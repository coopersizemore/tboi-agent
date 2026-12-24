suite: rooms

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

- runs: `20261223-020908` 49/49, `20261223-022910` 47/49, `20261223-024950` 49/49
- commit: `a8afdce+dirty`
- success: **145/147 = 99%** (95% CI 95% to 100%)
- floors cleared per run: 0.00
- outcomes: death 1, success 145, timeout 1; deaths by stage: stage 3: 1
- hits per room: mean 0.80, p90 3.00 (pooled 0.80)
- hits by tier: low 117
- stuck 0, door fails 0, timeouts 1
- not scored: empty 3

## Comparison, room by room

| rooms | n | measure | baseline | candidate | difference (95% interval) | rooms up / down | p |
|---|---|---|---|---|---|---|---|
| all | 49 | cleared | 95.2% | 98.6% | +3.4 points (-0.7 to +8.2) | 3 / 1 | 0.252 |
| all | 49 | hits per room | 0.92 | 0.80 | -0.12 (-0.35 to +0.12) | 11 / 17 | 0.353 |
| normal | 39 | cleared | 97.4% | 99.1% | +1.7 points (+0.0 to +5.1) | 1 / 0 | 1.000 |
| normal | 39 | hits per room | 0.56 | 0.45 | -0.10 (-0.31 to +0.09) | 8 / 12 | 0.366 |
| boss | 10 | cleared | 86.7% | 96.7% | +10.0 points (-6.7 to +30.0) | 2 / 1 | 0.495 |
| boss | 10 | hits per room | 2.33 | 2.13 | -0.20 (-0.97 to +0.70) | 3 / 5 | 0.725 |

Rooms that differ (28 of 49), biggest drop in hits first:

| room | cleared, baseline | cleared, candidate | hits, baseline | hits, candidate |
|---|---|---|---|---|
| r026 | 3/3 | 3/3 | 2.0 | 0.0 |
| r030 (boss) | 3/3 | 3/3 | 2.7 | 0.7 |
| r040 (boss) | 1/3 | 3/3 | 4.7 | 3.0 |
| r019 | 3/3 | 3/3 | 1.7 | 0.3 |
| r038 | 3/3 | 3/3 | 2.3 | 1.0 |
| r032 | 3/3 | 3/3 | 1.3 | 0.0 |
| r042 | 3/3 | 3/3 | 2.0 | 1.0 |
| r035 (boss) | 1/3 | 3/3 | 4.3 | 3.3 |
| r010 (boss) | 3/3 | 3/3 | 1.7 | 1.0 |
| r020 (boss) | 3/3 | 3/3 | 2.3 | 1.7 |
| r024 | 3/3 | 3/3 | 0.7 | 0.0 |
| r001 | 3/3 | 3/3 | 0.3 | 0.0 |
| r004 | 3/3 | 3/3 | 0.3 | 0.0 |
| r034 | 3/3 | 3/3 | 0.3 | 0.0 |
| r036 | 3/3 | 3/3 | 0.7 | 0.3 |
| r039 | 3/3 | 3/3 | 0.3 | 0.0 |
| r033 | 3/3 | 3/3 | 1.3 | 1.0 |
| r043 | 3/3 | 3/3 | 0.0 | 0.3 |
| r044 | 3/3 | 3/3 | 0.3 | 0.7 |
| r049 | 3/3 | 3/3 | 0.0 | 0.3 |
| r005 (boss) | 3/3 | 3/3 | 1.3 | 1.7 |
| r022 | 2/3 | 2/3 | 0.7 | 1.3 |
| r031 | 3/3 | 3/3 | 0.0 | 0.7 |
| r015 (boss) | 3/3 | 3/3 | 1.0 | 1.7 |
| r017 | 1/3 | 3/3 | 1.0 | 2.0 |
| r047 | 3/3 | 3/3 | 0.7 | 1.7 |
| r021 | 3/3 | 3/3 | 0.7 | 2.0 |
| r050 (boss) | 3/3 | 2/3 | 1.7 | 4.7 |

