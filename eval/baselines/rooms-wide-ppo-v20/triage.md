# Failure triage

- fighter: ppo-v20-200m; 180 challenges from `20261221-044112-ppo-v20-200m`, `20261221-085139-ppo-v20-200m`, `20261221-091953-ppo-v20-200m`
- sessions: `20261221-044112`
- bot hits attributed: 308 (the results count 307 low-level hits)
- demo coverage from 10 human/takeover sessions; low = under 150 steps with the enemy in the room

| bucket | hits | share | what to do |
|---|---|---|---|
| sim-missing | 24 | 8% | add the mechanic to the sim, retrain PPO |
| sim-partial | 156 | 51% | refine the sim if it keeps showing up |
| demo-coverage | 99 | 32% | collect takeover corrections in rooms with these enemies |
| policy | 29 | 9% | covered both ways: train more / reward / watch the replay |

## Sim gaps by hits

| mechanic | hits | challenges | sources |
|---|---|---|---|
| sim-partial: boss pattern (sim: generic slam/dash/burst/summon moves) | 73 | 14 | fallen/0 x14, bumbino/0 x10, daddylonglegs/0 x7, greed/0 x7 |
| sim-partial: dash (sim chargers only dash along an axis to a wall) | 48 | 15 | needle/0 x9, pooter/0 x8, oob/0 x6, charger/2 x5 |
| sim-missing: explosion (other) | 16 | 7 | tear/0 x10, bomb/9 x3, pin/2 x1, projectile/0 x1 |
| sim-partial: segmented enemy (worm, chain, orbiter) | 16 | 6 | mom/0 x5, mask/0 x4, small_leech/0 x3, pin/2 x2 |
| sim-partial: arcing shot (sim shots fly straight) | 13 | 6 | bony/1 x3, imp/0 x3, wizoob/0 x2, mother/30 x2 |
| sim-missing: hazard effect (shockwave, ...) | 8 | 2 | effect/19 x7, effect/141 x1 |
| sim-partial: unknown enemy (never seen in an obs) | 6 | 1 | mother/0 x4, mother/100 x2 |

## Hits by source

