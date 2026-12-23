suite: rooms-wide

# Eval aggregate

## Baseline

- runs: `20261220-025359` 46/59, `20261220-104949` 47/59, `20261220-111750` 49/59
- commit: `05b4ae4`
- success: **142/177 = 80%** (95% CI 74% to 85%)
- floors cleared per run: 0.00
- outcomes: death 34, left 1, success 142; deaths by stage: stage 2: 3, stage 4: 4, stage 5: 4, stage 7: 3, stage 8: 4, stage 9: 3, stage 10: 6, stage 11: 7
- hits per room: mean 1.65, p90 4.00 (pooled 1.65)
- hits by tier: low 292
- stuck 0, door fails 0, timeouts 0
- not scored: empty 3

## Candidate

- runs: `20261223-031023` 52/60, `20261223-034025` 49/60, `20261223-041115` 48/60
- commit: `a8afdce+dirty`
- success: **149/180 = 83%** (95% CI 77% to 88%)
- floors cleared per run: 0.00
- outcomes: death 30, success 149, timeout 1; deaths by stage: stage 4: 3, stage 5: 3, stage 6: 2, stage 7: 1, stage 8: 7, stage 9: 3, stage 10: 5, stage 11: 6
- hits per room: mean 1.72, p90 4.00 (pooled 1.72)
- hits by tier: low 309
- stuck 1, door fails 0, timeouts 1

## Comparison, room by room

| rooms | n | measure | baseline | candidate | difference (95% interval) | rooms up / down | p |
|---|---|---|---|---|---|---|---|
| all | 59 | cleared | 80.2% | 84.2% | +4.0 points (-1.1 to +9.6) | 9 / 3 | 0.227 |
| all | 59 | hits per room | 1.65 | 1.69 | +0.05 (-0.18 to +0.27) | 16 / 15 | 0.738 |
| normal | 48 | cleared | 87.5% | 90.3% | +2.8 points (-2.1 to +7.6) | 7 / 2 | 0.394 |
| normal | 48 | hits per room | 1.21 | 1.32 | +0.11 (-0.10 to +0.34) | 12 / 11 | 0.374 |
| boss | 11 | cleared | 48.5% | 57.6% | +9.1 points (-6.1 to +30.3) | 2 / 1 | 0.749 |
| boss | 11 | hits per room | 3.58 | 3.33 | -0.24 (-0.97 to +0.39) | 4 / 4 | 0.590 |

- scored only in the candidate, left out: r040

Rooms that differ (33 of 59), biggest drop in hits first:

| room | cleared, baseline | cleared, candidate | hits, baseline | hits, candidate |
|---|---|---|---|---|
| r025 (boss) | 0/3 | 3/3 | 6.0 | 3.3 |
| r045 (boss) | 2/3 | 3/3 | 4.0 | 2.0 |
| r038 | 2/3 | 3/3 | 4.7 | 3.0 |
| r006 | 2/3 | 3/3 | 1.7 | 0.7 |
| r034 | 3/3 | 3/3 | 3.0 | 2.0 |
| r046 | 0/3 | 1/3 | 3.0 | 2.0 |
| r016 | 2/3 | 3/3 | 1.0 | 0.3 |
| r050 (boss) | 3/3 | 3/3 | 2.3 | 1.7 |
| r024 | 2/3 | 2/3 | 4.0 | 3.3 |
| r055 (boss) | 3/3 | 3/3 | 3.7 | 3.0 |
| r013 | 3/3 | 3/3 | 1.0 | 0.7 |
| r047 | 3/3 | 3/3 | 0.3 | 0.0 |
| r054 | 3/3 | 3/3 | 0.3 | 0.0 |
| r056 | 2/3 | 3/3 | 0.3 | 0.0 |
| r042 | 3/3 | 3/3 | 1.3 | 1.0 |
| r018 | 2/3 | 3/3 | 2.0 | 2.0 |
| r041 | 1/3 | 2/3 | 3.0 | 3.0 |
| r008 | 3/3 | 3/3 | 0.0 | 0.3 |
| r033 | 3/3 | 3/3 | 0.3 | 0.7 |
| r059 | 3/3 | 3/3 | 0.0 | 0.3 |
| r020 (boss) | 0/3 | 0/3 | 3.0 | 3.3 |
| r023 | 3/3 | 3/3 | 3.0 | 3.3 |
| r030 (boss) | 2/3 | 1/3 | 2.3 | 3.0 |
| r003 | 3/3 | 3/3 | 1.7 | 2.3 |
| r015 (boss) | 3/3 | 3/3 | 0.3 | 1.0 |
| r017 | 3/3 | 3/3 | 1.3 | 2.0 |
| r053 | 3/3 | 3/3 | 0.7 | 1.7 |
| r057 | 3/3 | 3/3 | 0.0 | 1.0 |
| r048 | 3/3 | 3/3 | 1.3 | 2.7 |
| r036 | 3/3 | 3/3 | 0.7 | 2.3 |
| r060 (boss) | 3/3 | 3/3 | 0.7 | 2.3 |
| r027 | 3/3 | 1/3 | 1.7 | 4.3 |
| r028 | 3/3 | 2/3 | 1.0 | 3.7 |

