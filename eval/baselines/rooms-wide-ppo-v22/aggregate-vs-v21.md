suite: rooms-wide

# Eval aggregate

## Baseline

- runs: `20261221-120638-ppo-v21-200m` 49/59, `20261221-123607-ppo-v21-200m` 47/59, `20261221-130330-ppo-v21-200m` 46/59
- commit: `deab8b4`
- success: **142/177 = 80%** (95% CI 74% to 85%)
- floors cleared per run: 0.00
- outcomes: death 34, left 1, success 142; deaths by stage: stage 1: 2, stage 4: 5, stage 5: 3, stage 6: 3, stage 7: 1, stage 8: 5, stage 9: 3, stage 10: 2, stage 11: 10
- hits per room: mean 1.68, p90 4.00 (pooled 1.68)
- hits by tier: low 298
- stuck 0, door fails 0, timeouts 0

## Candidate

- runs: `20261221-164813-ppo-v22-200m` 49/59, `20261221-171831-ppo-v22-200m` 49/59, `20261221-174759-ppo-v22-200m` 49/59
- commit: `2a9520e`
- success: **147/177 = 83%** (95% CI 77% to 88%)
- floors cleared per run: 0.00
- outcomes: death 29, left 1, success 147; deaths by stage: stage 4: 4, stage 5: 3, stage 7: 1, stage 8: 4, stage 9: 3, stage 10: 2, stage 11: 12
- hits per room: mean 1.56, p90 4.00 (pooled 1.56)
- hits by tier: low 277
- stuck 2, door fails 0, timeouts 0

## Comparison

- success 142/177 vs. 147/177: Fisher exact p = 0.583 (not a clear difference)
- hits per room (mean of runs): 1.68 vs. 1.56: permutation p = 0.590

| seed | baseline | candidate |
|---|---|---|
| r001 | 3/3 | 3/3 |
| r002 | 3/3 | 3/3 |
| r003 | 3/3 | 3/3 |
| r004 | 3/3 | 3/3 |
| r005 | 1/3 | 1/3 |
| r006 | 0/3 | 3/3 |
| r007 | 3/3 | 3/3 |
| r008 | 3/3 | 3/3 |
| r009 | 1/3 | 0/3 |
| r010 | 0/3 | 0/3 |
| r011 | 3/3 | 3/3 |
| r012 | 2/3 | 0/3 |
| r013 | 3/3 | 3/3 |
| r014 | 3/3 | 3/3 |
| r015 | 2/3 | 2/3 |
| r016 | 3/3 | 3/3 |
| r017 | 3/3 | 3/3 |
| r018 | 2/3 | 0/3 |
| r019 | 3/3 | 3/3 |
| r020 | 0/3 | 0/3 |
| r021 | 3/3 | 3/3 |
| r022 | 3/3 | 3/3 |
| r023 | 3/3 | 3/3 |
| r024 | 1/3 | 0/3 |
| r025 | 3/3 | 3/3 |
| r026 | 3/3 | 3/3 |
| r027 | 0/3 | 3/3 |
| r028 | 1/3 | 2/3 |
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
| r041 | 3/3 | 3/3 |
| r042 | 3/3 | 3/3 |
| r043 | 3/3 | 3/3 |
| r044 | 3/3 | 3/3 |
| r045 | 2/3 | 3/3 |
| r046 | 2/3 | 2/3 |
| r047 | 3/3 | 3/3 |
| r048 | 3/3 | 3/3 |
| r049 | 3/3 | 3/3 |
| r050 | 1/3 | 2/3 |
| r051 | 3/3 | 3/3 |
| r052 | 3/3 | 3/3 |
| r053 | 3/3 | 3/3 |
| r054 | 3/3 | 3/3 |
| r055 | 1/3 | 3/3 |
| r056 | 3/3 | 3/3 |
| r057 | 3/3 | 3/3 |
| r058 | 3/3 | 3/3 |
| r059 | 3/3 | 3/3 |
| r060 | 3/3 | 3/3 |

