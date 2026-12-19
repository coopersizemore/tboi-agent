# Eval aggregate

## Baseline

- runs: `20261218-125305` 49/49, `20261218-132154` 46/49, `20261218-135517` 45/49
- commit: `91efd55`
- success: **140/147 = 95%** (95% CI 90% to 98%)
- floors cleared per run: 0.00
- outcomes: death 4, success 140, timeout 3; deaths by stage: stage 1: 2, stage 5: 2
- hits per room: mean 0.92, p90 3.00 (pooled 0.92)
- hits by tier: low 135
- stuck 0, door fails 0, timeouts 3
- not scored: empty 3

## Candidate

- runs: `20261219-012804-m3-first-prev-false` 23/49, `20261219-014953-m3-first-prev-false` 23/49, `20261219-132334-m3-first-prev-false` 24/49
- commit: `ac3b1b1`, `f581e86`  **(mixed commits)**
- success: **70/147 = 48%** (95% CI 40% to 56%)
- floors cleared per run: 0.00
- outcomes: death 74, left 1, success 70, timeout 2; deaths by stage: stage 1: 32, stage 3: 22, stage 5: 20
- hits per room: mean 4.91, p90 10.00 (pooled 4.91)
- hits by tier: low 722
- stuck 12, door fails 0, timeouts 2
- not scored: empty 3

## Comparison

- success 140/147 vs. 70/147: Fisher exact p = 0.000
- hits per room (mean of runs): 0.92 vs. 4.91: permutation p = 0.000

| seed | baseline | candidate |
|---|---|---|
| r001 | 3/3 | 3/3 |
| r002 | 3/3 | 0/3 |
| r003 | 3/3 | 2/3 |
| r004 | 3/3 | 3/3 |
| r005 | 3/3 | 0/3 |
| r006 | 3/3 | 1/3 |
| r007 | 3/3 | 2/3 |
| r008 | 3/3 | 1/3 |
| r009 | 3/3 | 0/3 |
| r010 | 3/3 | 0/3 |
| r011 | 3/3 | 1/3 |
| r012 | 3/3 | 3/3 |
| r013 | 3/3 | 3/3 |
| r014 | 3/3 | 3/3 |
| r015 | 3/3 | 0/3 |
| r016 | 3/3 | 0/3 |
| r017 | 1/3 | 1/3 |
| r018 | 3/3 | 3/3 |
| r019 | 3/3 | 0/3 |
| r020 | 3/3 | 0/3 |
| r021 | 3/3 | 0/3 |
| r022 | 2/3 | 0/3 |
| r023 | 3/3 | 3/3 |
| r024 | 3/3 | 3/3 |
| r025 | 3/3 | 0/3 |
| r026 | 3/3 | 0/3 |
| r027 | 3/3 | 3/3 |
| r028 | 3/3 | 2/3 |
| r029 | 3/3 | 0/3 |
| r030 | 3/3 | 0/3 |
| r031 | 3/3 | 3/3 |
| r032 | 3/3 | 3/3 |
| r033 | 3/3 | 3/3 |
| r034 | 3/3 | 3/3 |
| r035 | 1/3 | 0/3 |
| r036 | 3/3 | 3/3 |
| r037 | 3/3 | 0/3 |
| r038 | 3/3 | 3/3 |
| r039 | 3/3 | 1/3 |
| r040 | 1/3 | 0/3 |
| r042 | 3/3 | 3/3 |
| r043 | 3/3 | 2/3 |
| r044 | 3/3 | 3/3 |
| r045 | 3/3 | 0/3 |
| r046 | 3/3 | 0/3 |
| r047 | 3/3 | 2/3 |
| r048 | 3/3 | 1/3 |
| r049 | 3/3 | 3/3 |
| r050 | 3/3 | 0/3 |

