# spellEval: do sloppy prompts make coding agents worse?

these days prompting by voice is so popular. but i was wondering, does doing a brain dump where you say "um" and "like" a lot, or misspell things, mess up your favorite agents ability to get shit done? 

well, after some extensive testing, turns out there is no discernible difference in performance across prompts with perfect vs mispelled words. 


## Setup

- **Benchmark:** [SWE-bench-Live](https://swe-bench-live.github.io/) MultiLang. We used all **223 English tasks created in Jul 2026 or later**, after the model's Jun 2026 training cutoff, so the agent cannot have seen the issues or their fixes. The tasks cover Rust, Java, C, C++, C# and JS across 55 repos.
- **Agent:** Claude Code (headless) running `claude-sonnet-5-5`, with a blank config. It runs inside each task's container on Modal.
- **Three versions of every task**, compared task by task:
  - **clean:** the original issue text.
  - **typo:** typos modeled on one developer's real typing habits: swapped letters, shifted spaces, extra keys, dropped letters, run-together words, lowercase "i", missing apostrophes. Code, identifiers and paths are never changed.
  - **braindump:** an LLM rewrites the issue as rambling voice dictation (fillers, restarts, hedges). Every code block and identifier must survive word for word, and no fix may be added that the original didn't state.
- **Grading:** SWE-bench-Live's scoring (`FAIL_TO_PASS` / `PASS_TO_PASS`), run in Modal sandboxes. It matches the official harness test for test on a reference task. Only tasks whose official fix passes in our environment are scored: **174 of 223**. Each version ran once per task, for 522 agent runs in total.

Example prompts: [`results/samples.md`](results/samples.md). Full tables: [`results/summary.md`](results/summary.md).

## Results (174 tasks, 49 repos)

| Version | Solved | Total $ | Mean turns | Mean output tokens |
|---|---|---|---|---|
| clean | 88 (51%) | 21.14 | 8.9 | 2,732 |
| typo | 89 (51%) | 20.10 | 8.4 | 2,561 |
| braindump | 95 (55%) | 28.27 | 11.4 | 3,917 |

**Accuracy: no meaningful difference.**
- typo vs clean: 5 tasks solved only with clean, 6 only with typo (p = 1.0).
- braindump vs clean: 6 solved only with clean, 13 only with braindump (p = 0.17). That gap comes almost entirely from one repo, httrack (braindump solved 13 of its 30 tasks vs 7 for clean). Without httrack, the three versions are tied: clean 81/144, typo 81/144, braindump 82/144.

**Effort: brain-dump prompts make the agent work much harder. Typos don't change effort.** Below is the change vs clean, with a 95% CI that resamples whole repos.

| Metric | typo vs clean | braindump vs clean |
|---|---|---|
| Output tokens | −6% [−15%, +4%] | **+43% [+19%, +70%]**, more on 135/174 tasks |
| Cost | −5% [−10%, +1%] | **+34% [+14%, +56%]** |
| Turns | −5% [−14%, +5%] | **+28% [+8%, +49%]** |
| Tool calls | −5% [−13%, +3%] | **+32% [+11%, +54%]** |

**Takeaways:**
- **Typos:** don't matter for this agent, for either success or cost.
- **Rambling voice-style prompts:** succeed just as often, but cost about a third more.
- **Failure mode:** occasionally a rambling ending such as "what do you think?" leads the agent to give advice instead of code (e.g. `JasperFx__wolverine-3456`).

## Limitations

- One model, one agent harness, and one run per task per version. Accuracy differences smaller than about 10 points can't be ruled out.
- The noise is synthetic: an LLM writes the brain dumps, so they are cleaner than real speech and never drop facts.
- 49 of the 223 tasks failed their official-fix check in our environment (tests that never run, kernel-level or external-service tests, flaky tests) and were dropped. Most come from a few repos: duckdb 12, obscura 11, gleam 7, btrace 5, lance 4. Large repos are therefore somewhat under-represented.

## Environment fixes needed to grade faithfully on Modal

These are all in `spelleval/modal_backend.py` and `spelleval/repatch.py`:
- **`vm` sandbox runtime:** the default gVisor runtime has no IPv6 loopback, which hundreds of network tests need.
- **A static subreaper process:** cleans up orphaned processes the way Docker's PID 1 does, which process-watchdog tests need.
- **NuGet vulnerability audit disabled:** advisories published after a task was built would otherwise turn into .NET build errors.
- **Per-task network mode:** grade online, or offline if the official fix only passes offline. All three versions of a task use the same mode.
- **Long commands run detached and polled:** Modal drops exec streams held open through long builds.
- **Build output removed from patches:** repos with un-gitignored build directories leaked binaries and logs into the agent's diff. New source files the agent created are kept.

## Reproduce

Requires `uv`, Docker (only for the local backend) and Modal. The model endpoint is read from `ANTHROPIC_BASE_URL` and `ANTHROPIC_AUTH_TOKEN` (or `ANTHROPIC_API_KEY`), either in the environment or in a gitignored `.env`.

```bash
uv sync
uv run python -m spelleval.tasks --n 1000 --max-per-repo 1000  # all eligible tasks -> data/tasks.jsonl
uv run python -m spelleval.variants                            # clean / typo / braindump prompts
uv run python -m spelleval.pipeline --backend modal --workers 24
uv run python -m spelleval.analyze                             # -> results/summary.md
```

The Linux Claude Code binaries (`vendor/claude-linux/`) and the subreaper (`vendor/tools/`, built from `vendor_src/subreaper.c`) are not committed. See `spelleval/run_agent.py` and `spelleval/modal_backend.py` for how they are fetched and mounted.
