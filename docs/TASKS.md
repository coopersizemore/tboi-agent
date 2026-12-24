# Task list

What to try next, and why. Shared by the user and every Claude session, so nothing gets lost between them.
Goal: finish Isaac runs. The number that matters is **how far `eval/suites/endless.toml` runs get**; the room suites are a regression check.

Sources (`reports/` and `research_notes/` are local only, not in git): `reports/Endless eval - why 100 runs died.md` (**E**), `reports/Isaac agent combat and strategy roadmap.md` (**R**), `reports/Agent strategy - options and recommendation.md` (**P**, the agreed strategy plan; its own S0-S6 are different numbers), `docs/spikes.md`, `eval/ledger.md`.

## How to use this

- **Starting a task:** set its status to `doing` and fill in *Who* (session topic and date) before touching code. If it's already `doing`, ask the user first.
- **Finishing:** put the result in *Notes*, set the status, and move finished rows to "Done". Details go in SPEC or `docs/spikes.md`; keep one or two lines here.
- **New idea:** add a row with its evidence and how it would be judged. IDs are never reused.
- **Status:** `todo` · `doing` · `built` (coded and tested offline, not yet confirmed in the real game) · `measuring` · `done` · `dropped` (say why).

Last full review: 2026-12-22.

## Where things stand

- Endless, v22 (100 runs, before the fixes below): 15 reached stage 4, 2 reached stage 6, none got past it. 88 died, 12 got stuck.
- 23% of the damage and the last hit in 28 of 88 deaths came from the scripted controller, not the fighter.
- More training on nearly the same sim has stopped paying: v24 (1.2B more steps) had about 16% fewer sim hits than v22 but tied it in the real game (148 vs 147 of 177 rooms).
- Survival model (E; trust the order, not the odds), each line added to the ones above:

  | | Reach stage 4 | Clear stage 6 |
  |---|---|---|
  | Before the fixes | 17% | 0.5% |
  | + all controller fixes (C1-C5) | 32% | 4% |
  | + exploding enemies (T1) | 42% | 9% |
  | + 2 half hearts per floor (S1-S5) | 66% | 28% |
  | + boss damage -30% (T3) | 78% | 40% |

## Running now

| ID | What | Status | Who | Notes |
|---|---|---|---|---|
| M1 | Endless eval of v24 (`eval/results/20261222-175406-ppo-v24-1200m`) | done | v25 session, 12-22 | Stopped at 28 of 100 runs to free the game for v25. Mean stage 3.29 vs v22's 2.50 (p = 0.004; 0.01 without v22's 12 stuck runs); reached stage 4+: 12 of 28 vs 15 of 100; furthest stage 7; none stuck. Hits per room 0.28 vs 0.295. Not a clean policy comparison: code at `0879b4b` also has the Labyrinth boss-room fix, the blocklist and the exploder table, which v22's run lacked. It is the "before" for C1-C5. |
| T1 | v25: v24 + sim v1.14 (exploders, aligned beams, wall creeps, pit lakes), 1.2B steps | done | v25 session, 12-22 | Trained (`runs/ppo-v25-1200m/best.npz`). Sim v1.14, 1,024 rooms: v25 79.3% clear / 1.24 hits, v24 76.7% / 1.41, v22 73.7% / 1.55. Rooms-wide, 3 runs: 151/180, bosses 20/36, 1.53 hits (v22 147 / 17 / 1.59; paired p = 0.54 clears, 0.59 hits): not clearly better, but the default since 12-23 (user). Lasers 60 → 54 hits, explosions 16 → 15. Endless, 75 runs against C6's 53 of v22, same code: mean stage 3.48 vs 3.13 (p = 0.26), stage 4+ in 34 of 75 vs 19 of 53, half hearts per normal fight 0.35 vs 0.44 (p = 0.012, one of nine lines). Not clearly further, not worse: stays the default (`eval/baselines/endless-ppo-v25/`). |

