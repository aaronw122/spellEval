"""Process each task end to end:

  grade the reference patch (skip the task if it fails, saving agent spend) -> run the
  agent on clean/typo/braindump -> grade the 3 patches.

Backends:
  modal  Modal sandboxes (native x86); --workers tasks run in parallel. Default.
  local  local Docker, one task at a time: pull image, process, delete image.

Resumable: finished runs and graded reports are skipped on restart.
Usage: uv run python -m spelleval.pipeline [--backend modal|local] [--workers 10] [--only ID ...]
Then:  uv run python -m spelleval.grade --summary
"""

import argparse
import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

from spelleval.grade import CONDITIONS, RESULTS, grade, harness, reports
from spelleval.run_agent import RUNS, TASKS, VARIANTS, run_one


def pull(image: str, attempts: int = 5) -> None:
    for i in range(attempts):
        proc = subprocess.run(
            ["docker", "pull", "--platform", "linux/amd64", "-q", image],
            text=True, capture_output=True,
        )
        if proc.returncode == 0:
            return
        print(f"[pull] {image} failed ({proc.stderr.strip()[:120]}); retry {i + 1}", flush=True)
        time.sleep(60 * (i + 1))  # Docker Hub rate limits reset over time
    raise RuntimeError(f"could not pull {image}")


def process_local(task: dict, rows: list[dict], tag: str) -> None:
    iid, image = task["instance_id"], task["docker_image"]
    try:
        pull(image)
        if iid not in reports("gold"):
            harness("gold", RESULTS / "eval_gold", 1, [iid])
        if not reports("gold").get(iid):
            print(f"{tag}: reference patch fails here; skipped", flush=True)
            return
        for row in rows:
            r = run_one(row, image)
            print(f"{tag} {row['condition']}: ${r.get('cost_usd')} turns={r.get('num_turns')} patch={r.get('patch_bytes')}", flush=True)
        for cond in CONDITIONS:
            grade(cond, 1, [iid])
    finally:
        subprocess.run(["docker", "rmi", "-f", image], capture_output=True)


def process_modal(task: dict, rows: list[dict], tag: str) -> None:
    from spelleval import modal_backend as mb

    gold = mb.grade(task, "gold", task["patch"])
    if not (gold and gold["resolved"]):
        print(f"{tag}: reference patch fails here; skipped", flush=True)
        return

    def agent_then_grade(row: dict) -> None:
        r = mb.run_agent(row, task)
        print(f"{tag} {row['condition']}: ${r.get('cost_usd')} turns={r.get('num_turns')} patch={r.get('patch_bytes')}", flush=True)
        patch = (RUNS / task["instance_id"] / row["condition"] / "patch.diff").read_text()
        mb.grade(task, row["condition"], patch)

    # The three conditions are independent sandboxes; run them side by side.
    with ThreadPoolExecutor(len(rows)) as pool:
        list(pool.map(agent_then_grade, rows))


def done(iid: str) -> bool:
    gold = reports("gold")
    if iid in gold and not gold[iid]:
        return True
    return iid in gold and all(iid in reports(c) or _empty(iid, c) for c in CONDITIONS)


def _empty(iid: str, cond: str) -> bool:
    """Empty patches get no grader report; count them as graded (unresolved)."""
    patch = RUNS / iid / cond / "patch.diff"
    return patch.exists() and not patch.read_text().strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", choices=["modal", "local"], default="modal")
    ap.add_argument("--workers", type=int, default=10, help="parallel tasks (modal only)")
    ap.add_argument("--only", nargs="*")
    args = ap.parse_args()
    tasks = [json.loads(l) for l in TASKS.read_text().splitlines()]
    if args.only:
        tasks = [t for t in tasks if t["instance_id"] in args.only]
    variants: dict[str, list[dict]] = {}
    for r in map(json.loads, VARIANTS.read_text().splitlines()):
        variants.setdefault(r["instance_id"], []).append(r)
    RESULTS.mkdir(exist_ok=True)
    process = process_modal if args.backend == "modal" else process_local

    def one(item: tuple[int, dict]) -> None:
        n, task = item
        iid = task["instance_id"]
        tag = f"[{n}/{len(tasks)}] {iid}"
        if done(iid):
            print(f"{tag}: done", flush=True)
            return
        try:
            process(task, variants[iid], tag)
            print(f"{tag}: resolved " + ", ".join(f"{c}={reports(c).get(iid)}" for c in CONDITIONS), flush=True)
        except Exception as e:  # keep going; the task is retried on the next invocation
            print(f"{tag}: error {type(e).__name__}: {e}", flush=True)

    workers = args.workers if args.backend == "modal" else 1
    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(one, enumerate(tasks, 1)))


if __name__ == "__main__":
    main()
