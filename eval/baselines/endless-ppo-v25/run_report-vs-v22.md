# Full-run report

## Before

- runs: `20261223-044117-ppo-v22-200m`; fighter ppo-v22-200m-no-abilities
- 53 runs: death 51, stuck 2; mean furthest stage 3.13; reached stage 4: 19/53 (95% CI 24% to 49%)
- 660 hits, 757 half hearts

## After

- runs: `20261223-131818-ppo-v25-1200m`; fighter ppo-v25-1200m-no-abilities
- 75 runs: death 72, stuck 3; mean furthest stage 3.48; reached stage 4: 34/75 (95% CI 35% to 57%)
- 982 hits, 1130 half hearts

## Progress

- mean furthest stage: 3.13 vs. 3.48 (permutation p = 0.256)
- reached stage 4: 19/53 vs. 34/75 (Fisher p = 0.363)
- reached stage 6: 5/53 vs. 11/75 (Fisher p = 0.429)

## Health budget

53 runs against 75, different seeds.

| whose | line | before | after | difference (95% interval) | p |
|---|---|---|---|---|---|
| fighter | half hearts lost per normal fight, fixed stage mix | 0.44 | 0.35 | -0.09 (-0.16 to -0.02) | 0.012 |
| fighter | half hearts lost per boss fight | 1.55 | 1.59 | +0.04 (-0.31 to +0.40) | 0.825 |
| controller | half hearts lost outside fights, per 10 rooms | 0.29 | 0.25 | -0.04 (-0.15 to +0.06) | 0.402 |
| planner | half hearts gained per floor | 2.68 | 2.63 | -0.05 (-0.74 to +0.64) | 0.904 |
| all | stage reached | 3.13 | 3.48 | +0.35 (-0.22 to +0.88) | 0.262 |
| all | rooms per run | 47.2 | 53.5 | +6.3 (-6.4 to +18.0) | 0.341 |
| controller | stuck runs, per 100 | 4 | 4 | +0 (-7 to +7) | 1.000 |
| fighter | % of fight steps within 1.5 tiles, entered at 3 half hearts or less | 10.8 | 10.2 | -0.5 (-3.8 to +2.8) | 0.769 |
| fighter | ... entered at 7 or more | 15.4 | 15.5 | +0.1 (-2.7 to +2.9) | 0.934 |

## Numbers to judge tasks by

| task | measure | before | after | counts before | counts after | p |
|---|---|---|---|---|---|---|
| C1 | Deaths in plate rooms, per 100 runs | 0.00 | 1.33 | 0 / 53 | 1 / 75 | 1.000 |
| C2 | Hits from on/off spikes, per 100 rooms | 0.12 | 0.07 | 3 / 2503 | 3 / 4013 | 0.473 |
| C3 | Hits in cleared rooms, per 100 rooms | 1.52 | 1.30 | 38 / 2503 | 52 / 4013 | 0.546 |
| C4 | Rooms spent pushing at a sticky nickel, per 100 rooms | 0.00 | 0.00 | 0 / 2503 | 0 / 4013 | 1.000 |
| C5 | Hits per 1,000 `approach` steps | 3.55 | 1.21 | 30 / 8460 | 15 / 12397 | 0.030 |
| C5 | Hits per 1,000 `stuck` steps | 1.99 | 5.04 | 3 / 1507 | 7 / 1388 | 0.407 |
| C5, C8 | Runs that ended stuck | 4% | 4% | 2 / 53 | 3 / 75 | 1.000 |
| C9 | Hits from plain spikes in cleared rooms, per 100 rooms | 0.20 | 0.25 | 5 / 2503 | 10 / 4013 | 0.717 |
|  | Share of damage in the controller's areas | 13% | 11% | 102 / 757 | 125 / 1130 | 0.286 |
| T1 | Hits from explosions, per 100 rooms | 3.28 | 3.11 | 82 / 2503 | 125 / 4013 | 0.778 |
| T1 | Hits from lasers, per 100 rooms | 1.28 | 1.59 | 32 / 2503 | 64 / 4013 | 0.513 |
| T2 | Damage per normal fight | 0.45 | 0.40 | 478 / 1059 | 704 / 1757 | 0.189 |
| T3 | Damage per boss fight | 1.55 | 1.59 | 216 / 139 | 344 / 216 | 0.826 |
| T3 | Boss fights won | 81% | 86% | 113 / 139 | 186 / 216 | 0.194 |
| S5 | Boss fights entered with 3 half hearts or less | 20% | 12% | 28 / 139 | 25 / 216 | 0.055 |
| S3-S6 | Health on reaching a new floor | 6.99 | 6.83 | 776 / 111 | 1264 / 185 | 0.749 |

