# Task list

What to try next, and why. Shared by the user and every Claude session, so nothing gets lost between them. **This file holds open work only.**
Goal: finish Isaac runs. The number that matters is **how far `eval/suites/endless.toml` runs get**; the room suites are a regression check.

| File | What it holds | When to read it |
|---|---|---|
| `docs/TASKS.md` | Open tasks, decisions, what is running | Before starting or suggesting work |
| [tasks-done.md](tasks-done.md) | Finished rows with their results, details of finished tasks (S6 buying, S14 special rooms, S16 chests) | To look up an ID that isn't here |
| [task-details.md](task-details.md) | Long versions of open tasks (S15 strong actives, C11 and T11 charge items) | When taking on that task |

Sources (`reports/` and `research_notes/` are local only, not in git): `reports/Endless eval - why 100 runs died.md` (**E**), `reports/Isaac agent combat and strategy roadmap.md` (**R**), `reports/Agent strategy - options and recommendation.md` (**P**, the agreed strategy plan; its own S0-S6 are different numbers), `reports/Overnight report 2026-12-24.md`, `docs/spikes.md`, `eval/ledger.md`.

## How to use this

- **Starting a task:** set its status to `doing` and fill in *Who* (session topic and date) before touching code. If it's already `doing`, ask the user first.
- **Finishing:** put the result in the row and move the row to `tasks-done.md` in the same commit. If only real runs can confirm it, add a line to "Built, to be confirmed". Measurements go in SPEC or `docs/spikes.md`; keep one or two lines in the row.
- **Needs a person** (trying it in the game, a recording, a decision): add an H row under "Needs the user".
- **New idea:** add a row with its evidence and how it would be judged. IDs are never reused: check `tasks-done.md` for the last one too.
- **Long plans** (more than about 5 lines) go in `task-details.md`, with a link in the row.
- **Status:** `todo` · `doing` · `built` (coded and tested offline, not yet confirmed in the real game) · `measuring` · `done` · `dropped` (say why).

**Cleaning up.** Do it when one of these is true, and tell the user:
- this file is over about 40 KB, or 5 finished rows are still in it;
- a new default policy or strategy was adopted, or a big eval finished: "Where things stand" is then out of date;
- the last full review is more than a week old.

How:
1. Commit what is there first, so nothing can get lost.
2. Move finished rows and their details to `tasks-done.md` word for word. Don't shorten results. What is left over from a finished task gets a new row here.
3. Update "Where things stand", "Running now" and "Built, to be confirmed". Drop what has been confirmed.
4. Compare with the old version: every line should be in one of the three files or have been replaced on purpose.
5. Give the user the open decisions, each with a recommendation.

Last full review: 2026-12-24.

## Where things stand

- **Default fighter:** v25. Endless without the strategy layer (75 runs): mean stage 3.48, stage 4 reached in 45%, stage 6 in 15%. v22 on the same code: 3.13, 36%, 9%.
- **The strategy layer looks like the biggest gain so far, not decided yet:** on the same seeds, mean stage 4.9 with it against 3.9 without, 15 runs (12-24 11:54). Two of the 15 reached stage 10; without it v25 never got past stage 7 in 75 runs. First win ever on 12-24 (seed F3SL 87FM, Satan).
- **v26 is level with v25** in the room check and the gauntlet. Endless so far 4.45 against 3.65 on the same seeds, 20 runs.
- **The sim was too easy on bosses and too hard on lasers.** Fitted to the logs in v1.18, on which v27 is training.
- **About 30 fixes from the night of 12-24 have not been played in full runs yet.** Results from before them don't count for later code (`since` in `eval/protocols.toml`), so new baselines are needed.

## Running now

| What | Since | Then |
|---|---|---|
| T18: v27 (`ppo-v27-600m`) training on sim v1.18 | 12-24 11:05, until about 16:30 | Compare in the sim with v25, v26 and v22, then queue its room check and gauntlet |
| T14: v26 endless, 75 runs, game 1 | 12-24 06:16 | May stop at 50 if it isn't ahead |
| Strategy layer on or off with v25, 75 runs, game 2 | 12-24 | About Friday morning. If it helps, it becomes the default for floor evals (user, 12-24) |
| Queued: room check and new gauntlet for v25 and v22 on today's code | 12-24 11:39 | Baselines for v27 |

