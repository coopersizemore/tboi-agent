# Failure triage

- fighter: ppo-v25-1200m; 180 challenges from `20261222-220625-ppo-v25-1200m`, `20261222-224003-ppo-v25-1200m`, `20261222-231239-ppo-v25-1200m`
- sessions: `20261222-220625`
- bot hits attributed: 275 (the results count 275 low-level hits)
- demo coverage from 14 human/takeover sessions; low = under 150 steps with the enemy in the room

| bucket | hits | share | what to do |
|---|---|---|---|
| sim-missing | 22 | 8% | add the mechanic to the sim, retrain PPO |
| sim-partial | 104 | 38% | refine the sim if it keeps showing up |
| demo-coverage | 101 | 37% | collect takeover corrections in rooms with these enemies |
| policy | 48 | 17% | covered both ways: train more / reward / watch the replay |

## Sim gaps by hits

| mechanic | hits | challenges | sources |
|---|---|---|---|
| sim-partial: boss pattern (sim: generic slam/dash/burst/summon moves) | 74 | 12 | fallen/0 x12, bumbino/0 x12, gurdy/0 x9, daddylonglegs/0 x7 |
| sim-partial: arcing shot (sim shots fly straight) | 16 | 8 | wizoob/0 x3, mother/30 x3, imp/0 x3, maw/0 x1 |
| sim-missing: explosion (other) | 11 | 3 | tear/0 x10, tear/19 x1 |
| sim-missing: hazard effect (shockwave, ...) | 11 | 3 | effect/19 x10, effect/141 x1 |
| sim-partial: segmented enemy (worm, chain, orbiter) | 10 | 5 | mom/0 x3, pin/2 x3, mask/0 x2, small_leech/0 x1 |
| sim-partial: unknown enemy (never seen in an obs) | 4 | 1 | mother/0 x2, mother/100 x2 |

## Hits by source

