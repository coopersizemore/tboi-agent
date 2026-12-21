# Failure triage

- fighter: ppo-v17-200m; 180 challenges from `20261220-203152-ppo-v17-200m`, `20261220-205811-ppo-v17-200m`, `20261220-212850-ppo-v17-200m`
- sessions: `20261220-203152`
- bot hits attributed: 340 (the results count 339 low-level hits)
- demo coverage from 10 human/takeover sessions; low = under 150 steps with the enemy in the room

| bucket | hits | share | what to do |
|---|---|---|---|
| sim-missing | 77 | 23% | add the mechanic to the sim, retrain PPO |
| sim-partial | 192 | 56% | refine the sim if it keeps showing up |
| demo-coverage | 50 | 15% | collect takeover corrections in rooms with these enemies |
| policy | 21 | 6% | covered both ways: train more / reward / watch the replay |

## Sim gaps by hits

| mechanic | hits | challenges | sources |
|---|---|---|---|
| sim-partial: boss pattern (sim: generic slam/dash/burst/summon moves) | 110 | 15 | monstro2/0 x14, fallen/0 x11, satan/0 x11, bumbino/0 x11 |
| sim-partial: dash (sim chargers only dash along an axis to a wall) | 43 | 14 | needle/0 x7, mole/0 x6, deaths_head/3 x6, charger/2 x4 |
| sim-missing: segmented enemy (worm, chain) | 25 | 8 | mom/0 x6, pin/2 x6, small_leech/0 x3, eternalfly/0 x3 |
| sim-partial: stationary contact enemy | 22 | 4 | eye/0 x12, eye/1 x8, vis/0 x1, nerve_ending/1 x1 |
| sim-missing: homing shot | 20 | 4 | isaac/2 x11, isaac/1 x5, the_lamb/0 x2, psy_tumor/0 x1 |
| sim-missing: explosion | 17 | 5 | tear/0 x9, leech/1 x3, bomb/9 x2, boomfly/0 x2 |
| sim-missing: hazard effect (shockwave, ...) | 15 | 3 | effect/19 x13, effect/141 x2 |
| sim-partial: arcing shot (sim shots fly straight) | 11 | 6 | wizoob/0 x3, bony/1 x2, imp/0 x2, mother/30 x2 |
| sim-partial: unknown enemy (never seen in an obs) | 6 | 1 | mother/0 x4, mother/100 x2 |

## Hits by source