Next, once both long runs are done: load mod 0.4.1 (V12), then endless for v25 and v27 on today's code, one in each game.

## Built, to be confirmed

Done as work; the endless runs on today's code will show whether they hold. The rows are in `tasks-done.md`.

| Look at | For |
|---|---|
| Hits in cleared rooms, by cause: spikes, spiked rocks, poop, stone shooters, beams, machines | C3, C13, C17, C21, C25, C26, C27 |
| Steps and hits in `approach` against Hosts | C5, C23 |
| Stuck runs, loops, doors given up on while holding bombs | C8, C12, C14, C20 |
| Priced things taken during a fight; cards and pills swapped away | C18, S20 |
| Health lost at curse doors; deals that leave him on soul hearts alone | S24, S25 |
| Bombs, keys and coins left at the end; hearts, chests and items gained per floor | S2-S6, S9, S11, S14, S16 |
| "?" items treated as unknown (H8) | S13 |
| Cathedral with the Polaroid, Sheol with the Negative | S26 |

## Needs the user

### Decide

Each has a recommendation; "yes" to all of them is a valid answer.

| ID | Question | Recommendation | For |
|---|---|---|---|
| H20 | From Depths on, may a deal for one of the very best items (worth 9-10) leave him with 1 heart? Now 3 must be left | No. Fights there cost more, and few runs get that far | S6 |
| H21 | Is seeing the whole floor before the boss worth the extra fights? Now yes with 3+ hearts, up to stage 6 | Keep it, and decide when the 75 strategy runs are in. 6 floors so far: net -1.3 half hearts per floor, but it also brings items | S19 |
| H22 | Build Red Key? It needs routes through rooms that didn't exist before | No, park it: the most work of the strong actives for a rare item | S15 |
| H23 | Test the faster game (V9) and one game against two (V10) once the queue is free | Yes, before the next long endless runs: a game at 2x would halve every eval after it | V9, V10 |
| H24 | One mod update for several things: which items he holds (S18), telling red poop apart (C10), setting his health for late starts (V4), on top of 0.4.1 | Yes. Each needs the same reload, and held items can't be added to old logs later | V12 |
| H25 | Drop T5 (takeover play)? You found it hard to do well | Yes, drop | T5 |
| H26 | Drop T3 (boss signature moves) and put the effort into boss rooms in general (T16)? | Yes. It fits what you said about boss patterns, and T16 fixes a measured gap: 6 enemies in a sim boss room, 1-2 in a real one | T3, T16 |
| H27 | Park T4 (penalty shaping) and T8 (sim curriculum)? | Yes, both, until v27 shows whether the fitted sim carries over | T4, T8 |
| H28 | Play the beam reflex (T9) in a real test? Replaying 87 logged beams, 31 touched him without it and 10 with it | Yes, a room check of v25 with it, about half an hour | T9 |
| H29 | Which strong active first: Spindown Dice, then Glowing Hourglass? | Yes, in that order. Spindown's result is known beforehand, so it is a table lookup. H15 (a recording, 5 minutes) would confirm it | S15 |
| H30 | The Grudge maze (C19): time the crossings, or leave it? | Leave it until the endless runs show how often it comes up. So far one layout | C19 |
| H31 | Should he use machines and beggars only in cleared rooms, and keep off them in fights? The fighter still walks into them now (3 times in 14 sessions) | Yes, small and safe | C26 |
| H32 | Stop paying health for coins once he has plenty of coins? | Yes, small | S21 |
| H33 | After Isaac or Satan with the photo, go on through the big chest to the Chest or Dark Room? Evals now count that as a win and stop | Not yet. Only one run has won, and the chest can also start an ending, which stops the game until a key is pressed | S26, C16 |
| H34 | Will you play the 24 gauntlets once (V6, 1-2 hours, can be split) and review about 100 of his choices (V7)? | The review first: it is shorter and checks the strategy layer while it is new | V6, V7 |

