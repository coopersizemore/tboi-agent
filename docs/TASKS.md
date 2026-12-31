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
- the last full review is more than a week old.

How:
1. Commit what is there first, so nothing can get lost.
2. Move finished rows and their details to `tasks-done.md` word for word. Don't shorten results. What is left over from a finished task gets a new row here.
3. Update "Next" and "Built, to be confirmed". Drop what has been confirmed.
4. Compare with the old version: every line should be in one of the three files or have been replaced on purpose.
5. Give the user the open decisions, each with a recommendation.

Last full review: 2026-12-30.

## Where things stand

Not written here any more, because it was out of date within hours: `python -m eval.evalq` (or the dashboard's Queue page) shows the default fighter, the release the evals play, what is running, the verdicts and what waits for the user. The default fighter and why: `eval/fighters.toml`.

What past results taught:

- **The strategy layer helps** (12-25): same 75 seeds, mean stage 5.43 against 3.48 with v25. Endless has it on from `9184f9b`.
- **The sim was too easy on bosses and too hard on lasers.** Fitted to the logs in v1.18, on which v27 was trained.
- **Stage reached is a blunt measure with the layer on** (12-30): 75 runs show about 1.1 stages. Health lost over all fights shows about 13%, so fighters are judged by that. On the runs of 12-25: v28 0.328 and v27 0.325 half hearts per fight against v25's 0.374 (p = 0.009 and 0.012; recounted 12-30 with V25); v28 and v27 are level.

## Standing rules: what follows from a result

They hold for every version and change (the user, 12-25 and 12-30). The queue carries out those marked **by itself**; the numbers are in `eval/protocols.toml`. What the user says about a single case goes before them. No clear difference counts as "not worse", never as "better".

| When | Then | Who |
|---|---|---|
| Sim or training changes are ready | Add them to a recipe in `train/recipes.toml`: several changes per run, not a run per change. The sim version's tests must pass | the user approves the recipe |
| A recipe is approved and its batch is full | It trains, then goes through sim, trial, gauntlet and endless; the first step that comes out worse ends it | by itself |
| Better in the sim, no difference in the game | Compare fights (`eval.fights --compare`) and fix the largest gap before training again. More steps on the same sim is not the answer | a session |
| A step came out worse | Triage its hits before the next training | a session |
| Endless: loses clearly less health in fights, and stage reached isn't clearly worse, against the default and the references that have played this release | It becomes the default. `evalq default <id>` takes it back | by itself |
| Endless: ahead with p < 0.15, or better and worse at once | A close call | **the user decides** |
| Endless: anything else | The default stays. It may still be what the next training starts from | by itself |
| Changes to the bot (strategy, reflex, controller, mod) | Merge them as they are ready. About every two days `evalq cut` puts them into the evals together. An option that can be switched off is judged with the same fighter with and without it | a session; nothing may be playing |
| The release check comes out clearly worse | Find the change that did it (the budget table says which part of the bot) | **the user decides** |
| The trial finds a problem | The long evals after it don't start. Fix it, cut again | a session |
| Nothing is queued | Candidates that wait, then a release if one is due. Never a run only to fill time | a session |

An eval's size and stopping rule are fixed before it starts. Don't stop one early or make it longer because of how it looks.

## Next

By hand, for what the queue can't know (what plays now: `python -m eval.evalq`):

1. **Watch the first release check** (V24): r1 with v28, since 12-30. Then V26 on its deaths.
2. **Build v29's sim changes: T22, T19, T20**, in that order. The recipe is in `train/recipes.toml`; it starts by itself once all three are listed there as merged and the user has approved it. T12 isn't in it: Vis Versa was in none of the 225 full runs of 12-25.
3. **Runs that get stuck on the same seeds** (C41).
4. **Slides in cleared rooms** (C15, C34): the top cause of hits there.
5. **S31**, exploring weighed against the fixed rule, once the release check is done.
6. S21, unspent coins. S36 is what the user's review left open, V27 measures the values it changed. V6 needs the user.

## Built, to be confirmed

Done as work; the endless runs on today's code will show whether they hold. The rows are in `tasks-done.md`.

| Look at | For |
|---|---|
| Hits in cleared rooms, by cause: spikes, spiked rocks, poop, stone shooters, beams, machines | C3, C13, C17, C21, C25, C26, C27 |
| Steps and hits in `approach` against Hosts | C5, C23 |
| Stuck runs, loops, doors given up on while holding bombs (what is still open: C41) | C8, C12, C14, C20 |
| `pickup_unreachable` in the counts: given up on things he could have reached? Items left in boss rooms | C35, C36 |
| `no_progress` in the counts: do those fights end sooner, with no more hits? Fights over 900 steps | C37 |
| Plate rooms that time out in `puzzle` mode (gauntlet `g27-2`) | C30 |
| Priced things taken during a fight; cards and pills swapped away | C18, S20 |
| Health lost at curse doors; deals that leave him on soul hearts alone | S24, S25 |
| Curse rooms: no deaths at the door; any run that ends stuck in one | S33 |
| Deaths with a teleport card in hand; teleports that were wasted, or landed him somewhere worse | S35 |
| Explosion hits by Poison Mind, Black Maw and Black Bony | C40 |
| Revives spent per room | S34 |
| Hits by Slides and Wall Huggers in cleared rooms at 6 half hearts or fewer; coins and secrets missed for it | C34 |
| Bombs, keys and coins left at the end; hearts, chests and items gained per floor | S2-S6, S9, S11, S14, S16 |
| "?" items treated as unknown (H8) | S13 |
| Cathedral with the Polaroid, Sheol with the Negative | S26 |
| Coins or health paid to machines and beggars in fights | C26b |
| Hits by stone shooters in turret rooms: if there are some, a timed crossing gets a new row | C29 |
| Damage with source 0 beside spiked rocks (grid type 25) in fights | C31 |
| Floors left in fight mode; items left without a decision | C32 |
| `combat` steps in cleared rooms with only friendly NPCs (seed F3SL 87FM) | C33 |
| Health on arriving at stages 4 to 8 | S28 |
| Super secret rooms found per floor, against the bombs spent | S30 |

## Needs the user

### Decide

**Open: approve the v29 recipe** (`train/recipes.toml`; T22, T19 and T20 on top of v28, about 5 hours of GPU). A yes can be given now: it waits for the three changes.

Decided 12-30: C29 is closed, T4 and T8 stay parked, practice for late bosses goes on through V4, S21 can start. The user's answers of 12-24 (the questions are word for word in `tasks-done.md`):

| ID | Decided | Goes on in |
|---|---|---|
| H20, H32 | One system for everything paid with health (deals, black markets, curse rooms, spikes, blood machines): a heart has a price in the points items are valued in, about 1 on floor 1 and 5 on floor 7, dearer the fewer he has. A trade is made when it brings more than it costs | S28 |
| H21 | Seeing the whole floor before the boss is weighed against its health cost (12-25; before: stays as it is) | S31 |
| H22 | Red Key parked | Parked |
| H24 | One mod update for held items, red poop and setting his health | V12 |
| H25, H26, H27 | Drop T5 and T3 (T16 instead); T4 and T8 parked (again on 12-30) | T16 |
| H28 | Beam reflex: room check with v25, queued 12-24 | T9 |
| H29 | Spindown Dice first, then Glowing Hourglass | S15 |
| H30 | Grudge maze: leave it for now | C19 |
| H31 | Keeps off machines and beggars in fights | C26 |
| H33 | A win is when the game itself ends the run: he doesn't stop at Isaac or Satan, but goes on through the big chest | S29 |
| H34 | The user reviews about 100 choices first (V7, done 12-30), then plays the 24 gauntlets (V6) | V6 |

Waiting for data, not for you yet: S22 (prices paid with spikes), S23 (general loop breaker).

### Watch the bot

`python -m agent.run --task play --policy default`. Use F5 to take over, and give items or spawn things to reach a situation faster. The eval queue uses all open games: free one first (`python -m eval.evalq give --game <n>`) and add `--game <n>`. Write what you saw in *Result* or tell a session; the time and what looked wrong is enough.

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
| H19 | If you come across them: a deal whose price looks unusual (code -10 in the logs, took one soul heart); Mama Mega, does a blast hurt him; a curse door from stage 7 on, half a heart or a full one | Guesses now in `HEALTH_PRICES`, `use.toml` and `rooms.toml` | S6, S2, S14 | todo, no hurry | |

## 1. Controller fixes (no training)

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| C11 | Let go of fire on purpose, for items that charge while he shoots and go off when he stops: Maw of the Void, Montezuma's Revenge, Lil Brimstone (user, 12-23). **Details: [task-details.md](task-details.md)** | Not blocklisted, so he takes them, but only sets them off by accident: v22 held fire for 2.4 s and then let go about twice per minute of combat | Damage per fight with each item, on vs off; no more hits per room | built, on `main` with mod 0.4.3: `--release`, opt-in. Charge times and shapes measured in the game 12-27 with `tools.charge_spike` (docs/spikes.md), 5 items on, Lil Gurdy and Lil Abaddon included (H18). Not yet seen in a fight; damage values are the wiki's. Next: measure with the item given (V5). He held none of the first three in 213,000 decisions of 12-25, so expect little in full runs | charge-items session, 12-27 |
| C15 | Slides (Poky, variant 1) lunge at him in cleared rooms | 9 hits in v25's cleared rooms. In the endless runs of 12-25 the top cause there: 62 of v28's 255 hits in cleared rooms, 64 of v27's 223, 37 of v25's 233 | Hits in cleared rooms | todo: needs a design. 202 logged lunges show no clean trigger: mostly they don't lunge even when he is in line. 3 more hits 12-24 in one plate room (type 44) |  |
| C19 | Grudges (type 877) run along their row once he is within 25 units of its line | A teleporter maze on stage 5 ends in the same death in all 3 room sessions of 12-24: 4 full hearts in `puzzle` mode, two from Grudges, two from spikes | Grudge hits in `puzzle` mode | todo, left for now (user, 12-24) until the endless runs show how often it comes up. Skipping the plate is no way out: in the logged maze (`d.74`, stage 5) the only door stays shut until it is pressed, so he would be stuck for good. Left: time the crossings of the Grudges' rows, or bomb the door | v25 session, 12-24 |
| C22 | Super troll bombs still catch him, mostly in corners: he plans only 24 updates ahead | Offline 34 of 200 chases (61 before `56c9f10`); 14 full-heart hits in about 130 runs; then 12 hits (24 half hearts) in cleared rooms in 39 strategy runs (full-run scan, 12-25) | Super troll bomb hits | todo, high (user, 12-25). Tried offline without success (34 of 200 chases hit): keeping to the middle 31-35, looking 36 or 48 updates ahead 35 and 39. Next idea: routes with several turns |  |
| C34 | Errands in cleared rooms with things that can't be killed (Slides, Wall Huggers). Best: learn to run them safely, timed to how these move. Until that works: skip coins, bombing and secret walls there, at least at low health (user, 12-25) | 41 hits by them in cleared rooms in 39 strategy runs, 18 in 66 without the layer. Deaths: FCSK 6SLF (6 half hearts on a secret-wall errand), VWRV H3D4 (coins between two Slides) | Hits by them in cleared rooms; errands done there | todo: learning to run them safely, needs a design. **The interim part is built** (12-26, `84cb3aa`), not seen in the game: in a cleared room with a live Slide, Poky, Eternal Fly, Wall Hugger or Stoney, at 6 half hearts or fewer (`[roaming] skip_at` in `health.toml`; the number is the session's, not the user's), no coins, tinted rocks, secret walls, or bombs for pickups, machines and shopkeepers. Still taken: hearts, items, keys, bombs, chests. Replays of both deaths: the coin and the secret wall there are left alone. C15 covers only the Slides' lunges | full-run scan, 12-25; night subagents session, 12-26 |
| C41 | Runs that get stuck, mostly on the same seeds whichever fighter plays | Endless of 12-25, 13 stuck of 225. All three fighters: CJDS PX03 (stage 5), BB8W S17C (a Mom fight without end), FCSK 6SLF (about 3,000 steps in `open` in a super secret room; BM3M 4JCS did the same once). Two: 3SC1 3EPH (a Rag Man fight without end). C37 leaves out boss fights. r1, first 37 runs of 12-30: FCSK and BB8W no longer stuck, CJDS still, new are NFBV DJT4 and XWEQ TSTL (stage 4) and HJET Y8LA (stage 7) | Stuck runs per 100; these seeds | todo: start from the logs of r1's stuck runs once its release check is done |  |

## 2. Strategy: health and resources (no training)

The design is P and SPEC §10; the order of work is the M7 table in SPEC §16.

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| S31 | Weigh exploring the rest of a floor against its health cost, with S28's price for health: go on only while what the extra rooms are likely to give (items, hearts, pickups) is worth more than what they cost at his health and on this floor; judge again after each room (user, 12-25; replaces H21's "stays as it is") | Today one threshold, `explore_from = 6` half hearts (`config/rooms.toml`). Strategy runs, interim 12-25, 174 floors: 2.7 extra rooms per floor, 0.21 half hearts lost in each, net -0.4 per floor, an item per 11 rooms, no deaths there (`eval.full_clear`) | `eval.full_clear` (extra rooms, health and items by stage), health on entering the boss room, stage reached, on the same seeds as without it | built, on `main`, opt-in: `--weigh-explore`, or `+weigh-explore` on an `--arm` (`agent/exploring.py`, `[explore]` in `rooms.toml`). Offline it makes him explore more, not less: at 194 logged moments it never stopped him where the fixed rule goes on, and sent him on in 45 of the 72 where that stops, mostly with 3 to 5 half hearts on stages 1 to 3 (docs/spikes.md). Left: play it against the fixed rule, two arms on the same seeds. Nothing blocks it any more (12-30): the endless baseline has the strategy layer on. It needs a queue protocol, sized with `eval.power`, and goes after the release check. Expect a small effect: about one extra ordinary room per floor | S31 session, 12-25 |
| S27 | Left over from S6, S14 and S16: crawl spaces, the hatch under a bedroom's carpet, dice rooms, crane games, free uses while invincible, restock machines and black markets | He walks around or skips these now | Items and hearts gained per floor | todo. The first four wait for recordings (H10-H14). Plans and rules: S6 and S14 in `tasks-done.md` | |
| S12 | Run simulator to tune the planner's weights (P) | A basic version matched real survival, but no script for it was found | Tuned weights beat hand-set ones in the real game | todo, after S3-S6 | |
| S15 | Strong actives that need a skill of their own: Spindown Dice, Red Key, We Need To Go Deeper!, Dad's Key, Mr. Boom, Glowing Hourglass (user, 12-23). **Details: [task-details.md](task-details.md)** | He never presses them, so `item_values.toml` has them at 1 | Uses per run and what each brought | doing | v25 session, 12-24 |
| S17 | Alt path: Downpour, Mines, Mausoleum and their doors, mirror and mine rooms (user, 12-23: leave it for now) | – | Stage reached | todo, not soon | |
| S18 | Know what he holds, and value items by how they fit the build. The mod reports held items (id and count) and trinkets when they change (SPEC §10.1.1); then `item_values.py` adjusts an item's value for good and bad combinations | Each item has one fixed value, adjusted only for the state (health, flight already). He can't tell that a new item works well or badly with what he has | First, in logs: held list matches what he picked up. Then how often it changes a choice, whether the user agrees with those, and stage reached | todo: the values by build. The mod part is done (held items and trinkets, 0.4.2), and `World.items` and `World.trinkets` have them; the logs since 0.4.2 can be checked | v25 session, 12-24 |
| S21 | Coins stay unused | 45 at one death and 67 on stage 6 of another run (game 2, 12-24), nothing in the shops was worth buying to him. Strategy runs of the 12-25 scan ended with 99, 84, 81, 67 and 67 coins | Coins left at the end of a run; stage reached | todo, can start (user, 12-30): 225 runs with the strategy layer are there to look at. The review (V7) lowered the values of bombs, cards and pills in `shop.toml`, so replay the shops with today's values first | |
| S22 | A price paid with spikes (-10) can hurt twice before the item comes; it is valued as one soul heart | Seen once, in human play | Health paid against the price expected | todo, see it once more first | |
| S23 | General loop breaker: count an errand trip as used when he gives it up on the way, not only on arrival | Proposal after `tests/floor_sim.py` (`docs/spikes.md`). The catch: a trip interrupted for a good reason counts too | Floors stuck in the simulator, stuck runs | todo, a decision | |

