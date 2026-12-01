"""Run Claude Code on each prompt variant inside its SWE-bench-Live task container.

Per (instance_id, condition):
  1. Start the task's image with a Linux Claude Code binary and a fresh, empty Claude
     config dir mounted in (no user CLAUDE.md, hooks, MCP, or history).
  2. Snapshot the repo tree, then run `claude -p <prompt>` headless inside the container,
     in the repo, so the agent uses the task's real toolchain directly. The stream-json
     trajectory and final result event (cost, tokens, turns) are saved on the host.
  3. Diff the repo against the snapshot -> model patch for the grader.

Endpoint settings come from spelleval.llm (environment or gitignored .env).
Usage: uv run python -m spelleval.run_agent [--workers 1] [--only ID ...] [--conditions ...]
"""

import argparse
import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from spelleval.llm import endpoint_env

ROOT = Path(__file__).resolve().parent.parent
TASKS = ROOT / "data/tasks.jsonl"
VARIANTS = ROOT / "data/variants.jsonl"
RUNS = ROOT / "runs"
CLAUDE_BIN_DIR = ROOT / "vendor/claude-linux"  # claude-linux-x64 and claude-linux-x64-musl
MODEL = "claude-sonnet-5-5"
MAX_TURNS = 100
TIMEOUT_S = 60 * 60

# Benchmark-wide instructions only (SWE-bench-Live protocol: nothing task-specific).
ENV_NOTE = """\
You are running inside the task's Docker container. The current directory is the \
repository, and its build and test toolchain is installed. No one is available to answer \
questions: work autonomously and stop when you are done."""

# Same nested-repo rule as the SWE-bench-Live grader: /testbed, or a repo one level down.
FIND_REPO = (
    'cd /testbed && { [ -d .git ] || { g=$(find . -maxdepth 2 -mindepth 2 -type d -name .git '
    '-print -quit); [ -n "$g" ] && cd "${g%/.git}"; }; } && pwd'
)


def sh(*args: str, check: bool = True, **kw) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, check=check, text=True, capture_output=True, **kw)


def dexec(container: str, cmd: str, workdir: str = "/") -> str:
    return sh("docker", "exec", "-w", workdir, container, "bash", "-lc", cmd).stdout


def run_one(row: dict, image: str) -> dict:
    iid, cond = row["instance_id"], row["condition"]
    out = RUNS / iid / cond
    result_path = out / "result.json"
    if result_path.exists():
        return json.loads(result_path.read_text())
    cfg = out / "claude_config"
    cfg.mkdir(parents=True, exist_ok=True)
    container = f"sbx-{iid}-{cond}".replace("__", "-").lower()
    sh("docker", "rm", "-f", container, check=False)
    try:
        sh(
            "docker", "run", "-d", "--platform", "linux/amd64", "--name", container,
            "-v", f"{CLAUDE_BIN_DIR}:/opt/claude:ro", "-v", f"{cfg.resolve()}:/claude_config",
            "--entrypoint", "sleep", image, "infinity",
        )
        repo = dexec(container, FIND_REPO).strip().splitlines()[-1]
        musl = dexec(container, "ls /lib/ld-musl-* >/dev/null 2>&1 && echo musl || true").strip()
        binary = "/opt/claude/claude-linux-x64" + ("-musl" if musl else "")
        # Snapshot the starting tree without moving HEAD, so the diff excludes env setup.
        git = "git -c safe.directory='*'"
        base_tree = dexec(container, f"{git} add -A && {git} write-tree && {git} reset -q", repo).strip()

        env = endpoint_env() | {
            "CLAUDE_CONFIG_DIR": "/claude_config",
            "DISABLE_AUTOUPDATER": "1",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "IS_SANDBOX": "1",  # containers run as root; allows --dangerously-skip-permissions
        }
        env_args = [a for k, v in env.items() for a in ("-e", f"{k}={v}")]
        start = time.time()
        with open(out / "trajectory.jsonl", "w") as traj, open(out / "stderr.log", "w") as err:
            try:
                proc = subprocess.run(
                    [
                        "docker", "exec", "-w", repo, *env_args, container, binary,
                        "-p", row["prompt"], "--model", MODEL,
                        "--output-format", "stream-json", "--verbose",
                        "--dangerously-skip-permissions", "--max-turns", str(MAX_TURNS),
                        "--append-system-prompt", ENV_NOTE,
                    ],
                    stdout=traj, stderr=err, text=True, timeout=TIMEOUT_S,
                )
                exit_code, timed_out = proc.returncode, False
            except subprocess.TimeoutExpired:
                sh("docker", "exec", container, "pkill", "-f", "/opt/claude/", check=False)
                exit_code, timed_out = None, True
        wall = time.time() - start

        patch = dexec(
            container, f"{git} add -A && {git} diff --cached --text {base_tree} && {git} reset -q", repo
        )
        (out / "patch.diff").write_text(patch)
        result = summarize(out / "trajectory.jsonl")
        result |= {
            "instance_id": iid, "condition": cond, "exit_code": exit_code,
            "timed_out": timed_out, "wall_s": round(wall, 1), "patch_bytes": len(patch),
        }
        result_path.write_text(json.dumps(result, indent=2))
        return result
    finally:
        sh("docker", "rm", "-f", container, check=False)


def summarize(traj: Path) -> dict:
    """Pull cost/tokens/turns from the final result event; count tool calls ourselves."""
    final, tool_calls = {}, 0
    for line in traj.read_text().splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "assistant":
            tool_calls += sum(
                1 for b in ev["message"].get("content", []) if b.get("type") == "tool_use"
            )
        elif ev.get("type") == "result":
            final = ev
    usage = final.get("usage", {})
    return {
        "status": final.get("subtype", "missing"),
        "num_turns": final.get("num_turns"),
        "tool_calls": tool_calls,
        "cost_usd": final.get("total_cost_usd"),
        "input_tokens": usage.get("input_tokens"),
        "cache_creation_tokens": usage.get("cache_creation_input_tokens"),
        "cache_read_tokens": usage.get("cache_read_input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "duration_api_ms": final.get("duration_api_ms"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--conditions", nargs="*", default=["clean", "typo", "braindump"])
    args = ap.parse_args()
    images = {
        t["instance_id"]: t["docker_image"]
        for t in map(json.loads, TASKS.read_text().splitlines())
    }
    rows = [json.loads(l) for l in VARIANTS.read_text().splitlines()]
    rows = [r for r in rows if r["condition"] in args.conditions]
    if args.only:
        rows = [r for r in rows if r["instance_id"] in args.only]

    def safe(row):
        try:
            r = run_one(row, images[row["instance_id"]])
            print(f"[done] {row['instance_id']} {row['condition']} ${r.get('cost_usd')} turns={r.get('num_turns')} patch={r.get('patch_bytes')}", flush=True)
        except Exception as e:  # keep the batch going; the row is retried on the next invocation
            print(f"[fail] {row['instance_id']} {row['condition']}: {e}", flush=True)

    with ThreadPoolExecutor(args.workers) as pool:
        list(pool.map(safe, rows))


if __name__ == "__main__":
    main()
