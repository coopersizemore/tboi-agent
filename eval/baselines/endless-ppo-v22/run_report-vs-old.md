# Full-run report

## Before

- runs: `20261222-014228-ppo-v22-200m`; fighter ppo-v22-200m
- 100 runs: death 88, stuck 12; mean furthest stage 2.50; reached stage 4: 15/100 (95% CI 9% to 23%)
- 964 hits, 1081 half hearts

## After

- runs: `20261223-044117-ppo-v22-200m`; fighter ppo-v22-200m
- 53 runs: death 51, stuck 2; mean furthest stage 3.13; reached stage 4: 19/53 (95% CI 24% to 49%)
- 660 hits, 757 half hearts

## Progress

- mean furthest stage: 2.50 vs. 3.13 (permutation p = 0.007)
- reached stage 4: 15/100 vs. 19/53 (Fisher p = 0.004)
- reached stage 6: 2/100 vs. 5/53 (Fisher p = 0.049)

## Numbers to judge tasks by

| task | measure | before | after | counts before | counts after | p |
|---|---|---|---|---|---|---|
| C1 | Deaths in plate rooms, per 100 runs | 8.00 | 0.00 | 8 / 100 | 0 / 53 | 0.049 |
| C2 | Hits from on/off spikes, per 100 rooms | 0.21 | 0.12 | 7 / 3370 | 3 / 2503 | 0.508 |
| C3 | Hits in cleared rooms, per 100 rooms | 2.58 | 1.52 | 87 / 3370 | 38 / 2503 | 0.014 |
| C4 | Rooms spent pushing at a sticky nickel, per 100 rooms | 0.21 | 0.00 | 7 / 3370 | 0 / 2503 | 0.032 |
| C5 | Hits per 1,000 `approach` steps | 17.74 | 3.55 | 55 / 3100 | 30 / 8460 | 0.000 |
| C5 | Hits per 1,000 `stuck` steps | 5.15 | 1.99 | 33 / 6413 | 3 / 1507 | 0.224 |
| C5, C8 | Runs that ended stuck | 12% | 4% | 12 / 100 | 2 / 53 | 0.139 |
| C9 | Hits from plain spikes in cleared rooms, per 100 rooms | 0.24 | 0.20 | 8 / 3370 | 5 / 2503 | 0.776 |
|  | Share of damage in the controller's areas | 23% | 13% | 252 / 1081 | 102 / 757 | 0.002 |
| T1 | Hits from explosions, per 100 rooms | 4.27 | 3.28 | 144 / 3370 | 82 / 2503 | 0.161 |
| T1 | Hits from lasers, per 100 rooms | 0.71 | 1.28 | 24 / 3370 | 32 / 2503 | 0.203 |
| T2 | Damage per normal fight | 0.46 | 0.45 | 645 / 1415 | 478 / 1059 | 0.902 |
| T3 | Damage per boss fight | 1.49 | 1.55 | 284 / 190 | 216 / 139 | 0.759 |
| T3 | Boss fights won | 83% | 81% | 157 / 190 | 113 / 139 | 0.751 |
| S5 | Boss fights entered with 3 half hearts or less | 26% | 20% | 49 / 190 | 28 / 139 | 0.324 |
| S3-S6 | Health on reaching a new floor | 5.83 | 6.99 | 868 / 149 | 776 / 111 | 0.018 |

Later floors are harder, so a group that gets further can look worse per room or per fight: check "By stage". p-values are per row, with no correction for the number of rows.

# Before, in detail

## By stage

| stage | runs that got there | died there | stuck there | health on arrival | normal fights | damage per fight |
|---|---|---|---|---|---|---|
| 1 | 100 | 19 | 7 | 6.0 | 476 | 0.34 |
| 2 | 74 | 19 | 2 | 5.4 | 412 | 0.34 |
| 3 | 53 | 36 | 2 | 6.1 | 358 | 0.63 |
| 4 | 15 | 8 | 1 | 6.6 | 117 | 0.62 |
| 5 | 6 | 4 | 0 | 6.5 | 34 | 0.76 |
| 6 | 2 | 2 | 0 | 5.5 | 18 | 1.11 |

## Where the damage came from

The first four rows are the scripted controller's: 252 of 1081 half hearts (23%) and the last hit in 28 of 88 deaths.

