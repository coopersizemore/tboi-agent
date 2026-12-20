# Failure triage

- fighter: ppo-v13-200m; 180 challenges from `20261220-012704-ppo-v13-200m`, `20261220-015617-ppo-v13-200m`, `20261220-022543-ppo-v13-200m`
- sessions: `20261220-012704`
- bot hits attributed: 387 (the results count 385 low-level hits)
- demo coverage from 10 human/takeover sessions; low = under 150 steps with the enemy in the room

| bucket | hits | share | what to do |
|---|---|---|---|
| sim-missing | 76 | 20% | add the mechanic to the sim, retrain PPO |
| sim-partial | 213 | 55% | refine the sim if it keeps showing up |
| demo-coverage | 38 | 10% | collect takeover corrections in rooms with these enemies |
| policy | 60 | 16% | covered both ways: train more / reward / watch the replay |

## Sim gaps by hits

| mechanic | hits | challenges | sources |
|---|---|---|---|
| sim-partial: boss pattern (sim: bigger, usually armed archetypes; no phases) | 122 | 14 | fallen/0 x24, monstro2/0 x13, bumbino/0 x10, cage/0 x10 |
| sim-partial: dash (sim chargers only dash along an axis to a wall) | 63 | 13 | deaths_head/3 x9, charger/2 x8, drip/0 x8, needle/0 x7 |
| sim-missing: homing shot | 22 | 4 | isaac/2 x11, isaac/1 x5, psy_tumor/0 x3, the_lamb/0 x3 |
| sim-missing: segmented enemy (worm, chain) | 21 | 6 | pin/2 x7, mask/0 x5, small_leech/0 x4, eternalfly/0 x3 |
| sim-missing: explosion | 19 | 8 | tear/0 x8, bomb/9 x4, familiar/58 x2, boomfly/0 x2 |
| sim-partial: arcing shot (sim shots fly straight) | 15 | 11 | wizoob/0 x3, imp/0 x3, pooter/0 x2, lil_blub/? x1 |
| sim-partial: stationary contact enemy | 13 | 2 | eye/0 x9, eye/1 x4 |
| sim-missing: hazard effect (shockwave, ...) | 13 | 2 | effect/19 x13 |
| sim-missing: curved shot | 1 | 1 | isaac/2 x1 |

## Hits by source

