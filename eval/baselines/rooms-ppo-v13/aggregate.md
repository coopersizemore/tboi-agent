# Eval aggregate

## Baseline

- runs: `20261219-231623-ppo-v13-200m` 43/49, `20261219-233753-ppo-v13-200m` 44/49, `20261219-235914-ppo-v13-200m` 46/49
- commit: `bf3c584+dirty`
- success: **133/147 = 90%** (95% CI 85% to 94%)
- floors cleared per run: 0.00
- outcomes: death 11, success 133, timeout 3; deaths by stage: stage 1: 3, stage 3: 2, stage 5: 6
- hits per room: mean 1.33, p90 4.00 (pooled 1.33)
- hits by tier: low 196
- stuck 1, door fails 0, timeouts 3
- not scored: empty 3

## Candidate

- runs: `20261219-173505-ppo-v12-400m` 39/49, `20261219-175929-ppo-v12-400m` 44/49, `20261219-182129-ppo-v12-400m` 41/49
- commit: `9173f8a`
- success: **124/147 = 84%** (95% CI 78% to 89%)
- floors cleared per run: 0.00
- outcomes: death 18, success 124, timeout 5; deaths by stage: stage 1: 6, stage 3: 2, stage 5: 10
- hits per room: mean 1.47, p90 5.00 (pooled 1.47)
- hits by tier: low 216
- stuck 0, door fails 0, timeouts 5
- not scored: empty 3

## Comparison

- success 133/147 vs. 124/147: Fisher exact p = 0.159 (not a clear difference)
- hits per room (mean of runs): 1.33 vs. 1.47: permutation p = 0.550

| seed | baseline | candidate |
|---|---|---|
| r001 | 3/3 | 3/3 |
| r002 | 3/3 | 3/3 |
| r003 | 3/3 | 3/3 |
| r004 | 3/3 | 3/3 |
| r005 | 3/3 | 3/3 |
| r006 | 3/3 | 3/3 |
| r007 | 3/3 | 3/3 |
| r008 | 3/3 | 3/3 |
| r009 | 3/3 | 3/3 |
| r010 | 3/3 | 1/3 |
| r011 | 3/3 | 3/3 |
| r012 | 3/3 | 3/3 |
| r013 | 3/3 | 3/3 |
| r014 | 3/3 | 3/3 |
| r015 | 2/3 | 3/3 |
| r016 | 3/3 | 2/3 |
| r017 | 2/3 | 0/3 |
| r018 | 3/3 | 3/3 |
| r019 | 3/3 | 3/3 |
| r020 | 2/3 | 0/3 |
| r021 | 2/3 | 0/3 |
| r022 | 1/3 | 2/3 |
| r023 | 3/3 | 3/3 |
| r024 | 3/3 | 3/3 |
| r025 | 2/3 | 0/3 |
| r026 | 1/3 | 1/3 |
| r027 | 3/3 | 3/3 |
| r028 | 3/3 | 3/3 |
| r029 | 3/3 | 2/3 |
| r030 | 3/3 | 3/3 |
| r031 | 3/3 | 3/3 |
| r032 | 3/3 | 3/3 |
| r033 | 3/3 | 3/3 |
| r034 | 3/3 | 3/3 |
| r035 | 0/3 | 0/3 |
| r036 | 3/3 | 3/3 |
| r037 | 3/3 | 3/3 |
| r038 | 3/3 | 3/3 |
| r039 | 3/3 | 3/3 |
| r040 | 3/3 | 3/3 |
| r042 | 3/3 | 3/3 |
| r043 | 2/3 | 3/3 |
| r044 | 3/3 | 3/3 |
| r045 | 3/3 | 3/3 |
| r046 | 3/3 | 3/3 |
| r047 | 3/3 | 3/3 |
| r048 | 3/3 | 3/3 |
| r049 | 3/3 | 3/3 |
| r050 | 2/3 | 2/3 |