| source | hits | behavior (measured) | sim | demo steps | bucket |
|---|---|---|---|---|---|
| fallen/0 | 19 | boss, flying, moves, dashes, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x12, demo-coverage x7 |
| vis_versa/0 | 16 | stationary | modeled: laser | - | demo-coverage x16 |
| bumbino/0 | 12 | boss, moves, dashes, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x12 |
| tear/0 | 10 | - | missing: explosion (other) | - | sim-missing x10 |
| effect/19 | 10 | - | missing: hazard effect (shockwave, ...) | - | sim-missing x10 |
| needle/0 | 9 | flying, moves, dashes, jumps | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | 1076 | policy x9 |
| monstro2/0 | 9 | boss, flying, moves, dashes, jumps, shoots | modeled: laser | 363 | policy x6, sim-partial x3 |
| gasbag/0 | 9 | moves | modeled: chaser | - | demo-coverage x9 |
| isaac/2 | 9 | boss, shoots | modeled: homing shot | - | demo-coverage x9 |
| gurdy/0 | 9 | boss, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x9 |
| pin/2 | 8 | boss, segmented, jumps, shoots | modeled: laser | - | demo-coverage x5, sim-partial x3 |
| daddylonglegs/0 | 7 | boss, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x7 |
| cage/0 | 7 | boss, flying, moves, dashes, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x7 |
| oob/0 | 7 | flying, moves, dashes | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | - | demo-coverage x7 |
| fireplace/12 | 6 | - | modeled: fireplace | - | policy x6 |
| the_lamb/0 | 6 | boss, flying, moves, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | demo-coverage x4, sim-partial x2 |
| eye/1 | 6 | stationary | modeled: laser | - | demo-coverage x6 |
| eye/0 | 5 | stationary | modeled: laser | 234 | policy x5 |
| greed/0 | 5 | boss, moves, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x5 |
| charger/2 | 4 | moves, dashes | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | - | demo-coverage x4 |
| dople/0 | 4 | moves, shoots | modeled: straight shot | - | demo-coverage x4 |
| leech/1 | 4 | flying, moves, dashes | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | - | demo-coverage x4 |
| wizoob/0 | 4 | flying, jumps, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x3, demo-coverage x1 |
| host/0 | 4 | shoots | modeled: straight shot | 208 | policy x4 |
| satan/0 | 3 | boss, flying, jumps, shoots | modeled: laser | - | sim-partial x2, demo-coverage x1 |
| moms_heart/1 | 3 | boss, flying, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | 146 | sim-partial x2, demo-coverage x1 |
| red_ghost/0 | 3 | invulnerable, flying, jumps | modeled: laser | - | demo-coverage x3 |
| greed/1 | 3 | boss, moves, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x3 |
| mom/0 | 3 | boss, segmented, flying, jumps | partial: segmented enemy (worm, chain, orbiter) | - | sim-partial x3 |
| sucker/0 | 3 | flying, moves, shoots | modeled: shooter that moves | 333 | policy x3 |
| whipper/0 | 3 | moves | modeled: chaser | - | demo-coverage x3 |
| hush/0 | 3 | boss, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x3 |
| mother/30 | 3 | - | partial: arcing shot (sim shots fly straight) | - | sim-partial x3 |
| imp/0 | 3 | flying, moves, jumps, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x3 |
| effect/22 | 3 | - | modeled: creep | - | policy x3 |
| psy_tumor/0 | 3 | flying, moves, shoots | modeled: homing shot | - | demo-coverage x3 |
| mother/100 | 3 | - | partial: unknown enemy (never seen in an obs) | - | sim-partial x3 |
| charger/0 | 2 | moves | modeled: chaser | 3681 | policy x2 |
| mask/0 | 2 | segmented, invulnerable, moves | partial: segmented enemy (worm, chain, orbiter) | - | sim-partial x2 |
| sucker/4 | 2 | flying, moves, shoots | modeled: shooter that moves | - | demo-coverage x2 |
| the_lamb/10 | 2 | boss, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x2 |
| mother/0 | 2 | - | partial: unknown enemy (never seen in an obs) | - | sim-partial x2 |
| stain/0 | 2 | boss, moves, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x2 |
| drip/0 | 2 | moves, dashes | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | - | demo-coverage x2 |
| mole/0 | 2 | flying, moves, dashes, jumps, shoots | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | - | demo-coverage x2 |
| baby/0 | 2 | flying, moves, jumps, shoots | modeled: straight shot | 456 | policy x2 |
| begotten/0 | 2 | moves, dashes, shoots | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | - | demo-coverage x2 |
| brownie/0 | 2 | boss, moves, dashes, jumps, shoots | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x2 |
| small_leech/0 | 1 | segmented, flying, moves, jumps | partial: segmented enemy (worm, chain, orbiter) | - | sim-partial x1 |
| moter/0 | 1 | flying, moves | modeled: fly | 1735 | policy x1 |
| effect/141 | 1 | - | missing: hazard effect (shockwave, ...) | - | sim-missing x1 |
| tear/19 | 1 | - | missing: explosion (other) | - | sim-missing x1 |
| squirt/1 | 1 | moves, dashes | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | - | demo-coverage x1 |
| boomfly/0 | 1 | flying, moves | modeled: explosion | 3965 | policy x1 |
| maw/0 | 1 | flying, moves, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| lil_blub/? | 1 | - | modeled: straight shot | - | policy x1 |
| host/1 | 1 | shoots | modeled: straight shot | 273 | policy x1 |
| small_maggot/0 | 1 | flying, moves, dashes, jumps | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | - | demo-coverage x1 |
| knight/1 | 1 | moves | modeled: chaser | - | demo-coverage x1 |
| pooter/0 | 1 | flying, moves, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| deaths_head/3 | 1 | invulnerable, flying, moves, dashes, jumps | modeled: laser | - | demo-coverage x1 |
| isaac/1 | 1 | boss, moves, shoots | modeled: homing shot | - | demo-coverage x1 |
| satan/10 | 1 | boss, segmented, flying, jumps | partial: segmented enemy (worm, chain, orbiter) | - | sim-partial x1 |
| flesh_mobile_host/0 | 1 | moves, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| flesh_mobile_host/? | 1 | - | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| leper/1 | 1 | flying, moves, dashes, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |
| psy_tumor/? | 1 | - | modeled: homing shot | - | policy x1 |
| sucker/? | 1 | - | modeled: straight shot | - | policy x1 |
| swarm_spider/0 | 1 | moves | modeled: chaser | 1390 | policy x1 |
| crazy_long_legs/1 | 1 | moves, shoots | modeled: shooter that moves | 275 | policy x1 |
| sucker/6 | 1 | flying, moves, dashes, shoots | modeled: dash (sim v1.12: axis charges, aimed dashes, ambushes) | - | demo-coverage x1 |
| dingle/1 | 1 | boss, moves, dashes | partial: boss pattern (sim: generic slam/dash/burst/summon moves) | - | sim-partial x1 |
| round_worm/0 | 1 | jumps, shoots | partial: arcing shot (sim shots fly straight) | - | sim-partial x1 |

Hits in rooms other than 1x1 (the sim lays out all shapes since v1.4): shape 6 x22, shape 4 x17, shape 8 x12, shape 5 x4, shape 3 x3

## Aim (player tears)

- 16381 tears scored: **53% on target** (51% on an enemy that could be hurt); 63% had an enemy lined up when fired

