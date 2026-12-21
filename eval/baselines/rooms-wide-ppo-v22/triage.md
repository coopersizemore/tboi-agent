# Failure triage

- fighter: ppo-v22-200m; 180 challenges from `20261221-164813-ppo-v22-200m`, `20261221-171831-ppo-v22-200m`, `20261221-174759-ppo-v22-200m`
- sessions: `20261221-164813`
- bot hits attributed: 287 (the results count 286 low-level hits)
- demo coverage from 10 human/takeover sessions; low = under 150 steps with the enemy in the room

| bucket | hits | share | what to do |
|---|---|---|---|
| sim-missing | 27 | 9% | add the mechanic to the sim, retrain PPO |
| sim-partial | 114 | 40% | refine the sim if it keeps showing up |
| demo-coverage | 101 | 35% | collect takeover corrections in rooms with these enemies |
| policy | 45 | 16% | covered both ways: train more / reward / watch the replay |

## Sim gaps by hits

| mechanic | hits | challenges | sources |
|---|---|---|---|
| sim-partial: boss pattern (sim: generic slam/dash/burst/summon moves) | 90 | 14 | bumbino/0 x13, cage/0 x11, gurdy/0 x11, fallen/0 x10 |
| sim-missing: explosion (other) | 16 | 4 | tear/0 x9, leech/1 x5, familiar/58 x1, bomb/9 x1 |
| sim-missing: hazard effect (shockwave, ...) | 11 | 3 | effect/19 x10, effect/141 x1 |
| sim-partial: arcing shot (sim shots fly straight) | 8 | 7 | imp/0 x2, pin/? x1, mother/30 x1, bony/0 x1 |
| sim-partial: unknown enemy (never seen in an obs) | 8 | 1 | mother/0 x5, mother/100 x3 |
| sim-partial: segmented enemy (worm, chain, orbiter) | 7 | 5 | pin/2 x3, eternalfly/0 x2, mom/0 x1, mask/0 x1 |
| sim-partial: grid hazard | 1 | 1 | grid/10000 x1 |

## Hits by source

