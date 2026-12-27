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

- **Default fighter:** v28, since 12-27 (user's decision). Endless with the strategy layer: mean stage 6.93 against v25's 6.27 on the same seeds and code, p = 0.085: likely better, not shown. Older: v25 without the layer, 3.48.
- **The strategy layer helps, decided 12-25:** same 75 seeds, mean stage 5.43 against 3.48 with v25 (baseline from older code), 3.87 for v26 without it on the same code. Endless has it on from `9184f9b`.
- **v26 is level with v25:** room check, gauntlet, and endless (75 runs, same seeds: stage 3.87 against 3.48, p = 0.10). Ahead of v22 in endless (p = 0.02), though v22's runs are other seeds and older code. v25 stays the default.
- **The sim was too easy on bosses and too hard on lasers.** Fitted to the logs in v1.18, on which v27 was trained.
- **About 30 fixes from the night of 12-24 have not been played in full runs yet.** Results from before them don't count for later code (`since` in `eval/protocols.toml`), so new baselines are needed.

## Standing rules: what follows from a result

They hold for every version and change, so nobody has to wait for an answer (asked for by the user, 12-25; drawn from how earlier decisions went). What the user says about a single case goes before them. "Worse" and "better" are the queue's verdicts, against v25 **and** v22 on the same code. No clear difference counts as "not worse", never as "better".

| When | Then | Asks the user? |
|---|---|---|
| A training run is finished | Compare it in the sim with the default, the version before it and v22, on the sim it trained on. Not worse than the policy it started from: queue room check and gauntlet. Worse: no game time, find out why | no |
| Room check and gauntlet are in, neither worse | Queue its endless run. Playing `candidate` does all three steps | no |
| Either is worse | Stop there. Triage its hits before the next training (its own session) | no |
| Better in the sim, no difference in the game | The sim is off somewhere: compare fights (`eval.fights --compare`) and fix the largest gap before training again. More steps on the same sim is not the answer | no, but training is |
| Endless is in, and better than the default | Propose it as the new default, with the numbers | **yes** |
| Endless is in, no clear difference | The default stays. It may still be what the next training starts from, if it is ahead in the sim | no |
| A new training run | Propose one, with what changed in the sim, start policy, steps and hours. It needs that sim version's tests passed. Start it once the user said yes, also when the yes came in advance | **yes** |
| A change to the bot, not the fighter (strategy, reflex, controller) | Judge it with the same fighter with and without it. Better: it becomes the default for evals, and the baselines are played again with it. No clear difference: leave it as it is and say what it would take to know | only if it isn't better |
| A change that makes older results incomparable is about to be merged (`since`) | Start no long run before it. Merge between jobs, then play the baselines and the candidate on the same code | the merge: **yes**, unless "Next" has it |
| Nothing is queued | First missing baselines, then waiting candidates, then built things that need confirming. Never a run only to fill time | no |

An eval's size and stopping rule are fixed before it starts (`eval/protocols.toml`). Don't stop one early or make it longer because of how it looks.

## Running now

| What | Since | Then |
|---|---|---|
| Endless, strategy layer on, all on `6e7e540` (75 runs each). Mean stage: v25 6.27 (done), v28 6.93 (p = 0.085 against v25, limit 0.045) and v27 6.77 (p = 0.251): both **no clear difference**, the user made v28 the default anyway (12-27). Games 2 and 3 idle since 12-27 13:40; asked the user about a baseline run on newer code under an eval type of its own. v22 (the missing baseline, game 1) about 07:00 on 12-28. `--weigh-explore` stays off (S31) | 12-25 23:42; v22 12-27 09:17 | Verdicts against v22 once its run is in. Don't queue a v25 or v28 endless run on newer code before then: it would be pooled into the finished one (same `since`). Restart the runner before queueing anything: it started before v28 was a fighter. Room checks and gauntlets so far: v27 1.38 hits, 4.92 of 8 rooms (**clearly better** than v25 and v22 on the gauntlet); v28 1.40, 4.70 (no clear difference); v25 1.57, 4.10 |

`mod-next` is merged into `main` (`9184f9b`, mod 0.4.2 in all games). Nobody watches the queue unless a session runs `/oversee`; the runner goes on by itself.

**Sim v1.19, 1024 rooms** (cleared / hits per room / deaths; then rooms of 8 on one health bar): v28 81.8% / 1.54 / 8.8%, 3.17; v27 81.4 / 1.60 / 9.3, 3.26; v25 79.0 / 1.87 / 13.4, 2.69; v22 75.0 / 2.12 / 14.5, 2.27.

Next:
1. The three endless runs above. Watch their first runs for crashes: they are the first full runs on the merged code, and check what the merged rows ask to see in the game.
2. The user's review (V7) is ready: `reports/review-choices.html`. It gives a `review-answers.json`; adjust the values from it. Then V6.
3. The user wants to go through this file afterwards: clean up, and decide the open tasks.

## Built, to be confirmed

Done as work; the endless runs on today's code will show whether they hold. The rows are in `tasks-done.md`.

| Look at | For |
|---|---|
| Hits in cleared rooms, by cause: spikes, spiked rocks, poop, stone shooters, beams, machines | C3, C13, C17, C21, C25, C26, C27 |
| Steps and hits in `approach` against Hosts | C5, C23 |
| Stuck runs, loops, doors given up on while holding bombs | C8, C12, C14, C20 |
| `pickup_unreachable` in the counts: given up on things he could have reached? Items left in boss rooms | C35, C36 |
| `no_progress` in the counts: do those fights end sooner, with no more hits? Fights over 900 steps | C37 |
| Plate rooms that time out in `puzzle` mode (gauntlet `g27-2`) | C30 |
| Priced things taken during a fight; cards and pills swapped away | C18, S20 |
| Health lost at curse doors; deals that leave him on soul hearts alone | S24, S25 |
| Curse rooms: no deaths at the door; any run that ends stuck in one | S33 |
| Deaths with a teleport card in hand; teleports that were wasted, or landed him somewhere worse | S35 |
| Revives spent per room | S34 |
| Hits by Slides and Wall Huggers in cleared rooms at 6 half hearts or fewer; coins and secrets missed for it | C34 |
| Bombs, keys and coins left at the end; hearts, chests and items gained per floor | S2-S6, S9, S11, S14, S16 |
| "?" items treated as unknown (H8) | S13 |
| Cathedral with the Polaroid, Sheol with the Negative | S26 |

## Needs the user

### Decide

Nothing open. The user's answers of 12-24 (the questions are word for word in `tasks-done.md`):

| ID | Decided | Goes on in |
|---|---|---|
| H20, H32 | One system for everything paid with health (deals, black markets, curse rooms, spikes, blood machines): a heart has a price in the points items are valued in, about 1 on floor 1 and 5 on floor 7, dearer the fewer he has. A trade is made when it brings more than it costs | S28 |
| H21 | Seeing the whole floor before the boss is weighed against its health cost (12-25; before: stays as it is) | S31 |
| H22 | Red Key parked | Parked |
| H24 | One mod update for held items, red poop and setting his health | V12 |
| H25, H26, H27 | Drop T5 and T3 (T16 instead); T4 and T8 parked until v27 is judged | T16 |
| H28 | Beam reflex: room check with v25, queued 12-24 | T9 |
| H29 | Spindown Dice first, then Glowing Hourglass | S15 |
| H30 | Grudge maze: leave it for now | C19 |
| H31 | Keeps off machines and beggars in fights | C26 |
| H33 | A win is when the game itself ends the run: he doesn't stop at Isaac or Satan, but goes on through the big chest | S29 |
| H34 | The user reviews about 100 choices first (V7), then plays the 24 gauntlets (V6). The review waits for S28, which changes many of those choices | V7, V6 |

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
| H18 | Lil Gurdy (`giveitem c384`) and Lil Abaddon (`giveitem c679`): hold fire, then let go after different times, and write down what you see. The mod doesn't log familiars | Whether letting go sets them off, or full charge does | C11 | todo; `tools.charge_spike` on branch `charge-items` measures it by itself once mod 0.4.3 is loaded | |
| H19 | If you come across them: a deal whose price looks unusual (code -10 in the logs, took one soul heart); Mama Mega, does a blast hurt him; a curse door from stage 7 on, half a heart or a full one | Guesses now in `HEALTH_PRICES`, `use.toml` and `rooms.toml` | S6, S2, S14 | todo, no hurry | |

## 1. Controller fixes (no training)

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| C10 | Tell red poop from normal poop | 3 hits in cleared rooms; the mod doesn't send the grid variant | Red poop hits | doing | v25 session, 12-24 |
| C11 | Let go of fire on purpose, for items that charge while he shoots and go off when he stops: Maw of the Void, Montezuma's Revenge, Lil Brimstone (user, 12-23). **Details: [task-details.md](task-details.md)** | Not blocklisted, so he takes them, but only sets them off by accident: v22 held fire for 2.4 s and then let go about twice per minute of combat | Damage per fight with each item, on vs off; no more hits per room | built on branch `charge-items` (mod 0.4.3, so not into `main` while evals play), tested offline only: `--release`, opt-in. Next, once the queue has no eval left (user, 12-27; that session waits for it, v22's endless run is the last): merge, load the mod, run `tools.charge_spike` (about 8 min), put its numbers in `charge.toml`, then measure with the item given (V5). He held none of the three items in 213,000 decisions of 12-25, so expect little in full runs | charge-items session, 12-27 |
| C15 | Slides (Poky, variant 1) lunge at him in cleared rooms | 9 hits in v25's cleared rooms | Hits in cleared rooms | todo: needs a design. 202 logged lunges show no clean trigger: mostly they don't lunge even when he is in line. 3 more hits 12-24 in one plate room (type 44) |  |
| C19 | Grudges (type 877) run along their row once he is within 25 units of its line | A teleporter maze on stage 5 ends in the same death in all 3 room sessions of 12-24: 4 full hearts in `puzzle` mode, two from Grudges, two from spikes | Grudge hits in `puzzle` mode | todo, left for now (user, 12-24) until the endless runs show how often it comes up. Skipping the plate is no way out: in the logged maze (`d.74`, stage 5) the only door stays shut until it is pressed, so he would be stuck for good. Left: time the crossings of the Grudges' rows, or bomb the door | v25 session, 12-24 |
| C26b | Keep off machines and beggars in fights, use them only in cleared rooms (user, 12-24; left over from C26) | The fighter still walks into them: 3 times in 14 sessions | Coins or health paid in fights | doing | v25 session, 12-24 |
| C22 | Super troll bombs still catch him, mostly in corners: he plans only 24 updates ahead | Offline 34 of 200 chases (61 before `56c9f10`); 14 full-heart hits in about 130 runs; then 12 hits (24 half hearts) in cleared rooms in 39 strategy runs (full-run scan, 12-25) | Super troll bomb hits | todo, high (user, 12-25). Tried offline without success (34 of 200 chases hit): keeping to the middle 31-35, looking 36 or 48 updates ahead 35 and 39. Next idea: routes with several turns |  |
| C30 | He stands still in a plate room when the plate nearest in a straight line is walled in, though pressing another would open the way | Gauntlet `g27-2` (`d.438`, v25, 12-25): all 1800 steps in `puzzle` mode, timed out | No timeouts in `puzzle` mode | built: he takes the plate with the shortest walk (`_next_plate`); test in `test_spikes.py` fails on the old code. Not seen in the game: whether the other plates open the walled one | plate-room session, 12-25 |
| C29 | Stuck in a stone turret room and shot from about step 470 on | Offline loop of C27, turret rooms 12/13/19/20 between doors 1 and 3, before and after C27 | Hits by stone shooters | todo, a decision: close it, or a timed crossing. Looked into 12-26, nothing changed. The dodger refuses the way across two rows of shooters, since no single follow-up move is safe for 24 updates; after `DODGE_LIMIT` (300 steps) he walks through and takes about one hit per crossing. The loop fires in a cleared room, which the shooters in the logs mostly stop doing, so only walks to an unpressed plate are real. **Recommendation:** close it unless such hits show up in the endless runs; then time the crossing, as for spikes that go in and out | night subagents session, 12-26 |
| C32 | Leftovers in a cleared room (fires, a fly) kept the fighter on, and it sees neither the hole nor pedestals: he fell down the hole past an unseen item, and swapped actives in passing | 21 of about 230 floors ended in fight mode on 12-24; seed 30QQ 6HWF left A Pony without a decision, D6 and book changed places 20 times (docs/spikes.md) | Floors left in fight mode; items left without a decision | built on `mod-next`: he keeps off the hole, off actives he would swap for, off choices and blocklisted items until the fight is over. In a room that isn't cleared the hole stays allowed (Mother) | user (seen in run 13 of the v26 eval) and v25 session, 12-24 |
| C33 | Friendly NPCs (My Shadow's chargers) counted as enemies outside the fighter: he fought them in every cleared room until `CLEAR_FIGHT_LIMIT`, up to 40 s each | User, 12-25; `20261225-224343-p8125` (v27, seed F3SL 87FM): 14,972 of 22,754 steps in cleared rooms had such a "target", 474 with the fix | No `combat` steps in cleared rooms with only friendly NPCs | built: `World.enemies` leaves out FRIENDLY ones; test in `test_agent.py` fails on the old code. In the endless runs from 12-25 23:42 on; seed F3SL 87FM comes up again there, to compare. Black Powder isn't involved: the mod doesn't send player creep | friendly-NPC session, 12-25 |
| C34 | Errands in cleared rooms with things that can't be killed (Slides, Wall Huggers). Best: learn to run them safely, timed to how these move. Until that works: skip coins, bombing and secret walls there, at least at low health (user, 12-25) | 41 hits by them in cleared rooms in 39 strategy runs, 18 in 66 without the layer. Deaths: FCSK 6SLF (6 half hearts on a secret-wall errand), VWRV H3D4 (coins between two Slides) | Hits by them in cleared rooms; errands done there | todo: learning to run them safely, needs a design. **The interim part is built** (12-26, `84cb3aa`), not seen in the game: in a cleared room with a live Slide, Poky, Eternal Fly, Wall Hugger or Stoney, at 6 half hearts or fewer (`[roaming] skip_at` in `health.toml`; the number is the session's, not the user's), no coins, tinted rocks, secret walls, or bombs for pickups, machines and shopkeepers. Still taken: hearts, items, keys, bombs, chests. Replays of both deaths: the coin and the secret wall there are left alone. C15 covers only the Slides' lunges | full-run scan, 12-25; night subagents session, 12-26 |
| C31 | Spiked rocks look like any other rock to the fighter (no channel in the observation) | 1 of 15 logged brushes on 12-24 was in a fight, 14 while bombing (fixed in `56c9f10`, newer than the code the running evals play) | Damage with source 0 within 40 units of a grid type 25 | built on `mod-next`: he keeps off them in fights, unless that gets him hit. A channel for the policy: with the next schema change | user (seen in run 13 of the v26 eval) and v25 session, 12-24 |
| C39 | Runs ended as `chest_unopened`. After Isaac and ??? the game ignores a touch made as the big chest appears, for as long as he stays on it (one Sheol case too). After 3 s on it he now steps two tiles off and walks in again | 31 of the first 204 runs with the layer on. Reproduced on game 1, 12-27: stuck at 10 units for 20 s, stepped off and back, the run ended | No `chest_unopened` in full evals. The four endless runs on `6e7e540` still have it: their wins and stage 11 are understated | built, and seen working in the game on Blue Baby's chest (game 3, 12-27); `chest_retry` counts it | oversee session, 12-27 |
| C40 | Poison Mind (301), Black Maw (225) and Black Bony (277) explode when they die, but aren't in `EXPLODING_ENEMIES`: the fighter's `explodes_on_death` reads 0 for them, and whole-room items don't wait for them. Table change only, same layout, no retrain | User's question, 12-27. Deaths with an explosion on the spot, 129 logged sessions: 170/176, 20/22, 175/185. Damage events with the first two as source and the explosion flag: 58 and 6. Poot Mine (875) 2/2, too few | Explosion hits per death of these types | todo: ask the user. It changes what the fighter sees, so not in the middle of a comparison |  |

## 2. Strategy: health and resources (no training)

The design is P and SPEC §10; the order of work is the M7 table in SPEC §16.

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| S26 | With the Polaroid always up to the Cathedral, with the Negative always down to Sheol (user's rule, 12-24) | 4 runs went on from the Womb, all down to Sheol: 3 with the Polaroid, 1 with the Negative | Stage type after stage 8 or 9 against the photo he holds | built (`7d07c49`, `8af1019`); **does nothing until mod 0.4.1 is loaded** (V12), since the mod didn't send the beam of light. With the Polaroid he waits up to 10 s for the beam. Without a photo he goes down, as before. He takes whichever photo is nearer, mostly the Polaroid (6 of 7), since both are worth 6 | v25 session, 12-24 |
| S31 | Weigh exploring the rest of a floor against its health cost, with S28's price for health: go on only while what the extra rooms are likely to give (items, hearts, pickups) is worth more than what they cost at his health and on this floor; judge again after each room (user, 12-25; replaces H21's "stays as it is") | Today one threshold, `explore_from = 6` half hearts (`config/rooms.toml`). Strategy runs, interim 12-25, 174 floors: 2.7 extra rooms per floor, 0.21 half hearts lost in each, net -0.4 per floor, an item per 11 rooms, no deaths there (`eval.full_clear`) | `eval.full_clear` (extra rooms, health and items by stage), health on entering the boss room, stage reached, on the same seeds as without it | built on `mod-next`, opt-in: `--weigh-explore`, or `+weigh-explore` on an `--arm` (`agent/exploring.py`, `[explore]` in `rooms.toml`). Offline it makes him explore more, not less: at 194 logged moments it never stopped him where the fixed rule goes on, and sent him on in 45 of the 72 where that stops, mostly with 3 to 5 half hearts on stages 1 to 3 (docs/spikes.md). Left: play it against the fixed rule, two arms on the same seeds, after the strategy verdict. It gets a queue protocol once the endless baseline has the strategy layer on. Expect a small effect: about one extra ordinary room per floor | S31 session, 12-25 |
| S30 | Look for the super secret room: always beside one ordinary room, mostly near the boss | He tried 2 such walls on 145 floors, with bombs to spare on 110. First guess right 49%, second 26% (265 floors, docs/spikes.md) | Super secret rooms found per floor, and what they held against the bombs spent | built on `mod-next`: with 2 bombs or more, none kept for a tinted rock, and the boss room known, up to 2 walls within 4 map cells of it | user (seen in run 13 of the v26 eval) and v25 session, 12-24 |
| S28 | One price for health, used for every trade: deals, black markets, curse and sacrifice rooms, spikes, blood machines, hearts for sale (user, 12-24) | Each place has thresholds of its own now, the same on floor 2 as on floor 4 | Logged choices replayed (`tools.decisions --check`), then health on arriving at stages 4 to 8, and stage reached | doing | v25 session, 12-24 |
| S29 | A win is when the game itself ends the run: through the big chest after Isaac or Satan, on to the Chest or Dark Room with the photo (user, 12-24) | Evals stop at the big chest and call it a win | Runs that go past stage 10, and `game_end` recorded once per win | doing. Results from before count wins by the old rule | v25 session, 12-24 |
| S27 | Left over from S6, S14 and S16: crawl spaces, the hatch under a bedroom's carpet, dice rooms, crane games, free uses while invincible, restock machines and black markets | He walks around or skips these now | Items and hearts gained per floor | todo. The first four wait for recordings (H10-H14). Plans and rules: S6 and S14 in `tasks-done.md` | |
| S12 | Run simulator to tune the planner's weights (P) | A basic version matched real survival, but no script for it was found | Tuned weights beat hand-set ones in the real game | todo, after S3-S6 | |
| S15 | Strong actives that need a skill of their own: Spindown Dice, Red Key, We Need To Go Deeper!, Dad's Key, Mr. Boom, Glowing Hourglass (user, 12-23). **Details: [task-details.md](task-details.md)** | He never presses them, so `item_values.toml` has them at 1 | Uses per run and what each brought | doing | v25 session, 12-24 |
| S17 | Alt path: Downpour, Mines, Mausoleum and their doors, mirror and mine rooms (user, 12-23: leave it for now) | – | Stage reached | todo, not soon | |
| S18 | Know what he holds, and value items by how they fit the build. The mod reports held items (id and count) and trinkets when they change (SPEC §10.1.1); then `item_values.py` adjusts an item's value for good and bad combinations | Each item has one fixed value, adjusted only for the state (health, flight already). He can't tell that a new item works well or badly with what he has | First, in logs: held list matches what he picked up. Then how often it changes a choice, whether the user agrees with those, and stage reached | doing: the mod part (held items and trinkets), mod 0.4.2 | v25 session, 12-24 |
| S19 | What seeing the whole floor costs him: `eval.full_clear`, also in the full-run report (user, 12-24) | 6 floors of game 2: net -1.3 half hearts per floor, no deaths. From stage 7 on he looked for a treasure room that isn't there: 3 runs of 3 died, fixed (`docs/spikes.md`) | Health on entering the boss room, items, stage reached, with `explore_from` at 6 against 99 | report built, 12-24. Next: full runs with the strategy layer to feed it | v25 session, 12-24 |
| S21 | Coins stay unused | 45 at one death and 67 on stage 6 of another run (game 2, 12-24), nothing in the shops was worth buying to him. Strategy runs of the 12-25 scan ended with 99, 84, 81, 67 and 67 coins | Coins left at the end of a run; stage reached | todo, a decision on the values in `shop.toml`, after the `strategy` runs | |
| S22 | A price paid with spikes (-10) can hurt twice before the item comes; it is valued as one soul heart | Seen once, in human play | Health paid against the price expected | todo, see it once more first | |
| S23 | General loop breaker: count an errand trip as used when he gives it up on the way, not only on arrival | Proposal after `tests/floor_sim.py` (`docs/spikes.md`). The catch: a trip interrupted for a good reason counts too | Floors stuck in the simulator, stuck runs | todo, a decision | |

## 3. Training and the sim

One bet at a time, each judged on endless as well as rooms. The survival model that ranked these is in `tasks-done.md` ("Where things stood").

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| T18 | Train v27 on sim v1.18 | v26 got better in the sim, not in the game: the sim had weak bosses, too many lasers and long warnings (T7) | Sim v1.18's fixed rooms (v25 75.0% cleared, 1.97 hits per room; v26 78.3%, 1.93; v22 69.8%, 2.30), then the game against v25 on the same code | doing: `ppo-v27-600m` from v25, lr 1e-4, 600M steps, since 12-24 11:05. The laptop was shut down at 406M steps; the rest ran as `ppo-v27b-194m` (from its last weights, lr from 3.2e-5), done 21:26. **Sim, same 1024 rooms:** 77.2% cleared, 1.83 hits, 13.0% deaths (v26 78.3 / 1.93 / 14.3, v25 75.0 / 1.97 / 14.8, v22 69.8 / 2.30 / 17.7). Runs of 8 rooms on one health bar: 2.76 cleared (v26 2.50, v25 2.36, v22 1.80). Better at health, level with v26 on clears. v27's game results (12-25): gauntlet 4.92 of 8 rooms against v25's 4.10 (p = 0.029) and v22's 4.00 (p = 0.019), **clearly better**; room check 1.38 hits per room against 1.57 and 1.67, no clear difference. Endless is due, on the new code after the merge | v25 session, 12-24 |
| T14 | Make standoffs cost something in training: he stays off and hurts nothing, mostly near Hosts | Sim: 40% of corridor rooms with Hosts unfinished at 120 s. Game: `approach` had to step in in 6% of v22's fights. Waiting is nearly free (SPEC §16 v1.16) | Sim rooms unfinished at 120 s (v25 5.8%) with no more hits per room; then `approach` use in the game | doing: v26 trained, better in the sim (unfinished 3.5% against v25's 5.7%, 8-room sequences 4.14 rooms against 3.60), no clear difference in the game: room check 1.47 hits per room against 1.53 (p = 0.65), gauntlet 6.69 of 8 rooms against 6.81 (p = 0.71), `approach` in 5.0% of the gauntlet's fights against 5.7% (v22 10.8%). endless done 12-25 (75 runs): stage 3.87 against v25's 3.48 on the same seeds (p = 0.10, likely 0.04 worse to 0.84 better; v25's runs are from older code), 3.13 for v22 (p = 0.02). The default stays v25 | v25 session, 12-24 |
| T9 | Vis reflex: step off the line when the charge starts (R) | Still in line for 43% of 81 beams | Vis hits | built (`a0f83ae`, `agent/beams.py`, opt-in with `--beams`). Replaying 87 logged charges with v22: a beam touches him in 31 without it, 10 with it. Room check with v25, 12-25: 1.35 hits per room against 1.57 without (p = 0.20, likely 0.08 worse to 0.53 better; against v22 p = 0.065). Not clear, so it stays opt-in; settling it takes more rooms (size with `eval.power`). Policies trained on schema v8 see the line themselves | v25 session, 12-23 |
| T11 | Charge weapons as the main attack: Brimstone, Mom's Knife, Monstro's Lung, later Chocolate Milk, Tech X and the rest (user, 12-23; SPEC §8 and M6). **Details: [task-details.md](task-details.md)** | All blocklisted: he holds a direction and never releases on purpose. Brimstone, the Knife and the Lung were on 0 pedestals in the 100-run log, so the gain is small until he takes deals (S6) | Room suite with the weapon given, against the same rooms with normal tears | todo. Try the scripted version first | |
| T12 | Homing beams (Vis Versa): show the policy the bent beam, and add bending beams to the sim | A third of the laser hits in rooms-wide (16-18 of 54-60), all in r009. The mod only sent a straight line; 0.3.7 sends points along it (`pts`) | Hits in r009 | todo, first step done 12-24: `pts` is right. All 82 observations of Vis Versa's beam in v26's room check have it; at the 6 hits he was 14 units from the points (median) but 28 from the straight line the policy sees. Next: encode the bent beam, then add bending beams to the sim | v25 session, 12-24 |
| T16 | Boss rooms and spawns in the sim: a shot speed of their own for bosses, fewer companions, enemies that split or spawn others in normal rooms | A sim boss room starts with 6 enemies, a real one with 1-2; 23% of the enemies in logged normal fights turn up later, none in the sim (T7, `docs/spikes.md`) | `eval.fights --compare` | doing | v25 session, 12-24 |
| T19 | Long boss beams that stay on and turn slowly, in the sim as a generic attack: he learns to leave the beam, not just its first line | The Frail (`pin/2`): 0 won of 5, entered at about 5.6 half hearts, all 5 runs ended there. 27 beam hits, 13 within 2 s of the one before (full-run scan, 12-25) | Sim rooms with such beams; The Frail and other beam bosses in full runs | todo, for a run after v28. Checked 12-26: `--beams` (T9) barely helps, 18 of 20 beams still touch him against 19 (docs/spikes.md) |  |
| T20 | Bosses that patrol along a wall, with contact damage, in the sim as a generic movement: he learns to keep away from that wall | The Haunt: 3 won of 8, about 6 half hearts per fight. All 19 contact hits of its last phase came in the strip along the top wall, where he spent 38% of that phase (same scan) | Contact hits by such bosses in the sim; The Haunt in full runs | todo, for a run after v28 |  |

## 4. Measuring

| ID | What | Why | Judge by | Status | Who |
|---|---|---|---|---|---|
| V12 | Load the next mod version. Branch `mod-next` has 0.4.1: the beam of light and the photo he holds (S26) | `mod/` is what the running games load, so mod changes wait on the branch until no job is playing | `hello` says 0.4.1 in both games; `lights` in the log after It Lives | built, tested in the fake game. Next: pause the queue (`give`), merge, `luamod isaac_agent` in both games, `resume`. Do it before the next endless jobs. C10, S18 and V4 can go in the same version (H24) | v25 session, 12-24 |
| V4 | Late starts: runs from stage 4-5 with the items and health of real runs | 19% of v22's runs reach stage 5 | Late-floor numbers from 25 runs | doing: a mod command that sets his health, mod 0.4.2. First step done 12-24: `eval.arrivals`, 53 real states at stage 4, items included (`docs/spikes.md`). Next: runs from those states | v25 session, 12-24 |
| V5 | Item trials: the same 20 rooms with and without an item | No way yet to tell whether a charge rule or an item helps | Finds a known strong item | todo, with C11 | |
| V6 | The user plays the 24 gauntlets once | Shows where the bot is far from a person | – | todo, after V2 (needs the user, 1-2 h, can be split): `eval.run_rooms --human --suite eval/suites/gauntlet.toml` |  |
| V7 | Offline review of the planner's choices, then the 2 x 2 test with `ppo-seq1` | One set of runs answers both questions | SPEC §14.4 | todo. The 2 x 2 test was dropped with `ppo-seq1`; the on/off test is the `strategy` protocol, playing since 12-24 (v25). Next: a blind review of about 100 decisions (needs the user) |  |
| V13 | More than two games: up to four (`docs/several-games.md`; user's decision, 12-24). Games 3 and 4 keep their saves in Documents, outside Steam's three slots | More jobs at a time; about 0.3 of a core and 1.4 GB of reserved memory per game with its eval | The launcher's check finds the local saves in the real game; then fps of 3 and 4 games at least 28 updates/s | built 12-24, in `main`. Game 3 works in the real game: it loaded its own saves, and three games at once made 28.9, 28.3 and 29.4 updates/s (2.4 min, training in WSL going). Steam Cloud was still on after game 3 closed. Since 22:20 on 12-24 game 3 plays queue jobs, at 30.0 updates/s beside 29 in the other two. Left: a fourth game. After that, to gain more: play one long job in several games (now a job is never split) | parallel games session, 12-24 |
| V14 | Queue watchdog: also unstick a game that died while the runner was restarting. `press_space.ps1` finds a game by its live connection and the runner only presses for a game it has seen connected, so a game on the death screen waits for ever; fall back on the process id in `data/games/<n>.json` | On 12-24 at 13:49 game 2 was in a fight when the runner was restarted; Isaac died and it stood still until a hand-sent space at 13:54 | Test: a restarted runner with a known process and no connection presses space, and never in another game's window | built, merged into `mod-next`; the script told games 1 and 2 apart when it was run (12-24 22:16). The case itself hasn't come up again. Until it is in `main`: pause with `give` and let the run end before restarting the runner | v25 session, 12-24 |
| V17 | An interrupted eval counts on: "seed 21/75" instead of "1/55" | User, 12-24 | The status line after a restart | built on `mod-next` (`--played`, sent by the queue). Jobs added from older code still count from 1 | user (seen in run 13 of the v26 eval) and v25 session, 12-24 |
| V23 | The interim look with no finished baseline says "the baseline played without the strategy layer": the baseline is just empty (`with_abilities([])` is False). Say there is none, and look once it exists | The three endless jobs of 12-25 23:42 all logged it at 25 runs. v25's run is the baseline, so v27 and v28 may get no early stop at 50; the final verdicts are not affected | The message, and a look at 50 | todo | |

## Parked

- **Penalty shaping (T4) and the sim curriculum (T8):** until v27 shows whether the fitted sim carries over (user, 12-24). Rows below.
- **Red Key (part of S15):** the most work of the strong actives, for a rare item (user, 12-24).
- **A local LLM or trained strategy model during play:** only if the gate at the end of M7 (SPEC §16) shows the planner making mistakes a table can't fix (P).
- **Late-boss practice** (It Lives!, Isaac, Satan: 4 wins in 26): hardly any run gets there.
- **More steps on an unchanged sim, or a new network design:** see v24 above; no evidence that the network is the limit.
- **Preferring damage items to lower hits:** R argues for it; E's logs don't show it (0.57 / 0.76 / 0.67 damage per fight at low / middle / high DPS).

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| T4 | Keep-away shaping, or a hit budget (PID-Lagrangian) instead of a fixed penalty (R) | v23's fixed -2 didn't work | Close-range time, contact hits | todo, with or after T2 | |
| T8 | Curriculum over sim settings (PLR/ACCEL) (R) | Research only | Sim test set, then rooms-wide | todo, after T7 | |
