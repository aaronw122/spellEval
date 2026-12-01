# spellEval: do sloppy prompts make coding agents worse?

these days prompting by voice is so popular. but i was wondering, does doing a brain dump where you say "um" and "like" a lot, or misspell things, mess up your favorite agents ability to get shit done? 

well, after some extensive testing, turns out there is no discernible difference in performance across prompts with perfect vs mispelled words. 

## Results

Claude Code (`claude-sonnet-5-5`) on 174 [SWE-bench-Live](https://swe-bench-live.github.io/) tasks: real GitHub issues from 49 repos (Rust, Java, C, C++, C#, JS), all created after the model's training cutoff. Each issue was given three ways: the original text, a version with realistic typos, and a rambling voice-dictation rewrite.

| Prompt | Solved | Total $ | Mean turns | Mean output tokens |
|---|---|---|---|---|
| clean | 88 (51%) | 21.14 | 8.9 | 2,732 |
| typo | 89 (51%) | 20.10 | 8.4 | 2,561 |
| braindump | 95 (55%) | 28.27 | 11.4 | 3,917 |

None of the solve-rate differences is statistically significant. Brain dumps did cost more: about +34% in dollars and +43% in output tokens.
