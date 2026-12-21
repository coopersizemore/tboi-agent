# Eval aggregate

## Baseline

- runs: `20261220-012704-ppo-v13-200m` 41/59, `20261220-015617-ppo-v13-200m` 46/59, `20261220-022543-ppo-v13-200m` 48/59
- commit: `cb054e5`
- success: **135/177 = 76%** (95% CI 69% to 82%)
- floors cleared per run: 0.00
- outcomes: death 40, left 2, success 135; deaths by stage: stage 1: 1, stage 2: 1, stage 4: 6, stage 5: 6, stage 6: 2, stage 7: 2, stage 8: 3, stage 9: 3, stage 10: 5, stage 11: 11
- hits per room: mean 2.18, p90 5.00 (pooled 2.18)
- hits by tier: low 385
- stuck 9, door fails 0, timeouts 0

## Candidate

- runs: `20261220-203152-ppo-v17-200m` 48/59, `20261220-205811-ppo-v17-200m` 45/59, `20261220-212850-ppo-v17-200m` 47/59
- commit: `2c826b7`
- success: **140/177 = 79%** (95% CI 73% to 84%)
- floors cleared per run: 0.00
- outcomes: death 34, left 1, success 140, timeout 2; deaths by stage: stage 1: 1, stage 4: 3, stage 5: 3, stage 6: 3, stage 8: 4, stage 9: 3, stage 10: 4, stage 11: 13
- hits per room: mean 1.86, p90 4.00 (pooled 1.86)
- hits by tier: low 330
- stuck 4, door fails 0, timeouts 2

## Comparison

- success 135/177 vs. 140/177: Fisher exact p = 0.610 (not a clear difference)
- hits per room (mean of runs): 2.18 vs. 1.86: permutation p = 0.173

| seed | baseline | candidate |
|---|---|---|
| r001 | 3/3 | 3/3 |
| r002 | 3/3 | 3/3 |
| r003 | 3/3 | 3/3 |
| r004 | 3/3 | 3/3 |
| r005 | 0/3 | 0/3 |
| r006 | 1/3 | 1/3 |
| r007 | 3/3 | 3/3 |
| r008 | 3/3 | 3/3 |
| r009 | 0/3 | 0/3 |
| r010 | 0/3 | 0/3 |
| r011 | 3/3 | 3/3 |
| r012 | 1/3 | 0/3 |
| r013 | 3/3 | 3/3 |
| r014 | 3/3 | 3/3 |
| r015 | 1/3 | 2/3 |
| r016 | 3/3 | 3/3 |
| r017 | 2/3 | 2/3 |
| r018 | 1/3 | 1/3 |
| r019 | 3/3 | 3/3 |
| r020 | 0/3 | 0/3 |
| r021 | 3/3 | 3/3 |
| r022 | 3/3 | 3/3 |
| r023 | 3/3 | 3/3 |
| r024 | 1/3 | 0/3 |
| r025 | 2/3 | 3/3 |
| r026 | 3/3 | 3/3 |
| r027 | 1/3 | 0/3 |
| r028 | 3/3 | 1/3 |
| r029 | 2/3 | 3/3 |
| r030 | 0/3 | 0/3 |
| r031 | 3/3 | 3/3 |
| r032 | 3/3 | 3/3 |
| r033 | 3/3 | 3/3 |
| r034 | 3/3 | 3/3 |
| r035 | 0/3 | 0/3 |
| r036 | 3/3 | 3/3 |
| r037 | 3/3 | 3/3 |
| r038 | 2/3 | 3/3 |
| r039 | 3/3 | 3/3 |
| r041 | 3/3 | 3/3 |
| r042 | 3/3 | 3/3 |
| r043 | 3/3 | 3/3 |
| r044 | 3/3 | 3/3 |
| r045 | 1/3 | 3/3 |
| r046 | 1/3 | 2/3 |
| r047 | 3/3 | 3/3 |
| r048 | 3/3 | 3/3 |
| r049 | 3/3 | 3/3 |
| r050 | 1/3 | 3/3 |
| r051 | 2/3 | 3/3 |
| r052 | 3/3 | 3/3 |
| r053 | 3/3 | 3/3 |
| r054 | 3/3 | 3/3 |
| r055 | 2/3 | 2/3 |
| r056 | 3/3 | 3/3 |
| r057 | 3/3 | 3/3 |
| r058 | 3/3 | 3/3 |
| r059 | 3/3 | 3/3 |
| r060 | 3/3 | 3/3 |