## 1. Controller fixes (no training)

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| C1 | Go to the plate before fighting unhurtable enemies | 8 deaths, 51 damage | Deaths in plate rooms | built (`5c7d1ae`) | |
| C2 | Timed crossings of retracting spikes | 7 hits, 2 deaths; 16 rooms blocked | On/off spike hits | built (`5c7d1ae`) | |
| C3 | Dodge in cleared rooms and on the way to plates (`agent/dodge.py`) | 87 hits, 114 damage, 9 deaths in cleared rooms | Hits in cleared rooms per run | built | dodge session, 12-22 |
| C4 | Skip sticky nickels | About 30 s each in 7 rooms | None pushed at | built | dodge session, 12-22 |
| C5 | `approach` shoots from a firing spot at a distance (`agent/firing.py`) and dodges; so does `stuck`. Also starts after 15 s of hurting nothing, and never goes for what can't be hurt. Offline, in 15 logged Horf and Blind Creep rooms: 26 → 45 of 45 cleared, 2.27 → 0.67 hits per fight (v22); v25 34 → 44, 1.80 → 0.38 | 59 damage, 10 deaths; 17.7 hits per 1,000 steps vs 2.1 in combat | Hits per 1,000 `approach`/`stuck` steps, and that rooms still finish | built | approach session, 12-22 |
| C6 | Endless eval of C1-C5 and C9 together | 15% → 30% reaching stage 4 is detectable with 100 runs (about 72% power); 15% → 22% isn't (25%) | Stage reached, plus each fix's own count | done: v22, 53 seeds on `4239959` (`eval/baselines/endless-ppo-v22/`). Mean stage 2.50 → 3.13 (p = 0.007), stage 4 reached 15% → 36% (p = 0.004), stuck 12% → 4%. Per fix: C1 plate-room deaths 8 → 0 per 100 runs (p = 0.05); C3 cleared-room hits 2.6 → 1.5 per 100 rooms (p = 0.01); C4 none pushed at (p = 0.03); C5 `approach` hits 17.7 → 3.6 per 1,000 steps (p < 0.001); C2 and C9 too rare to tell. The controller's share of damage 23% → 13%. Fighting itself unchanged: 0.46 → 0.45 damage per normal fight, 1.49 → 1.55 per boss fight. "Before" also lacked D2 and D3 | v25 session, 12-23 |
| C7 | Rerun the scripted baselines | `m2-scripted` and `rooms-scripted` predate C1-C4 and C9 | 3 runs each | done: basement 11/30 → 18/30 (p = 0.12), rooms 140 → 145 of 147 (p = 0.25), rooms-wide 142 → 149 of 177 without Mother (p = 0.23), 0/3 against Mother. New baselines: `eval/baselines/{m2,rooms,rooms-wide}-scripted-v2/` | v25 session, 12-23 |
| C8 | Rooms where spawners outpace the bot: Baby Long Legs (runs 5, 50), Rag Man (run 25) | 3 of 12 stuck runs | Stuck runs | no stuck run in the 128 newest: Baby Long Legs 22 rooms, 1 death; Crazy Long Legs 39, 1; Rag Man 16, 1 (two of the three entered with half a heart). Suggest closing | v25 session, 12-24 |
| C9 | Cross spikes only for an item of quality 2+, with 3+ hearts, red + soul (user's rule, 12-22; `[spikes]` in `items.toml`) | 7 of the 8 plain-spike hits in cleared rooms were such crossings, allowed for any item above 2 hearts | Spike hits in cleared rooms, and quality of what they bought | built | dodge session, 12-22 |
| C10 | Tell red poop from normal poop | 3 hits in cleared rooms; the mod doesn't send the grid variant | Red poop hits | todo, with the next mod change. Until then he keeps off all poop outside fights (`56c9f10`); 7 more hits 12-24 |  |
| C12 | Bomb a way through when rocks block the only path to unexplored rooms or the boss | v25's first stuck run (FBSZ V8MY, stage 3): 3 bombs in hand, a rock wall across the room, the door given up after one step, then idle until the time limit (`docs/spikes.md`) | Stuck runs; doors given up while holding bombs | built, 12-23: S4 did not open that wall (it flipped between two plans, and missed the chain of barrels); fixed. v25's other two stuck runs were doors failed by a timer that ran on after he left the doorway; fixed too (`docs/spikes.md`). Left: see it in the game (H3) | v25 session, 12-23 |
| C13 | Standing next to plain spikes to open a chest, he was pushed onto them | Game 2, stage 6, room 25: 1 heart, in `cleanup` (12-24) | Hits from plain spikes in cleared rooms | done (`696d917`): the dodger treats plain spikes as walls. Offline, 1,864 walks in 547 logged rooms: accidental spike hits 33 → 0, with random pushes 185 → 73. Also covers the stage 5 accident of 12-24 (035943 f26120), checked on the log. Not yet played | v25 session, 12-24 |
| C14 | TNT and rows of barrels or poops: he shot TNT from too close and wedged himself between touching ones | Logged rooms, offline | Hits in TNT and plate rooms, stuck steps | done (`b642719`): shoots TNT from a safe place, counts chains, no diagonal between touching ones. Offline hits 78 → 38, stuck steps 7,285 → 1,666. Not yet played | v25 session, 12-24 |
| C15 | Slides (Poky, variant 1) lunge at him in cleared rooms | 9 hits in v25's cleared rooms | Hits in cleared rooms | todo: needs a design. 202 logged lunges show no clean trigger: mostly they don't lunge even when he is in line. 3 more hits 12-24 in one plate room (type 44) |  |
| C16 | After the last boss: walk into the big chest when nothing leads on (it always has sub 0, which reads as opened) | First win ever, 12-24, seed F3SL 87FM with the strategy layer: Satan dead, then in and out of the room for 6 min | Runs that go on after a win | done (`547bd1d`, `531c64b`): in evals a won run ends as `success` after 5 s at the chest, untouched, since the ending's prompts stop the game; `agent.run` walks into it. Not yet seen in the game | v25 session, 12-24 |
| C17 | Stone shooters (type 202) fire on in cleared rooms | First win, session 20261224-035943: 5 half hearts in 5 crossings on stage 3, about 990 steps stuck or blocked over 4 crossings on stage 6, aiming at a fire | Hits and stuck steps in cleared rooms | done (`9bda944`, `56c9f10`). Stuck part: a fire at a bend, he now shoots it from a place 2-4 tiles off or walks round it; the fires of the stage 6 room are blue and can't be shot out, there he walks round (offline 45 s, 1 hit instead of 11). Crossings: shots of stone shooters are foreseen from their animation after two alike; offline 22 → 4 hits in 304 walks (11 if nothing was learned before). Applies without the strategy layer too. Not yet played | v25 session, 12-24 |
| C18 | Walks onto a priced pedestal during a fight and buys it | Once, 20261224-045223 run 2 (f2478): a heart container, and D6 swapped for The Nail | Deals taken in rooms not clear | done (`9bda944`): priced items are walls while he fights; changes 1 of 130 logged fight steps, the one before the purchase. Not yet played | v25 session, 12-24 |
| C19 | Grudges (type 877) run along their row once he is within 25 units of its line | A teleporter maze on stage 5 ends in the same death in all 3 room sessions of 12-24: 4 full hearts in `puzzle` mode, two from Grudges, two from spikes | Grudge hits in `puzzle` mode | todo. Needs a model of the lunge, and a decision: skip a plate that costs hearts, or take the hits? | |
| C20 | With two boss rooms on a floor (Curse of the Labyrinth), go back to the one with the way down | 12-24, seed F3SL 87FM, stage 7: he left the second boss room for hearts, then walked between the first one and the room next to it until stopped | Loops | done (`7322a72`): boss rooms he waited in for nothing no longer count as the way down; the endless eval ends a run as `stuck` after 60 room changes among 4 rooms or fewer. Then a floor simulator (`tests/floor_sim.py`) found five more dead ends, fixed (`70b9171`): 56 of 600 made-up floors stuck → 0. Two of those also apply without the strategy layer, only where he would have stood still. Not yet played | v25 session, 12-24 |
| C21 | Brushes spiked rocks (grid type 25) when he places a bomb beside them | 20261224-051906 f65065 and f65188: 4 half hearts in one secret room | Damage in `bomb` mode | done (`56c9f10`, `b77f2c1`): the dodger and the choice of bombing spot keep off spiked rocks (they hurt outside bombing too, 4 hits logged); offline 137 → 0 of 300 walks touch one. Bridges made of a spiked rock count as spikes (a full heart per crossing, 3 of 3). Also: keeps off all poop, since red poop can't be told apart (6 hits on 12-24; offline 34 → 3 of 258 walks); troll bombs go off from age 44 on; super troll bombs follow him; blue and purple fires can't be shot out and count as walls. Results before and after differ in the controller. Not yet played | v25 session, 12-24 |
| C22 | Super troll bombs still catch him, mostly in corners: he plans only 24 updates ahead | Offline 34 of 200 chases (61 before `56c9f10`); 14 full-heart hits in about 130 runs | Super troll bomb hits | todo | |
| C23 | Long `approach` stretches against Hosts | v26, 20261224-061631-p8125, stage 3, room 147: 870 steps | `approach` steps per fight | doing | v25 session, 12-24 |
| C24 | Crash in the timed-spikes route search: a waiting time overwrote the grid's width, and a route ran through an open door off the grid | 12-24 07:37, v26's endless run 5 on stage 5 (20261224-061631-p8125); the queue started the job again and replayed the seed | Crashes | done: replaying the log crashes the old code, not the new. In `a4e6174` and every version since `37a6fc5`, so the jobs of that night can hit it again | v25 session, 12-24 |

## 2. Strategy: health and resources (no training)

The biggest lever after the controller fixes. The bot can't press the bomb, active-item or card button today.
The design is P and SPEC §10; the order of work is the M7 table in SPEC §16.

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| S1 | Mod `press` command for bomb, active and card/pill (R) | Blocks S2-S4. [VERIFY] a 2-update press works in the game | In-game spike | done: all three buttons work in the game (12-24; 5 of 5 card or pill presses emptied the slot) | abilities session, 12-22. Mod 0.4.0, `act.press` |
| S2 | Rules for actives, cards and pills, starting with the D6 | Active fully charged at the end of 99% of floors, D6 still held on 69%, card or pill held on 48% | Uses per floor; stage reached | todo, after S1 | |
| S3 | Bomb tinted rocks for soul hearts | 2 / 3.9 / 6.3 bombs unused after stages 1 / 2 / 3 | Soul hearts per floor | todo, after S1 | |
| S4 | Bomb a way out when the only route is blocked | Run 67, holding 16 bombs | Stuck runs | todo, after S1 | |
| S5 | Go back for hearts before the boss at 3 half hearts or less | Boss wins 63% at 3 or less, 89% above. But hearts left behind are only about 0.4 per floor | Health on boss entry | todo | |
| S6 | Shops: buy hearts | Weak: only 1.7 / 4.2 coins after stages 1 / 2; 3+ coins and a known shop on 39% of floors | Health per floor | built; first shop heart and devil deals in the game 12-24. Paying with spikes (price -10) no longer counts as a hit, in any room; container prices make no damage event | abilities session, 12-23. Parts 1-3; 4 not built |
| S7 | `FloorDB`: remember pickups, shops and machines in rooms already left (R) | Needed for S5, S6 and secret rooms | – | todo | |
| S9 | Secret rooms, found the way a player would (D4): score empty map cells by their known neighbors, check the wall is reachable, bomb it. Rules in `research_notes/Isaac agent combat and strategy roadmap/isaac_high_level_mechanics.md` Q1 | Many unused bombs | Found / existing | todo, after S1, S7 | |
| S10 | Decision log and the option/planner interface, with today's rules as the first chooser (P) | Everything below plugs into it | Same choices as today in replayed logs | todo, first with S1 | |
| S11 | Written item table: take, skip, reroll, swap (P) | D6 never used; 40 of 100 runs swapped it away, often for a quality-0 item | D6 kept, average quality of items taken | todo, after S10; the D6 part needs S1 | |
| S12 | Run simulator to tune the planner's weights (P) | A basic version matched real survival, but no script for it was found | Tuned weights beat hand-set ones in the real game | todo, after S3-S6 | |
| S13 | Hide what a player couldn't see under Curse of the Blind: the pedestal's real item id is in the logs [VERIFY] | Same principle as D4; matters once S11 picks by item | – | todo, with S11 | |
| S19 | What seeing the whole floor costs him: `eval.full_clear`, also in the full-run report (user, 12-24) | 6 floors of game 2: net -1.3 half hearts per floor, no deaths. From stage 7 on he looked for a treasure room that isn't there: 3 runs of 3 died, fixed (`docs/spikes.md`) | Health on entering the boss room, items, stage reached, with `explore_from` at 6 against 99 | report built, 12-24. Next: full runs with the strategy layer to feed it | v25 session, 12-24 |
| S20 | Card or pill swapped by walking over another one | 45 times in all play logs | Swaps for something worse | todo, a decision: never swap, or say which to keep | |
| S21 | Coins stay unused | 45 at one death and 67 on stage 6 of another run (game 2, 12-24), nothing in the shops was worth buying to him | Coins left at the end of a run; stage reached | todo, a decision on the values in `shop.toml`, after the `strategy` runs | |
| S22 | A price paid with spikes (-10) can hurt twice before the item comes; it is valued as one soul heart | Seen once, in human play | Health paid against the price expected | todo, see it once more first | |
| S23 | General loop breaker: count an errand trip as used when he gives it up on the way, not only on arrival | Proposal after `tests/floor_sim.py` (`docs/spikes.md`). The catch: a trip interrupted for a good reason counts too | Floors stuck in the simulator, stuck runs | todo, a decision | |
| S24 | Curse rooms: do they pay? | 13 logged strategy runs (12-24). Stages 1-6: 31 visits, 51 half hearts at the doors for 16 of soul, 1 container, 1 item, 21 coins, 7 keys, 3 bombs; 15 brought nothing. Stage 7 on: 6 visits, 22 half hearts for 2 of soul, 9 coins, 3 keys, 1 bomb | Health lost at curse doors, stage reached | todo, a decision: skip them from stage 7 on (recommended) | |

## 3. Training and the sim

One bet at a time, each judged on endless as well as rooms.

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| T2 | Room sequences: health carries over 3-8 rooms, death ends the episode, higher gamma, time limit near the real 120 s (R) | The sim rewards hurry: 13.4% of fight steps within 1 tile of an enemy, against 8.4% for the user | Endless stage reached; hits per room | done: no gain. `ppo-seq1-600m` clears fewer sim rooms than v25 (80.0% vs 84.7% of single rooms, 3.46 vs 3.60 of 8 in a row) with the same hits, and stalls more. Stopped at rung 0, no game time. SPEC §16 v1.15 | v25 session, 12-23 |
| T3 | Boss signature moves: jump landing, long slide, dash, burrowed travel | 5 bosses (Dingle, Pin, Widow, Monstro, Famine) cause 72% of boss contact hits | Contact hits per fight with those bosses | todo | |
| T4 | Keep-away shaping, or a hit budget (PID-Lagrangian) instead of a fixed penalty (R) | v23's fixed -2 didn't work | Close-range time, contact hits | todo, with or after T2 | |
| T5 | Takeover data on `rooms-focus-train`, then a fine-tune | Bosses, lasers, creeps, exploders | Rooms-wide | todo (needs the user to play) | |
| T6 | Schema bump, all at once: pending beams, time in current state, damaging vs slowing creep, spike timing, `explosive_tears` (R, E) | Hazard rows have no upgrade path, so each bump costs a retrain | – | done (`a0f83ae`, schema v8). Appended features no longer cost a retrain: v13, v22 and v25 load and act as before. Left out: a truer creep radius (creep is 1.3% of hits) | v25 session, 12-23 |
| T7 | Fit sim timings and speeds to the logs (SimOpt), with replay rooms as a sim test (R) | Sim gains stopped carrying over | Sim ranking matches real ranking | todo, a decision: sim v1.18. Measured from rollouts 12-24 (`eval.sim_fights`, `docs/spikes.md`): lasers cause 37% of the sim's hits against 7% in endless runs and 20% in rooms-wide; toughest boss 14 tears against 58; boss dashes and short warnings too rare. Ranges proposed, with `max_steps` 1800; tried on v25 without training, boss rooms then come out harder than real (4.3 hits a fight against 1.4-2.8) | v25 session, 12-24 |
| T8 | Curriculum over sim settings (PLR/ACCEL) (R) | Research only | Sim test set, then rooms-wide | todo, after T7 | |
| T9 | Vis reflex: step off the line when the charge starts (R) | Still in line for 43% of 81 beams | Vis hits | built (`a0f83ae`, `agent/beams.py`, opt-in with `--beams`). Replaying 87 logged charges with v22: a beam touches him in 31 without it, 10 with it. Not yet tried in the game. Policies trained on schema v8 see the line themselves | v25 session, 12-23 |
| T10 | Large rooms with passive enemies (r029) | SPEC §16 M5 "Deferred, revisit"; partly covered by sim v1.4 | r029 time | done, nothing left to build: v14 and v15 clear r029 in 22-33 s with no hits (v12 55-120 s). Fixed by sim v1.4 | v25 session, 12-23 |
| T12 | Homing beams (Vis Versa): show the policy the bent beam, and add bending beams to the sim | A third of the laser hits in rooms-wide (16-18 of 54-60), all in r009. The mod only sent a straight line; 0.3.7 sends points along it (`pts`) | Hits in r009 | todo, first step done 12-24: `pts` is right. All 82 observations of Vis Versa's beam in v26's room check have it; at the 6 hits he was 14 units from the points (median) but 28 from the straight line the policy sees. Next: encode the bent beam, then add bending beams to the sim | v25 session, 12-24 |
| T13 | Why half of the sim's 8-room runs end on the time limit | In the real game none of v25's 29 failed rooms did. It distorts the sim score and may waste training | Time limits near 0, or a reason why not | done: they were stuck, not slow. Enemies pushed into walls and shooters nobody could hit (fixed, sim v1.16), a 60 s limit in the scorer instead of 120 s (fixed), and standoffs, mostly with Hosts, which the game's controller breaks up (T14). v25 unfinished at 120 s: 10.1% -> 5.8%. SPEC §16 v1.16 | v25 session, 12-23 |
| T14 | Make standoffs cost something in training: he stays off and hurts nothing, mostly near Hosts | Sim: 40% of corridor rooms with Hosts unfinished at 120 s. Game: `approach` had to step in in 6% of v22's fights. Waiting is nearly free (SPEC §16 v1.16) | Sim rooms unfinished at 120 s (v25 5.8%) with no more hits per room; then `approach` use in the game | doing: v26 trained, better in the sim (unfinished 3.5% against v25's 5.7%, 8-room sequences 4.14 rooms against 3.60), no clear difference in the game: room check 1.47 hits per room against 1.53 (p = 0.65), gauntlet 6.69 of 8 rooms against 6.81 (p = 0.71), `approach` in 5.0% of the gauntlet's fights against 5.7% (v22 10.8%). 75 endless runs playing since 12-24 06:16 | v25 session, 12-24 |
| T15 | Exploding enemy shots in the sim (Gurgle, Roundy, some of Pin's and Boils') | About 50 of v25's 926 hits in 75 runs (5%), more than lasers in normal rooms | Explosion hits per 100 rooms | doing: the mechanic only, off by default | v25 session, 12-24 |
| T16 | Boss rooms and spawns in the sim: a shot speed of their own for bosses, fewer companions, enemies that split or spawn others in normal rooms | A sim boss room starts with 6 enemies, a real one with 1-2; 23% of the enemies in logged normal fights turn up later, none in the sim (T7, `docs/spikes.md`) | `eval.fights --compare` | todo, needs code; with or after v1.18 | |
| T17 | Tears at a closed Host keep it shut, in the sim too | In the logs a closed Host opened after about 500 updates while tears kept hitting it, after 49-76 with him near and not firing (C23). The sim's Hosts open by distance alone (`env.py`, GUARD_NEAR), so firing at a closed one costs nothing there; may be part of why v26's fewer standoffs don't show in the game | `approach` steps against Hosts | doing: the mechanic only, off by default | v25 session, 12-24 |

