# spellEval: do sloppy prompts make coding agents worse?

People rarely type prompts carefully. They make typos, or they dictate by voice and ramble ("uh, so like, the thing is…"). This eval checks whether that changes how well a coding agent does, using real GitHub issues from [SWE-bench Verified](https://www.swebench.com/).

## Setup

- **Tasks:** the first 100 tasks of SWE-bench Verified (78 django, 22 astropy).
- **Agent:** Claude Code (headless) running `claude-sonnet-5-5`, with a blank config.
- **Three versions of every task:**
  - **clean:** the original issue text.
  - **typo:** typos modeled on one person's real typing habits, mined from about 2,400 of their prompts: swapped letters, shifted spaces, extra keys, dropped letters, run-together words, lowercase "i", missing apostrophes. Median 6 typos per task. Code, tracebacks, identifiers and paths are never changed.
  - **braindump:** an LLM rewrites the issue as rambling voice dictation (fillers, restarts, hedges), using real dictated prompts as style examples. Every code block and identifier must survive word for word, and no fix may be added that the original didn't state.
- **Grading:** the official SWE-bench harness, with 1 run per task per version (300 runs in total).

Example prompts: [`results/samples.md`](results/samples.md)

## Results

| Version | Solved | Total $ | Mean turns | Mean output tokens |
|---|---|---|---|---|
| clean | 85 / 100 | 6.96 | 5.5 | 1,246 |
| typo | 87 / 100 | 7.39 | 5.9 | 1,416 |
| braindump | 86 / 100 | 8.17 | 6.7 | 1,739 |

**Accuracy: no detectable difference.** Comparing each task across versions:
- typo vs clean: 2 tasks solved only with clean, 4 only with typo.
- braindump vs clean: 3 tasks solved only with clean, 4 only with braindump.

The same few borderline tasks flip in both noisy versions, which looks like run-to-run variance rather than an effect of the prompt.

**Effort: brain-dump prompts make the agent do more work.** All numbers below are paired by task; the 95% CI is from a bootstrap over tasks.

| Metric | typo vs clean | braindump vs clean |
|---|---|---|
| Output tokens | +14% (CI −1% to +29%), more on 61/100 tasks | **+40% (CI +22% to +62%), more on 88/100 tasks**, p < 1e-9 |
| Cost | +6% (CI −0% to +14%) | **+17% (CI +10% to +27%)**, p < 1e-6 |
| Turns | +8% (CI −2% to +18%) | **+21% (CI +10% to +35%)**, p < 1e-3 |

How confident to be in each finding:
- **Brain dumps increase output tokens:** the direction is very robust. The agent wrote more on 88 of 100 tasks, and this holds in both repos. How big the increase is remains uncertain (+22% to +62%), because a few tasks account for much of the extra (the top 5 tasks contribute 43% of it).
- **Typos:** the evidence is suggestive, not conclusive. The direction is consistent, but the confidence intervals touch zero.
- **The brain-dump effect has two possible causes:** the "messiness" itself, or the fact that brain dumps are about 1.5× longer and more conversational. This setup doesn't tell those two apart.

One notable failure mode: a brain dump that ended with "what do you think?" led the agent to review the proposal and change no code (`astropy__astropy-13398`).

## Limitations

- One model, one agent harness, and one run per task per version.
- The first 100 tasks are mostly django and relatively easy: clean runs already solve 85%.
- The typos are mild ("here and there"), and code is never corrupted.
- Costs are Claude Code's estimates at list prices.

## Reproduce

Requires Docker, `uv`, and the Claude Code CLI. The model calls go through an Anthropic-compatible endpoint, configured in `spelleval/run_agent.py` and `spelleval/braindump.py`.

```bash
uv sync
uv run python -m spelleval.variants --n 100        # build the three prompt versions
uv run python -m spelleval.run_agent --workers 1   # run the agent (x86 images; slow on Apple Silicon)
uv run python -m spelleval.grade --workers 1       # SWE-bench grading -> results/summary.md
uv run python -m spelleval.cleanup --yes           # delete the SWE-bench images (~48 GB)
```

Outputs:
- `results/per_task.csv`: per-run metrics
- `results/<version>.<version>.json`: harness reports
- `results/preds_*.jsonl`: the agent patches
