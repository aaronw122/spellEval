"""Run agent rollouts and SWE-bench-Live grading in Modal sandboxes (native x86, no local Docker).

Agent: same as run_agent.py, but the task image runs as a Modal Sandbox with the Linux
Claude Code binaries mounted at /opt/claude.

Grading mirrors SWE-bench-Live's evaluate_instance on a fresh sandbox from the pristine
image, with its resources (4 CPUs, 16 GB): an interactive bash in /testbed applies the
test patch, then the candidate patch (git apply --reject --whitespace=nowarn), runs
rebuild_cmds, test_cmds, then print_cmds; the printed log is parsed with the task's own
log_parser script and scored with the harness's FAIL_TO_PASS / PASS_TO_PASS rule.

Network: grading runs online like the official harness, with NuGet's live vulnerability
audit disabled (advisories published after a task was built turn into build errors). If
the reference patch fails online, it is retried offline (some tests hit live endpoints);
each task's three conditions are then graded in the mode its reference patch passed in.
Reports land in results/eval_<name>/<instance_id>/report.json.
"""

import json
import time
from pathlib import Path

import modal

from spelleval.llm import endpoint_env
from spelleval.run_agent import (
    CLAUDE_BIN_DIR, ENV_NOTE, FIND_REPO, MAX_TURNS, MODEL, RUNS, TIMEOUT_S, summarize,
)

RESULTS = Path(__file__).resolve().parent.parent / "results"
APP_NAME = "spelleval"
GRADE_CPU, GRADE_MEM_MB = 4, 16 * 1024  # SWE-bench-Live harness container limits
AGENT_CPU, AGENT_MEM_MB = 4, (16 * 1024, 64 * 1024)  # same request; burst for big C++ builds
SANDBOX_TIMEOUT_S = 4 * 60 * 60
GRADE_TIMEOUT_S = 150 * 60  # harness per-command timeout
LOG_MARKER = "<<<SPELLEVAL_TEST_LOG>>>"
DRIFT_ENV = {"NuGetAudit": "false"}  # MSBuild reads env vars as properties

_app: modal.App | None = None


def app() -> modal.App:
    global _app
    if _app is None:
        _app = modal.App.lookup(APP_NAME, create_if_missing=True)
    return _app


TOOLS_DIR = CLAUDE_BIN_DIR.parent / "tools"  # static x86 subreaper (vendor_src/subreaper.c)
SUBREAPER = "/opt/tools/subreaper"


def task_image(task: dict, with_claude: bool) -> modal.Image:
    image = modal.Image.from_registry(task["docker_image"]).entrypoint([])
    image = image.add_local_dir(str(TOOLS_DIR), "/opt/tools")
    if with_claude:
        image = image.add_local_dir(str(CLAUDE_BIN_DIR), "/opt/claude")
    return image


def sandbox(
    task: dict, with_claude: bool, cpu: float, memory, block_network: bool = False
) -> modal.Sandbox:
    # vm runtime: a real Linux kernel with IPv6 loopback, like a Docker host. The default
    # gVisor runtime cannot bind ::1, which fails hundreds of network tests (e.g. c-ares).
    return modal.Sandbox.create(
        "sleep", "infinity", app=app(), image=task_image(task, with_claude),
        cpu=cpu, memory=memory, timeout=SANDBOX_TIMEOUT_S, runtime="vm",
        block_network=block_network,
    )


def run(sb: modal.Sandbox, cmd: str, workdir: str = "/", timeout: int = 600) -> str:
    # Bytes mode: build/test logs can contain non-UTF-8 output (e.g. Latin-1 test data).
    proc = sb.exec("bash", "-lc", cmd, workdir=workdir, timeout=timeout, text=False)
    out = proc.stdout.read()
    proc.wait()
    return out.decode("utf-8", errors="replace")


def write_file(sb: modal.Sandbox, path: str, content: str) -> None:
    proc = sb.exec("bash", "-c", f"cat > {path}")
    proc.stdin.write(content)
    proc.stdin.write_eof()
    proc.stdin.drain()
    proc.wait()