## 4. Measuring

| ID | What | Why | Judge by | Status | Who |
|---|---|---|---|---|---|
| E1 | Compare room evals room by room (paired tests) instead of pooled (R) | 177 trials have only about 25-30% power for a 5-point difference | – | done: `eval/paired.py` (`d5cad2e`), used by `eval.aggregate` for room suites |  |
| V1 | Health budget: `eval.run_report` gives half hearts lost per fight by stage and at a fixed stage mix, gained per floor, and closeness by health; compares same-seed runs pairwise. Design: SPEC §14.4 | Hits per room punishes a bot for getting further | Reproduces the prototype's numbers in `docs/spikes.md` | done: `eval.budget`, also in `eval.run_report` and the queue's verdicts. Its fight numbers are lower than the prototype's, which merged runs (`docs/spikes.md`) | v25 session, 12-23 |
| V2 | Gauntlets: 24 fixed runs of 8 real rooms, health carried over | Rooms-wide is saturated and refills his health | Ranks v22 and v25 like endless does | done: 36 of 40 counted on both sides (12-24). v25 clears 6.81 of 8, v22 6.58: -0.22 (-0.53 to +0.08), p = 0.24; half hearts lost per room 1.01 and 1.15; all 8 rooms 44% and 36%. Same order as endless, not clear either. The interval is tighter than planned, but the runs are easier than planned (expected about 4-5 rooms), so there is little room left to improve: see V11. v26 plays it next | v25 session, 12-24 |
| V3 | `run_eval`: play a list of seeds from an earlier result, and several setups per seed in shuffled order | Two endless baselines went stale | `ppo-seq1` on v25's 53 seeds | done: `--seeds-from`, `--arm`, `finish`. First use: `ppo-seq1` on v25's 75 seeds | v25 session, 12-23 |
| V4 | Late starts: runs from stage 4-5 with the items and health of real runs | 19% of v22's runs reach stage 5 | Late-floor numbers from 25 runs | todo. First step done 12-24: `eval.arrivals`, 53 real states at stage 4, items included (`docs/spikes.md`). Next: a way to set his health in the game (probably a mod command), then runs from those states |  |
| V5 | Item trials: the same 20 rooms with and without an item | No way yet to tell whether a charge rule or an item helps | Finds a known strong item | todo, with C11 | |
| V6 | The user plays the 24 gauntlets once | Shows where the bot is far from a person | – | todo, after V2 (needs the user, 1-2 h, can be split): `eval.run_rooms --human --suite eval/suites/gauntlet.toml` |  |
| V7 | Offline review of the planner's choices, then the 2 x 2 test with `ppo-seq1` | One set of runs answers both questions | SPEC §14.4 | todo. The 2 x 2 test was dropped with `ppo-seq1`; the on/off test is the `strategy` protocol, playing since 12-24 (v25). Next: a blind review of about 100 decisions (needs the user) |  |
| V8 | One eval queue that owns the game (`eval/queue.py`), standard protocols (`eval/protocols.toml`) and a dashboard page for both | Every eval so far ran from a throwaway script, with its own run count and stopping point | No more throwaway scripts; verdicts without a session looking at them | built (`eval/evalq.py`): **use it for every eval from now on.** `python -m eval.evalq` or the dashboard's Queue page. Left: see it through its first real jobs | v25 session, 12-23 |
| V9 | Run the game faster than real time: extra `Game():Update()` calls per frame (`agent_speed <n>`) | Game time is the bottleneck: 75 endless runs take about 19 h | Same movement per update and same hits per fight at 1x and 2x | built in mod 0.3.8, off by default. Left: try it when the game is free, 1x against 2x | v25 session, 12-23 |
| V10 | Two games at once: `scripts/launch_game.ps1`, `--game 2`, and a queue that plays a job in each (`docs/two-games.md`; mod 0.3.9) | Game time is the bottleneck; the user got two copies open on 12-23, each at about 0.23 of a core and 540 MB | Same policy on the room suite, one game open against two: fps, clears and hits per room within noise | built. Left: the user fills save slots 2 and 3 (`tools/save_slots.py`), a first connection of game 2 in the real game, then the check | parallel games session, 12-23 |
| V11 | Gauntlet suite: replace Mirror and Mineshaft rooms without enemies | 13 legs in 12 of 40 gauntlets; 2 of 11 variants seen, both empty. An empty leg counts as not cleared, for both sides alike | No `empty` legs | todo, a decision: new rooms make older results incomparable. Also: g12, g22 and g38 never count, since their Mineshaft rooms (`d.10010`, `d.10126`, `d.10130`) fail at setup, and g36 was left once by each side. If the suite is remade, make it harder too (V2: 6.6-6.8 of 8 cleared) |  |