Later floors are harder, so a group that gets further can look worse per room or per fight: check "By stage". p-values are per row, with no correction for the number of rows.

# Before, in detail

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

# After, in detail

## By stage

| stage | runs that got there | died there | stuck there | health on arrival | normal fights | damage per fight |
|---|---|---|---|---|---|---|
| 1 | 75 | 12 | 0 | 6.0 | 357 | 0.19 |
| 2 | 63 | 9 | 1 | 5.7 | 360 | 0.20 |
| 3 | 53 | 18 | 1 | 6.7 | 415 | 0.44 |
| 4 | 34 | 13 | 1 | 7.0 | 301 | 0.44 |
| 5 | 20 | 9 | 0 | 9.2 | 170 | 0.68 |
| 6 | 11 | 6 | 0 | 7.6 | 97 | 0.67 |
| 7 | 5 | 5 | 0 | 9.4 | 57 | 1.25 |

## Where the damage came from

The first four rows are the scripted controller's: 125 of 1130 half hearts (11%) and the last hit in 7 of 72 deaths.

| area | hits | damage | share | last hit of a run | hits per 1,000 steps | main sources |
|---|---|---|---|---|---|---|
| Plate room, only unhurtable enemies | 12 | 17 | 2% | 1 | 9.3 | constant_stone_shooter/0 3, grid/14 2, stonehead/0 2, poky/0 2, fireplace/1 2 |
| Room already clear | 52 | 75 | 7% | 1 | 0.3 | grid/8 10, poky/1 9, grid/14 6, grid/0 5, eternalfly/0 3 |
| `approach` / `stuck` / `blocked` modes | 21 | 28 | 2% | 5 | 2.1 | host/0 2, effect/24 2, grid/8 2, larryjr/0 2, horf/0 2 |
| Walking to a plate (`puzzle`) | 3 | 5 | 0% | 0 | 1.8 | grid/0 3 |
| Boss rooms | 302 | 336 | 30% | 27 | 2.2 | dingle/0 33, effect/22 18, the_haunt/0 15, widow/0 15, bumbino/0 14 |
| Normal rooms | 592 | 669 | 59% | 38 | 1.9 | one_tooth/0 28, squirt/0 27, gurgle/0 26, swarm_spider/0 25, needle/0 23 |
| – contact | 318 | 367 | 32% | 17 | 1.0 | squirt/0 27, one_tooth/0 27, swarm_spider/0 25, needle/0 23, spider/0 19 |
| – shot | 124 | 142 | 13% | 10 | 0.4 | bony/0 16, maw/0 15, horf/0 10, fat_bat/0 7, round_worm/0 6 |
| – explosion | 91 | 95 | 8% | 6 | 0.3 | gurgle/0 22, projectile/0 17, boomfly/0 15, roundy/0 8, walkingboil/1 4 |
| – laser | 36 | 42 | 4% | 2 | 0.1 | vis/0 18, rage_creep/0 8, eye/0 5, vis/1 3, gluttony/0 1 |
| – creep | 23 | 23 | 2% | 3 | 0.1 | effect/22 15, effect/23 8 |

## By controller mode

| mode | steps | hits | damage | hits per 1,000 steps | last hit of a run | causes |
|---|---|---|---|---|---|---|
| `combat` | 431295 | 854 | 958 | 2.0 | 60 | contact 485, shot 158, explosion 102 |
| `navigate` | 92360 | 19 | 29 | 0.2 | 1 | explosion 6, contact 4, spikes 4 |
| `cleanup` | 39195 | 26 | 36 | 0.7 | 0 | contact 12, spikes 9, shot 2 |
| `wait` | 22517 | 41 | 48 | 1.8 | 4 | shot 16, contact 15, explosion 8 |
| `approach` | 12397 | 15 | 19 | 1.2 | 2 | shot 6, contact 5, spikes 2 |
| `idle` | 10028 | 2 | 2 | 0.2 | 1 | explosion 1, shot 1 |
| `puzzle` | 2887 | 11 | 15 | 3.8 | 1 | shot 6, explosion 3, contact 2 |
| `stuck` | 1388 | 7 | 11 | 5.0 | 3 | explosion 3, creep 2, contact 1 |
| `blocked` | 769 | 7 | 12 | 9.1 | 0 | other 5, shot 1, explosion 1 |

