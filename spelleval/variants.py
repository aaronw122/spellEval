"""Build clean / typo / braindump variants for every task in data/tasks.jsonl.

Usage: uv run python -m spelleval.variants [--only ID ...] [--rebuild]
Writes data/variants.jsonl: one row per (instance_id, condition) with the prompt text.
Existing tasks are kept unless --rebuild: brain dumps are not deterministic, so
regenerating would invalidate runs already made with the old prompt.
"""

import argparse
import json
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from spelleval.braindump import brain_dump
from spelleval.typos import add_typos

TASKS = Path("data/tasks.jsonl")
OUT = Path("data/variants.jsonl")


def build(task: dict) -> list[dict]:
    iid, issue = task["instance_id"], task["problem_statement"]
    seed = zlib.crc32(iid.encode())
    dump, issues = brain_dump(issue)
    if issues:
        print(f"[warn] {iid}: braindump unresolved: {issues[:3]}")
    return [
        {"instance_id": iid, "condition": "clean", "prompt": issue},
        {"instance_id": iid, "condition": "typo", "prompt": add_typos(issue, seed=seed)},
        {"instance_id": iid, "condition": "braindump", "prompt": dump, "problems": issues},
    ]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--rebuild", action="store_true", help="regenerate tasks already in the file")
    args = ap.parse_args()
    tasks = [json.loads(l) for l in TASKS.read_text().splitlines()]
    sampled = {t["instance_id"] for t in tasks}
    if args.only:
        tasks = [t for t in tasks if t["instance_id"] in args.only]
    wanted = {t["instance_id"] for t in tasks}
    existing = [json.loads(l) for l in OUT.read_text().splitlines()] if OUT.exists() else []
    redo = wanted if args.rebuild else set()
    # Drop prompts for tasks no longer in the sample, and those being rebuilt.
    kept = [r for r in existing if r["instance_id"] in sampled and r["instance_id"] not in redo]
    have = {r["instance_id"] for r in kept}
    todo = [t for t in tasks if t["instance_id"] not in have]
    with ThreadPoolExecutor(8) as pool:
        new = [r for rs in pool.map(build, todo) for r in rs]
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("".join(json.dumps(r) + "\n" for r in kept + new))
    print(f"kept {len(kept)} rows, added {len(new)}; {OUT} has {len(kept) + len(new)} rows")


if __name__ == "__main__":
    main()