## 3. Training and the sim

One bet at a time, each judged on endless as well as rooms. The survival model that ranked these is in `tasks-done.md` ("Where things stood").

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| T9 | Vis reflex: step off the line when the charge starts (R) | Still in line for 43% of 81 beams | Vis hits | built (`a0f83ae`, `agent/beams.py`, opt-in with `--beams`). Replaying 87 logged charges with v22: a beam touches him in 31 without it, 10 with it. Room check with v25, 12-25: 1.35 hits per room against 1.57 without (p = 0.20, likely 0.08 worse to 0.53 better; against v22 p = 0.065). Not clear, so it stays opt-in; settling it takes more rooms (size with `eval.power`). Policies trained on schema v8 see the line themselves | v25 session, 12-23 |
| T11 | Charge weapons as the main attack: Brimstone, Mom's Knife, Monstro's Lung, later Chocolate Milk, Tech X and the rest (user, 12-23; SPEC §8 and M6). **Details: [task-details.md](task-details.md)** | All blocklisted: he holds a direction and never releases on purpose. Brimstone, the Knife and the Lung were on 0 pedestals in the 100-run log, so the gain is small until he takes deals (S6) | Room suite with the weapon given, against the same rooms with normal tears | todo. Try the scripted version first | |
| T12 | Homing beams (Vis Versa): show the policy the bent beam, and add bending beams to the sim | A third of the laser hits in rooms-wide (16-18 of 54-60), all in r009. The mod only sent a straight line; 0.3.7 sends points along it (`pts`) | Hits in r009 | todo, first step done 12-24: `pts` is right. All 82 observations of Vis Versa's beam in v26's room check have it; at the 6 hits he was 14 units from the points (median) but 28 from the straight line the policy sees. Next: encode the bent beam, then add bending beams to the sim. Not in v29 (12-30): Vis Versa was in none of the 225 full runs of 12-25 | v25 session, 12-24 |
| T19 | Long boss beams that stay on and turn slowly, in the sim as a generic attack: he learns to leave the beam, not just its first line | The Frail (`pin/2`): 0 won of 5, entered at about 5.6 half hearts, all 5 runs ended there. 27 beam hits, 13 within 2 s of the one before (full-run scan, 12-25). Endless of 12-25: It Lives (`moms_heart/1`) cost v28 5.4 half hearts per fight, about a quarter of its boss damage, and 75 of the 93 hits there were lasers. **Checked 12-30** (docs/spikes.md): 40 of the 184 laser hits there, in all three fighters' runs, are of this kind, a cross of four thick beams that spins at about 1.7 degrees per update for about 110 updates; the other 144 are T22 | Sim rooms with such beams; The Frail and other beam bosses in full runs | todo, for v29. Two kinds: beams that turn after him (The Frail) and crosses that spin steadily. The policy has no memory and sees only a beam's angle, so it needs the turn rate as an appended hazard feature. Checked 12-26: `--beams` (T9) barely helps, 18 of 20 beams still touch him against 19 (docs/spikes.md) |  |
| T20 | Bosses that patrol along a wall, with contact damage, in the sim as a generic movement: he learns to keep away from that wall | The Haunt: 3 won of 8, about 6 half hearts per fight. All 19 contact hits of its last phase came in the strip along the top wall, where he spent 38% of that phase (same scan) | Contact hits by such bosses in the sim; The Haunt in full runs | todo, for v29 |  |
| T22 | Aimed beams that fix their aim before they fire: the sim aims them at the moment of firing, so they can't be dodged there. Show the policy the fixed line too (`beam_pending` is only for beams along an axis; `BEAM_EMITTERS` lacks the Eye) | Eyes (type 60) fix the line about 10 updates ahead: it passes within 0.4 units of where he stood then (604 beams). He is hit when he moved about 6 units sideways in the 12 updates before, missed at 19 to 37. They made 144 of 184 laser hits against It Lives (225 runs), and 105 of v28's 284 laser hits in all rooms (docs/spikes.md, 12-30) | Hits by Eyes per beam, in It Lives fights (138 of 479) and elsewhere (v28: 43 of 125); laser hits per 100 rooms | todo, first of v29's changes |  |
| T21 | A channel for spiked rocks in the observation (left over from C31) | The fighter can't tell them from other rocks; a script keeps him off them | Damage by them in fights | todo, with the next schema change |  |

