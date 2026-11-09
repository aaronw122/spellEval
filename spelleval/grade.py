"""Grade agent patches with the SWE-bench harness and summarize per condition.

Usage:
  uv run python -m spelleval.grade            # grade every condition, then summarize
  uv run python -m spelleval.grade --summary  # summarize existing reports only
Writes results/summary.md and results/per_task.csv.
"""

import argparse
import csv
import json
import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNS, RESULTS = ROOT / "runs", ROOT / "results"
DATASET = "SWE-bench/SWE-bench_Verified"
CONDITIONS = ["clean", "typo", "braindump"]


def predictions(cond: str) -> Path:
    rows = [
        {"instance_id": d.parent.name, "model_name_or_path": cond, "model_patch": (d / "patch.diff").read_text()}
        for d in sorted(RUNS.glob(f"*/{cond}"))
        if (d / "patch.diff").exists()
    ]
    path = RESULTS / f"preds_{cond}.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return path


def grade(cond: str, workers: int) -> None:
    preds = predictions(cond)
    ids = [json.loads(l)["instance_id"] for l in preds.read_text().splitlines()]
    subprocess.run(
        [
            sys.executable, "-m", "swebench.harness.run_evaluation",
            "-d", DATASET, "-p", str(preds), "-id", cond, "-i", *ids,
            "--max_workers", str(workers), "--report_dir", str(RESULTS),
        ],
        check=True, cwd=RESULTS,
    )


def resolved_ids(cond: str) -> set[str] | None:
    reports = list(RESULTS.glob(f"{cond}.{cond}.json"))
    if not reports:
        return None
    return set(json.loads(reports[0].read_text()).get("resolved_ids", []))


def summarize() -> str:
    rows = []
    for cond in CONDITIONS:
        resolved = resolved_ids(cond)
        for f in sorted(RUNS.glob(f"*/{cond}/result.json")):
            r = json.loads(f.read_text())
            r["resolved"] = None if resolved is None else r["instance_id"] in resolved
            rows.append(r)
    if not rows:
        return "no results yet"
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
    text = "\n".join(lines)
    (RESULTS / "summary.md").write_text(text + "\n")
    return text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args()
    RESULTS.mkdir(exist_ok=True)
    if not args.summary:
        for cond in CONDITIONS:
            grade(cond, args.workers)
    print(summarize())


if __name__ == "__main__":
    main()