| nearest enemy at firing | tears | on target | lined up | on target when lined up |
|---|---|---|---|---|
| < 2 tiles | 9142 | 65% | 75% | 82% |
| 2-4 | 4926 | 46% | 59% | 74% |
| 4-6 | 1267 | 25% | 36% | 60% |
| 6+ | 669 | 9% | 16% | 37% |
| moving | 8339 | 55% | 67% | 74% |
| still | 7665 | 53% | 61% | 83% |

Least accurate challenges (at least 20 tears): r017 7% of 739, r009 9% of 456, r039 23% of 205, r008 26% of 39, r028 26% of 130, r042 31% of 113

## Failed challenges

| challenge | outcome | room | hits by bucket | top sources | alive at the end |
|---|---|---|---|---|---|
| r005 | death | `s.boss.3600` (boss) | sim-partial 5, demo-coverage 4 | fallen/0 x6, satan/0 x2, leech/1 x1 | - |
| r006 | death | `d.6` | sim-partial 3 | daddylonglegs/0 x3 | - |
| r009 | death | `d.458` | demo-coverage 6 | vis_versa/0 x6 | - |
| r010 | death | `s.boss.1092` (boss) | policy 3, sim-partial 1 | eye/0 x3, moms_heart/1 x1 | - |
| r012 | death | `d.72` | sim-partial 3 | greed/0 x2, greed/1 x1 | - |
| r018 | death | `d.187` | policy 3 | needle/0 x3 | - |
| r020 | death | `s.boss.5271` (boss) | sim-partial 5 | bumbino/0 x5 | - |
| r024 | death | `d.32` | policy 4, sim-partial 1 | monstro2/0 x4, sucker/0 x1 | - |
| r028 | death | `d.480` | demo-coverage 4, sim-missing 1 | gasbag/0 x3, sucker/4 x1, effect/141 x1 | - |
| r030 | death | `s.boss.5130` (boss) | sim-partial 2, demo-coverage 1 | the_lamb/0 x2, the_lamb/10 x1 | - |
| r035 | death | `x.boss.0` (boss) | demo-coverage 3, sim-partial 1 | isaac/2 x3, hush/0 x1 | - |
| r040 | death | `s.boss.6000` (boss) | sim-partial 3 | mother/30 x2, mother/0 x1 | - |
| r005 | death | `s.boss.3600` (boss) | sim-partial 5, demo-coverage 4 | fallen/0 x7, leech/1 x2 | - |
| r018 | death | `d.187` | policy 3 | needle/0 x3 | - |
| r020 | death | `s.boss.5271` (boss) | sim-partial 3 | bumbino/0 x3 | - |
| r028 | death | `d.480` | demo-coverage 5 | gasbag/0 x5 | - |
| r029 | death | `d.525` | policy 3 | fireplace/12 x3 | - |
| r035 | death | `x.boss.0` (boss) | demo-coverage 2, sim-partial 2 | isaac/2 x2, hush/0 x2 | - |
| r040 | death | `s.boss.6000` (boss) | sim-partial 2, demo-coverage 1 | mother/30 x1, mother/0 x1, small_maggot/0 x1 | - |
| r005 | death | `s.boss.3600` (boss) | sim-partial 5, demo-coverage 4 | fallen/0 x6, leech/1 x1, satan/0 x1 | - |
| r006 | death | `d.6` | sim-partial 3 | daddylonglegs/0 x3 | - |
| r010 | death | `s.boss.1092` (boss) | sim-partial 2, policy 1, demo-coverage 1 | eye/0 x1, flesh_mobile_host/0 x1, flesh_mobile_host/? x1 | - |
| r012 | death | `d.72` | sim-partial 3 | greed/0 x2, greed/1 x1 | - |
| r017 | death | `d.494` | sim-missing 2, demo-coverage 1, sim-partial 1 | effect/19 x2, wizoob/0 x2 | - |
| r018 | death | `d.187` | policy 3 | needle/0 x3 | - |
| r020 | death | `s.boss.5271` (boss) | sim-partial 4 | bumbino/0 x4 | - |
| r030 | death | `s.boss.5130` (boss) | demo-coverage 2, sim-partial 1 | the_lamb/0 x2, the_lamb/10 x1 | - |
| r035 | death | `x.boss.0` (boss) | demo-coverage 4 | isaac/2 x4 | - |
| r040 | death | `s.boss.6000` (boss) | sim-partial 3 | mother/100 x3 | - |

Buckets are heuristics from the logs (eval/triage.py); confirm a sim gap in the replay before building it.

wrote eval\results\20261222-220625-ppo-v25-1200m\triage.md