## Plate rooms with only unhurtable enemies left

23 rooms; 1 ended the run.

| run | room | steps like that | hits | damage | health on entry | ended | alive at the end |
|---|---|---|---|---|---|---|---|
| 29 | normal room, stage 7 | 111 | 3 | 4 | 4 | death | stonehead/0 |
| 1 | normal room, stage 7 | 91 | 3 | 6 | 10 | cleared | stonehead/0, stonehead/1 |
| 26 | normal room, stage 7 | 86 | 0 | 0 | 6 | cleared | - |
| 3 | normal room, stage 5 | 80 | 2 | 2 | 9 | cleared | poky/0 |
| 32 | normal room, stage 3 | 78 | 0 | 0 | 8 | cleared | constant_stone_shooter/0 |
| 38 | normal room, stage 3 | 76 | 1 | 1 | 5 | cleared | constant_stone_shooter/0 |
| 8 | normal room, stage 3 | 70 | 1 | 1 | 6 | cleared | constant_stone_shooter/0 |
| 30 | normal room, stage 3 | 68 | 1 | 1 | 6 | cleared | constant_stone_shooter/0 |
| 4 | normal room, stage 3 | 65 | 1 | 1 | 8 | cleared | constant_stone_shooter/0 |
| 58 | normal room, stage 3 | 64 | 0 | 0 | 1 | cleared | constant_stone_shooter/0 |
| 48 | normal room, stage 7 | 59 | 0 | 0 | 10 | cleared | stonehead/0 |
| 8 | normal room, stage 3 | 57 | 0 | 0 | 7 | cleared | constant_stone_shooter/0 |
| 48 | normal room, stage 7 | 56 | 1 | 2 | 12 | cleared | wall_hugger/0 |
| 26 | normal room, stage 7 | 55 | 0 | 0 | 6 | cleared | stonehead/0 |
| 14 | normal room, stage 3 | 37 | 0 | 0 | 5 | cleared | gaping_maw/0 |
| 25 | normal room, stage 3 | 37 | 0 | 0 | 7 | cleared | gaping_maw/0 |
| 66 | normal room, stage 3 | 37 | 0 | 0 | 4 | cleared | gaping_maw/0 |
| 26 | normal room, stage 5 | 34 | 0 | 0 | 16 | cleared | constant_stone_shooter/10, eternalfly/0 |
| 14 | normal room, stage 5 | 31 | 0 | 0 | 10 | cleared | poky/1 |
| 58 | normal room, stage 3 | 25 | 0 | 0 | 2 | cleared | constant_stone_shooter/0 |
| 31 | normal room, stage 3 | 24 | 0 | 0 | 4 | cleared | constant_stone_shooter/0 |
| 24 | normal room, stage 5 | 23 | 0 | 0 | 10 | cleared | constant_stone_shooter/10 |
| 48 | normal room, stage 7 | 20 | 0 | 0 | 10 | cleared | wall_hugger/0 |

## Cleared rooms

52 hits, 0.69 per run. Most common:

| cause (source) | hits | damage | mode |
|---|---|---|---|
| spikes (grid/8) | 10 | 20 | cleanup 8, navigate 2 |
| contact (poky/1) | 9 | 9 | cleanup 8, navigate 1 |
| other (grid/14) | 6 | 8 | cleanup 2, navigate 2, blocked 2 |
| explosion (grid/0) | 5 | 10 | stuck 2, navigate 2, cleanup 1 |
| contact (eternalfly/0) | 3 | 3 | cleanup 3 |
| contact (wall_hugger/0) | 3 | 3 | navigate 3 |
| spikes (grid/9) | 3 | 6 | navigate 2, cleanup 1 |
| shot (baby_plum/?) | 2 | 2 | cleanup 2 |
| explosion (bomb/4) | 2 | 4 | navigate 2 |
| shot (bony/?) | 1 | 1 | navigate 1 |
| contact (pickup/58) | 1 | 1 | cleanup 1 |
| shot (psy_horf/0) | 1 | 1 | combat 1 |

