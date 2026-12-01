# Results: 174 valid SWE-bench-Live tasks (49 repos)

| Version | Solved | Solve % | Total $ | Mean turns | Mean tool calls | Mean output tokens |
|---|---|---|---|---|---|---|
| clean | 88/174 | 51% | 21.14 | 8.9 | 8.2 | 2,732 |
| typo | 89/174 | 51% | 20.10 | 8.4 | 7.8 | 2,561 |
| braindump | 95/174 | 55% | 28.27 | 11.4 | 10.8 | 3,917 |

## Solve rate vs clean (paired, exact McNemar)

- typo: 5 solved only with clean, 6 only with typo; p = 1.00
- braindump: 6 solved only with clean, 13 only with braindump; p = 0.17

## Effort vs clean (total change, 95% CI resampling repos; sign test)

| Metric | typo | braindump |
|---|---|---|
| output_tokens | -6% [-15%, +4%], more on 75/168, p = 0.2 | +43% [+19%, +70%], more on 135/174, p = 1e-13 |
| cost_usd | -5% [-10%, +1%], more on 78/168, p = 0.4 | +34% [+14%, +56%], more on 134/174, p = 5e-13 |
| num_turns | -5% [-14%, +5%], more on 51/116, p = 0.2 | +28% [+8%, +49%], more on 110/152, p = 3e-08 |
| tool_calls | -5% [-13%, +3%], more on 51/116, p = 0.2 | +32% [+11%, +54%], more on 111/153, p = 2e-08 |

## By language (solved: clean / typo / braindump)

- java (43 tasks): 29 / 30 / 31
- c (41 tasks): 14 / 16 / 21
- rust (41 tasks): 18 / 18 / 18
- cs (22 tasks): 11 / 11 / 11
- cpp (20 tasks): 12 / 10 / 10
- js (7 tasks): 4 / 4 / 4