| source | hits | behavior (measured) | sim | demo steps | bucket |
|---|---|---|---|---|---|
| vis_versa/0 | 18 | stationary | modeled: laser | - | demo-coverage x18 |
| monstro2/0 | 14 | boss, flying, moves, dashes, jumps, shoots | modeled: laser | 363 | policy x13, sim-partial x1 |
| bumbino/0 | 13 | boss, moves, dashes, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x13 |
| fallen/0 | 12 | boss, flying, moves, dashes, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x10, demo-coverage x2 |
| cage/0 | 11 | boss, flying, moves, dashes, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x11 |
| gurdy/0 | 11 | boss, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x11 |
| effect/19 | 10 | - | missing: hazard effect (shockwave, ...) | - | sim-missing x10 |
| the_lamb/0 | 10 | boss, flying, moves, jumps, shoots | modeled: homing shot | - | demo-coverage x5, sim-partial x5 |
| tear/0 | 9 | - | missing: explosion (other) | - | sim-missing x9 |
| needle/0 | 9 | flying, moves, dashes, jumps | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | 1076 | policy x9 |
| hush/0 | 9 | boss, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x5, demo-coverage x4 |
| oob/0 | 9 | flying, moves, dashes | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | - | demo-coverage x9 |
| leech/1 | 8 | flying, moves | modeled: fly | - | sim-missing x5, demo-coverage x3 |
| greed/0 | 7 | boss, moves, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x7 |
| host/0 | 7 | shoots | modeled: straight shot | 208 | policy x7 |
| charger/2 | 6 | moves, dashes | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | - | demo-coverage x6 |
| satan/0 | 6 | boss, flying, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x3, demo-coverage x3 |
| mole/0 | 6 | flying, moves, dashes, jumps, shoots | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | - | demo-coverage x6 |
| mom/10 | 6 | boss, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x6 |
| pin/2 | 6 | boss, segmented, dashes, jumps, shoots | partial: segmented enemy (worm, chain, orbiter) | - | sim-partial x3, demo-coverage x3 |
| eye/0 | 5 | stationary | modeled: laser | - | demo-coverage x5 |
| moms_heart/1 | 5 | boss, flying, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x4, demo-coverage x1 |
| lil_blub/0 | 5 | boss, flying, moves, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x5 |
| mother/0 | 5 | - | partial: unknown enemy (never seen in an obs) | - | sim-partial x5 |
| effect/22 | 5 | - | modeled: creep | - | policy x5 |
| dople/0 | 4 | moves, shoots | modeled: straight shot | - | demo-coverage x4 |
| whipper/0 | 4 | moves | modeled: chaser | - | demo-coverage x4 |
| deaths_head/3 | 4 | invulnerable, flying, moves, dashes, jumps | modeled: laser | - | demo-coverage x4 |
| gasbag/0 | 4 | moves | modeled: chaser | - | demo-coverage x4 |
| eye/1 | 4 | stationary | modeled: laser | - | demo-coverage x4 |
| daddylonglegs/0 | 3 | boss, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x3 |
| red_ghost/0 | 3 | flying, jumps | modeled: laser | - | demo-coverage x3 |
| swarm_spider/0 | 3 | moves | modeled: chaser | 1390 | policy x3 |
| isaac/2 | 3 | boss, shoots | modeled: homing shot | - | demo-coverage x3 |
| mother/100 | 3 | - | partial: unknown enemy (never seen in an obs) | - | sim-partial x3 |
| flesh_mobile_host/0 | 2 | moves, shoots | modeled: shooter that moves | - | demo-coverage x1, sim-partial x1 |
| imp/0 | 2 | flying, moves, jumps, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x2 |
| isaac/1 | 2 | boss, moves, shoots | modeled: homing shot | - | demo-coverage x2 |
| greed/1 | 2 | boss, moves, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x2 |
| clog/0 | 2 | boss, flying, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x2 |
| squirt/0 | 2 | moves, dashes | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | 1605 | policy x2 |
| eternalfly/0 | 2 | segmented, invulnerable, flying, dashes, jumps | partial: segmented enemy (worm, chain, orbiter) | - | sim-partial x2 |
| fireplace/12 | 1 | - | modeled: fireplace | - | policy x1 |
| pin/? | 1 | - | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| mother/30 | 1 | - | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| brownie/0 | 1 | boss, moves, dashes, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x1 |
| squirt/1 | 1 | moves, dashes | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | - | demo-coverage x1 |
| bony/0 | 1 | moves, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| fat_sack/0 | 1 | flying, moves, jumps, shoots | modeled: straight shot | 245 | policy x1 |
| mom/0 | 1 | boss, segmented, invulnerable, flying, jumps, shoots | partial: segmented enemy (worm, chain, orbiter) | - | sim-partial x1 |
| leper/? | 1 | - | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| wizoob/0 | 1 | flying, jumps, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| mask/0 | 1 | segmented, invulnerable, moves | partial: segmented enemy (worm, chain, orbiter) | - | sim-partial x1 |
| psy_tumor/0 | 1 | flying, moves, shoots | modeled: homing shot | - | demo-coverage x1 |
| crazy_long_legs/1 | 1 | moves, shoots | modeled: shooter that moves | 275 | policy x1 |
| effect/141 | 1 | - | missing: hazard effect (shockwave, ...) | - | sim-missing x1 |
| familiar/58 | 1 | - | missing: explosion (other) | - | sim-missing x1 |
| bomb/9 | 1 | - | missing: explosion (other) | - | sim-missing x1 |
| dingle/1 | 1 | boss, moves, dashes, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x1 |
| brimstone_head/0 | 1 | invulnerable, flying | modeled: laser | - | demo-coverage x1 |
| grid/10000 | 1 | - | partial: grid hazard | - | sim-partial x1 |
| dart_fly/0 | 1 | flying, moves | modeled: fly | 2591 | policy x1 |
| sucker/0 | 1 | flying, moves, shoots | modeled: shooter that moves | 333 | policy x1 |
| spider/0 | 1 | moves, dashes, jumps | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | 4797 | policy x1 |
| full_fly/0 | 1 | flying, moves, shoots | modeled: straight shot | 129 | demo-coverage x1 |
| sucker/4 | 1 | flying, moves, shoots | modeled: shooter that moves | - | demo-coverage x1 |
| knight/1 | 1 | moves | modeled: chaser | - | demo-coverage x1 |
| bony/1 | 1 | moves, shoots | modeled: shooter that moves | - | demo-coverage x1 |

Hits in rooms other than 1x1 (the sim lays out all shapes since v1.4): shape 6 x18, shape 4 x17, shape 8 x14, shape 3 x3, shape 5 x3

## Aim (player tears)

- 16156 tears scored: **50% on target** (49% on an enemy that could be hurt); 60% had an enemy lined up when fired