| source | hits | behavior (measured) | sim | demo steps | bucket |
|---|---|---|---|---|---|
| fallen/0 | 20 | boss, flying, moves, dashes, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x14, demo-coverage x6 |
| vis_versa/0 | 15 | stationary | modeled: laser | - | demo-coverage x15 |
| eye/0 | 11 | stationary | modeled: laser | - | demo-coverage x11 |
| monstro2/0 | 11 | boss, flying, moves, dashes, jumps, shoots | modeled: laser | 363 | policy x8, sim-partial x3 |
| tear/0 | 10 | - | missing: explosion (other) | - | sim-missing x10 |
| bumbino/0 | 10 | boss, moves, dashes, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x10 |
| gasbag/0 | 10 | moves | modeled: chaser | - | demo-coverage x10 |
| pin/2 | 10 | boss, segmented, dashes, jumps, shoots | missing: explosion (other) | - | demo-coverage x7, sim-partial x2, sim-missing x1 |
| needle/0 | 9 | flying, moves, dashes, jumps | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x9 |
| the_lamb/0 | 9 | boss, flying, moves, shoots | modeled: homing shot | - | demo-coverage x8, sim-partial x1 |
| pooter/0 | 8 | flying, moves, dashes, shoots | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x8 |
| eye/1 | 8 | stationary | modeled: laser | - | demo-coverage x8 |
| host/0 | 8 | shoots | modeled: straight shot | 208 | policy x8 |
| deaths_head/3 | 8 | invulnerable, flying, moves, dashes, jumps | modeled: laser | - | demo-coverage x8 |
| daddylonglegs/0 | 7 | boss, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x7 |
| greed/0 | 7 | boss, moves, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x7 |
| effect/19 | 7 | - | missing: hazard effect (shockwave, ...) | - | sim-missing x7 |
| cage/0 | 7 | boss, flying, moves, dashes, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x7 |
| whipper/0 | 6 | moves | modeled: chaser | - | demo-coverage x6 |
| oob/0 | 6 | flying, moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x6 |
| gurdy/0 | 6 | boss, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x6 |
| charger/2 | 5 | moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x5 |
| mom/0 | 5 | boss, segmented, flying, jumps | partial: segmented enemy (worm, chain, orbiter) | - | sim-partial x5 |
| mother/0 | 5 | - | partial: arcing shot (sim shots fly straight) | - | sim-partial x5 |
| isaac/1 | 5 | boss, moves, shoots | modeled: curved shot | - | demo-coverage x3, sim-partial x2 |
| mole/0 | 4 | flying, moves, dashes, jumps, shoots | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x4 |
| mask/0 | 4 | segmented, invulnerable, moves | partial: segmented enemy (worm, chain, orbiter) | - | sim-partial x4 |
| lil_blub/0 | 4 | boss, flying, moves, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x4 |
| isaac/2 | 4 | boss, shoots | modeled: curved shot | - | demo-coverage x4 |
| bony/1 | 4 | moves, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x3, demo-coverage x1 |
| hush/0 | 4 | boss, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x4 |
| dople/0 | 3 | moves, shoots | modeled: straight shot | - | demo-coverage x3 |
| red_ghost/0 | 3 | flying, jumps | modeled: laser | - | demo-coverage x3 |
| bigspider/0 | 3 | moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x3 |
| brownie/0 | 3 | boss, moves, dashes, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x3 |
| fireplace/12 | 3 | - | modeled: fireplace | - | policy x3 |
| drip/0 | 3 | moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x3 |
| effect/22 | 3 | - | modeled: creep | - | policy x3 |
| satan/0 | 3 | boss, flying, jumps, shoots | modeled: laser | - | demo-coverage x2, sim-partial x1 |
| leech/1 | 3 | flying, moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x2, sim-missing x1 |
| bomb/9 | 3 | - | missing: explosion (other) | - | sim-missing x3 |
| small_leech/0 | 3 | segmented, flying, moves, jumps | partial: segmented enemy (worm, chain, orbiter) | - | sim-partial x3 |
| imp/0 | 3 | flying, moves, jumps, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x3 |
| wizoob/0 | 2 | flying, jumps, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x2 |
| swarm_spider/0 | 2 | moves | modeled: chaser | 1390 | policy x2 |
| baby/1 | 2 | flying, moves, dashes, jumps, shoots | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x2 |
| mother/30 | 2 | - | partial: arcing shot (sim shots fly straight) | - | sim-partial x2 |
| mother/100 | 2 | - | partial: unknown enemy (never seen in an obs) | - | sim-partial x2 |
| clog/0 | 2 | boss, flying, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x2 |
| psy_tumor/0 | 2 | flying, moves, shoots | modeled: homing shot | - | demo-coverage x2 |
| attackfly/0 | 2 | flying, moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x2 |
| squirt/0 | 2 | moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x2 |
| greed/1 | 1 | boss, moves, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x1 |
| leper/0 | 1 | moves, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| bishop/0 | 1 | shoots | modeled: straight shot | - | demo-coverage x1 |
| dip/2 | 1 | moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x1 |
| bony/0 | 1 | moves, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| full_fly/? | 1 | - | modeled: straight shot | - | policy x1 |
| charger/0 | 1 | moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x1 |
| sucker/? | 1 | - | modeled: straight shot | - | policy x1 |
| crazy_long_legs/1 | 1 | moves, shoots | modeled: shooter that moves | 275 | policy x1 |
| projectile/0 | 1 | - | missing: explosion (other) | - | sim-missing x1 |
| eternalfly/0 | 1 | segmented, invulnerable, flying, dashes, jumps | partial: segmented enemy (worm, chain, orbiter) | - | sim-partial x1 |
| satan/10 | 1 | boss, segmented, jumps | partial: segmented enemy (worm, chain, orbiter) | - | sim-partial x1 |
| polycephalus/0 | 1 | boss, moves, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x1 |
| dart_fly/0 | 1 | flying, moves | modeled: fly | 2591 | policy x1 |
| effect/141 | 1 | - | missing: hazard effect (shockwave, ...) | - | sim-missing x1 |
| fireplace/10 | 1 | - | modeled: fireplace | - | policy x1 |
| brimstone_head/0 | 1 | invulnerable, flying | modeled: laser | - | demo-coverage x1 |

Hits in rooms other than 1x1 (the sim lays out all shapes since v1.4): shape 6 x22, shape 4 x19, shape 8 x18, shape 5 x4, shape 3 x3

## Aim (player tears)

- 15512 tears scored: **53% on target** (52% on an enemy that could be hurt); 62% had an enemy lined up when fired

| nearest enemy at firing | tears | on target | lined up | on target when lined up |
|---|---|---|---|---|
| < 2 tiles | 8404 | 63% | 71% | 83% |
| 2-4 | 4772 | 52% | 64% | 77% |
| 4-6 | 1405 | 29% | 39% | 66% |
| 6+ | 644 | 7% | 19% | 31% |
| moving | 7922 | 56% | 67% | 76% |
| still | 7303 | 52% | 60% | 83% |