Waiting for data, not for you yet: S21 (unspent coins), S22 (prices paid with spikes), S23 (general loop breaker).

### Watch the bot

`python -m agent.run --task play --policy <path to runs/ppo-v25-1200m/best.npz>`. Use F5 to take over, and give items or spawn things to reach a situation faster. Both games are in use by the eval queue: free one first (`python -m eval.evalq give`). Write what you saw in *Result* or tell a session; the time and what looked wrong is enough.

| ID | What to do | What should happen | For | Status | Result |
|---|---|---|---|---|---|
| H3 | Let him clear a floor with 3+ bombs, ideally with a tinted rock, a way blocked by rocks, or a pickup behind rocks | He bombs the right rock, gets clear of the blast, then collects. He looks for a secret room at a sensible wall | S3, S4, S9, S16 | partly done, 12-24 | Tinted rock bombed, 5 pickups behind rocks reached, no hit from his own bombs. A blocked way (TNT wall, C12) not seen yet |
| H5 | Give him keys next to a golden chest, a red chest and a key block | He opens them, steps away from a red chest's bombs, and doesn't shove a locked chest around | S16 | partly done, 12-24 | 4 chests opened. Red chest and key block not looked at |
| H6 | Watch one of each when it comes up: curse, challenge, sacrifice, library, vault or arcade, bedroom, error room | He goes in at sensible health, does something useful and gets out again. Worst case to look for: stuck in a room, or walking in and out of a curse door | S14 | partly done, 12-24 | Sacrifice room: spent soul hearts and gave up after 2 uses, both fixed; watch it once more |
| H7 | Spawn a beggar (`6.4`), blood machine (`6.2`) and fortune teller (`6.3`) near him, with coins and red hearts lying around | One bump, one payment. He stops at 15 coins (beggar), and gives health only if hearts lie around to restore it | S14 | todo | |
| H8 | Find a "?" item: a floor with Curse of the Blind, or a treasure room with a "?" choice. Also look whether the curse hides shop items | He treats it as unknown and takes it. Tell a session the time, so the log can be checked for `blind` = true | S13 | todo | |

### Record or check

Needed before these can be built. Free a game first, then `uv run python -m bridge.server --mode record` and play. Lines typed in that terminal go to the game's console. Give yourself what you need: `giveitem c<item id>`, `spawn 5.100.<item id>` (a pedestal), `spawn 6.<variant>` (a machine or beggar), `spawn 5.30.1` (key), `spawn 5.40.1` (bomb), `stage 3` (a new floor). Only `giveitem c...` and one enemy `spawn` were tried so far; if a code fails, say so. Unseeded run, one topic per session if you can, and note the session's folder name. **H10 is the most useful one.**

