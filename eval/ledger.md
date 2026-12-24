# Checkpoint ledger

Generated 2026-12-23 13:18 by `python -m eval.ledger`. Real-game results are the source of truth; sim numbers are each run's own training sim (not comparable across sim versions).

## Policies

| policy | kind | from | data / sim | commit | sim eval: clear / hits / deaths | BC val: move / shoot |
|---|---|---|---|---|---|---|
| `m3-first-v6` | bc | scratch | data/bc/m3-first-v6 | - | - | 0.708 / 0.798 |
| `ppo-first` | ppo | scratch | sim n_enemies=[1, 4], max_steps=600 | - | 85.9% / 0.88 / 4.3% | - |
| `ppo-100m` | ppo | scratch | sim n_enemies=[1, 4], max_steps=600 | - | 98.8% / 0.14 / 0.2% | - |
| `ppo-v11-100m` | ppo | scratch | sim n_enemies=[1, 4], max_steps=600 | - | 91.0% / 0.52 / 1.8% | - |
| `ppo-v12-100m` | ppo | scratch | sim n_enemies=[1, 7], max_steps=600 | - | 75.0% / 1.29 / 3.5% | - |
| `ppo-v12-400m` | ppo | ppo-v12-100m | sim n_enemies=[1, 7], max_steps=600 | - | 91.0% / 0.47 / 0.6% | - |
| `ppo-v12-500m-boot` | ppo | ppo-v12-400m | sim n_enemies=[1, 7], max_steps=600 | 19df402* | 93.0% / 0.40 / 1.2% | - |
| `ppo-v13-200m` | ppo | ppo-v12-500m-boot | sim n_enemies=[1, 7], max_steps=600 | b39771c | 89.6% / 0.55 / 1.2% | - |
| `ppo-v14-200m` | ppo | ppo-v13-200m | sim n_enemies=[1, 7], max_steps=900 | 34591b5 | 90.4% / 0.37 / 0.2% | - |
| `ppo-v15-200m` | ppo | ppo-v14-200m | sim n_enemies=[1, 7], max_steps=900 | 05b4ae4 | 89.3% / 0.42 / 0.4% | - |
| `ppo-v16-200m` | ppo | ppo-v15-200m | sim n_enemies=[1, 7], max_steps=900 | 6051cd1 | 88.9% / 0.59 / 0.0% | - |
| `ppo-v17-200m` | ppo | ppo-v16-200m | sim n_enemies=[1, 7], max_steps=900 | da34703* | 90.0% / 0.52 / 0.6% | - |
| `ppo-v18-200m` | ppo | ppo-v17-200m | sim n_enemies=[1, 7], max_steps=900 | bf91679 | 81.2% / 1.01 / 5.3% | - |
| `m3-first-v7` | bc | scratch | data/bc/m3-first-v7 | 745f01f | - | 0.707 / 0.799 |
| `ppo-v19-200m` | ppo | ppo-v18-200m | sim n_enemies=[1, 7], max_steps=900 | 899f2de | 80.7% / 1.44 / 7.8% | - |
| `ppo-v20-200m` | ppo | ppo-v19-200m | sim n_enemies=[1, 7], max_steps=900 | 2ef3da5 | 82.8% / 1.27 / 5.5% | - |
| `ppo-v21-200m` | ppo | ppo-v20-200m | sim n_enemies=[1, 7], max_steps=900 | deab8b4 | 82.2% / 1.29 / 6.1% | - |
| `ppo-v22-200m` | ppo | ppo-v20-200m | sim n_enemies=[1, 7], max_steps=900 | 2a9520e | 82.4% / 1.41 / 6.1% | - |
| `ppo-s13-500m` | ppo | scratch | sim n_enemies=[1, 7], max_steps=900 | 792476a | 61.5% / 2.12 / 13.1% | - |
| `ppo-v23-200m` | ppo | ppo-v22-200m | sim n_enemies=[1, 7], max_steps=900 | c78b90f | 74.4% / 1.38 / 7.0% | - |
| `ppo-v24-1200m` | ppo | ppo-v22-200m | sim n_enemies=[1, 7], max_steps=900 | 23550ba* | 84.6% / 1.27 / 4.9% | - |
| `ppo-v25-1200m` | ppo | ppo-v24-1200m | sim n_enemies=[1, 7], max_steps=900 | 35daf9e | 83.0% / 1.17 / 3.7% | - |