| area | hits | damage | share | last hit of a run | hits per 1,000 steps | main sources |
|---|---|---|---|---|---|---|
| Plate room, only unhurtable enemies | 49 | 51 | 5% | 8 | 6.1 | constant_stone_shooter/0 32, poky/1 15, grid/8 2 |
| Room already clear | 87 | 114 | 11% | 9 | 0.6 | wall_hugger/0 17, bomb/3 11, fireplace/0 8, grid/8 8, eternalfly/0 7 |
| `approach` / `stuck` / `blocked` modes | 55 | 59 | 5% | 10 | 8.9 | horf/0 17, blind_creep/0 7, spider/0 5, fireplace/0 3, clotty/0 2 |
| Walking to a plate (`puzzle`) | 15 | 28 | 3% | 1 | 10.2 | grid/9 6, grid/0 6, fireplace/0 1, bomb/3 1, fireplace/1 1 |
| Boss rooms | 251 | 281 | 26% | 30 | 2.3 | dingle/0 35, pin/0 30, widow/0 21, monstro/0 18, famine/0 17 |
| Normal rooms | 507 | 548 | 51% | 30 | 2.0 | spider/0 37, ticking_spider/0 34, swarm_spider/0 28, horf/0 24, needle/0 23 |
| – contact | 282 | 312 | 29% | 16 | 1.1 | spider/0 37, swarm_spider/0 28, needle/0 23, squirt/0 22, vis/22 17 |
| – explosion | 110 | 115 | 11% | 6 | 0.4 | ticking_spider/0 28, mulligan/2 20, projectile/0 14, boomfly/0 12, gurgle/0 8 |
| – shot | 87 | 93 | 9% | 6 | 0.3 | horf/0 23, round_worm/0 6, maw/0 5, bony/0 5, host/0 5 |
| – creep | 16 | 16 | 1% | 1 | 0.1 | effect/22 11, effect/23 5 |
| – laser | 7 | 7 | 1% | 1 | 0.0 | vis/0 5, rage_creep/0 2 |
| – other | 5 | 5 | 0% | 0 | 0.0 | grid/10000 3, fireplace/0 1, grid/25 1 |

# After, in detail

## By stage

| stage | runs that got there | died there | stuck there | health on arrival | normal fights | damage per fight |
|---|---|---|---|---|---|---|
| 1 | 53 | 10 | 0 | 6.0 | 254 | 0.25 |
| 2 | 43 | 6 | 1 | 6.1 | 260 | 0.27 |
| 3 | 36 | 16 | 1 | 7.5 | 253 | 0.63 |
| 4 | 19 | 9 | 0 | 7.6 | 162 | 0.62 |
| 5 | 10 | 5 | 0 | 8.4 | 84 | 0.65 |
| 6 | 5 | 5 | 0 | 5.6 | 46 | 0.65 |

## Where the damage came from

The first four rows are the scripted controller's: 102 of 757 half hearts (13%) and the last hit in 4 of 51 deaths.

| area | hits | damage | share | last hit of a run | hits per 1,000 steps | main sources |
|---|---|---|---|---|---|---|
| Plate room, only unhurtable enemies | 10 | 10 | 1% | 0 | 10.3 | constant_stone_shooter/0 4, poky/1 4, stonehead/0 2 |
| Room already clear | 38 | 53 | 7% | 2 | 0.4 | wall_hugger/0 8, grid/8 5, bomb/4 5, grid/0 4, psy_horf/0 4 |
| `approach` / `stuck` / `blocked` modes | 29 | 35 | 5% | 2 | 3.3 | horf/0 7, psy_horf/0 7, grid/0 2, larryjr/0 1, gaper/1 1 |
| Walking to a plate (`puzzle`) | 2 | 4 | 1% | 0 | 1.6 | grid/0 2 |
| Boss rooms | 180 | 212 | 28% | 25 | 2.2 | monstro/0 9, peep/0 8, dingle/1 8, effect/22 8, gemini/2 8 |
| Normal rooms | 401 | 443 | 59% | 22 | 2.0 | needle/0 24, fat_bat/0 19, swarm_spider/0 17, squirt/0 16, vis/22 13 |
| – contact | 208 | 235 | 31% | 15 | 1.1 | needle/0 24, swarm_spider/0 17, squirt/0 16, vis/22 13, buttlicker/0 10 |
| – shot | 111 | 119 | 16% | 4 | 0.6 | horf/0 12, bony/0 11, fat_bat/0 11, round_worm/0 5, round_worm/1 5 |
| – explosion | 57 | 64 | 8% | 1 | 0.3 | boomfly/0 9, walkingboil/1 8, boomfly/2 8, projectile/0 7, gurgle/0 7 |
| – laser | 14 | 14 | 2% | 1 | 0.1 | vis/0 12, rage_creep/0 2 |
| – creep | 8 | 8 | 1% | 1 | 0.0 | effect/22 4, effect/23 4 |
| – other | 3 | 3 | 0% | 0 | 0.0 | grid/10000 2, grid/25 1 |