| ID | What to do | What it settles | For | Status | Result |
|---|---|---|---|---|---|
| H10 | **Crawl spaces, the most useful recording.** Walk through 3 or more: in by the hatch, take what is there, out again. One with an item, and one with the way to a black market if you find it. We Need To Go Deeper! (`giveitem c84`) should open one when used on a floor tile with grass or paper [wiki] | How he moves with gravity and ladders, where the exits are; also whether the mod sees those floor tiles | S14 crawl spaces, S15 Go Deeper | todo | |
| H11 | A clean and a dirty bedroom: bomb the carpet, go down the hatch | Where the hatch is, how many bombs it takes, where each one leads | S14 bedrooms | todo | |
| H12 | A dice room: can you see the number from the door, or only once inside? Then step on it | The notes disagree. He skips these rooms, since the door takes 2 keys and he may not know what he gets | S14 dice rooms | todo | |
| H13 | A crane game (`spawn 6.16`): write down which item it shows, pay until it pays out or breaks | A player sees the prize, but the mod's data had none (`sub` was always 0). If nothing in the log matches, it needs REPENTOGON or stays skipped | S14 crane | todo | |
| H14 | Book of Shadows (`giveitem c58`), then while the shield is up: blood machine, devil beggar (`6.5`), sacrifice spikes, curse door | Which of them are really free while invincible, and how many uses fit in one shield | S14 free uses | todo | |
| H15 | Spindown Dice (`giveitem c723`) on 5 or more pedestals. Also: is everything unlocked on this save? | Whether the result is always the next lower id, and which items it skips | S15 Spindown | todo | |
| H16 | Glowing Hourglass (`giveitem c422`): lose some health in a fight, use it, go back in. Try a 4th use on one floor | What comes back (health, pickups, items), where he ends up, how often it works | S15 Hourglass | todo | |
| H17 | Mr. Boom (`giveitem c37`): use it near rocks, a few times at different distances from yourself. Dad's Key (`giveitem c175`): use it in a room with a locked door, and in one next to a secret room | Mr. Boom's fuse, its reach on rocks and the safe distance; which doors Dad's Key opens | S15 | todo | |
| H18 | Lil Gurdy (`giveitem c384`) and Lil Abaddon (`giveitem c679`): hold fire, then let go after different times, and write down what you see. The mod doesn't log familiars | Whether letting go sets them off, or full charge does | C11 | todo | |
| H19 | If you come across them: a deal whose price looks unusual (code -10 in the logs, took one soul heart); Mama Mega, does a blast hurt him; a curse door from stage 7 on, half a heart or a full one | Guesses now in `HEALTH_PRICES`, `use.toml` and `rooms.toml` | S6, S2, S14 | todo, no hurry | |

## 1. Controller fixes (no training)

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| C10 | Tell red poop from normal poop | 3 hits in cleared rooms; the mod doesn't send the grid variant | Red poop hits | todo, with the next mod change. Until then he keeps off all poop outside fights (`56c9f10`); 7 more hits 12-24 |  |
| C11 | Let go of fire on purpose, for items that charge while he shoots and go off when he stops: Maw of the Void, Montezuma's Revenge, Lil Brimstone (user, 12-23). **Details: [task-details.md](task-details.md)** | Not blocklisted, so he takes them, but only sets them off by accident: v22 held fire for 2.4 s and then let go about twice per minute of combat | Damage per fight with each item, on vs off; no more hits per room | todo. Needs a mod change: it doesn't send which items he holds | |
| C15 | Slides (Poky, variant 1) lunge at him in cleared rooms | 9 hits in v25's cleared rooms | Hits in cleared rooms | todo: needs a design. 202 logged lunges show no clean trigger: mostly they don't lunge even when he is in line. 3 more hits 12-24 in one plate room (type 44) |  |
| C19 | Grudges (type 877) run along their row once he is within 25 units of its line | A teleporter maze on stage 5 ends in the same death in all 3 room sessions of 12-24: 4 full hearts in `puzzle` mode, two from Grudges, two from spikes | Grudge hits in `puzzle` mode | todo, needs an idea. Skipping the plate is no way out: in the logged maze (`d.74`, stage 5) the only door stays shut until it is pressed, so he would be stuck for good. Left: time the crossings of the Grudges' rows, or bomb the door | v25 session, 12-24 |
| C22 | Super troll bombs still catch him, mostly in corners: he plans only 24 updates ahead | Offline 34 of 200 chases (61 before `56c9f10`); 14 full-heart hits in about 130 runs | Super troll bomb hits | todo. Tried offline without success (34 of 200 chases hit): keeping to the middle 31-35, looking 36 or 48 updates ahead 35 and 39. Next idea: routes with several turns |  |
| C29 | Stuck in a stone turret room and shot from about step 470 on | Offline loop of C27, turret rooms 12/13/19/20 between doors 1 and 3, before and after C27 | Hits by stone shooters | todo, low | |

## 2. Strategy: health and resources (no training)