POLL_S = 20


def run_long(
    sb: modal.Sandbox, script: str, env: dict[str, str], timeout: int, workdir: str = "/"
) -> tuple[str, int | None]:
    """Run a long bash script detached, polling for completion, then read its output.

    Holding one exec stream open for a long build fails on Modal ("exec not found"), so
    the script runs in the background (under the subreaper) writing to a file, and only
    short execs touch the sandbox. Returns (combined output, exit code or None on timeout).
    """
    write_file(sb, "/tmp/job.sh", script)
    launch = (
        f"cd {workdir} && setsid nohup {SUBREAPER} bash /tmp/job.sh </dev/null "
        "> /tmp/job.out 2>&1; echo $? > /tmp/job.rc"
    )
    sb.exec("bash", "-c", f"( {launch} ) </dev/null >/dev/null 2>&1 &", env=env).wait()
    deadline = time.time() + timeout
    rc = None
    while time.time() < deadline:
        time.sleep(POLL_S)
        status = run(sb, "cat /tmp/job.rc 2>/dev/null").strip()
        if status:
            rc = int(status)
            break
    if rc is None:
        run(sb, "pkill -f /tmp/job.sh || true")
    return run(sb, "cat /tmp/job.out", timeout=900), rc


def run_agent(row: dict, task: dict) -> dict:
    """One agent rollout; writes runs/<iid>/<cond>/{trajectory.jsonl,patch.diff,result.json}."""
    iid, cond = row["instance_id"], row["condition"]
    out = RUNS / iid / cond
    result_path = out / "result.json"
    if result_path.exists():
        return json.loads(result_path.read_text())
    out.mkdir(parents=True, exist_ok=True)
    sb = sandbox(task, True, AGENT_CPU, AGENT_MEM_MB)
    try:
        repo = run(sb, FIND_REPO).strip().splitlines()[-1]
        musl = run(sb, "ls /lib/ld-musl-* >/dev/null 2>&1 && echo musl || true").strip()
        binary = "/opt/claude/claude-linux-x64" + ("-musl" if musl else "")
        git = "git -c safe.directory='*'"
        run(sb, "mkdir -p /claude_config")
        env = endpoint_env() | {
            "CLAUDE_CONFIG_DIR": "/claude_config",
            "DISABLE_AUTOUPDATER": "1",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "IS_SANDBOX": "1",
        } | DRIFT_ENV
        start = time.time()
        write_file(sb, "/tmp/prompt.txt", row["prompt"])
        write_file(sb, "/tmp/env_note.txt", ENV_NOTE)
        script = (
            f'{binary} -p "$(cat /tmp/prompt.txt)" --model {MODEL} '
            "--output-format stream-json --verbose --dangerously-skip-permissions "
            f'--max-turns {MAX_TURNS} --append-system-prompt "$(cat /tmp/env_note.txt)"\n'
        )
        output, exit_code = run_long(sb, script, env, TIMEOUT_S, workdir=repo)
        lines = output.splitlines(keepends=True)
        (out / "trajectory.jsonl").write_text("".join(l for l in lines if l.startswith("{")))
        (out / "stderr.log").write_text("".join(l for l in lines if not l.startswith("{")))
        wall = time.time() - start
        timed_out = exit_code is None
        # SWE-bench-Live protocol: tracked files only (untracked build output never leaks in).
        patch = run(sb, f"{git} --no-pager diff HEAD --text", repo)
        (out / "patch.diff").write_text(patch)
        result = summarize(out / "trajectory.jsonl") | {
            "instance_id": iid, "condition": cond, "exit_code": exit_code,
            "timed_out": timed_out, "wall_s": round(wall, 1), "patch_bytes": len(patch),
        }
        result_path.write_text(json.dumps(result, indent=2))
        return result
    finally:
        sb.terminate()


def parse_log(parser_script: str, log: str) -> dict[str, str]:
    """SWE-bench-Live's run_parser: the task ships a script defining parser(log)."""
    namespace: dict = {}
    exec(parser_script, namespace)
    return namespace["parser"](log)