## Parked

- **A local LLM or trained strategy model during play:** only if the gate at the end of M7 (SPEC §16) shows the planner making mistakes a table can't fix (P).
- **Late-boss practice** (It Lives!, Isaac, Satan: 4 wins in 26): hardly any run gets there.
- **More steps on an unchanged sim, or a new network design:** see v24 above; no evidence that the network is the limit.
- **Preferring damage items to lower hits:** R argues for it; E's logs don't show it (0.57 / 0.76 / 0.67 damage per fight at low / middle / high DPS).

## Done

| ID | What | Result |
|---|---|---|
| D1 | v24: v22 + 1.2B steps | Tied v22 in rooms-wide (148 vs 147 of 177); not adopted |
| D2 | Idle in a Labyrinth floor's first boss room | Fixed in `0a8b258` (7 of the 12 stuck runs) |
| D3 | Blocklist Ipecac and Fire Mind; exploders by variant | `35daf9e` |
| D4 | Map knowledge (was S8) | **Fair** (user, 12-22): the bot may not use secret room locations from the mod. It has to work them out as a player would. Hidden data may be logged to score it, never used to decide. |
| E2 | Automatic report for full runs | `python -m eval.run_report <results> [--vs <later>]`, also in the dashboard. Matches every damage bucket of E's hand-made table for v22. For C6: `--vs` against `20261222-014228-ppo-v22-200m`; its counts are per 100 rooms, since longer runs meet more of everything. |