## Room suite (real game)

Pooled over runs; normal and boss as cleared/played.

### Challenges rooms-wide-train: r001-r120 (120)

| policy | runs | cleared | normal | boss | hits/room | deaths | timeouts |
|---|---|---|---|---|---|---|---|
| `ppo-v22-200m` | 1 | 106/118 (90%) | 91/94 | 15/24 | 1.62 | 10 | 1 |
| `ppo-v22-200m-shield` | 1 | 101/118 (86%) | 90/94 | 11/24 | 1.55 | 16 | 0 |
| `ppo-v20-200m` | 1 | 101/118 (86%) | 89/94 | 12/24 | 1.82 | 15 | 0 |

### Challenges rooms-wide: r001-r012 (12)

| policy | runs | cleared | normal | boss | hits/room | deaths | timeouts |
|---|---|---|---|---|---|---|---|
| `scripted` | 1 | 8/12 (67%) | 8/10 | 0/2 | 2.33 | 4 | 0 |

### Challenges rooms-wide: r001-r019 (19)

| policy | runs | cleared | normal | boss | hits/room | deaths | timeouts |
|---|---|---|---|---|---|---|---|
| `ppo-s13-500m` | 1 | 14/19 (74%) | 13/16 | 1/3 | 1.89 | 5 | 0 |

### Challenges rooms-wide: r001-r060 (60)

| policy | runs | cleared | normal | boss | hits/room | deaths | timeouts |
|---|---|---|---|---|---|---|---|
| `ppo-v25-1200m` | 3 | 151/180 (84%) | 131/144 | 20/36 | 1.53 | 29 | 0 |
| `ppo-v24-1200m` | 3 | 148/180 (82%) | 131/144 | 17/36 | 1.57 | 30 | 1 |
| `ppo-v22-200m` | 3 | 147/180 (82%) | 130/144 | 17/36 | 1.59 | 32 | 0 |
| `ppo-v20-200m` | 3 | 147/180 (82%) | 130/144 | 17/36 | 1.71 | 33 | 0 |
| `scripted` | 6 | 291/357 (82%) | 256/288 | 35/69 | 1.68 | 64 | 1 |
| `ppo-v19-200m` | 3 | 145/180 (81%) | 131/144 | 14/36 | 1.72 | 32 | 2 |
| `ppo-v21-200m` | 3 | 142/180 (79%) | 129/144 | 13/36 | 1.71 | 37 | 0 |
| `ppo-v17-200m` | 3 | 140/180 (78%) | 124/144 | 16/36 | 1.88 | 37 | 2 |
| `ppo-v18-200m` | 3 | 139/180 (77%) | 128/144 | 11/36 | 1.85 | 38 | 1 |
| `ppo-v16-200m` | 3 | 138/180 (77%) | 125/144 | 13/36 | 2.03 | 39 | 0 |
| `ppo-s13-500m` | 1 | 46/60 (77%) | 43/48 | 3/12 | 2.40 | 13 | 0 |
| `ppo-v15-200m` | 3 | 137/180 (76%) | 123/144 | 14/36 | 1.98 | 40 | 1 |
| `ppo-v14-200m` | 3 | 134/180 (74%) | 124/144 | 10/36 | 2.06 | 43 | 0 |
| `ppo-v13-200m` | 2 | 87/118 (74%) | 81/96 | 6/22 | 2.26 | 29 | 0 |

Sim (`20261222-220615.json`) vs real over 3 policies, Kendall's tau (+1 = same order): hits per room +1.00, clear rate +1.00.

### Challenges rooms: r001-r010 (10)

