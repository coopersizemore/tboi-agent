# Failure triage

- fighter: ppo-v24-1200m; 180 challenges from `20261222-124538-ppo-v24-1200m`, `20261222-131526-ppo-v24-1200m`, `20261222-134826-ppo-v24-1200m`
- sessions: `20261222-124538`
- bot hits attributed: 283 (the results count 282 low-level hits)
- demo coverage from 10 human/takeover sessions; low = under 150 steps with the enemy in the room

| bucket | hits | share | what to do |
|---|---|---|---|
| sim-missing | 24 | 8% | add the mechanic to the sim, retrain PPO |
| sim-partial | 103 | 36% | refine the sim if it keeps showing up |
| demo-coverage | 120 | 42% | collect takeover corrections in rooms with these enemies |
| policy | 36 | 13% | covered both ways: train more / reward / watch the replay |

## Sim gaps by hits

| mechanic | hits | challenges | sources |
|---|---|---|---|
| sim-partial: boss pattern (sim: generic slam/dash/burst/summon moves) | 75 | 14 | bumbino/0 x11, gurdy/0 x10, cage/0 x8, fallen/0 x7 |
| sim-missing: explosion (other) | 12 | 3 | tear/0 x11, tear/19 x1 |
| sim-missing: hazard effect (shockwave, ...) | 12 | 2 | effect/19 x12 |
| sim-partial: arcing shot (sim shots fly straight) | 11 | 8 | mother/0 x2, imp/0 x2, bony/1 x2, flesh_mobile_host/0 x1 |
| sim-partial: segmented enemy (worm, chain, orbiter) | 11 | 4 | mask/0 x5, pin/0 x2, small_leech/0 x2, eternalfly/0 x2 |
| sim-partial: unknown enemy (never seen in an obs) | 6 | 1 | mother/100 x4, mother/0 x2 |

## Hits by source