The design is P and SPEC §10; the order of work is the M7 table in SPEC §16.

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| S26 | With the Polaroid always up to the Cathedral, with the Negative always down to Sheol (user's rule, 12-24) | 4 runs went on from the Womb, all down to Sheol: 3 with the Polaroid, 1 with the Negative | Stage type after stage 8 or 9 against the photo he holds | built (`7d07c49`, `8af1019`); **does nothing until mod 0.4.1 is loaded** (V12), since the mod didn't send the beam of light. With the Polaroid he waits up to 10 s for the beam. Without a photo he goes down, as before. He takes whichever photo is nearer, mostly the Polaroid (6 of 7), since both are worth 6 | v25 session, 12-24 |
| S27 | Left over from S6, S14 and S16: crawl spaces, the hatch under a bedroom's carpet, dice rooms, crane games, free uses while invincible, restock machines and black markets | He walks around or skips these now | Items and hearts gained per floor | todo. The first four wait for recordings (H10-H14). Plans and rules: S6 and S14 in `tasks-done.md` | |
| S12 | Run simulator to tune the planner's weights (P) | A basic version matched real survival, but no script for it was found | Tuned weights beat hand-set ones in the real game | todo, after S3-S6 | |
| S15 | Strong actives that need a skill of their own: Spindown Dice, Red Key, We Need To Go Deeper!, Dad's Key, Mr. Boom, Glowing Hourglass (user, 12-23). **Details: [task-details.md](task-details.md)** | He never presses them, so `item_values.toml` has them at 1 | Uses per run and what each brought | todo. Start with Spindown and Hourglass | |
| S17 | Alt path: Downpour, Mines, Mausoleum and their doors, mirror and mine rooms (user, 12-23: leave it for now) | – | Stage reached | todo, not soon | |
| S18 | Know what he holds, and value items by how they fit the build. The mod reports held items (id and count) and trinkets when they change (SPEC §10.1.1); then `item_values.py` adjusts an item's value for good and bad combinations | Each item has one fixed value, adjusted only for the state (health, flight already). He can't tell that a new item works well or badly with what he has | First, in logs: held list matches what he picked up. Then how often it changes a choice, whether the user agrees with those, and stage reached | todo. Mod part first and early: a raw-only addition (`MOD_VERSION`, not the schema), and sessions without it can't be filled in later. [VERIFY] `GetCollectibleNum`, and how to catch rerolls that leave the count the same. Combinations: start with a short written list of the ones that matter for this bot | |
| S19 | What seeing the whole floor costs him: `eval.full_clear`, also in the full-run report (user, 12-24) | 6 floors of game 2: net -1.3 half hearts per floor, no deaths. From stage 7 on he looked for a treasure room that isn't there: 3 runs of 3 died, fixed (`docs/spikes.md`) | Health on entering the boss room, items, stage reached, with `explore_from` at 6 against 99 | report built, 12-24. Next: full runs with the strategy layer to feed it | v25 session, 12-24 |
| S21 | Coins stay unused | 45 at one death and 67 on stage 6 of another run (game 2, 12-24), nothing in the shops was worth buying to him | Coins left at the end of a run; stage reached | todo, a decision on the values in `shop.toml`, after the `strategy` runs | |
| S22 | A price paid with spikes (-10) can hurt twice before the item comes; it is valued as one soul heart | Seen once, in human play | Health paid against the price expected | todo, see it once more first | |
| S23 | General loop breaker: count an errand trip as used when he gives it up on the way, not only on arrival | Proposal after `tests/floor_sim.py` (`docs/spikes.md`). The catch: a trip interrupted for a good reason counts too | Floors stuck in the simulator, stuck runs | todo, a decision | |

## 3. Training and the sim

One bet at a time, each judged on endless as well as rooms. The survival model that ranked these is in `tasks-done.md` ("Where things stood").

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| T18 | Train v27 on sim v1.18 | v26 got better in the sim, not in the game: the sim had weak bosses, too many lasers and long warnings (T7) | Sim v1.18's fixed rooms (v25 75.0% cleared, 1.97 hits per room; v26 78.3%, 1.93; v22 69.8%, 2.30), then the game against v25 on the same code | doing: `ppo-v27-600m` from v25, lr 1e-4, 600M steps, since 12-24 11:05. If it stalls on the bosses, `boss_hp_mult` to 5-16 | v25 session, 12-24 |
| T14 | Make standoffs cost something in training: he stays off and hurts nothing, mostly near Hosts | Sim: 40% of corridor rooms with Hosts unfinished at 120 s. Game: `approach` had to step in in 6% of v22's fights. Waiting is nearly free (SPEC §16 v1.16) | Sim rooms unfinished at 120 s (v25 5.8%) with no more hits per room; then `approach` use in the game | doing: v26 trained, better in the sim (unfinished 3.5% against v25's 5.7%, 8-room sequences 4.14 rooms against 3.60), no clear difference in the game: room check 1.47 hits per room against 1.53 (p = 0.65), gauntlet 6.69 of 8 rooms against 6.81 (p = 0.71), `approach` in 5.0% of the gauntlet's fights against 5.7% (v22 10.8%). 75 endless runs playing since 12-24 06:16 | v25 session, 12-24 |
| T3 | Boss signature moves: jump landing, long slide, dash, burrowed travel | 5 bosses (Dingle, Pin, Widow, Monstro, Famine) cause 72% of boss contact hits | Contact hits per fight with those bosses | todo | |
| T4 | Keep-away shaping, or a hit budget (PID-Lagrangian) instead of a fixed penalty (R) | v23's fixed -2 didn't work | Close-range time, contact hits | todo, with or after T2 | |
| T5 | Takeover data on `rooms-focus-train`, then a fine-tune | Bosses, lasers, creeps, exploders | Rooms-wide | todo (needs the user to play) | |
| T8 | Curriculum over sim settings (PLR/ACCEL) (R) | Research only | Sim test set, then rooms-wide | todo, after T7 | |
| T9 | Vis reflex: step off the line when the charge starts (R) | Still in line for 43% of 81 beams | Vis hits | built (`a0f83ae`, `agent/beams.py`, opt-in with `--beams`). Replaying 87 logged charges with v22: a beam touches him in 31 without it, 10 with it. Not yet tried in the game. Policies trained on schema v8 see the line themselves | v25 session, 12-23 |
| T11 | Charge weapons as the main attack: Brimstone, Mom's Knife, Monstro's Lung, later Chocolate Milk, Tech X and the rest (user, 12-23; SPEC §8 and M6). **Details: [task-details.md](task-details.md)** | All blocklisted: he holds a direction and never releases on purpose. Brimstone, the Knife and the Lung were on 0 pedestals in the 100-run log, so the gain is small until he takes deals (S6) | Room suite with the weapon given, against the same rooms with normal tears | todo. Try the scripted version first | |
| T12 | Homing beams (Vis Versa): show the policy the bent beam, and add bending beams to the sim | A third of the laser hits in rooms-wide (16-18 of 54-60), all in r009. The mod only sent a straight line; 0.3.7 sends points along it (`pts`) | Hits in r009 | todo, first step done 12-24: `pts` is right. All 82 observations of Vis Versa's beam in v26's room check have it; at the 6 hits he was 14 units from the points (median) but 28 from the straight line the policy sees. Next: encode the bent beam, then add bending beams to the sim | v25 session, 12-24 |
| T16 | Boss rooms and spawns in the sim: a shot speed of their own for bosses, fewer companions, enemies that split or spawn others in normal rooms | A sim boss room starts with 6 enemies, a real one with 1-2; 23% of the enemies in logged normal fights turn up later, none in the sim (T7, `docs/spikes.md`) | `eval.fights --compare` | todo, needs code; with or after v1.18 | |