Least accurate challenges (at least 20 tears): r017 7% of 866, r009 7% of 258, r011 13% of 31, r039 26% of 180, r041 26% of 154, r047 29% of 107

## Failed challenges

| challenge | outcome | room | hits by bucket | top sources | alive at the end |
|---|---|---|---|---|---|
| r005 | death | `s.boss.3600` (boss) | sim-partial 8, demo-coverage 1 | fallen/0 x9 | - |
| r010 | death | `s.boss.1092` (boss) | demo-coverage 4 | eye/0 x4 | - |
| r018 | death | `d.187` | sim-partial 3 | needle/0 x3 | - |
| r020 | death | `s.boss.5271` (boss) | sim-partial 3 | bumbino/0 x3 | - |
| r024 | death | `d.32` | policy 3, sim-partial 2 | monstro2/0 x5 | - |
| r027 | death | `d.285` | demo-coverage 2, sim-partial 2, policy 2 | whipper/0 x2, bigspider/0 x2, swarm_spider/0 x2 | - |
| r028 | death | `d.480` | demo-coverage 5 | gasbag/0 x5 | - |
| r030 | death | `s.boss.5130` (boss) | demo-coverage 3 | the_lamb/0 x3 | - |
| r035 | death | `x.boss.0` (boss) | demo-coverage 3, sim-partial 1 | isaac/2 x3, pooter/0 x1 | - |
| r040 | death | `s.boss.6000` (boss) | sim-partial 3 | mother/0 x1, mother/30 x1, mother/100 x1 | - |
| r005 | death | `s.boss.3600` (boss) | demo-coverage 5, sim-partial 4 | fallen/0 x7, satan/0 x1, leech/1 x1 | - |
| r006 | death | `d.6` | sim-partial 3 | daddylonglegs/0 x3 | - |
| r010 | death | `s.boss.1092` (boss) | demo-coverage 4 | eye/0 x4 | - |
| r012 | death | `d.72` | sim-partial 3 | greed/0 x3 | - |
| r018 | death | `d.187` | sim-partial 3 | needle/0 x3 | - |
| r020 | death | `s.boss.5271` (boss) | sim-partial 2, sim-missing 1 | bumbino/0 x2, bomb/9 x1 | - |
| r024 | death | `d.32` | policy 4, sim-partial 1 | monstro2/0 x4, sucker/? x1 | - |
| r030 | death | `s.boss.5130` (boss) | demo-coverage 3 | the_lamb/0 x3 | - |
| r035 | death | `x.boss.0` (boss) | sim-partial 4 | hush/0 x3, pooter/0 x1 | - |
| r040 | death | `s.boss.6000` (boss) | sim-partial 3 | mother/0 x3 | - |
| r041 | death | `d.7` | demo-coverage 4 | eye/1 x4 | - |
| r046 | death | `d.550` | policy 3 | effect/22 x2, host/0 x1 | - |
| r050 | death | `s.boss.1066` (boss) | sim-partial 6 | gurdy/0 x6 | - |
| r005 | death | `s.boss.3600` (boss) | sim-partial 6, demo-coverage 2, sim-missing 1 | fallen/0 x4, satan/0 x2, leech/1 x2 | - |
| r010 | death | `s.boss.1092` (boss) | demo-coverage 3, sim-partial 1 | eye/0 x3, polycephalus/0 x1 | - |
| r012 | death | `d.72` | sim-partial 3 | greed/0 x3 | - |
| r018 | death | `d.187` | sim-partial 3 | needle/0 x3 | - |
| r020 | death | `s.boss.5271` (boss) | sim-partial 5 | bumbino/0 x5 | - |
| r028 | death | `d.480` | demo-coverage 4, sim-missing 1 | gasbag/0 x4, effect/141 x1 | - |
| r030 | death | `s.boss.5130` (boss) | demo-coverage 2, sim-partial 1 | the_lamb/0 x3 | - |
| r035 | death | `x.boss.0` (boss) | sim-partial 3, demo-coverage 1 | pooter/0 x2, isaac/2 x1, hush/0 x1 | - |
| r040 | death | `s.boss.6000` (boss) | sim-partial 3 | mother/30 x1, mother/0 x1, mother/100 x1 | - |
| r051 | death | `d.565` | demo-coverage 6 | deaths_head/3 x5, brimstone_head/0 x1 | - |

Buckets are heuristics from the logs (eval/triage.py); confirm a sim gap in the replay before building it.

wrote eval\results\20261221-044112-ppo-v20-200m\triage.md