| source | hits | behavior (measured) | sim | demo steps | bucket |
|---|---|---|---|---|---|
| vis_versa/0 | 16 | stationary | modeled: laser | - | demo-coverage x16 |
| fallen/0 | 14 | boss, flying, moves, dashes, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x7, demo-coverage x7 |
| effect/19 | 12 | - | missing: hazard effect (shockwave, ...) | - | sim-missing x12 |
| monstro2/0 | 12 | boss, flying, moves, dashes, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | 363 | sim-partial x6, policy x6 |
| tear/0 | 11 | - | missing: explosion (other) | - | sim-missing x11 |
| bumbino/0 | 11 | boss, moves, dashes, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x11 |
| gasbag/0 | 10 | moves | modeled: chaser | - | demo-coverage x10 |
| gurdy/0 | 10 | boss, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x10 |
| the_lamb/0 | 9 | boss, flying, moves, jumps, shoots | modeled: laser | - | demo-coverage x7, sim-partial x2 |
| eye/0 | 8 | stationary | modeled: laser | - | demo-coverage x8 |
| cage/0 | 8 | boss, flying, moves, dashes, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x8 |
| leech/1 | 7 | flying, moves, dashes | modeled: explosion | - | demo-coverage x7 |
| mom/10 | 7 | boss, invulnerable, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x7 |
| needle/0 | 7 | flying, moves, dashes, jumps | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | 1076 | policy x7 |
| satan/0 | 6 | boss, flying, jumps, shoots | modeled: laser | - | demo-coverage x4, sim-partial x2 |
| pin/2 | 6 | boss, segmented, invulnerable, jumps, shoots | modeled: laser | - | demo-coverage x6 |
| isaac/2 | 6 | boss, shoots | modeled: homing shot | - | demo-coverage x6 |
| hush/0 | 6 | boss, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | demo-coverage x5, sim-partial x1 |
| charger/2 | 5 | moves, dashes | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | - | demo-coverage x5 |
| mask/0 | 5 | segmented, invulnerable, moves | partial: segmented enemy (worm, chain, orbiter) | - | sim-partial x5 |
| host/0 | 5 | shoots | modeled: straight shot | 208 | policy x5 |
| eye/1 | 5 | stationary | modeled: laser | - | demo-coverage x5 |
| daddylonglegs/0 | 5 | boss, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x5 |
| greed/0 | 4 | boss, moves, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x4 |
| baby/1 | 4 | flying, moves, dashes, jumps, shoots | modeled: straight shot | 24 | demo-coverage x4 |
| mother/0 | 4 | - | partial: arcing shot (sim shots fly straight) | - | sim-partial x4 |
| mother/100 | 4 | - | partial: unknown enemy (never seen in an obs) | - | sim-partial x4 |
| oob/0 | 4 | flying, moves, dashes | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | - | demo-coverage x4 |
| effect/22 | 4 | - | modeled: creep | - | policy x4 |
| dople/0 | 3 | moves, shoots | modeled: straight shot | - | demo-coverage x3 |
| red_ghost/0 | 3 | flying, jumps | modeled: hopper/jumper | - | demo-coverage x3 |
| mole/0 | 3 | flying, moves, dashes, jumps, shoots | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | - | demo-coverage x3 |
| sucker/0 | 3 | flying, moves, dashes, shoots | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | 333 | policy x3 |
| clog/0 | 3 | boss, flying, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x3 |
| isaac/1 | 3 | boss, moves, shoots | modeled: homing shot | - | demo-coverage x3 |
| moms_heart/1 | 3 | boss, flying, jumps, shoots | modeled: laser | - | demo-coverage x3 |
| greed/1 | 3 | boss, moves, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x3 |
| deaths_head/3 | 3 | invulnerable, flying, moves, dashes, jumps | modeled: laser | - | demo-coverage x3 |
| lil_blub/0 | 3 | boss, flying, moves, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x3 |
| pin/0 | 2 | boss, segmented, dashes, jumps, shoots | partial: segmented enemy (worm, chain, orbiter) | - | sim-partial x2 |
| whipper/0 | 2 | moves | modeled: chaser | - | demo-coverage x2 |
| imp/0 | 2 | flying, moves, jumps, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x2 |
| dingle/1 | 2 | boss, moves, dashes, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x2 |
| small_leech/0 | 2 | segmented, flying, moves, jumps | partial: segmented enemy (worm, chain, orbiter) | - | sim-partial x2 |
| spider/0 | 2 | moves, dashes, jumps | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | 4797 | policy x2 |
| bony/1 | 2 | moves, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x2 |
| fireplace/12 | 2 | - | modeled: fireplace | - | policy x2 |
| eternalfly/0 | 2 | segmented, invulnerable, flying, dashes, jumps | partial: segmented enemy (worm, chain, orbiter) | - | sim-partial x2 |
| flesh_mobile_host/0 | 1 | moves, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| sucker/4 | 1 | flying, moves, shoots | modeled: shooter that moves | - | demo-coverage x1 |
| small_maggot/0 | 1 | flying, jumps | modeled: hopper/jumper | - | demo-coverage x1 |
| stonehead/0 | 1 | invulnerable, flying, shoots | modeled: straight shot | 1250 | policy x1 |
| drip/0 | 1 | moves, dashes | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | - | demo-coverage x1 |
| squirt/0 | 1 | moves, dashes | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | 1605 | policy x1 |
| blubber/0 | 1 | moves | modeled: chaser | 1676 | policy x1 |
| leper/? | 1 | - | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| host/1 | 1 | shoots | modeled: straight shot | 273 | policy x1 |
| bone_knight/0 | 1 | moves, dashes | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | - | demo-coverage x1 |
| bony/0 | 1 | moves, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| stain/0 | 1 | boss, moves, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x1 |
| wizoob/0 | 1 | flying, jumps, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| swarm_spider/0 | 1 | moves | modeled: chaser | 1390 | policy x1 |
| tear/19 | 1 | - | missing: explosion (other) | - | sim-missing x1 |
| begotten/0 | 1 | moves, dashes, shoots | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | - | demo-coverage x1 |
| mother/30 | 1 | - | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| effect/23 | 1 | - | modeled: creep | - | policy x1 |
| brimstone_head/0 | 1 | invulnerable, flying | modeled: laser | - | demo-coverage x1 |
| attackfly/0 | 1 | flying, moves, dashes | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | 4401 | policy x1 |

Hits in rooms other than 1x1 (the sim lays out all shapes since v1.4): shape 6 x21, shape 8 x17, shape 4 x15, shape 3 x3, shape 5 x3

## Aim (player tears)

- 16315 tears scored: **50% on target** (49% on an enemy that could be hurt); 60% had an enemy lined up when fired

