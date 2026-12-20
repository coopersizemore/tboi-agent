# Eval aggregate

## Baseline

- runs: `20261219-012804-m3-first-prev-false` 23/49, `20261219-014953-m3-first-prev-false` 23/49, `20261219-132334-m3-first-prev-false` 24/49
- commit: `ac3b1b1`, `f581e86`  **(mixed commits)**
- success: **70/147 = 48%** (95% CI 40% to 56%)
- floors cleared per run: 0.00
- outcomes: death 74, left 1, success 70, timeout 2; deaths by stage: stage 1: 32, stage 3: 22, stage 5: 20
- hits per room: mean 4.91, p90 10.00 (pooled 4.91)
- hits by tier: low 722
- stuck 12, door fails 0, timeouts 2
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

- success 70/147 vs. 124/147: Fisher exact p = 0.000
- hits per room (mean of runs): 4.91 vs. 1.47: permutation p = 0.000

| seed | baseline | candidate |
|---|---|---|
| r001 | 3/3 | 3/3 |
| r002 | 0/3 | 3/3 |
| r003 | 2/3 | 3/3 |
| r004 | 3/3 | 3/3 |
| r005 | 0/3 | 3/3 |
| r006 | 1/3 | 3/3 |
| r007 | 2/3 | 3/3 |
| r008 | 1/3 | 3/3 |
| r009 | 0/3 | 3/3 |
| r010 | 0/3 | 1/3 |
| r011 | 1/3 | 3/3 |
| r012 | 3/3 | 3/3 |
| r013 | 3/3 | 3/3 |
| r014 | 3/3 | 3/3 |
| r015 | 0/3 | 3/3 |
| r016 | 0/3 | 2/3 |
| r017 | 1/3 | 0/3 |
| r018 | 3/3 | 3/3 |
| r019 | 0/3 | 3/3 |
| r020 | 0/3 | 0/3 |
| r021 | 0/3 | 0/3 |
| r022 | 0/3 | 2/3 |
| r023 | 3/3 | 3/3 |
| r024 | 3/3 | 3/3 |
| r025 | 0/3 | 0/3 |
| r026 | 0/3 | 1/3 |
| r027 | 3/3 | 3/3 |
| r028 | 2/3 | 3/3 |
| r029 | 0/3 | 2/3 |
| r030 | 0/3 | 3/3 |
| r031 | 3/3 | 3/3 |
| r032 | 3/3 | 3/3 |
| r033 | 3/3 | 3/3 |
| r034 | 3/3 | 3/3 |
| r035 | 0/3 | 0/3 |
| r036 | 3/3 | 3/3 |
| r037 | 0/3 | 3/3 |
| r038 | 3/3 | 3/3 |
| r039 | 1/3 | 3/3 |
| r040 | 0/3 | 3/3 |
| r042 | 3/3 | 3/3 |
| r043 | 2/3 | 3/3 |
| r044 | 3/3 | 3/3 |
| r045 | 0/3 | 3/3 |
| r046 | 0/3 | 3/3 |
| r047 | 2/3 | 3/3 |
| r048 | 1/3 | 3/3 |
| r049 | 3/3 | 3/3 |
| r050 | 0/3 | 2/3 |

