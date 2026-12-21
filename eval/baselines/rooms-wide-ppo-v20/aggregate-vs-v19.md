suite: rooms-wide

# Eval aggregate

## Baseline

- runs: `20261221-025831-ppo-v19-200m` 49/59, `20261221-032756-ppo-v19-200m` 49/59, `20261221-035930-ppo-v19-200m` 47/59
- commit: `7fb9773`
- success: **145/177 = 82%** (95% CI 76% to 87%)
- floors cleared per run: 0.00
- outcomes: death 29, left 1, success 145, timeout 2; deaths by stage: stage 1: 1, stage 4: 5, stage 5: 1, stage 6: 1, stage 7: 1, stage 8: 4, stage 9: 2, stage 10: 3, stage 11: 11
- hits per room: mean 1.70, p90 4.00 (pooled 1.70)
- hits by tier: low 301
- stuck 0, door fails 0, timeouts 2

## Candidate

- runs: `20261221-044112-ppo-v20-200m` 50/59, `20261221-085139-ppo-v20-200m` 47/59, `20261221-091953-ppo-v20-200m` 50/59
- commit: `46698f4`
- success: **147/177 = 83%** (95% CI 77% to 88%)
- floors cleared per run: 0.00
- outcomes: death 30, success 147; deaths by stage: stage 4: 4, stage 5: 1, stage 6: 1, stage 7: 1, stage 8: 5, stage 9: 3, stage 10: 4, stage 11: 11
- hits per room: mean 1.68, p90 4.00 (pooled 1.68)
- hits by tier: low 298
- stuck 3, door fails 0, timeouts 0

## Comparison

- success 145/177 vs. 147/177: Fisher exact p = 0.889 (not a clear difference)
- hits per room (mean of runs): 1.70 vs. 1.68: permutation p = 0.956

| seed | baseline | candidate |
|---|---|---|
| r001 | 3/3 | 3/3 |
| r002 | 3/3 | 3/3 |
| r003 | 3/3 | 3/3 |
| r004 | 2/3 | 3/3 |
| r005 | 0/3 | 0/3 |
| r006 | 1/3 | 2/3 |
| r007 | 3/3 | 3/3 |
| r008 | 3/3 | 3/3 |
| r009 | 2/3 | 3/3 |
| r010 | 0/3 | 0/3 |
| r011 | 3/3 | 3/3 |
| r012 | 1/3 | 1/3 |
| r013 | 3/3 | 3/3 |
| r014 | 3/3 | 3/3 |
| r015 | 2/3 | 3/3 |
| r016 | 3/3 | 3/3 |
| r017 | 3/3 | 3/3 |
| r018 | 2/3 | 0/3 |
| r019 | 3/3 | 3/3 |
| r020 | 0/3 | 0/3 |
| r021 | 3/3 | 3/3 |
| r022 | 3/3 | 3/3 |
| r023 | 3/3 | 3/3 |
| r024 | 0/3 | 1/3 |
| r025 | 3/3 | 3/3 |
| r026 | 3/3 | 3/3 |
| r027 | 2/3 | 2/3 |
| r028 | 2/3 | 1/3 |
| r029 | 3/3 | 3/3 |
| r030 | 0/3 | 0/3 |
| r031 | 3/3 | 3/3 |
| r032 | 3/3 | 3/3 |
| r033 | 3/3 | 3/3 |
| r034 | 3/3 | 3/3 |
| r035 | 0/3 | 0/3 |
| r036 | 3/3 | 3/3 |
| r037 | 3/3 | 3/3 |
| r038 | 3/3 | 3/3 |
| r039 | 3/3 | 3/3 |
| r041 | 3/3 | 2/3 |
| r042 | 3/3 | 3/3 |
| r043 | 3/3 | 3/3 |
| r044 | 3/3 | 3/3 |
| r045 | 3/3 | 3/3 |
| r046 | 2/3 | 2/3 |
| r047 | 3/3 | 3/3 |
| r048 | 3/3 | 3/3 |
| r049 | 3/3 | 3/3 |
| r050 | 1/3 | 2/3 |
| r051 | 3/3 | 2/3 |
| r052 | 3/3 | 3/3 |
| r053 | 3/3 | 3/3 |
| r054 | 3/3 | 3/3 |
| r055 | 2/3 | 3/3 |
| r056 | 3/3 | 3/3 |
| r057 | 3/3 | 3/3 |
| r058 | 3/3 | 3/3 |
| r059 | 3/3 | 3/3 |
| r060 | 3/3 | 3/3 |