def score(task: dict, status: dict[str, str]) -> dict:
    """The harness's resolved rule, unchanged."""
    suc = {t for t, s in status.items() if "pass" in s.lower()}
    fail = {t for t, s in status.items() if "fail" in s.lower()}
    f2p, p2p = set(task["FAIL_TO_PASS"]), set(task["PASS_TO_PASS"])
    report = {
        "instance_id": task["instance_id"],
        "resolved": False,
        "PASS_TO_PASS": {"success": sorted(suc & p2p), "failure": sorted(fail & p2p)},
        "FAIL_TO_PASS": {"success": sorted(suc & f2p), "failure": sorted(fail & f2p)},
    }
    f2p_ok = f2p <= set(report["FAIL_TO_PASS"]["success"]) or (
        len(report["FAIL_TO_PASS"]["success"]) == len(f2p)
    )
    if not report["PASS_TO_PASS"]["failure"] and not report["FAIL_TO_PASS"]["failure"] and f2p_ok:
        report["resolved"] = True
    return report


def _grade_run(task: dict, patch: str, out: Path, online: bool) -> dict:
    """One grading pass in a fresh sandbox; writes logs and report.json under `out`."""
    out.mkdir(parents=True, exist_ok=True)
    sb = sandbox(task, False, GRADE_CPU, GRADE_MEM_MB, block_network=not online)
    try:
        write_file(sb, "/tmp/test.diff", task["test_patch"])
        write_file(sb, "/tmp/pred.diff", patch)
        lines = [
            "exec 2>&1",
            "cd /testbed",
            "git apply --reject  --whitespace=nowarn  /tmp/test.diff",
            "git apply --reject  --whitespace=nowarn  /tmp/pred.diff",
            " ; ".join(task.get("rebuild_cmds") or []),
            " ; ".join(task["test_cmds"]),
            f"echo '{LOG_MARKER}'",
            " ; ".join(task["print_cmds"]),
        ]
        script = "\n".join(l for l in lines if l.strip()) + "\n"
        write_file(sb, "/tmp/grade.sh", script)
        # Interactive bash, like the harness's tty session (sources ~/.bashrc).
        full, _ = run_long(
            sb, "bash -i /tmp/grade.sh\n", {"TERM": "xterm-mono"} | DRIFT_ENV, GRADE_TIMEOUT_S
        )
    finally:
        sb.terminate()
    pre, _, log = full.partition(LOG_MARKER) if LOG_MARKER in full else ("", "", full)
    (out / "build_and_test_output.txt").write_text(pre)  # patch apply, rebuild, test run
    (out / "post_patch_log.txt").write_text(log)
    status = parse_log(task["log_parser"], log)
    (out / "status.json").write_text(json.dumps(status, indent=1))
    report = score(task, status) | {"network": "online" if online else "offline"}
    (out / "report.json").write_text(json.dumps(report, indent=1))
    return report


def grade(task: dict, name: str, patch: str) -> dict | None:
    """Grade one patch; name 'gold' grades the reference fix and picks the network mode.
    Returns the report, or None for an empty patch (or a task without a valid gold)."""
    iid = task["instance_id"]
    final = RESULTS / f"eval_{name}" / iid / "report.json"
    if final.exists():
        return json.loads(final.read_text())
    if name == "gold":
        # Online first (like the harness), then offline (live endpoints), then online once
        # more (flaky tests); the first passing mode is used for all three conditions.
        attempts = [("online", True), ("offline", False), ("online_retry", True)]
        for label, online in attempts:
            report = _grade_run(task, patch, RESULTS / f"eval_gold_{label}" / iid, online=online)
            if report["resolved"]:
                break
        final.parent.mkdir(parents=True, exist_ok=True)
        final.write_text(json.dumps(report, indent=1))
        return report
    if not patch.strip():
        return None
    gold = json.loads((RESULTS / "eval_gold" / iid / "report.json").read_text())
    return _grade_run(task, patch, final.parent, online=gold["network"] == "online")