| source | hits | behavior (measured) | sim | demo steps | bucket |
|---|---|---|---|---|---|
| vis_versa/0 | 18 | moves | modeled: chaser | - | demo-coverage x18 |
| monstro2/0 | 14 | boss, flying, moves, dashes, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x14 |
| effect/19 | 13 | - | missing: hazard effect (shockwave, ...) | - | sim-missing x13 |
| eye/0 | 12 | stationary | partial: stationary contact enemy | - | sim-partial x12 |
| fallen/0 | 11 | boss, flying, moves, dashes, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x11 |
| satan/0 | 11 | boss, flying, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x11 |
| bumbino/0 | 11 | boss, moves, dashes, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x11 |
| isaac/2 | 11 | boss, shoots | missing: homing shot | - | sim-missing x11 |
| cage/0 | 11 | boss, flying, moves, dashes, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x11 |
| tear/0 | 9 | - | missing: explosion | - | sim-missing x9 |
| whipper/0 | 9 | moves | modeled: chaser | - | demo-coverage x9 |
| the_lamb/0 | 9 | boss, flying, moves, jumps, shoots | missing: homing shot | - | sim-partial x7, sim-missing x2 |
| daddylonglegs/0 | 8 | boss, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x8 |
| eye/1 | 8 | stationary | partial: stationary contact enemy | - | sim-partial x8 |
| greed/0 | 7 | boss, moves, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x7 |
| needle/0 | 7 | flying, moves, dashes, jumps | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x7 |
| lil_blub/0 | 7 | boss, flying, moves, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x7 |
| effect/22 | 7 | - | modeled: creep | - | policy x7 |
| gurdy/0 | 7 | boss, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x7 |
| isaac/1 | 7 | boss, moves, shoots | missing: homing shot | - | sim-missing x5, sim-partial x2 |
| mole/0 | 6 | flying, moves, dashes, jumps, shoots | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x6 |
| mom/0 | 6 | boss, segmented, invulnerable, flying, jumps, shoots | missing: segmented enemy (worm, chain) | - | sim-missing x6 |
| gasbag/0 | 6 | moves | modeled: chaser | - | demo-coverage x6 |
| pin/2 | 6 | boss, segmented, dashes, jumps, shoots | missing: segmented enemy (worm, chain) | - | sim-missing x6 |
| deaths_head/3 | 6 | invulnerable, flying, moves, dashes, jumps | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x6 |
| host/0 | 5 | shoots | modeled: straight shot | 208 | policy x5 |
| mother/0 | 5 | - | partial: unknown enemy (never seen in an obs) | - | sim-partial x5 |
| brimstone_head/0 | 5 | invulnerable, flying | modeled: guarded enemy | - | demo-coverage x5 |
| charger/2 | 4 | flying, moves, dashes, shoots | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x4 |
| clog/0 | 4 | boss, flying, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x4 |
| dople/0 | 3 | moves, shoots | modeled: straight shot | - | demo-coverage x3 |
| red_ghost/0 | 3 | flying, jumps | modeled: hopper/jumper | - | demo-coverage x3 |
| mom/10 | 3 | boss, invulnerable, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x3 |
| small_leech/0 | 3 | segmented, flying, moves, dashes, jumps | missing: segmented enemy (worm, chain) | - | sim-missing x3 |
| sucker/4 | 3 | flying, moves, shoots | modeled: shooter that moves | - | demo-coverage x3 |
| oob/0 | 3 | flying, moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x3 |
| eternalfly/0 | 3 | segmented, invulnerable, flying, dashes, jumps | missing: segmented enemy (worm, chain) | - | sim-missing x3 |
| boomfly/0 | 3 | flying, moves | missing: explosion | 3965 | sim-missing x2, policy x1 |
| leech/1 | 3 | flying, moves, dashes | missing: explosion | - | sim-missing x3 |
| wizoob/0 | 3 | flying, jumps, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x3 |
| mask/0 | 3 | segmented, invulnerable, moves | missing: segmented enemy (worm, chain) | - | sim-missing x3 |
| drip/0 | 3 | moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x3 |
| satan/10 | 2 | boss, segmented, flying, moves, jumps | missing: segmented enemy (worm, chain) | - | sim-missing x2 |
| greed/1 | 2 | boss, moves, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x2 |
| baby/0 | 2 | flying, moves, jumps, shoots | modeled: straight shot | 456 | policy x2 |
| crazy_long_legs/1 | 2 | moves, shoots | modeled: shooter that moves | 275 | policy x2 |
| bigspider/0 | 2 | moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x2 |
| effect/141 | 2 | - | missing: hazard effect (shockwave, ...) | - | sim-missing x2 |
| bomb/9 | 2 | - | missing: explosion | - | sim-missing x2 |
| bony/1 | 2 | moves, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x2 |
| stain/0 | 2 | boss, moves, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x2 |
| begotten/0 | 2 | moves, dashes, shoots | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x2 |
| mother/100 | 2 | - | partial: unknown enemy (never seen in an obs) | - | sim-partial x2 |
| imp/0 | 2 | flying, moves, jumps, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x2 |
| squirt/1 | 2 | moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x2 |
| attackfly/0 | 2 | flying, moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x2 |
| mother/30 | 2 | - | partial: arcing shot (sim shots fly straight) | - | sim-partial x2 |
| psy_tumor/0 | 1 | flying, moves, shoots | missing: homing shot | - | sim-missing x1 |
| sucker/0 | 1 | flying, moves, dashes, shoots | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x1 |
| swarm_spider/0 | 1 | moves | modeled: chaser | 1390 | policy x1 |
| small_maggot/0 | 1 | flying, jumps | modeled: hopper/jumper | - | demo-coverage x1 |
| gurgling/0 | 1 | moves, dashes, shoots | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x1 |
| fireplace/12 | 1 | - | modeled: fireplace | - | policy x1 |
| pin/0 | 1 | boss, segmented, jumps, shoots | missing: segmented enemy (worm, chain) | - | sim-missing x1 |
| lil_blub/? | 1 | - | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| tear/1 | 1 | - | missing: explosion | - | sim-missing x1 |
| the_lamb/10 | 1 | boss, shoots | missing: homing shot | - | sim-missing x1 |
| hush/0 | 1 | boss, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x1 |
| bone_knight/0 | 1 | moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x1 |
| gusher/0 | 1 | moves, dashes, shoots | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x1 |
| maw/? | 1 | - | modeled: straight shot | - | policy x1 |
| heart/0 | 1 | shoots | modeled: straight shot | 144 | demo-coverage x1 |
| spider_l2/0 | 1 | flying, moves, dashes, jumps | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x1 |
| fly_l2/0 | 1 | flying, moves | modeled: fly | - | demo-coverage x1 |
| stonehead/0 | 1 | invulnerable, flying, shoots | modeled: straight shot | 1250 | policy x1 |
| brownie/0 | 1 | boss, moves, dashes, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x1 |
| dip/2 | 1 | moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x1 |
| dingle/1 | 1 | boss, moves, dashes, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x1 |
| vis/0 | 1 | stationary | partial: stationary contact enemy | - | sim-partial x1 |
| nerve_ending/1 | 1 | stationary | partial: stationary contact enemy | - | sim-partial x1 |
| heart/1 | 1 | segmented, moves, shoots | missing: segmented enemy (worm, chain) | - | sim-missing x1 |