| policy | runs | cleared | normal | boss | hits/room | deaths | timeouts |
|---|---|---|---|---|---|---|---|
| `ppo-v12-100m` | 1 | 9/10 (90%) | 8/8 | 1/2 | 1.60 | 1 | 0 |
| `ppo-100m` | 1 | 8/10 (80%) | 7/8 | 1/2 | 2.00 | 2 | 0 |
| `ppo-v11-100m` | 1 | 7/10 (70%) | 6/8 | 1/2 | 1.70 | 2 | 1 |
| `ppo-first` | 1 | 6/10 (60%) | 5/8 | 1/2 | 3.90 | 4 | 0 |
| `m3-first-prev-false` | 2 | 10/20 (50%) | 9/16 | 1/4 | 5.80 | 10 | 0 |
| `m3v2-cw20-prevoff` | 1 | 2/10 (20%) | 2/8 | 0/2 | 6.10 | 8 | 0 |
| `m3v2-cw10-prevoff` | 1 | 2/10 (20%) | 2/8 | 0/2 | 6.10 | 8 | 0 |
| `m3v2-ref-prevoff` | 1 | 1/10 (10%) | 1/8 | 0/2 | 6.30 | 9 | 0 |
| `m3-cw5-prevoff` | 1 | 1/10 (10%) | 1/8 | 0/2 | 6.60 | 9 | 0 |
| `m3-cw5-prevon` | 1 | 0/10 (0%) | 0/8 | 0/2 | 2.10 | 3 | 0 |

### Challenges rooms: r001-r050 (50)

| policy | runs | cleared | normal | boss | hits/room | deaths | timeouts |
|---|---|---|---|---|---|---|---|
| `scripted` | 6 | 285/294 (97%) | 230/234 | 55/60 | 0.86 | 5 | 4 |
| `ppo-v15-200m` | 3 | 137/147 (93%) | 113/117 | 24/30 | 1.18 | 8 | 2 |
| `ppo-v14-200m` | 3 | 136/147 (93%) | 112/117 | 24/30 | 1.28 | 10 | 1 |
| `ppo-v13-200m` | 3 | 133/147 (90%) | 110/117 | 23/30 | 1.33 | 11 | 3 |
| `ppo-v12-400m` | 3 | 124/147 (84%) | 106/117 | 18/30 | 1.47 | 18 | 5 |
| `m3-first-prev-false` | 3 | 70/147 (48%) | 70/117 | 0/30 | 4.91 | 74 | 2 |

### Challenges rooms: r001-r001 (1)

| policy | runs | cleared | normal | boss | hits/room | deaths | timeouts |
|---|---|---|---|---|---|---|---|
| `m3v2-cw20-prevoff` | 2 | 1/2 (50%) | 1/2 | 0/0 | 4.00 | 1 | 0 |

### Challenges rooms: r001-r003 (3)

| policy | runs | cleared | normal | boss | hits/room | deaths | timeouts |
|---|---|---|---|---|---|---|---|
| `scripted` | 1 | 3/3 (100%) | 3/3 | 0/0 | 0.33 | 0 | 0 |

## Floor suite (real game)

| policy | seeds per run | runs | success | hits/room |
|---|---|---|---|---|
| `ppo-v17-200m` | 10 | 1 | 6/10 | 0.31 |
| `ppo-v22-200m` | 1 | 1 | 0/1 | 0.57 |
| `ppo-v22-200m` | 10 | 1 | 0/10 | 0.22 |
| `ppo-v22-200m` | 53 | 1 | 0/53 | 0.30 |
| `ppo-v22-200m` | 100 | 1 | 0/100 | 0.42 |
| `ppo-v24-1200m` | 28 | 1 | 0/28 | 0.41 |
| `scripted` | 2 | 2 | 0/4 | 0.63 |
| `scripted` | 10 | 9 | 38/90 | 0.37 |

Left out (assisted or human): 20261218-122924-human, 20261218-233920-human, 20261219-002048-human, 20261220-022543-ppo-v13-200m
