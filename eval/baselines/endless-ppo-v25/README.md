# v25 on random-seed floors, compared with v22

75 random seeds (stopped at 75 as planned), against the 53 of v22 in `endless-ppo-v22`. Same code on both sides, different seeds.

| | v22, 53 runs | v25, 75 runs | p |
|---|---|---|---|
| Mean stage reached | 3.13 | 3.48 | 0.26 (95% interval of the difference: -0.2 to +0.9) |
| Reached stage 4 | 19 (36%) | 34 (45%) | 0.36 |
| Reached stage 6 | 5 (9%) | 11 (15%) | 0.43 |
| Half hearts lost per normal fight, fixed stage mix | 0.44 | 0.35 | 0.012 |
| Half hearts lost per boss fight | 1.55 | 1.59 | 0.83 |
| Stuck | 2 | 3 | 1.0 |

Not clearly further than v22, and no sign of being worse. The normal-fight line is one of nine looked at, with no correction, so it is a hint. v25 stays the default.
[run_report-vs-v22.md](run_report-vs-v22.md) has the rest.

Played 2026-12-23/24 from a separate copy of the code at `4239959` (mod 0.3.6), without the strategy layer. A second copy of the game was open during about the last 15 runs, at an unchanged game speed. The 3 stuck runs had two causes, both fixed since (TASKS C12).
