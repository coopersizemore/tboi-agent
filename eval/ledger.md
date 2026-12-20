# Checkpoint ledger

Generated 2026-12-19 18:03 by `python -m eval.ledger`. Real-game results are the source of truth; sim numbers are each run's own training sim (not comparable across sim versions).

## Policies

| policy | kind | from | data / sim | commit | sim eval: clear / hits / deaths | BC val: move / shoot |
|---|---|---|---|---|---|---|
| `m3-first-v6` | bc | scratch | data/bc/m3-first-v6 | - | - | 0.708 / 0.798 |
| `ppo-first` | ppo | scratch | sim n_enemies=[1, 4], max_steps=600 | - | 85.9% / 0.88 / 4.3% | - |
| `ppo-100m` | ppo | scratch | sim n_enemies=[1, 4], max_steps=600 | - | 98.8% / 0.14 / 0.2% | - |
| `ppo-v11-100m` | ppo | scratch | sim n_enemies=[1, 4], max_steps=600 | - | 91.0% / 0.52 / 1.8% | - |
| `ppo-v12-100m` | ppo | scratch | sim n_enemies=[1, 7], max_steps=600 | - | 75.0% / 1.29 / 3.5% | - |
| `ppo-v12-400m` | ppo | ppo-v12-100m | sim n_enemies=[1, 7], max_steps=600 | - | 91.0% / 0.47 / 0.6% | - |

## Room suite (real game)

Pooled over runs; normal and boss as cleared/played.

### Challenges r001-r010 (10)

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

### Challenges r001-r012 (12)

| policy | runs | cleared | normal | boss | hits/room | deaths | timeouts |
|---|---|---|---|---|---|---|---|
| `ppo-v12-400m` | 1 | 12/12 (100%) | 10/10 | 2/2 | 0.58 | 0 | 0 |

### Challenges r001-r050 (50)

| policy | runs | cleared | normal | boss | hits/room | deaths | timeouts |
|---|---|---|---|---|---|---|---|
| `scripted` | 3 | 140/147 (95%) | 114/117 | 26/30 | 0.92 | 4 | 3 |
| `ppo-v12-400m` | 1 | 39/49 (80%) | 34/39 | 5/10 | 1.45 | 8 | 2 |
| `m3-first-prev-false` | 3 | 70/147 (48%) | 70/117 | 0/30 | 4.91 | 74 | 2 |

### Challenges r001-r001 (1)

| policy | runs | cleared | normal | boss | hits/room | deaths | timeouts |
|---|---|---|---|---|---|---|---|
| `m3v2-cw20-prevoff` | 2 | 1/2 (50%) | 1/2 | 0/0 | 4.00 | 1 | 0 |

### Challenges r001-r003 (3)

| policy | runs | cleared | normal | boss | hits/room | deaths | timeouts |
|---|---|---|---|---|---|---|---|
| `scripted` | 1 | 3/3 (100%) | 3/3 | 0/0 | 0.33 | 0 | 0 |

## Floor suite (real game)

| policy | seeds per run | runs | success | hits/room |
|---|---|---|---|---|
| `scripted` | 2 | 2 | 0/4 | 0.63 |
| `scripted` | 10 | 6 | 20/60 | 0.39 |

Left out (assisted or human): 20261218-122924-human, 20261218-233920-human, 20261219-002048-human