| source | hits | behavior (measured) | sim | demo steps | bucket |
|---|---|---|---|---|---|
| effect/22 | 40 | - | modeled: creep | - | policy x40 |
| fallen/0 | 24 | boss, flying, moves, dashes, jumps, shoots | partial: boss pattern (sim: bigger, usually armed archetypes; no phases) | - | sim-partial x24 |
| vis_versa/0 | 18 | moves | modeled: chaser | - | demo-coverage x18 |
| effect/19 | 13 | - | missing: hazard effect (shockwave, ...) | - | sim-missing x13 |
| monstro2/0 | 13 | boss, flying, moves, dashes, jumps, shoots | partial: boss pattern (sim: bigger, usually armed archetypes; no phases) | - | sim-partial x13 |
| the_lamb/0 | 12 | boss, flying, moves, dashes, jumps, shoots | missing: homing shot | - | sim-partial x9, sim-missing x3 |
| isaac/2 | 12 | boss, shoots | missing: homing shot | - | sim-missing x12 |
| bumbino/0 | 10 | boss, moves, dashes, shoots | partial: boss pattern (sim: bigger, usually armed archetypes; no phases) | - | sim-partial x10 |
| cage/0 | 10 | boss, flying, moves, dashes, jumps, shoots | partial: boss pattern (sim: bigger, usually armed archetypes; no phases) | - | sim-partial x10 |
| gurdy/0 | 10 | boss, shoots | partial: boss pattern (sim: bigger, usually armed archetypes; no phases) | - | sim-partial x10 |
| eye/0 | 9 | stationary | partial: stationary contact enemy | - | sim-partial x9 |
| deaths_head/3 | 9 | invulnerable, flying, moves, dashes, jumps | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x9 |
| charger/2 | 8 | moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x8 |
| daddylonglegs/0 | 8 | boss, jumps, shoots | partial: boss pattern (sim: bigger, usually armed archetypes; no phases) | - | sim-partial x8 |
| greed/0 | 8 | boss, moves, shoots | partial: boss pattern (sim: bigger, usually armed archetypes; no phases) | - | sim-partial x8 |
| tear/0 | 8 | - | missing: explosion | - | sim-missing x8 |
| mom/10 | 8 | boss, invulnerable, jumps, shoots | partial: boss pattern (sim: bigger, usually armed archetypes; no phases) | - | sim-partial x8 |
| host/0 | 8 | shoots | modeled: straight shot | 208 | policy x8 |
| pin/2 | 8 | boss, segmented, dashes, jumps, shoots | missing: segmented enemy (worm, chain) | - | sim-missing x8 |
| drip/0 | 8 | moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x8 |
| needle/0 | 7 | flying, moves, dashes, jumps | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x7 |
| lil_blub/0 | 7 | boss, flying, moves, jumps, shoots | partial: boss pattern (sim: bigger, usually armed archetypes; no phases) | - | sim-partial x7 |
| brownie/0 | 7 | boss, moves, dashes, jumps, shoots | partial: boss pattern (sim: bigger, usually armed archetypes; no phases) | - | sim-partial x7 |
| mole/0 | 6 | flying, moves, dashes, jumps, shoots | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x6 |
| mask/0 | 5 | segmented, invulnerable, moves | missing: segmented enemy (worm, chain) | - | sim-missing x5 |
| oob/0 | 5 | flying, moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x5 |
| isaac/1 | 5 | boss, moves, shoots | missing: homing shot | - | sim-missing x5 |
| whipper/0 | 4 | moves | modeled: chaser | - | demo-coverage x4 |
| eye/1 | 4 | stationary | partial: stationary contact enemy | - | sim-partial x4 |
| bomb/9 | 4 | - | missing: explosion | - | sim-missing x4 |
| small_leech/0 | 4 | segmented, flying, moves, jumps | missing: segmented enemy (worm, chain) | - | sim-missing x4 |
| dople/0 | 3 | moves, shoots | modeled: straight shot | - | demo-coverage x3 |
| satan/0 | 3 | boss, invulnerable, flying, jumps, shoots | partial: boss pattern (sim: bigger, usually armed archetypes; no phases) | - | sim-partial x3 |
| red_ghost/0 | 3 | flying, jumps | modeled: hopper/jumper | - | demo-coverage x3 |
| wizoob/0 | 3 | flying, jumps, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x3 |
| psy_tumor/0 | 3 | flying, moves, shoots | missing: homing shot | - | sim-missing x3 |
| bigspider/0 | 3 | moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x3 |
| spider/0 | 3 | moves, dashes, jumps | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x3 |
| begotten/0 | 3 | moves, dashes, shoots | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x3 |
| effect/23 | 3 | - | modeled: creep | - | policy x3 |
| eternalfly/0 | 3 | segmented, invulnerable, flying, dashes, jumps | missing: segmented enemy (worm, chain) | - | sim-missing x3 |
| spider_l2/0 | 3 | flying, moves, dashes, jumps | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x3 |
| swarm_spider/0 | 3 | moves | modeled: chaser | 1390 | policy x3 |
| imp/0 | 3 | flying, moves, jumps, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x3 |
| small_maggot/0 | 3 | flying, moves, jumps | modeled: hopper/jumper | - | demo-coverage x3 |
| clog/0 | 3 | boss, flying, shoots | partial: boss pattern (sim: bigger, usually armed archetypes; no phases) | - | sim-partial x3 |
| leper/1 | 2 | flying, moves, dashes, shoots | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x2 |
| fireplace/12 | 2 | - | modeled: fireplace | - | policy x2 |
| familiar/58 | 2 | - | missing: explosion | - | sim-missing x2 |
| pooter/0 | 2 | flying, moves, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x2 |
| brimstone_head/0 | 2 | invulnerable, flying | modeled: guarded enemy | - | demo-coverage x2 |
| boomfly/0 | 2 | flying, moves | missing: explosion | - | sim-missing x2 |
| full_fly/? | 1 | - | modeled: straight shot | - | policy x1 |
| mom/0 | 1 | boss, segmented, flying, jumps, shoots | missing: segmented enemy (worm, chain) | - | sim-missing x1 |
| pin/0 | 1 | boss, segmented, jumps, shoots | missing: segmented enemy (worm, chain) | - | sim-missing x1 |
| sucker/0 | 1 | flying, moves, shoots | modeled: shooter that moves | 333 | policy x1 |
| lil_blub/? | 1 | - | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| full_fly/0 | 1 | flying, moves | modeled: fly | 129 | demo-coverage x1 |
| sucker/? | 1 | - | modeled: straight shot | - | policy x1 |
| baby/1 | 1 | flying, moves, jumps, shoots | modeled: shooter that moves | 24 | demo-coverage x1 |
| tear/19 | 1 | - | missing: explosion | - | sim-missing x1 |
| pin/? | 1 | - | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| bone_knight/0 | 1 | moves | modeled: chaser | - | demo-coverage x1 |
| fireplace/2 | 1 | - | modeled: fireplace | - | policy x1 |
| stain/0 | 1 | boss, moves, jumps, shoots | partial: boss pattern (sim: bigger, usually armed archetypes; no phases) | - | sim-partial x1 |
| flesh_mobile_host/0 | 1 | moves, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| leper/? | 1 | - | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| sucker/4 | 1 | flying, moves, shoots | modeled: shooter that moves | - | demo-coverage x1 |
| gasbag/0 | 1 | moves | modeled: chaser | - | demo-coverage x1 |
| tear/1 | 1 | - | missing: explosion | - | sim-missing x1 |
| bony/1 | 1 | moves, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| gurgling/0 | 1 | moves, dashes, shoots | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x1 |
| charger/0 | 1 | moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x1 |
| squirt/1 | 1 | moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x1 |
| dip/0 | 1 | moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x1 |
| squirt/0 | 1 | dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x1 |
| moms_heart/1 | 1 | boss, flying, jumps, shoots | partial: boss pattern (sim: bigger, usually armed archetypes; no phases) | - | sim-partial x1 |
| crazy_long_legs/1 | 1 | moves, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| dip/2 | 1 | moves, dashes | partial: dash (sim chargers only dash along an axis to a wall) | - | sim-partial x1 |
| bony/0 | 1 | moves, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |

Hits in rooms other than 1x1 (the sim lays out all shapes since v1.4): shape 6 x33, shape 8 x14, shape 4 x11, shape 5 x6, shape 3 x3

## Aim (player tears)

- 16950 tears scored: **40% on target** (38% on an enemy that could be hurt); 48% had an enemy lined up when fired

| nearest enemy at firing | tears | on target | lined up | on target when lined up |
|---|---|---|---|---|
| < 2 tiles | 8089 | 52% | 60% | 76% |
| 2-4 | 5908 | 38% | 46% | 77% |
| 4-6 | 1817 | 19% | 24% | 67% |
| 6+ | 752 | 3% | 14% | 25% |
| moving | 8892 | 43% | 51% | 72% |
| still | 7674 | 39% | 46% | 80% |

Least accurate challenges (at least 20 tears): r017 4% of 1307, r028 10% of 1155, r039 14% of 255, r051 15% of 52, r009 20% of 401, r004 21% of 24

## Failed challenges

| challenge | outcome | room | hits by bucket | top sources | alive at the end |
|---|---|---|---|---|---|
| r005 | death | `s.boss.3600` (boss) | sim-partial 9 | fallen/0 x8, satan/0 x1 | - |
| r009 | death | `d.458` | demo-coverage 6 | vis_versa/0 x6 | - |
| r010 | death | `s.boss.1092` (boss) | sim-partial 4 | eye/0 x4 | - |
| r012 | death | `d.72` | sim-partial 3 | greed/0 x3 | - |
| r017 | death | `d.494` | sim-missing 3, sim-partial 1 | effect/19 x3, wizoob/0 x1 | - |
| r018 | death | `d.187` | sim-partial 2, sim-missing 1 | needle/0 x2, pin/0 x1 | - |
| r020 | death | `s.boss.5271` (boss) | sim-partial 4 | bumbino/0 x4 | - |
| r024 | death | `d.32` | sim-partial 4, policy 1 | monstro2/0 x4, sucker/0 x1 | - |
| r025 | death | `s.boss.5173` (boss) | sim-partial 5 | lil_blub/0 x4, lil_blub/? x1 | - |
| r027 | death | `d.285` | demo-coverage 3, sim-partial 3 | whipper/0 x2, bigspider/0 x2, spider/0 x1 | - |
| r029 | death | `d.525` | demo-coverage 1, sim-missing 1, policy 1 | baby/1 x1, tear/0 x1, fireplace/12 x1 | - |
| r030 | death | `s.boss.5130` (boss) | sim-partial 3, sim-missing 1 | the_lamb/0 x4 | - |
| r035 | death | `x.boss.0` (boss) | sim-missing 4 | isaac/2 x4 | - |
| r045 | death | `s.boss.1116` (boss) | sim-partial 3, policy 3 | brownie/0 x3, effect/23 x3 | - |
| r046 | death | `d.550` | policy 3 | effect/22 x3 | - |
| r050 | death | `s.boss.1066` (boss) | sim-partial 6 | gurdy/0 x5, pooter/0 x1 | - |
| r055 | death | `s.boss.5194` (boss) | sim-partial 4, sim-missing 2 | drip/0 x4, eternalfly/0 x2 | - |
| r005 | death | `s.boss.3600` (boss) | sim-partial 9 | fallen/0 x9 | - |
| r006 | death | `d.6` | sim-partial 3 | daddylonglegs/0 x3 | - |
| r009 | death | `d.458` | demo-coverage 6 | vis_versa/0 x6 | - |
| r010 | death | `s.boss.1092` (boss) | sim-partial 3, sim-missing 1 | eye/0 x2, flesh_mobile_host/0 x1, bomb/9 x1 | - |
| r018 | death | `d.187` | sim-partial 3 | needle/0 x3 | - |
| r020 | death | `s.boss.5271` (boss) | sim-partial 3 | bumbino/0 x3 | - |
| r024 | death | `d.32` | sim-partial 5 | monstro2/0 x5 | - |
| r030 | death | `s.boss.5130` (boss) | sim-partial 4 | the_lamb/0 x4 | - |
| r035 | death | `x.boss.0` (boss) | sim-missing 4 | isaac/2 x4 | - |
| r038 | death | `d.658` | policy 4 | host/0 x4 | - |
| r046 | death | `d.550` | policy 3 | effect/22 x3 | - |
| r051 | death | `d.565` | sim-partial 5, demo-coverage 1 | deaths_head/3 x5, brimstone_head/0 x1 | - |
| r005 | death | `s.boss.3600` (boss) | sim-partial 9 | fallen/0 x7, satan/0 x2 | - |
| r006 | death | `d.6` | sim-partial 3 | daddylonglegs/0 x3 | - |
| r009 | death | `d.458` | demo-coverage 6 | vis_versa/0 x6 | - |
| r010 | death | `s.boss.1092` (boss) | sim-partial 4 | eye/0 x3, moms_heart/1 x1 | - |
| r012 | death | `d.72` | sim-partial 3 | greed/0 x3 | - |
| r020 | death | `s.boss.5271` (boss) | sim-partial 3 | bumbino/0 x3 | - |
| r027 | death | `d.285` | sim-partial 4, demo-coverage 1, policy 1 | whipper/0 x1, crazy_long_legs/1 x1, bigspider/0 x1 | - |
| r030 | death | `s.boss.5130` (boss) | sim-missing 2, sim-partial 2 | the_lamb/0 x4 | - |
| r035 | death | `x.boss.0` (boss) | sim-missing 4 | isaac/2 x4 | - |
| r045 | death | `s.boss.1116` (boss) | sim-partial 3, sim-missing 2 | brownie/0 x2, bomb/9 x2, dip/2 x1 | - |
| r050 | death | `s.boss.1066` (boss) | sim-partial 6 | gurdy/0 x5, pooter/0 x1 | - |

Buckets are heuristics from the logs (eval/triage.py); confirm a sim gap in the replay before building it.
