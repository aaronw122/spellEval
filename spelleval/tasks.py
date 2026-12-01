"""Pick the task sample: SWE-bench-Live/MultiLang Linux tasks created after the model's
training cutoff, so the agent cannot have seen the issue or its fix.

Claude Sonnet 5.5's training data cutoff is Jun 2026, so we keep tasks whose PR was created
on or after 2026-07-01. Only English issues are kept: the noise conditions are English typos
and English speech, and an LLM rewrite of a non-English issue would also translate it.
Sampling is seeded and caps tasks per repo, so one big repo (e.g. 30 httrack issues)
cannot dominate the result.

Usage: uv run python -m spelleval.tasks --n 100 [--max-per-repo 5] [--max-image-gb 3]
Writes data/tasks.jsonl with full dataset rows (the grader reads this file directly).
"""

import argparse
import json
import random
import re
from collections import defaultdict
from pathlib import Path

import requests
from datasets import get_dataset_split_names, load_dataset

DATASET = "SWE-bench-Live/MultiLang"
CUTOFF = "2026-07-01"
OUT = Path("data/tasks.jsonl")
FENCE = re.compile(r"```.*?```", re.S)
LETTER = re.compile(r"[^\W\d_]")


def is_english(text: str) -> bool:
    """Prose (outside code fences) is at least 90% ASCII letters."""
    letters = LETTER.findall(FENCE.sub("", text))
    return not letters or sum(c.isascii() for c in letters) / len(letters) >= 0.9


def post_cutoff_tasks() -> list[dict]:
    rows = []
    for lang in get_dataset_split_names(DATASET):
        for r in load_dataset(DATASET, split=lang):
            if str(r["created_at"]) >= CUTOFF and is_english(r["problem_statement"]):
                rows.append(dict(r) | {"language": lang, "created_at": str(r["created_at"])})
    return rows


def image_gb(image: str) -> float | None:
    """Compressed size of the image's latest tag from the Docker Hub API (no pull)."""
    repo = image.split(":")[0]
    try:
        resp = requests.get(f"https://hub.docker.com/v2/repositories/{repo}/tags?page_size=1", timeout=20)
        return resp.json()["results"][0]["full_size"] / 1e9
    except (requests.RequestException, KeyError, IndexError, ValueError):
        return None


def sample(rows: list[dict], n: int, max_per_repo: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    rows = sorted(rows, key=lambda r: r["instance_id"])
    rng.shuffle(rows)
    per_repo: dict[str, int] = defaultdict(int)
    picked = []
    for r in rows:
        if per_repo[r["repo"]] < max_per_repo:
            per_repo[r["repo"]] += 1
            picked.append(r)
        if len(picked) == n:
            break
    return sorted(picked, key=lambda r: r["instance_id"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--max-per-repo", type=int, default=5)
    ap.add_argument("--max-image-gb", type=float, help="skip tasks whose image is larger (or unknown)")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    rows = post_cutoff_tasks()
    print(f"{len(rows)} English tasks created on or after {CUTOFF}")
    for r in rows:
        r["image_gb"] = image_gb(r["docker_image"])
    if args.max_image_gb is not None:
        rows = [r for r in rows if r["image_gb"] is not None and r["image_gb"] <= args.max_image_gb]
        print(f"{len(rows)} with image <= {args.max_image_gb} GB")
    picked = sample(rows, args.n, args.max_per_repo, args.seed)
    if len(picked) < args.n:
        print(f"[warn] only {len(picked)} tasks available under these limits")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("".join(json.dumps(r) + "\n" for r in picked))
    langs = defaultdict(int)
    for r in picked:
        langs[r["language"]] += 1
    print(f"wrote {len(picked)} tasks from {len({r['repo'] for r in picked})} repos to {OUT}: {dict(langs)}")


if __name__ == "__main__":
    main()