| nearest enemy at firing | tears | on target | lined up | on target when lined up |
|---|---|---|---|---|
| < 2 tiles | 8003 | 61% | 68% | 82% |
| 2-4 | 5269 | 50% | 63% | 76% |
| 4-6 | 1718 | 32% | 41% | 67% |
| 6+ | 801 | 10% | 22% | 34% |
| moving | 8178 | 55% | 66% | 75% |
| still | 7613 | 48% | 56% | 81% |

Least accurate challenges (at least 20 tears): r009 3% of 199, r017 7% of 1307, r018 17% of 86, r039 19% of 236, r001 26% of 34, r004 29% of 21

## Failed challenges

| challenge | outcome | room | hits by bucket | top sources | alive at the end |
|---|---|---|---|---|---|
| r009 | death | `d.458` | demo-coverage 6 | vis_versa/0 x6 | - |
| r010 | death | `s.boss.1092` (boss) | demo-coverage 3, sim-partial 1 | eye/0 x2, moms_heart/1 x1, flesh_mobile_host/0 x1 | - |
| r012 | death | `d.72` | sim-partial 3 | greed/0 x3 | - |
| r018 | death | `d.187` | policy 3 | needle/0 x3 | - |
| r020 | death | `s.boss.5271` (boss) | sim-partial 4 | bumbino/0 x4 | - |
| r024 | death | `d.32` | policy 5 | monstro2/0 x5 | - |
| r030 | death | `s.boss.5130` (boss) | demo-coverage 3 | the_lamb/0 x3 | - |
| r035 | death | `x.boss.0` (boss) | sim-partial 3, demo-coverage 1 | hush/0 x3, isaac/2 x1 | - |
| r040 | death | `s.boss.6000` (boss) | sim-partial 3 | mother/0 x2, mother/30 x1 | - |
| r046 | death | `d.550` | policy 3 | host/0 x2, effect/22 x1 | - |
| r050 | death | `s.boss.1066` (boss) | sim-partial 6 | gurdy/0 x6 | - |
| r005 | death | `s.boss.3600` (boss) | sim-partial 5, demo-coverage 2, sim-missing 2 | fallen/0 x4, leech/1 x3, satan/0 x2 | - |
| r009 | death | `d.458` | demo-coverage 6 | vis_versa/0 x6 | - |
| r010 | death | `s.boss.1092` (boss) | demo-coverage 2, sim-partial 2 | eye/0 x2, moms_heart/1 x1, flesh_mobile_host/0 x1 | - |
| r012 | death | `d.72` | sim-partial 3 | greed/1 x2, greed/0 x1 | - |
| r018 | death | `d.187` | policy 3 | needle/0 x3 | - |
| r020 | death | `s.boss.5271` (boss) | sim-partial 4 | bumbino/0 x4 | - |
| r024 | death | `d.32` | policy 5 | monstro2/0 x5 | - |
| r028 | death | `d.480` | demo-coverage 4, sim-missing 1 | gasbag/0 x4, effect/141 x1 | - |
| r030 | death | `s.boss.5130` (boss) | sim-partial 3, demo-coverage 1 | the_lamb/0 x4 | - |
| r035 | death | `x.boss.0` (boss) | demo-coverage 4 | isaac/2 x2, hush/0 x2 | - |
| r040 | death | `s.boss.6000` (boss) | sim-partial 3 | mother/0 x3 | - |
| r005 | death | `s.boss.3600` (boss) | sim-partial 5, demo-coverage 3, sim-missing 1 | fallen/0 x4, satan/0 x3, leech/1 x2 | - |
| r009 | death | `d.458` | demo-coverage 6 | vis_versa/0 x6 | - |
| r010 | death | `s.boss.1092` (boss) | demo-coverage 2, sim-partial 2 | moms_heart/1 x3, eye/0 x1 | - |
| r012 | death | `d.72` | sim-partial 3 | greed/0 x3 | - |
| r018 | death | `d.187` | policy 3 | needle/0 x3 | - |
| r020 | death | `s.boss.5271` (boss) | sim-partial 5 | bumbino/0 x5 | - |
| r024 | death | `d.32` | policy 4, sim-partial 1 | monstro2/0 x4, sucker/0 x1 | - |
| r030 | death | `s.boss.5130` (boss) | sim-partial 2, demo-coverage 1 | the_lamb/0 x3 | - |
| r035 | death | `x.boss.0` (boss) | demo-coverage 2, sim-partial 2 | hush/0 x4 | - |
| r040 | death | `s.boss.6000` (boss) | sim-partial 3 | mother/100 x3 | - |

Buckets are heuristics from the logs (eval/triage.py); confirm a sim gap in the replay before building it.
