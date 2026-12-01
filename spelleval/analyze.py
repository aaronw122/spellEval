"""Paired analysis of clean vs typo vs braindump on tasks whose reference patch passes.

Solve rate: exact McNemar (binomial on discordant pairs). Effort metrics (output tokens,
cost, turns, tool calls): total ratio vs clean with a 95% bootstrap CI that resamples
whole repos (so repos with many tasks, e.g. httrack, cannot dominate), plus a sign test.
Usage: uv run python -m spelleval.analyze   -> prints and writes results/summary.md
"""

import json
import random
from collections import defaultdict
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNS, RESULTS = ROOT / "runs", ROOT / "results"
TASKS = ROOT / "data/tasks.jsonl"
CONDITIONS = ["clean", "typo", "braindump"]
METRICS = ["output_tokens", "cost_usd", "num_turns", "tool_calls"]
BOOT = 10000


def reports(name: str) -> dict[str, dict]:
    out = {}
    for f in (RESULTS / f"eval_{name}").glob("*/report.json"):
        r = json.loads(f.read_text())
        out[r["instance_id"]] = r
    return out


def binom_two_sided(k: int, n: int) -> float:
    if n == 0:
        return 1.0
    tail = sum(comb(n, i) for i in range(min(k, n - k) + 1)) / 2**n
    return min(1.0, 2 * tail)


def load() -> tuple[dict[str, dict], dict[str, dict[str, dict]]]:
    tasks = {t["instance_id"]: t for t in map(json.loads, TASKS.read_text().splitlines())}
    gold = reports("gold")
    graded = {c: reports(c) for c in CONDITIONS}
    rows: dict[str, dict[str, dict]] = {}
    for iid in tasks:
        if not gold.get(iid, {}).get("resolved"):
            continue
        per = {}
        for c in CONDITIONS:
            res = RUNS / iid / c / "result.json"
            if not res.exists():
                break
            r = json.loads(res.read_text())
            if iid in graded[c]:
                r["resolved"] = graded[c][iid]["resolved"]
            elif r["patch_bytes"] == 0:
                r["resolved"] = False  # empty patch: graded as unresolved
            else:
                break
            per[c] = r
        if len(per) == len(CONDITIONS):
            rows[iid] = per
    return tasks, rows


def cluster_ratio_ci(ids: list[str], tasks: dict, rows: dict, cond: str, metric: str) -> tuple[float, float, float]:
    by_repo = defaultdict(list)
    for i in ids:
        by_repo[tasks[i]["repo"]].append(i)
    repos = list(by_repo)

    def ratio(sample_ids):
        a = sum(rows[i]["clean"][metric] or 0 for i in sample_ids)
        b = sum(rows[i][cond][metric] or 0 for i in sample_ids)
        return b / a - 1 if a else float("nan")

    rng = random.Random(0)
    boots = sorted(
        ratio([i for r in (rng.choice(repos) for _ in repos) for i in by_repo[r]]) for _ in range(BOOT)
    )
    return ratio(ids), boots[int(0.025 * BOOT)], boots[int(0.975 * BOOT)]


def main():
    tasks, rows = load()
    ids = sorted(rows)
    n = len(ids)
    lines = [f"# Results: {n} valid SWE-bench-Live tasks ({len({tasks[i]['repo'] for i in ids})} repos)\n"]
    lines += [
        "| Version | Solved | Solve % | Total $ | Mean turns | Mean tool calls | Mean output tokens |",
        "|---|---|---|---|---|---|---|",
    ]
    for c in CONDITIONS:
        rs = [rows[i][c] for i in ids]
        solved = sum(r["resolved"] for r in rs)
        mean = lambda k: sum(r[k] or 0 for r in rs) / n
        lines.append(
            f"| {c} | {solved}/{n} | {100 * solved / n:.0f}% | {sum(r['cost_usd'] or 0 for r in rs):.2f} "
            f"| {mean('num_turns'):.1f} | {mean('tool_calls'):.1f} | {mean('output_tokens'):,.0f} |"
        )
    lines.append("\n## Solve rate vs clean (paired, exact McNemar)\n")
    for c in CONDITIONS[1:]:
        only_clean = sum(rows[i]["clean"]["resolved"] and not rows[i][c]["resolved"] for i in ids)
        only_c = sum(rows[i][c]["resolved"] and not rows[i]["clean"]["resolved"] for i in ids)
        p = binom_two_sided(only_c, only_clean + only_c)
        lines.append(f"- {c}: {only_clean} solved only with clean, {only_c} only with {c}; p = {p:.2f}")
    lines.append("\n## Effort vs clean (total change, 95% CI resampling repos; sign test)\n")
    lines += ["| Metric | " + " | ".join(CONDITIONS[1:]) + " |", "|---|" + "---|" * (len(CONDITIONS) - 1)]
    for m in METRICS:
        cells = []
        for c in CONDITIONS[1:]:
            est, lo, hi = cluster_ratio_ci(ids, tasks, rows, c, m)
            more = sum((rows[i][c][m] or 0) > (rows[i]["clean"][m] or 0) for i in ids)
            less = sum((rows[i][c][m] or 0) < (rows[i]["clean"][m] or 0) for i in ids)
            cells.append(f"{est:+.0%} [{lo:+.0%}, {hi:+.0%}], more on {more}/{more + less}, p = {binom_two_sided(more, more + less):.1g}")
        lines.append(f"| {m} | " + " | ".join(cells) + " |")
    lines.append("\n## By language (solved: clean / typo / braindump)\n")
    langs = defaultdict(list)
    for i in ids:
        langs[tasks[i]["language"]].append(i)
    for lang, li in sorted(langs.items(), key=lambda x: -len(x[1])):
        s = [sum(rows[i][c]["resolved"] for i in li) for c in CONDITIONS]
        lines.append(f"- {lang} ({len(li)} tasks): {s[0]} / {s[1]} / {s[2]}")
    text = "\n".join(lines) + "\n"
    (RESULTS / "summary.md").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
