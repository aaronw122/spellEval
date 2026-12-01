"""Remove build output from saved agent patches.

Our extractor diffs the repo against a snapshot taken before the agent ran, including
untracked files. Repos whose build directory is not gitignored (httrack's build/) then
leak rebuilt artifacts and binaries into the patch, which fails to apply. SWE-bench-Live's
own `git diff HEAD` would drop those, but it also drops new source files the agent adds,
which can be part of a correct fix.

Rule: drop a diff block when its path was untracked in the original image, or sits under a
directory that held only untracked files there (a build dir). Keep tracked files and new
files the agent created in the source tree. Runs whose patch changes lose their grade
report so the pipeline re-grades them; the original is kept as patch.untracked_included.diff.

Usage: uv run python -m spelleval.repatch [--workers 24]
"""

import argparse
import json
import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import PurePosixPath

from spelleval import modal_backend as mb
from spelleval.run_agent import FIND_REPO, RUNS, TASKS

CONDITIONS = ["clean", "typo", "braindump"]
BLOCK = re.compile(r"^diff --git a/(.*?) b/", re.M)
ORIGINAL = "patch.untracked_included.diff"


def repo_files(task: dict) -> tuple[set[str], set[str]]:
    """(tracked files, untracked files) in the task image's repo before any agent edits."""
    sb = mb.sandbox(task, False, 1, 2048)
    try:
        repo = mb.run(sb, FIND_REPO).strip().splitlines()[-1]
        git = "git -c safe.directory='*'"
        tracked = mb.run(sb, f"{git} ls-files", repo, timeout=600).splitlines()
        untracked = mb.run(sb, f"{git} ls-files --others", repo, timeout=600).splitlines()
        return set(tracked), set(untracked)
    finally:
        sb.terminate()


def build_output_filter(tracked: set[str], untracked: set[str]):
    tracked_dirs = {str(p) for f in tracked for p in PurePosixPath(f).parents}
    # Directories that exist only because of untracked files (e.g. build/, build/tests/).
    build_dirs = {
        str(p) for f in untracked for p in PurePosixPath(f).parents
        if str(p) != "." and str(p) not in tracked_dirs
    }

    def is_build_output(path: str) -> bool:
        if path in tracked:
            return False
        if path in untracked:
            return True
        return any(str(p) in build_dirs for p in PurePosixPath(path).parents)

    return is_build_output


def is_binary(block: str) -> bool:
    head = block[:600]
    return "Binary files " in head or "GIT binary patch" in head or "\x00" in block


def filter_patch(patch: str, is_build_output) -> str:
    """Drop build-output paths and binary blocks (compiled artifacts are never a fix)."""
    starts = [m.start() for m in BLOCK.finditer(patch)] + [len(patch)]
    blocks = (patch[s:e] for s, e in zip(starts, starts[1:]))
    return "".join(
        b for b in blocks if not is_build_output(BLOCK.match(b).group(1)) and not is_binary(b)
    )


def process(task: dict) -> str:
    iid = task["instance_id"]
    dirs = [RUNS / iid / c for c in CONDITIONS if (RUNS / iid / c / "patch.diff").exists()]
    if not dirs:
        return f"{iid}: no runs"
    is_build_output = build_output_filter(*repo_files(task))
    changed = []
    for d in dirs:
        original = (d / ORIGINAL) if (d / ORIGINAL).exists() else (d / "patch.diff")
        old = original.read_text(errors="replace")
        new = filter_patch(old, is_build_output)
        current = (d / "patch.diff").read_text(errors="replace")
        if new != old and not (d / ORIGINAL).exists():
            (d / ORIGINAL).write_text(old)
        if new != current:
            (d / "patch.diff").write_text(new)
            result = json.loads((d / "result.json").read_text())
            result["patch_bytes"] = len(new)
            result["patch_bytes_with_build_output"] = len(old)
            (d / "result.json").write_text(json.dumps(result, indent=2))
            shutil.rmtree(mb.RESULTS / f"eval_{d.name}" / iid, ignore_errors=True)
            changed.append(f"{d.name} {len(old)}->{len(new)}")
    return f"{iid}: " + (", ".join(changed) if changed else "unchanged")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=24)
    args = ap.parse_args()
    tasks = [json.loads(l) for l in TASKS.read_text().splitlines()]
    with ThreadPoolExecutor(args.workers) as pool:
        for line in pool.map(process, tasks):
            if "unchanged" not in line and "no runs" not in line:
                print(line, flush=True)


if __name__ == "__main__":
    main()
