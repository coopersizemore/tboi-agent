# Eval aggregate

## Baseline

- runs: `20261217-022403` 6/10, `20261217-104136` 3/10, `20261217-122454` 2/10
- commit: `8752b8c`
- success: **11/30 = 37%** (95% CI 22% to 54%)
- floors cleared per run: 1.03
- outcomes: death 19, success 11; deaths by stage: stage 1: 10, stage 2: 9
- hits per room: mean 0.43, p90 0.71 (pooled 0.30)
- hits by tier: low 198, mid 14
- stuck 0, door fails 0, timeouts 0

## Candidate

- runs: `20261222-234415` 6/10, `20261223-003559` 6/10, `20261223-011819` 6/10
- commit: `a8afdce+dirty`
- success: **18/30 = 60%** (95% CI 42% to 75%)
- floors cleared per run: 1.43
- outcomes: death 12, success 18; deaths by stage: stage 1: 5, stage 2: 7
- hits per room: mean 0.31, p90 0.61 (pooled 0.24)
- hits by tier: low 182, mid 7
- stuck 2, door fails 0, timeouts 0

## Comparison

- success 11/30 vs. 18/30: Fisher exact p = 0.120 (not a clear difference)
- hits per room (mean of runs): 0.43 vs. 0.31: permutation p = 0.114

| seed | baseline | candidate |
|---|---|---|
| J7ZG 8CXZ | 0/3 | 0/3 |
| AGCL 77HQ | 1/3 | 1/3 |
| A7YQ 8DRK | 0/3 | 1/3 |
| NTD0 NQLA | 0/3 | 1/3 |
| 7QFD GSBK | 0/3 | 2/3 |
| QXMN K4AA | 2/3 | 3/3 |
| 93AA WKYZ | 2/3 | 3/3 |
| Q160 KBVD | 2/3 | 3/3 |
| CDYY M1SN | 1/3 | 1/3 |
| D2YC 3Y9J | 3/3 | 3/3 |