## 4. Measuring

| ID | What | Why | Judge by | Status | Who |
|---|---|---|---|---|---|
| V4 | Late starts: runs from stage 4-5 with the items and health of real runs | 19% of v22's runs reach stage 5 | Late-floor numbers from 25 runs | doing: the mod command that sets his health is there (`agent_health`, 0.4.2). First step done 12-24: `eval.arrivals`, 53 real states at stage 4, items included (`docs/spikes.md`). Next: runs from those states. Also the way to practise late bosses (user, 12-30): 26 to 29 of 75 runs reach stage 10 now, and 12 of v28's 29 died there | v25 session, 12-24 |
| V5 | Item trials: the same 20 rooms with and without an item | No way yet to tell whether a charge rule or an item helps | Finds a known strong item | todo, with C11 | |
| V6 | The user plays the 24 gauntlets once | Shows where the bot is far from a person | – | todo (needs the user, 1-2 h, can be split): `eval.run_rooms --human --suite eval/suites/gauntlet.toml` |  |
| V27 | Does the bot do better with the values of 12-30 (items, shop points, soul hearts)? Nothing has played them | They are the user's judgement on 100 choices, unmeasured on floors | Endless, strategy on, same seeds, against the commit before | todo (waits for the user's go: no long evals before then) | |
| S36 | What the review of 12-30 left open (the user's answers in `data/review-answers.json`, his logs in `data/review/`): a secret wall before going down with many bombs (#95); a shop before the boss when it has something he wants (#76, #98); saving for an item more than 5 coins short (#20); an unknown item in a devil room only with containers to spare or a 2-heart price (#14); reroll a devil room with one poor and one middling item (#2); curse and challenge rooms at near full health (#59, #70); 1 heart left for a familiar worth 5 (#3) | 21 of 100 still differ; a part are only the order of errands (#80, #83) or too little on the page (#100) | The same 100 judged again, then the eval below | todo | |
| V24 | The eval process runs by itself (user, 12-30): trial, parts, looks beside a playing baseline, fighters judged by health lost in fights, training and sim in the queue, adoption, releases, the mod from `data/mod` | Idle games and GPU between steps, evals restarted by hand, a 35-hour eval that can only show 1.1 stages | A recipe goes from approval to a verdict with nobody stepping in | built, tested without the game. The mod link points to `data/mod` since 12-30. Release r1 (a395f40) was cut on 12-30 with the new runner and three games open; v28's trial found no problem, and its release check (75 runs in 4 parts) is playing in four games. **Left:** watch the first look. Not tried for real: a training run through the lane, and its continuation after a crash | automation session, 12-30 |
| V26 | Where does the health go before a run ends? For each death in the r1 release check, trace health over the rooms before the fatal one: what cost it, what healing or shop hearts he passed up, what more exploring gave | v28, 75 runs of 12-25: 33 of 54 deaths entered the fatal room with 3 half hearts or fewer (recounted: low-health boss fights are won 25 of 32, others 409 of 423) | A ranked list of causes with the half hearts each cost, and from it the next one or two changes (planner or sim) | todo, once the four parts of the release check are done | |

## Parked

- **Penalty shaping (T4) and the sim curriculum (T8):** parked on 12-24 until v27 was judged, and kept parked on 12-30 (user): beams and stuck runs have stronger evidence. Rows below.
- **Red Key (part of S15):** the most work of the strong actives, for a rare item (user, 12-24).
- **A local LLM or trained strategy model during play:** only if the gate at the end of M7 (SPEC §16) shows the planner making mistakes a table can't fix (P).
- **More steps on an unchanged sim, or a new network design:** see v24 above; no evidence that the network is the limit.
- **Preferring damage items to lower hits:** R argues for it; E's logs don't show it (0.57 / 0.76 / 0.67 damage per fight at low / middle / high DPS).

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| T4 | Keep-away shaping, or a hit budget (PID-Lagrangian) instead of a fixed penalty (R) | v23's fixed -2 didn't work | Close-range time, contact hits | parked | |
| T8 | Curriculum over sim settings (PLR/ACCEL) (R) | Research only | Sim test set, then rooms-wide | parked | |