Hits in rooms other than 1x1 (the sim lays out all shapes since v1.4): shape 6 x26, shape 4 x15, shape 8 x15, shape 3 x3, shape 5 x3

## Aim (player tears)

- 17284 tears scored: **45% on target** (44% on an enemy that could be hurt); 54% had an enemy lined up when fired

| nearest enemy at firing | tears | on target | lined up | on target when lined up |
|---|---|---|---|---|
| < 2 tiles | 8634 | 58% | 66% | 80% |
| 2-4 | 5641 | 43% | 54% | 74% |
| 4-6 | 1614 | 21% | 31% | 62% |
| 6+ | 1089 | 3% | 8% | 32% |
| moving | 8625 | 50% | 61% | 74% |
| still | 8353 | 41% | 49% | 80% |

Least accurate challenges (at least 20 tears): r017 6% of 1145, r028 9% of 960, r039 16% of 345, r011 19% of 43, r009 20% of 382, r058 25% of 125

## Failed challenges

| challenge | outcome | room | hits by bucket | top sources | alive at the end |
|---|---|---|---|---|---|
| r005 | death | `s.boss.3600` (boss) | sim-partial 7, sim-missing 2 | satan/0 x5, fallen/0 x2, satan/10 x2 | - |
| r006 | death | `d.6` | sim-partial 3 | daddylonglegs/0 x3 | - |
| r009 | death | `d.458` | demo-coverage 6 | vis_versa/0 x6 | - |
| r010 | death | `s.boss.1092` (boss) | sim-partial 4 | eye/0 x4 | - |
| r012 | death | `d.72` | sim-partial 3 | greed/0 x2, greed/1 x1 | - |
| r020 | death | `s.boss.5271` (boss) | sim-partial 4 | bumbino/0 x4 | - |
| r024 | death | `d.32` | sim-partial 5 | monstro2/0 x4, sucker/0 x1 | - |
| r027 | death | `d.285` | demo-coverage 3, policy 2, sim-partial 1 | whipper/0 x3, crazy_long_legs/1 x1, swarm_spider/0 x1 | - |
| r028 | death | `d.480` | demo-coverage 4, sim-missing 1 | sucker/4 x2, effect/141 x1, gasbag/0 x1 | - |
| r030 | death | `s.boss.5130` (boss) | sim-partial 3, sim-missing 1 | the_lamb/0 x4 | - |
| r035 | death | `x.boss.0` (boss) | sim-missing 4 | isaac/2 x4 | - |
| r040 | death | `s.boss.6000` (boss) | sim-partial 3 | mother/0 x3 | - |
| r005 | death | `s.boss.3600` (boss) | sim-partial 7, sim-missing 2 | fallen/0 x4, satan/0 x3, leech/1 x2 | - |
| r009 | death | `d.458` | demo-coverage 6 | vis_versa/0 x6 | - |
| r010 | death | `s.boss.1092` (boss) | sim-partial 4 | eye/0 x4 | - |
| r012 | death | `d.72` | sim-partial 3 | greed/0 x2, greed/1 x1 | - |
| r017 | death | `d.494` | sim-missing 2, sim-partial 2 | effect/19 x2, wizoob/0 x2 | - |
| r018 | death | `d.187` | sim-partial 2, sim-missing 1 | needle/0 x2, pin/0 x1 | - |
| r020 | death | `s.boss.5271` (boss) | sim-partial 4 | bumbino/0 x4 | - |
| r024 | death | `d.32` | sim-partial 5 | monstro2/0 x5 | - |
| r027 | death | `d.285` | demo-coverage 4 | whipper/0 x4 | - |
| r028 | timeout | `d.480` | demo-coverage 3, sim-missing 1 | gasbag/0 x2, sucker/4 x1, tear/1 x1 | small_maggot/0 |
| r030 | death | `s.boss.5130` (boss) | sim-missing 2, sim-partial 1 | the_lamb/0 x2, the_lamb/10 x1 | - |
| r035 | death | `x.boss.0` (boss) | sim-missing 3, sim-partial 1 | isaac/2 x3, hush/0 x1 | - |
| r040 | death | `s.boss.6000` (boss) | sim-partial 3 | mother/100 x2, mother/0 x1 | - |
| r046 | timeout | `d.550` | policy 2 | host/0 x2 | host/0 |
| r005 | death | `s.boss.3600` (boss) | sim-partial 8, sim-missing 1 | fallen/0 x5, satan/0 x3, leech/1 x1 | - |
| r006 | death | `d.6` | sim-partial 3 | daddylonglegs/0 x3 | - |
| r009 | death | `d.458` | demo-coverage 6 | vis_versa/0 x6 | - |
| r010 | death | `s.boss.1092` (boss) | sim-partial 4 | eye/0 x4 | - |
| r012 | death | `d.72` | sim-partial 3 | greed/0 x3 | - |
| r018 | death | `d.187` | sim-partial 3 | needle/0 x3 | - |
| r020 | death | `s.boss.5271` (boss) | sim-partial 3 | bumbino/0 x3 | - |
| r024 | death | `d.32` | sim-partial 5 | monstro2/0 x5 | - |
| r027 | death | `d.285` | demo-coverage 3, sim-partial 2, policy 1 | whipper/0 x2, spider_l2/0 x1, bigspider/0 x1 | - |
| r030 | death | `s.boss.5130` (boss) | sim-partial 4 | the_lamb/0 x3, attackfly/0 x1 | - |
| r035 | death | `x.boss.0` (boss) | sim-missing 4 | isaac/2 x4 | - |
| r040 | death | `s.boss.6000` (boss) | sim-partial 3 | mother/30 x2, mother/0 x1 | - |
| r055 | death | `s.boss.5194` (boss) | sim-partial 6 | drip/0 x3, clog/0 x3 | - |

Buckets are heuristics from the logs (eval/triage.py); confirm a sim gap in the replay before building it.