## 4. Measuring

| ID | What | Why | Judge by | Status | Who |
|---|---|---|---|---|---|
| V12 | Load the next mod version. Branch `mod-next` has 0.4.1: the beam of light and the photo he holds (S26) | `mod/` is what the running games load, so mod changes wait on the branch until no job is playing | `hello` says 0.4.1 in both games; `lights` in the log after It Lives | built, tested in the fake game. Next: pause the queue (`give`), merge, `luamod isaac_agent` in both games, `resume`. Do it before the next endless jobs. C10, S18 and V4 can go in the same version (H24) | v25 session, 12-24 |
| V4 | Late starts: runs from stage 4-5 with the items and health of real runs | 19% of v22's runs reach stage 5 | Late-floor numbers from 25 runs | todo. First step done 12-24: `eval.arrivals`, 53 real states at stage 4, items included (`docs/spikes.md`). Next: a way to set his health in the game (probably a mod command), then runs from those states |  |
| V5 | Item trials: the same 20 rooms with and without an item | No way yet to tell whether a charge rule or an item helps | Finds a known strong item | todo, with C11 | |
| V6 | The user plays the 24 gauntlets once | Shows where the bot is far from a person | – | todo, after V2 (needs the user, 1-2 h, can be split): `eval.run_rooms --human --suite eval/suites/gauntlet.toml` |  |
| V7 | Offline review of the planner's choices, then the 2 x 2 test with `ppo-seq1` | One set of runs answers both questions | SPEC §14.4 | todo. The 2 x 2 test was dropped with `ppo-seq1`; the on/off test is the `strategy` protocol, playing since 12-24 (v25). Next: a blind review of about 100 decisions (needs the user) |  |
| V9 | Run the game faster than real time: extra `Game():Update()` calls per frame (`agent_speed <n>`) | Game time is the bottleneck: 75 endless runs take about 19 h | Same movement per update and same hits per fight at 1x and 2x | built in mod 0.3.8, off by default. Left: try it when the game is free, 1x against 2x | v25 session, 12-23 |
| V10 | Two games at once: `scripts/launch_game.ps1`, `--game 2`, and a queue that plays a job in each (`docs/several-games.md`; mod 0.3.9) | Game time is the bottleneck; the user got two copies open on 12-23, each at about 0.23 of a core and 540 MB | Same policy on the room suite, one game open against two: fps, clears and hits per room within noise | built. Left: the user fills save slots 2 and 3 (`tools/save_slots.py`), a first connection of game 2 in the real game, then the check | parallel games session, 12-23 |
| V13 | More than two games: up to four (`docs/several-games.md`; user's decision, 12-24). Games 3 and 4 keep their saves in Documents, outside Steam's three slots | More jobs at a time; about 0.3 of a core and 1.4 GB of reserved memory per game with its eval | The launcher's check finds the local saves in the real game; then fps of 3 and 4 games at least 28 updates/s | built 12-24, in `main`. Game 3 works in the real game: it loaded its own saves, and three games at once made 28.9, 28.3 and 29.4 updates/s (2.4 min, training in WSL going). Steam Cloud was still on after game 3 closed. Left: a queue job in game 3, a fourth game. After that, to gain more: play one long job in several games (now a job is never split) | parallel games session, 12-24 |
| V14 | Queue watchdog: also unstick a game that died while the runner was restarting. `press_space.ps1` finds a game by its live connection and the runner only presses for a game it has seen connected, so a game on the death screen waits for ever; fall back on the process id in `data/games/<n>.json` | On 12-24 at 13:49 game 2 was in a fight when the runner was restarted; Isaac died and it stood still until a hand-sent space at 13:54 | Test: a restarted runner with a known process and no connection presses space, and never in another game's window | open. Until then: pause with `give` and let the run end before restarting the runner | |

## Parked

- **A local LLM or trained strategy model during play:** only if the gate at the end of M7 (SPEC §16) shows the planner making mistakes a table can't fix (P).
- **Late-boss practice** (It Lives!, Isaac, Satan: 4 wins in 26): hardly any run gets there.
- **More steps on an unchanged sim, or a new network design:** see v24 above; no evidence that the network is the limit.
- **Preferring damage items to lower hits:** R argues for it; E's logs don't show it (0.57 / 0.76 / 0.67 damage per fight at low / middle / high DPS).
