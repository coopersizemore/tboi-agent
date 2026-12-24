suite: rooms-wide

# Eval aggregate

## Baseline

- runs: `20261221-164813-ppo-v22-200m` 49/60, `20261221-171831-ppo-v22-200m` 49/60, `20261221-174759-ppo-v22-200m` 49/60
- commit: `2a9520e`
- success: **147/180 = 82%** (95% CI 75% to 87%)
- floors cleared per run: 0.00
- outcomes: death 32, left 1, success 147; deaths by stage: stage 4: 4, stage 5: 3, stage 7: 1, stage 8: 7, stage 9: 3, stage 10: 2, stage 11: 12
- hits per room: mean 1.59, p90 4.00 (pooled 1.59)
- hits by tier: low 286
- stuck 2, door fails 0, timeouts 0

## Candidate

- runs: `20261222-220625-ppo-v25-1200m` 48/60, `20261222-224003-ppo-v25-1200m` 53/60, `20261222-231239-ppo-v25-1200m` 50/60
- commit: `a53ca6b+dirty`
- success: **151/180 = 84%** (95% CI 78% to 89%)
- floors cleared per run: 0.00
- outcomes: death 29, success 151; deaths by stage: stage 4: 3, stage 5: 1, stage 8: 7, stage 9: 3, stage 10: 5, stage 11: 10
- hits per room: mean 1.53, p90 4.00 (pooled 1.53)
- hits by tier: low 275
- stuck 5, door fails 0, timeouts 0

## Comparison, room by room

| rooms | n | measure | baseline | candidate | difference (95% interval) | rooms up / down | p |
|---|---|---|---|---|---|---|---|
| all | 60 | cleared | 81.7% | 83.9% | +2.2 points (-2.8 to +7.2) | 8 / 5 | 0.537 |
| all | 60 | hits per room | 1.59 | 1.53 | -0.06 (-0.25 to +0.13) | 17 / 21 | 0.585 |
| normal | 48 | cleared | 90.3% | 91.0% | +0.7 points (-4.9 to +6.2) | 4 / 4 | 1.000 |
| normal | 48 | hits per room | 1.19 | 1.20 | +0.01 (-0.23 to +0.24) | 15 / 13 | 1.000 |
| boss | 12 | cleared | 47.2% | 55.6% | +8.3 points (-2.8 to +19.4) | 4 / 1 | 0.379 |
| boss | 12 | hits per room | 3.17 | 2.83 | -0.33 (-0.58 to -0.08) | 2 / 8 | 0.044 |

Rooms that differ (38 of 60), biggest drop in hits first:

| room | cleared, baseline | cleared, candidate | hits, baseline | hits, candidate |
|---|---|---|---|---|
| r048 | 3/3 | 3/3 | 4.3 | 2.3 |
| r046 | 2/3 | 3/3 | 2.0 | 0.3 |
| r014 | 3/3 | 3/3 | 2.0 | 0.7 |
| r027 | 3/3 | 3/3 | 3.3 | 2.0 |
| r051 | 3/3 | 3/3 | 1.7 | 0.3 |
| r015 (boss) | 2/3 | 3/3 | 2.3 | 1.3 |
| r025 (boss) | 3/3 | 3/3 | 1.7 | 0.7 |
| r057 | 3/3 | 3/3 | 1.0 | 0.0 |
| r009 | 0/3 | 2/3 | 6.0 | 5.3 |
| r024 | 0/3 | 2/3 | 5.0 | 4.3 |
| r030 (boss) | 0/3 | 1/3 | 3.3 | 2.7 |
| r003 | 3/3 | 3/3 | 2.0 | 1.3 |
| r053 | 3/3 | 3/3 | 0.7 | 0.0 |
| r010 (boss) | 0/3 | 1/3 | 4.0 | 3.3 |
| r012 | 0/3 | 1/3 | 3.0 | 2.7 |
| r013 | 3/3 | 3/3 | 3.3 | 3.0 |
| r052 | 3/3 | 3/3 | 3.0 | 2.7 |
| r055 (boss) | 3/3 | 3/3 | 1.0 | 0.7 |
| r060 (boss) | 3/3 | 3/3 | 0.7 | 0.3 |
| r020 (boss) | 0/3 | 0/3 | 4.3 | 4.0 |
| r050 (boss) | 2/3 | 3/3 | 3.7 | 3.3 |
| r034 | 3/3 | 3/3 | 2.3 | 2.7 |
| r038 | 3/3 | 3/3 | 1.0 | 1.3 |
| r008 | 3/3 | 3/3 | 0.0 | 0.3 |
| r021 | 3/3 | 3/3 | 0.3 | 0.7 |
| r033 | 3/3 | 3/3 | 0.0 | 0.3 |
| r042 | 3/3 | 3/3 | 0.7 | 1.0 |
| r045 (boss) | 3/3 | 3/3 | 1.3 | 1.7 |
| r005 (boss) | 1/3 | 0/3 | 8.7 | 9.0 |
| r022 | 3/3 | 3/3 | 0.0 | 0.7 |
| r036 | 3/3 | 3/3 | 0.0 | 0.7 |
| r041 | 3/3 | 3/3 | 1.7 | 2.3 |
| r023 | 3/3 | 3/3 | 2.7 | 3.3 |
| r054 | 3/3 | 3/3 | 0.0 | 1.0 |
| r017 | 3/3 | 2/3 | 1.3 | 2.7 |
| r006 | 3/3 | 1/3 | 1.0 | 2.3 |
| r029 | 3/3 | 2/3 | 0.3 | 2.0 |
| r028 | 2/3 | 1/3 | 2.0 | 4.7 |