## By controller mode

| mode | steps | hits | damage | hits per 1,000 steps | last hit of a run | causes |
|---|---|---|---|---|---|---|
| `combat` | 270245 | 568 | 641 | 2.1 | 46 | contact 323, shot 127, explosion 64 |
| `navigate` | 57639 | 18 | 26 | 0.3 | 0 | contact 8, explosion 7, spikes 2 |
| `cleanup` | 24286 | 13 | 20 | 0.5 | 0 | spikes 5, contact 4, explosion 2 |
| `wait` | 13785 | 14 | 15 | 1.0 | 1 | shot 7, explosion 4, contact 2 |
| `approach` | 8460 | 30 | 33 | 3.5 | 4 | shot 21, contact 8, spikes 1 |
| `idle` | 3822 | 0 | 0 | 0.0 | 0 | - |
| `puzzle` | 2091 | 12 | 14 | 5.7 | 0 | shot 6, contact 4, explosion 2 |
| `stuck` | 1507 | 3 | 5 | 2.0 | 0 | explosion 2, shot 1 |
| `blocked` | 507 | 2 | 3 | 3.9 | 0 | shot 1, explosion 1 |

## Plate rooms with only unhurtable enemies left

12 rooms; 0 ended the run.

| run | room | steps like that | hits | damage | health on entry | ended | alive at the end |
|---|---|---|---|---|---|---|---|
| 29 | normal room, stage 3 | 183 | 1 | 1 | 7 | cleared | stonehead/0 |
| 38 | normal room, stage 3 | 172 | 1 | 1 | 5 | cleared | stonehead/0 |
| 44 | normal room, stage 5 | 98 | 0 | 0 | 6 | cleared | poky/0 |
| 19 | normal room, stage 6 | 97 | 3 | 3 | 12 | cleared | poky/1 |
| 9 | normal room, stage 4 | 70 | 2 | 2 | 3 | cleared | constant_stone_shooter/0 |
| 17 | normal room, stage 3 | 70 | 1 | 1 | 6 | cleared | constant_stone_shooter/0 |
| 10 | normal room, stage 4 | 67 | 0 | 0 | 1 | cleared | constant_stone_shooter/0 |
| 28 | normal room, stage 3 | 66 | 1 | 1 | 8 | cleared | constant_stone_shooter/0 |
| 35 | normal room, stage 3 | 57 | 1 | 1 | 8 | cleared | constant_stone_shooter/0 |
| 44 | normal room, stage 5 | 47 | 0 | 0 | 6 | cleared | gaping_maw/0 |
| 22 | normal room, stage 5 | 31 | 1 | 1 | 7 | cleared | poky/1 |
| 44 | normal room, stage 5 | 10 | 0 | 0 | 6 | cleared | poky/0, poky/1 |

## Cleared rooms

38 hits, 0.72 per run. Most common:

| cause (source) | hits | damage | mode |
|---|---|---|---|
| contact (wall_hugger/0) | 8 | 8 | navigate 7, cleanup 1 |
| spikes (grid/8) | 5 | 10 | cleanup 5 |
| explosion (bomb/4) | 5 | 10 | navigate 4, cleanup 1 |
| explosion (grid/0) | 4 | 7 | navigate 3, cleanup 1 |
| shot (psy_horf/0) | 4 | 4 | approach 4 |
| contact (poky/1) | 3 | 3 | cleanup 2, navigate 1 |
| spikes (grid/9) | 2 | 4 | navigate 2 |
| other (grid/14) | 2 | 2 | cleanup 1, navigate 1 |
| shot (fireplace/1) | 1 | 1 | blocked 1 |
| contact (attackfly/0) | 1 | 1 | approach 1 |
| contact (eternalfly/0) | 1 | 1 | cleanup 1 |
| shot (round_worm/?) | 1 | 1 | cleanup 1 |