| nearest enemy at firing | tears | on target | lined up | on target when lined up |
|---|---|---|---|---|
| < 2 tiles | 8663 | 64% | 73% | 82% |
| 2-4 | 5242 | 45% | 56% | 75% |
| 4-6 | 1413 | 19% | 29% | 56% |
| 6+ | 674 | 5% | 16% | 21% |
| moving | 7853 | 54% | 66% | 74% |
| still | 8139 | 49% | 57% | 83% |

Least accurate challenges (at least 20 tears): r009 5% of 414, r017 9% of 818, r028 12% of 860, r039 16% of 348, r004 20% of 25, r018 23% of 83

## Failed challenges

| challenge | outcome | room | hits by bucket | top sources | alive at the end |
|---|---|---|---|---|---|
| r005 | death | `s.boss.3600` (boss) | demo-coverage 5, sim-partial 4 | leech/1 x3, fallen/0 x3, satan/0 x3 | - |
| r009 | death | `d.458` | demo-coverage 6 | vis_versa/0 x6 | - |
| r010 | death | `s.boss.1092` (boss) | demo-coverage 3, sim-partial 1 | eye/0 x3, flesh_mobile_host/0 x1 | - |
| r018 | death | `d.187` | policy 2, sim-partial 1 | needle/0 x2, pin/0 x1 | - |
| r020 | death | `s.boss.5271` (boss) | sim-partial 3 | bumbino/0 x3 | - |
| r024 | death | `d.32` | sim-partial 3, policy 2 | monstro2/0 x4, sucker/0 x1 | - |
| r030 | death | `s.boss.5130` (boss) | demo-coverage 3 | the_lamb/0 x3 | - |
| r035 | death | `x.boss.0` (boss) | demo-coverage 4 | isaac/2 x4 | - |
| r040 | death | `s.boss.6000` (boss) | sim-partial 3 | mother/0 x2, mother/100 x1 | - |
| r050 | death | `s.boss.1066` (boss) | sim-partial 6 | gurdy/0 x6 | - |
| r005 | death | `s.boss.3600` (boss) | demo-coverage 6, sim-partial 3 | fallen/0 x6, leech/1 x2, satan/0 x1 | - |
| r010 | death | `s.boss.1092` (boss) | demo-coverage 4 | eye/0 x3, moms_heart/1 x1 | - |
| r012 | death | `d.72` | sim-partial 3 | greed/0 x2, greed/1 x1 | - |
| r018 | death | `d.187` | policy 2, sim-partial 1 | needle/0 x2, pin/0 x1 | - |
| r020 | death | `s.boss.5271` (boss) | sim-partial 4 | bumbino/0 x4 | - |
| r024 | death | `d.32` | policy 4, sim-partial 1 | monstro2/0 x4, sucker/0 x1 | - |
| r028 | death | `d.480` | demo-coverage 5 | gasbag/0 x5 | - |
| r035 | death | `x.boss.0` (boss) | demo-coverage 3, sim-partial 1 | hush/0 x4 | - |
| r040 | death | `s.boss.6000` (boss) | sim-partial 3 | mother/100 x3 | - |
| r046 | death | `d.550` | policy 3 | effect/22 x2, host/0 x1 | - |
| r005 | death | `s.boss.3600` (boss) | demo-coverage 7, sim-partial 2 | fallen/0 x5, leech/1 x2, satan/0 x2 | - |
| r006 | death | `d.6` | sim-partial 3 | daddylonglegs/0 x3 | - |
| r009 | death | `d.458` | demo-coverage 6 | vis_versa/0 x6 | - |
| r010 | death | `s.boss.1092` (boss) | demo-coverage 4 | eye/0 x2, moms_heart/1 x2 | - |
| r018 | death | `d.187` | policy 3 | needle/0 x3 | - |
| r020 | death | `s.boss.5271` (boss) | sim-partial 4 | bumbino/0 x4 | - |
| r024 | death | `d.32` | policy 3, sim-partial 2 | monstro2/0 x4, sucker/0 x1 | - |
| r028 | timeout | `d.480` | demo-coverage 3 | gasbag/0 x3 | small_maggot/0 |
| r030 | death | `s.boss.5130` (boss) | demo-coverage 2, sim-partial 1 | the_lamb/0 x3 | - |
| r035 | death | `x.boss.0` (boss) | demo-coverage 4 | isaac/2 x2, hush/0 x2 | - |
| r040 | death | `s.boss.6000` (boss) | sim-partial 3 | mother/0 x2, mother/30 x1 | - |

Buckets are heuristics from the logs (eval/triage.py); confirm a sim gap in the replay before building it.
