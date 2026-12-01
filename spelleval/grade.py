"""Grade agent patches with the SWE-bench-Live harness and summarize per condition.

Usage:
  uv run python -m spelleval.grade --gold     # run reference patches: which tasks are valid here
  uv run python -m spelleval.grade            # grade every condition, then summarize
  uv run python -m spelleval.grade --summary  # summarize existing reports only
Writes results/summary.md and results/per_task.csv. When a gold run exists, only tasks
whose reference patch passes on this machine are scored (as the SWE-bench-Live docs advise).
"""

import argparse
import csv
import json
import statistics
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNS, RESULTS = ROOT / "runs", ROOT / "results"
TASKS = ROOT / "data/tasks.jsonl"
HARNESS = ROOT / "vendor/SWE-bench-Live"  # cloned harness with its own .venv
CONDITIONS = ["clean", "typo", "braindump"]


def harness(patch_dir: str, out: Path, workers: int, ids: list[str] | None = None) -> None:
    cmd = [
        str(HARNESS / ".venv/bin/python"), "-m", "evaluation.evaluation",
        "--dataset", str(TASKS), "--platform", "linux", "--patch_dir", patch_dir,
        "--output_dir", str(out), "--workers", str(workers), "--overwrite", "0",
    ]
    if ids:
        cmd += ["--instance_ids", *ids]
    subprocess.run(cmd, check=True, cwd=HARNESS)


def grade(cond: str, workers: int, ids: list[str] | None = None) -> None:
    preds = {
        d.parent.name: {"model_patch": (d / "patch.diff").read_text()}
        for d in sorted(RUNS.glob(f"*/{cond}"))
        if (d / "patch.diff").exists()
    }
    path = RESULTS / f"preds_{cond}.json"
    path.write_text(json.dumps(preds))
    todo = [i for i in (ids or preds) if i in preds]
    if todo:
        harness(str(path), RESULTS / f"eval_{cond}", workers, todo)


def reports(name: str) -> dict[str, bool]:
    """instance_id -> resolved, from per-task report.json files (results.json only holds the
    last harness call, and we call it once per task)."""
    out = {}
    for f in (RESULTS / f"eval_{name}").glob("*/report.json"):
        resolved = json.loads(f.read_text()).get("resolved")
        if resolved is not None:
            out[f.parent.name] = resolved
    return out


def success_ids(name: str) -> set[str] | None:
    graded = reports(name)
    return {i for i, ok in graded.items() if ok} if graded else None


def summarize() -> str:
    valid = success_ids("gold")
    rows = []
    for cond in CONDITIONS:
        resolved = success_ids(cond)
        for f in sorted(RUNS.glob(f"*/{cond}/result.json")):
            r = json.loads(f.read_text())
            if valid is not None and r["instance_id"] not in valid:
                continue
            r["resolved"] = None if resolved is None else r["instance_id"] in resolved
            rows.append(r)
    if not rows:
        return "no results yet"
    RESULTS.mkdir(exist_ok=True)
    with open(RESULTS / "per_task.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=sorted({k for r in rows for k in r}))
        w.writeheader()
        w.writerows(rows)

    def stat(rs, key, fn=statistics.mean):
        vals = [r[key] for r in rs if r.get(key) is not None]
        return fn(vals) if vals else float("nan")

    lines = [
        "| Condition | Runs | Resolved | Resolve % | Total $ | Mean $ | Mean turns | Mean tool calls | Mean output tok | Mean wall (min) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for cond in CONDITIONS:
        rs = [r for r in rows if r["condition"] == cond]
        if not rs:
            continue
        graded = [r for r in rs if r["resolved"] is not None]
        n_res = sum(r["resolved"] for r in graded)
        pct = f"{100 * n_res / len(graded):.0f}%" if graded else "-"
        lines.append(
            f"| {cond} | {len(rs)} | {n_res if graded else '-'} | {pct} "
            f"| {stat(rs, 'cost_usd', sum):.2f} | {stat(rs, 'cost_usd'):.2f} "
            f"| {stat(rs, 'num_turns'):.1f} | {stat(rs, 'tool_calls'):.1f} "
            f"| {stat(rs, 'output_tokens'):.0f} | {stat(rs, 'wall_s') / 60:.1f} |"
        )

    # Paired view against clean: only tasks with both runs graded.
    by = {(r["instance_id"], r["condition"]): r for r in rows}
    for cond in CONDITIONS[1:]:
        pairs = [
            (by[(i, "clean")], by[(i, cond)])
            for (i, c) in by
            if c == "clean" and (i, cond) in by and by[(i, "clean")]["resolved"] is not None
            and by[(i, cond)]["resolved"] is not None
        ]
        if not pairs:
            continue
        lost = sum(a["resolved"] and not b["resolved"] for a, b in pairs)
        gained = sum(b["resolved"] and not a["resolved"] for a, b in pairs)
        lines.append(
            f"\n{cond} vs clean over {len(pairs)} paired tasks: {lost} solved only when clean, "
            f"{gained} solved only with {cond}."
        )
    if valid is not None:
        lines.append(f"\nScored only the {len(valid)} tasks whose reference patch passes on this machine.")
    text = "\n".join(lines)
    (RESULTS / "summary.md").write_text(text + "\n")
    return text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--gold", action="store_true", help="run the reference patches only")
    ap.add_argument("--only", nargs="*", help="instance ids (with --gold)")
    ap.add_argument("--workers", type=int, default=1)
    args = ap.parse_args()
    RESULTS.mkdir(exist_ok=True)
    if args.gold:
        harness("gold", RESULTS / "eval_gold", args.workers, args.only)
        return
    if not args.summary:
        for cond in CONDITIONS:
            grade(cond, args.workers)
    print(summarize())


if __name__ == "__main__":
    main()