## Bosses

139 fights, 113 won.
- entered with 3 half hearts or less: 16/28 won (57%)
- entered with more: 97/111 won (87%)

| boss | won | damage per fight | hits by cause |
|---|---|---|---|
| duke/0 | 13/13 | 0.0 | - |
| little_horn/0 | 11/12 | 0.7 | explosion 3, contact 2 |
| baby_plum/0 | 10/10 | 0.4 | shot 2, contact 2 |
| gurgling/1 | 8/8 | 0.5 | creep 3, contact 1 |
| larryjr/0 | 7/7 | 0.1 | contact 1 |
| gemini/0 | 6/6 | 0.8 | contact 4, explosion 1 |
| monstro/0 | 5/6 | 1.5 | contact 5, shot 4 |
| peep/0 | 3/6 | 3.2 | contact 5, shot 5, creep 4 |
| rag_man/0 | 5/6 | 1.0 | contact 6 |
| gemini/2 | 5/5 | 2.8 | contact 8, laser 4, creep 2 |
| big_horn/0 | 2/4 | 3.8 | contact 8, explosion 4 |
| the_haunt/0 | 0/4 | 3.0 | contact 5, shot 1, laser 1 |
| dingle/0 | 2/3 | 1.7 | contact 5 |
| famine/0 | 1/3 | 3.7 | contact 5, shot 1 |
| mega_maw/0 | 3/3 | 1.3 | shot 4 |
| pin/0 | 2/3 | 1.3 | contact 4 |
| pin/2 | 2/3 | 1.3 | laser 4 |
| rag_mega/0 | 2/3 | 2.3 | contact 7 |
| dark_one/0 | 1/2 | 3.5 | contact 7 |
| dingle/1 | 0/2 | 5.5 | contact 11 |
| fistula_big/0 | 2/2 | 1.0 | contact 1, explosion 1 |
| gemini/1 | 2/2 | 0.0 | - |
| gurdy_jr/0 | 2/2 | 2.5 | contact 5 |
| mega_fatty/0 | 2/2 | 2.5 | contact 2, shot 1, creep 1 |
| mom/0 | 0/2 | 7.0 | contact 9 |
| monstro2/0 | 2/2 | 4.5 | laser 7, shot 1, contact 1 |
| pestilence/0 | 2/2 | 1.0 | explosion 2 |
| stain/0 | 2/2 | 1.5 | creep 2, contact 1 |
| war/0 | 2/2 | 2.0 | contact 2 |
| widow/0 | 2/2 | 1.0 | contact 2 |
| cage/0 | 0/1 | 3.0 | contact 2, laser 1 |
| chub/0 | 1/1 | 0.0 | - |
| chub/1 | 1/1 | 0.0 | - |
| chub/2 | 1/1 | 2.0 | contact 1 |
| gurdy/0 | 1/1 | 1.0 | shot 1 |
| heart_of_infamy/0 | 1/1 | 2.0 | contact 1, shot 1 |
| larryjr/1 | 1/1 | 0.0 | - |
| polycephalus/0 | 1/1 | 0.0 | - |
| reap_creep/0 | 0/1 | 8.0 | shot 2, spikes 1, laser 1, contact 1 |
| widow/1 | 0/1 | 4.0 | contact 3, shot 1 |

## Stuck runs

| run | seed | outcome | last room | steps in it | modes | alive at the end |
|---|---|---|---|---|---|---|
| 20 | YZH4 1WBA | stuck | normal room, stage 2 | 3599 | combat 3457, approach 142 | spider/0, ticking_spider/0 |
| 29 | 8Q10 HZ0E | stuck | normal room, stage 3 (clear) | 3599 | idle 3594, cleanup 4, navigate 1 | - |

Run numbers count from 0, in results.jsonl order. Areas are defined in eval/run_report.py.

wrote eval\results\20261223-044117-ppo-v22-200m\run_report.md
