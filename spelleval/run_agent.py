"""Run Claude Code (via TokenParty) on each prompt variant inside its SWE-bench environment.

Per (instance_id, condition):
  1. Start the task's prebuilt SWE-bench image and copy /testbed to the host.
  2. Restart the container with that host copy bind-mounted at /testbed, so the agent
     edits files on the host and runs Python/tests in the real environment via docker exec.
  3. Run `claude -p <prompt>` headless with an isolated config dir; save the stream-json
     trajectory and the final result event (cost, tokens, turns).
  4. Diff /testbed against its pre-run snapshot tree -> model patch for the grader.

Usage: uv run python -m spelleval.run_agent [--workers 3] [--only ID ...] [--conditions ...]
"""

import argparse
import json
import os
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VARIANTS = ROOT / "data/variants.jsonl"
RUNS = ROOT / "runs"
# Per-run repo copies are large and short-lived; a .noindex dir keeps Spotlight off them.
SCRATCH = ROOT / "scratch.noindex"
MODEL = "claude-sonnet-5-5"
MAX_TURNS = 100
TIMEOUT_S = 45 * 60
ACTIVATE = "source /opt/miniconda3/bin/activate testbed"

ENV_NOTE = """\
You are working in a git repository (the current directory). Its Python environment is \
in a Docker container named {container}, where this directory is mounted at /testbed, so \
your file edits apply there immediately. Run Python, tests, or scripts with:
  docker exec -w /testbed {container} bash -lc '{activate} && <command>'
Do not run the project's code on the host. No one is available to answer questions: work \
autonomously and stop when you are done."""


def image_for(iid: str) -> str:
    return f"swebench/sweb.eval.x86_64.{iid.replace('__', '_1776_')}:latest".lower()


def sh(*args: str, check: bool = True, **kw) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, check=check, text=True, capture_output=True, **kw)


def dexec(container: str, cmd: str) -> str:
    return sh("docker", "exec", "-w", "/testbed", container, "bash", "-lc", cmd).stdout


def tokenparty_env(config_dir: Path) -> dict[str, str]:
    key = os.environ.get("MINT_API")
    if not key:
        for line in (Path.home() / ".env").read_text().splitlines():
            if line.startswith("MINT_API="):
                key = line.split("=", 1)[1].strip().strip("\"'")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "CLAUDE_"))}
    env |= {
        "ANTHROPIC_BASE_URL": "https://api.tokenparty.net",
        "ANTHROPIC_AUTH_TOKEN": key or "",
        "CLAUDE_CONFIG_DIR": str(config_dir),  # no user CLAUDE.md, hooks, MCP, or history
        "DISABLE_AUTOUPDATER": "1",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    }
    return env


def run_one(row: dict) -> dict:
    iid, cond = row["instance_id"], row["condition"]
    out = RUNS / iid / cond
    result_path = out / "result.json"
    if result_path.exists():
        return json.loads(result_path.read_text())
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    repo, cfg = SCRATCH / f"{iid}-{cond}", out / "claude_config"
    shutil.rmtree(repo, ignore_errors=True)
    repo.parent.mkdir(exist_ok=True)
    cfg.mkdir()
    container = f"sbx-{iid}-{cond}".replace("__", "-").lower()
    image = image_for(iid)
    sh("docker", "rm", "-f", container, check=False)
    try:
        sh("docker", "create", "--platform", "linux/amd64", "--name", container, image)
        sh("docker", "cp", f"{container}:/testbed", str(repo))
        sh("docker", "rm", container)
        sh(
            "docker", "run", "-d", "--platform", "linux/amd64", "--name", container,
            "-v", f"{repo}:/testbed", image, "sleep", "infinity",
        )
        # Snapshot the starting tree without moving HEAD, so the diff excludes env setup.
        base_tree = dexec(container, "git add -A && git write-tree && git reset -q").strip()

        note = ENV_NOTE.format(container=container, activate=ACTIVATE)
        start = time.time()
        with open(out / "trajectory.jsonl", "w") as traj, open(out / "stderr.log", "w") as err:
            try:
                proc = subprocess.run(
                    [
                        "claude", "-p", row["prompt"], "--model", MODEL,
                        "--output-format", "stream-json", "--verbose",
                        "--dangerously-skip-permissions", "--max-turns", str(MAX_TURNS),
                        "--append-system-prompt", note,
                    ],
                    cwd=repo, env=tokenparty_env(cfg), stdout=traj, stderr=err,
                    text=True, timeout=TIMEOUT_S,
                )
                exit_code, timed_out = proc.returncode, False
            except subprocess.TimeoutExpired:
                exit_code, timed_out = None, True
        wall = time.time() - start

        patch = dexec(container, f"git add -A && git diff --cached {base_tree} && git reset -q")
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
        shutil.rmtree(repo, ignore_errors=True)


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
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--conditions", nargs="*", default=["clean", "typo", "braindump"])
    args = ap.parse_args()
    rows = [json.loads(l) for l in VARIANTS.read_text().splitlines()]
    rows = [r for r in rows if r["condition"] in args.conditions]
    if args.only:
        rows = [r for r in rows if r["instance_id"] in args.only]

    def safe(row):
        try:
            r = run_one(row)
            print(f"[done] {row['instance_id']} {row['condition']} ${r.get('cost_usd')} turns={r.get('num_turns')} patch={r.get('patch_bytes')}", flush=True)
        except Exception as e:  # keep the batch going; the row is retried on the next invocation
            print(f"[fail] {row['instance_id']} {row['condition']}: {e}", flush=True)

    with ThreadPoolExecutor(args.workers) as pool:
        list(pool.map(safe, rows))


if __name__ == "__main__":
    main()