## Bosses

216 fights, 186 won.
- entered with 3 half hearts or less: 15/25 won (60%)
- entered with more: 171/191 won (90%)

| boss | won | damage per fight | hits by cause |
|---|---|---|---|
| duke/0 | 15/15 | 0.0 | - |
| baby_plum/0 | 13/13 | 0.5 | contact 4, shot 2 |
| monstro/0 | 13/13 | 0.8 | contact 9, shot 2 |
| dingle/0 | 9/11 | 3.0 | contact 26, shot 7 |
| little_horn/0 | 10/10 | 0.4 | contact 2, explosion 1 |
| rag_man/0 | 10/10 | 1.1 | contact 11 |
| stain/0 | 9/9 | 0.9 | creep 4, contact 3, explosion 1 |
| widow/0 | 6/9 | 1.7 | contact 15 |
| gurgling/1 | 8/8 | 0.4 | contact 3 |
| gemini/0 | 7/7 | 0.1 | shot 1 |
| mom/0 | 5/7 | 1.9 | contact 8 |
| gemini/2 | 3/6 | 3.3 | contact 11, creep 7, laser 2 |
| larryjr/0 | 6/6 | 0.3 | contact 2 |
| mega_maw/0 | 6/6 | 2.2 | shot 11 |
| pin/0 | 6/6 | 1.0 | explosion 3, contact 3 |
| big_horn/0 | 3/5 | 2.8 | contact 10, explosion 3 |
| bumbino/0 | 2/5 | 4.6 | contact 11, shot 3, explosion 2 |
| pestilence/0 | 4/5 | 0.6 | explosion 2, creep 1 |
| rag_mega/0 | 4/5 | 2.0 | contact 9, shot 1 |
| the_haunt/0 | 3/5 | 4.2 | contact 6, laser 6, shot 3 |
| chub/0 | 4/4 | 0.0 | - |
| gemini/1 | 4/4 | 1.5 | contact 4, shot 1 |
| gurdy/0 | 3/4 | 1.5 | shot 6 |
| gurdy_jr/0 | 3/4 | 2.8 | contact 11 |
| peep/0 | 3/4 | 2.5 | creep 8, shot 2 |
| brownie/0 | 3/3 | 1.0 | contact 3 |
| dingle/1 | 1/3 | 4.0 | contact 9, shot 3 |
| famine/0 | 2/3 | 2.7 | contact 3, shot 2 |
| fistula_big/0 | 3/3 | 0.0 | - |
| monstro2/0 | 2/3 | 5.7 | contact 6, laser 6, explosion 3, shot 2 |
| pin/2 | 0/3 | 3.7 | laser 10, explosion 1 |
| dark_one/0 | 2/2 | 2.5 | contact 5 |
| mega_fatty/0 | 2/2 | 3.0 | shot 3, contact 1 |
| peep/1 | 2/2 | 4.5 | creep 6, laser 2, shot 1 |
| war/0 | 2/2 | 7.0 | contact 6, explosion 1 |
| chub/1 | 1/1 | 0.0 | - |
| chub/2 | 1/1 | 0.0 | - |
| forsaken/0 | 1/1 | 1.0 | explosion 1 |
| horseman_head/0 | 1/1 | 2.0 | explosion 1, creep 1 |
| larryjr/1 | 1/1 | 1.0 | contact 1 |
| loki/0 | 1/1 | 1.0 | explosion 1 |
| polycephalus/0 | 1/1 | 0.0 | - |
| polycephalus/1 | 0/1 | 2.0 | shot 1, other 1 |
| reap_creep/0 | 1/1 | 2.0 | laser 2 |

## Stuck runs

| run | seed | outcome | last room | steps in it | modes | alive at the end |
|---|---|---|---|---|---|---|
| 5 | FBSZ V8MY | stuck | normal room, stage 3 (clear) | 3599 | idle 3502, combat 71, cleanup 20 | - |
| 19 | YXCS 8MV4 | stuck | normal room, stage 4 (clear) | 3599 | idle 3496, cleanup 68, navigate 35 | - |
| 42 | 30QQ 6HWF | stuck | normal room, stage 2 (clear) | 3599 | idle 2879, combat 390, approach 210 | full_fly/0, round_worm/0 |

Run numbers count from 0, in results.jsonl order. Areas are defined in eval/run_report.py.
