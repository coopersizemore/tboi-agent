# Task list

What to try next, and why. Shared by the user and every Claude session, so nothing gets lost between them.
Goal: finish Isaac runs. The number that matters is **how far `eval/suites/endless.toml` runs get**; the room suites are a regression check.

Sources (`reports/` and `research_notes/` are local only, not in git): `reports/Endless eval - why 100 runs died.md` (**E**), `reports/Isaac agent combat and strategy roadmap.md` (**R**), `reports/Agent strategy - options and recommendation.md` (**P**, the agreed strategy plan; its own S0-S6 are different numbers), `docs/spikes.md`, `eval/ledger.md`.

## How to use this

- **Starting a task:** set its status to `doing` and fill in *Who* (session topic and date) before touching code. If it's already `doing`, ask the user first.
- **Finishing:** put the result in *Notes*, set the status, and move finished rows to "Done". Details go in SPEC or `docs/spikes.md`; keep one or two lines here.
- **Needs a person** (trying it in the game, a recording, a decision): add an H row under "Needs the user".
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

## Needs the user

Things only the user can do: try it in the game, record a few minutes, or decide. Added 12-23 by the abilities session. When a row is done, write what you saw in *Result* (or tell a session). The logs hold the details, so the time and what looked wrong is enough.

**Before you start**
- An endless eval was using the game on 12-23 (T1). Wait until it's finished: a recording or another bridge would break it.
- **Recordings (H10-H17)** work with the mod in the game now or the new one: `uv run python -m bridge.server --mode record`, then play. Lines typed in that terminal go to the game's console. Give yourself what you need: `giveitem c<item id>`, `spawn 5.100.<item id>` (a pedestal), `spawn 6.<variant>` (a machine or beggar), `spawn 5.30.1` (key), `spawn 5.40.1` (bomb), `stage 3` (a new floor). Only `giveitem c...` and one enemy `spawn` were tried so far; if a code fails, say so. Unseeded run, one topic per session if you can, and note the session's folder name.
- **Trying what is built (H2-H8)** needs mod 0.4.0 in the game: `luamod isaac_agent` in the console, or restart the game. The status line on screen and `hello` in the log show it's connected.

**First: getting it into the game**

| ID | What to do | Why | Status | Result |
|---|---|---|---|---|
| H1 | Merge `strategy-abilities` into `main` | Nothing in S1-S7, S9-S11, S13, S14, S16 has run in the real game | done, 12-23 (`fcffa34`) | On `main`, mod 0.4.0. The game still runs the old mod until `luamod isaac_agent` or a restart: not while an eval is playing. Endless runs in the eval queue leave the strategy layer off (`abilities` in `eval/protocols.toml`) |

**Watch the bot: built, never seen in the game**

`python -m agent.run --task play --policy <path to runs/ppo-v25-1200m/best.npz>`. Use F5 to take over, and give items or spawn things to reach a situation faster.

| ID | What to do | What should happen | For | Status | Result |
|---|---|---|---|---|---|
| H2 | Give him an active, a card and bombs. **Do this one first** | He really presses the buttons: the item goes off, the card is used, a bomb is laid, each once and not twice | S1; everything below depends on it | done, 12-24 | Active and bombs work: D6 pressed once, full to empty, Ipecac became Seraphim; 11 bombs laid, one per press. The card was used in the next run |
| H3 | Let him clear a floor with 3+ bombs, ideally with a tinted rock, a way blocked by rocks, or a pickup behind rocks | He bombs the right rock, gets clear of the blast, then collects. He looks for a secret room at a sensible wall | S3, S4, S9, S16 | partly done, 12-24 | Tinted rock bombed, 5 pickups behind rocks reached, no hit from his own bombs. A blocked way (TNT wall, C12) not seen yet |
| H4 | Let him into a shop with 15+ coins, and into a devil room | Walking onto it buys it. He takes the best thing, leaves 2 full hearts after a deal, and doesn't brush against deals he doesn't want | S6 | done, 12-24 | Shop: a heart for 5 coins. Devil room: took Guppy's Collar, kept 3 hearts, left the other deal. **Bug, fixed:** he then stood there 6 minutes, as the door back calls the boss room an ordinary one |
| H5 | Give him keys next to a golden chest, a red chest and a key block | He opens them, steps away from a red chest's bombs, and doesn't shove a locked chest around | S16 | partly done, 12-24 | 4 chests opened. Red chest and key block not looked at |
| H6 | Watch one of each when it comes up: curse, challenge, sacrifice, library, vault or arcade, bedroom, error room | He goes in at sensible health, does something useful and gets out again. Worst case to look for: stuck in a room, or walking in and out of a curse door | S14 | partly done, 12-24 | Sacrifice room: spent soul hearts and gave up after 2 uses, both fixed; watch it once more |
| H7 | Spawn a beggar (`6.4`), blood machine (`6.2`) and fortune teller (`6.3`) near him, with coins and red hearts lying around | One bump, one payment. He stops at 15 coins (beggar), and gives health only if hearts lie around to restore it | S14 | todo | |
| H8 | Find a "?" item: a floor with Curse of the Blind, or a treasure room with a "?" choice. Also look whether the curse hides shop items | He treats it as unknown and takes it. Tell a session the time, so the log can be checked for `blind` = true | S13 | todo | |

**Record or check: needed before these can be built**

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

**Decide**

| ID | Question | Now | For | Status | Result |
|---|---|---|---|---|---|
| H20 | From Depths on, may a deal for one of the very best items (worth 9-10) leave him with 1 heart? | No, 3 hearts must be left there | S6 | todo | |
| H21 | Is seeing the whole floor before the boss worth the extra fights? Best answered after watching a few floors | Yes, with 3+ hearts (`explore_from` in `rooms.toml`; 99 turns it off) | S14 | todo, after H6 | `eval.full_clear` measures it now (S19): 6 floors so far, net -1.3 half hearts per floor. Off from stage 7 on |
| H22 | Is Red Key worth building? It needs routes through rooms that didn't exist before | Last in S15, not started | S15 | todo | |

Other rows that wait for the user: T5 (takeover play), V6 (playing the gauntlets, after V2).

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
| C19 | Grudges (type 877) run along their row once he is within 25 units of its line | A teleporter maze on stage 5 ends in the same death in all 3 room sessions of 12-24: 4 full hearts in `puzzle` mode, two from Grudges, two from spikes | Grudge hits in `puzzle` mode | todo, needs an idea. Skipping the plate is no way out: in the logged maze (`d.74`, stage 5) the only door stays shut until it is pressed, so he would be stuck for good. Left: time the crossings of the Grudges' rows, or bomb the door | v25 session, 12-24 |
| C20 | With two boss rooms on a floor (Curse of the Labyrinth), go back to the one with the way down | 12-24, seed F3SL 87FM, stage 7: he left the second boss room for hearts, then walked between the first one and the room next to it until stopped | Loops | done (`7322a72`): boss rooms he waited in for nothing no longer count as the way down; the endless eval ends a run as `stuck` after 60 room changes among 4 rooms or fewer. Then a floor simulator (`tests/floor_sim.py`) found five more dead ends, fixed (`70b9171`): 56 of 600 made-up floors stuck → 0. Two of those also apply without the strategy layer, only where he would have stood still. Not yet played | v25 session, 12-24 |
| C21 | Brushes spiked rocks (grid type 25) when he places a bomb beside them | 20261224-051906 f65065 and f65188: 4 half hearts in one secret room | Damage in `bomb` mode | done (`56c9f10`, `b77f2c1`): the dodger and the choice of bombing spot keep off spiked rocks (they hurt outside bombing too, 4 hits logged); offline 137 → 0 of 300 walks touch one. Bridges made of a spiked rock count as spikes (a full heart per crossing, 3 of 3). Also: keeps off all poop, since red poop can't be told apart (6 hits on 12-24; offline 34 → 3 of 258 walks); troll bombs go off from age 44 on; super troll bombs follow him; blue and purple fires can't be shot out and count as walls. Results before and after differ in the controller. Not yet played | v25 session, 12-24 |
| C22 | Super troll bombs still catch him, mostly in corners: he plans only 24 updates ahead | Offline 34 of 200 chases (61 before `56c9f10`); 14 full-heart hits in about 130 runs | Super troll bomb hits | todo. Tried offline without success (34 of 200 chases hit): keeping to the middle 31-35, looking 36 or 48 updates ahead 35 and 39. Next idea: routes with several turns |  |
| C23 | Long `approach` stretches against Hosts | v26, 20261224-061631-p8125, stage 3, room 147: 870 steps | `approach` steps per fight | done (`b02c82e`): his own shots kept Hosts shut. A closed one opened after about 500 updates while tears kept hitting it, after 49-76 with him near and not firing (logs, not an experiment). `approach` now holds fire while nothing can be hurt. Also: an old walk's clock called him stuck on his firing spot (13 cases). Applies without the strategy layer and in room evals. Not yet played: check `approach` steps and hits by type 27 | v25 session, 12-24 |
| C24 | Crash in the timed-spikes route search: a waiting time overwrote the grid's width, and a route ran through an open door off the grid | 12-24 07:37, v26's endless run 5 on stage 5 (20261224-061631-p8125); the queue started the job again and replayed the seed | Crashes | done: replaying the log crashes the old code, not the new. In `a4e6174` and every version since `37a6fc5`, so the jobs of that night can hit it again | v25 session, 12-24 |
| C25 | Beams of what can't be killed (Brimstone Heads, type 203) in cleared rooms | 3 hits on stage 10, 12-24, seed FARS AC1Q | Hits by type 203 | done (`0a5436b`): learned from the animation like stone shooters' shots, and beams hurt about 10 updates past their timeout. Offline 9 → 0 hits in 120 crossings. Of the 3 logged hits the first volley and one behind a head's corner remain. Not yet played | v25 session, 12-24 |
| C26 | Brushes a blood donation machine while collecting | v26, 20261224-073746-p8125, stage 1: 4 half hearts in one room | Machine hits outside play | done (`0a5436b`): keeps off machines and beggars outside fights unless he plays one. During fights the fighter still touches them (3 in 14 sessions). Not yet played | v25 session, 12-24 |
| C27 | The dodger expects corners of solid tiles to stop him where he slips past | Third beam hit of C25; `56c9f10` worked around the same error for spiked rocks | Path model against logged walks | done (`3bd1931`): the path model is now a circle of his full radius that corners turn aside. Where the two models differ, on 7 held-out sessions, errors over 8 units went from 43% to 15%. No clear change in offline hits (docs/spikes.md). Not yet played | v25 session, 12-24 |
| C28 | Bombs his way to loot at one heart left | 12-24, strategy run 3 (FARS AC1Q) died on stage 10 touching a spiked rock on such a trip | Deaths outside fights | decided 12-24 by the user: no, he keeps bombing for loot at one hit left | v25 session, 12-24 |
| C29 | Stuck in a stone turret room and shot from about step 470 on | Offline loop of C27, turret rooms 12/13/19/20 between doors 1 and 3, before and after C27 | Hits by stone shooters | todo, low | |
| C11 | Let go of fire on purpose, for items that charge while he shoots and go off when he stops: Maw of the Void, Montezuma's Revenge, Lil Brimstone (user, 12-23). **Details under section 3, with T11** | Not blocklisted, so he takes them, but only sets them off by accident: v22 held fire for 2.4 s and then let go about twice per minute of combat | Damage per fight with each item, on vs off; no more hits per room | todo. Needs a mod change: it doesn't send which items he holds | |

## 2. Strategy: health and resources (no training)

The biggest lever after the controller fixes. The bot can't press the bomb, active-item or card button today.
The design is P and SPEC §10; the order of work is the M7 table in SPEC §16.

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| S1 | Mod `press` command for bomb, active and card/pill (R) | Blocks S2-S4. [VERIFY] a 2-update press works in the game | In-game spike | done: all three buttons work in the game (12-24; 5 of 5 card or pill presses emptied the slot) | abilities session, 12-22. Mod 0.4.0, `act.press` |
| S2 | Rules for actives, cards and pills, starting with the D6 | Active fully charged at the end of 99% of floors, D6 still held on 69%, card or pill held on 48% | Uses per floor; stage reached | built | abilities session, 12-22 (worktree `strategy-abilities`). `agent/use_items.py`, rules in `agent/config/use.toml`. Unlisted items are never used. Tough fights go by learned cost per enemy type (`tools.danger`), not by count. Dagaz waits for a curse, health items until they fit, Hagalaz is used on tinted rocks, room-wide damage waits until no exploding enemy is within 3 tiles. Book of the Dead and reversed Death wait for 3 kills in the room |
| S3 | Bomb tinted rocks for soul hearts | 2 / 3.9 / 6.3 bombs unused after stages 1 / 2 / 3 | Soul hearts per floor | built | abilities session, 12-22 (worktree `strategy-abilities`). Tinted rocks still stood on 65 of 250 endless floors |
| S4 | Bomb a way out when the only route is blocked | Run 67, holding 16 bombs | Stuck runs | built | abilities session, 12-22 (worktree `strategy-abilities`). `agent/bombing.py`; shoots a TNT barrel first if that opens the way. Doors given up on are tried again before idling. Run 67's exact room was not found |
| S5 | Go back for hearts before the boss at 3 half hearts or less | Boss wins 63% at 3 or less, 89% above. But hearts left behind are only about 0.4 per floor | Health on boss entry | built | abilities session, 12-22 (worktree `strategy-abilities`). Goes back when below full before the boss, at once at 3 half hearts or less. Leaves hearts that would mostly be wasted unless health is low. Replay: 27 trips in the 100-run log |
| S6 | One purchase decision for everything with a price: shop items, hearts, bombs, keys, and devil deals. "I have these resources, these things are on offer: which do I take?" **Details below the table** | The bot never buys anything. A shop was seen on 174 of 250 floors, unlocked on floor 1. Coins at floor end reach 5+ on 8% / 33% / 49% / 73% of stages 1-4, 15+ on 7 of 250 floors. A devil room opened on 22 floors, 20 of them stage 2 | What it bought and at what health; then stage reached | built; first shop heart and devil deals in the game 12-24. Paying with spikes (price -10) no longer counts as a hit, in any room; container prices make no damage event | abilities session, 12-23. Parts 1-3; 4 not built |
| S7 | `FloorDB`: remember pickups, shops and machines in rooms already left (R) | Needed for S5, S6 and secret rooms | – | built | abilities session, 12-22 (worktree `strategy-abilities`). `FloorMap` keeps each room's last view, pickups and slots included |
| S9 | Secret rooms, found the way a player would (D4): score empty map cells by their known neighbors, check the wall is reachable, bomb it. Rules in `research_notes/Isaac agent combat and strategy roadmap/isaac_high_level_mechanics.md` Q1 | Many unused bombs | Found / existing | built | abilities session, 12-22 (worktree `strategy-abilities`). `agent/secrets.py`, checked with `tools.secret_eval`: first guess right 62% with 3+ rooms touching. 2 tries per floor, one bomb kept |
| S10 | Decision log and the option/planner interface, with today's rules as the first chooser (P) | Everything below plugs into it | Same choices as today in replayed logs | built | abilities session, 12-22 (worktree `strategy-abilities`). `agent/strategy/options.py` and `rules.py`; menus for route, pedestals and item use, logged to `decisions.jsonl` (`tools.decisions`). Same as before on all 523,885 steps of the 100-run log. S11 plugs in as a `Chooser` |
| S11 | Written item table: take, skip, reroll, swap (P) | D6 never used; 40 of 100 runs swapped it away, often for a quality-0 item | D6 kept, average quality of items taken | built, user's first corrections in (12-23) | abilities session, 12-22 (worktree `strategy-abilities`). `agent/config/item_values.toml`: 0-10 for all 721 items, with a reason each. Rerolls below 4 (logged average: 3.5 in treasure rooms, 5.2 after bosses), swaps an active only for one worth 2+ more, takes the best of a choose-one group. On the 100-run log it never gave the D6 away for an item it could see. Quality of items taken falls (2.62 to 2.42) because it keeps useful low-quality ones, so judge by value and stage, not quality. One-use actives (Mama Mega, Pandora's Box, Mystery Gift) are used on the spot and the old active taken back; Void and Abyss swallow poor items; Flush and Sharp Straw are fight items; Eden's Soul is used once charged |
| S12 | Run simulator to tune the planner's weights (P) | A basic version matched real survival, but no script for it was found | Tuned weights beat hand-set ones in the real game | todo, after S3-S6 | |
| S13 | Hide what a player couldn't see under Curse of the Blind | Confirmed: the real item id is in the logs under the curse | Same choice whatever the item is (tested) | built | abilities session, 12-22 (worktree `strategy-abilities`). `World.pickups` gives "?" items no id, so no rule and no decision log sees one. Also covers the "?" choice in some treasure rooms (mod 0.4.0 compares the sprite). He takes unknown items, and takes his old active back if the swap was bad. **Sprite check still to be seen in the game** |
| S19 | What seeing the whole floor costs him: `eval.full_clear`, also in the full-run report (user, 12-24) | 6 floors of game 2: net -1.3 half hearts per floor, no deaths. From stage 7 on he looked for a treasure room that isn't there: 3 runs of 3 died, fixed (`docs/spikes.md`) | Health on entering the boss room, items, stage reached, with `explore_from` at 6 against 99 | report built, 12-24. Next: full runs with the strategy layer to feed it | v25 session, 12-24 |
| S20 | Card or pill swapped by walking over another one | 45 times in all play logs | Swaps for something worse | built (`5cd3602`, user's rule): a card or pill he would swap his own for is walked around, in fights too. Not yet played | v25 session, 12-24 |
| S21 | Coins stay unused | 45 at one death and 67 on stage 6 of another run (game 2, 12-24), nothing in the shops was worth buying to him | Coins left at the end of a run; stage reached | todo, a decision on the values in `shop.toml`, after the `strategy` runs | |
| S22 | A price paid with spikes (-10) can hurt twice before the item comes; it is valued as one soul heart | Seen once, in human play | Health paid against the price expected | todo, see it once more first | |
| S23 | General loop breaker: count an errand trip as used when he gives it up on the way, not only on arrival | Proposal after `tests/floor_sim.py` (`docs/spikes.md`). The catch: a trip interrupted for a good reason counts too | Floors stuck in the simulator, stuck runs | todo, a decision | |
| S24 | Curse rooms: do they pay? | 13 logged strategy runs (12-24). Stages 1-6: 31 visits, 51 half hearts at the doors for 16 of soul, 1 container, 1 item, 21 coins, 7 keys, 3 bombs; 15 brought nothing. Stage 7 on: 6 visits, 22 half hearts for 2 of soul, 9 coins, 3 keys, 1 bomb | Health lost at curse doors, stage reached | built (`5cd3602`, user's rule): none from stage 7 on, unless the way in costs nothing (through a secret room's wall). Not yet played | v25 session, 12-24 |
| S25 | A red heart stays when he pays for a deal | User's rule, 12-24: always, unless there are plenty of soul hearts (6 half hearts left) and the item is very good (worth 8 or more) | Deals that leave him on soul hearts alone | built (`5cd3602`), `[deal]` in `shop.toml`. Not yet played | v25 session, 12-24 |
| S14 | Special rooms: planetarium, dice, vault, arcade, curse, challenge, sacrifice, library, bedroom, miniboss, error and the rest, with their machines and beggars. **Details below the table** | The bot enters only normal, treasure, boss and opened secret rooms. Curse rooms were seen on 168 of 250 floors, sacrifice on 46, challenge on 38, the others on 28 or fewer each | Per room type: health in, health out, what it got | built, merged 12-23; not tried in the game. Left over: crawl spaces, see "Built" below | special rooms (abilities session), 12-23 |
| S15 | Strong actives that need a skill of their own: Spindown Dice, Red Key, We Need To Go Deeper!, Dad's Key, Mr. Boom, Glowing Hourglass (user, 12-23). **Details below the table** | He never presses them, so `item_values.toml` has them at 1 | Uses per run and what each brought | todo. Start with Spindown and Hourglass | |
| S17 | Alt path: Downpour, Mines, Mausoleum and their doors, mirror and mine rooms (user, 12-23: leave it for now) | – | Stage reached | todo, not soon | |
| S16 | Chests of every kind, and spending bombs and keys to reach pickups: bomb the rock in the way, open key blocks (user, 12-23). **Details below the table** | On 250 floors he left 54 golden chests (8 he could walk to with a key in hand) and 151 rooms with a pickup one bomb away, while holding a bomb each time | Chests opened and pickups gained per bomb and key; treasure rooms missed for lack of a key; then stage reached | built, merged 12-23, all 6 parts; not tried in the game. See "Built" below | abilities session, 12-23 |
| S18 | Know what he holds, and value items by how they fit the build. The mod reports held items (id and count) and trinkets when they change (SPEC §10.1.1); then `item_values.py` adjusts an item's value for good and bad combinations | Each item has one fixed value, adjusted only for the state (health, flight already). He can't tell that a new item works well or badly with what he has | First, in logs: held list matches what he picked up. Then how often it changes a choice, whether the user agrees with those, and stage reached | todo. Mod part first and early: a raw-only addition (`MOD_VERSION`, not the schema), and sessions without it can't be filled in later. [VERIFY] `GetCollectibleNum`, and how to catch rerolls that leave the count the same. Combinations: start with a short written list of the ones that matter for this bot | |

### S6 in detail: one purchase decision

Today anything with a price is ignored (`ItemPolicy.wants`). The plan is one decision for all of it, not a rule per shop item. Counts below are from the 100-run endless log (12-22). Rules marked [wiki] come from wiki.gg and haven't been checked in the game.

**Question.** Given his resources and everything on offer in this room, which set does he buy, and in what order? "Nothing" is always an option.

**What goes in**

| | |
|---|---|
| Resources | Coins, bombs, keys; red, soul, black and bone hearts, empty containers; the active and its charge; card, pill and trinket slots |
| Offers | Each priced pickup: what it is, its price, whether taking it removes others (`options`). An item shown as "?" stays unknown (S13) |
| Situation | Stage, boss alive or dead, locked rooms known on this floor (treasure, planetarium, vault), blocked ways or tinted rocks that want a bomb, whether a later shop is likely |

**The user's decisions (12-23)**
- *Health after a deal:* at least 2 full hearts, soul hearts included. 1 is enough for the very best items (worth 9-10). 3 from Depths on.
- *First devil room:* go in and look, and take a deal that passes the health limit.
- *Later shops:* worth a key with 5+ coins, or 3+ when missing health, once the treasure room is taken care of.
- *Item or heart:* an item worth 6+ comes first when he has more than 2 hearts. At 2 or fewer, hearts first.

**Prices**

| Where | Price |
|---|---|
| Shop [wiki] | Red heart 3; soul heart, bomb, key, battery, pill, card 5; grab bag 7; item 15 (some actives 10). Sale: half. Restock machines raise prices |
| Getting in [wiki] | The first floor's shop is free, later ones take a key. No shops after Depths |
| Devil room | Negative price codes: -1 one container, -2 two, -3 three soul hearts, -4 one container and two soul hearts, -5 spikes, -6 the soul, -7 / -8 one / two soul hearts, -9 one container and one soul heart, -1000 free |
| Angel room, free pedestals | 0: the same decision with nothing to pay |
| Black market | Health, as in the devil room |

**How to choose**

1. **Value of an offer**, in the points of `item_values.toml`:
   - Items: `ItemValues.worth`. "Of no use before S6" entries (Steam Sale, coins, Goat Head and so on) need new values once this works.
   - Hearts: what they would really add (`red_missing`, `heart_room`), and more when health is low or the boss is next. A red heart at full health is worth 0.
   - Key: high with none left and a locked treasure room or planetarium known, low with 3 or more.
   - Bomb: high with none left and a tinted rock, a likely secret room or a blocked way known.
   - Battery: only if the active is worth charging and empty. Cards and pills: only into a free slot.
2. **Cost of a price**, in the same points:
   - Coins cost little: they are only good for this shop, a later one or an arcade. So spend rather than save, unless something worth more is just out of reach and another shop is likely.
   - Health costs more the less is left. Containers cost more than soul hearts, because they are gone for good.
3. **Hard limits**, before any scoring [DEFAULT]: the health left after a deal (the user's decision above). Never the last key if the treasure room is still locked. Nothing on the blocklist.
4. **Pick the set** with the best value minus cost that he can afford. With 8 offers at most there are 256 sets, so try them all. Buy the best one first, then decide again, since prices and stock can change.
5. **Reroll** with a D6 is on the same menu. It doesn't keep the price (user).

**Examples to use as tests**

| He has | On offer | Choice |
|---|---|---|
| 5 coins, 1 heart left of 3 | Red heart 3, soul heart 5, bomb 5 | Soul heart: the same health now, and it leaves room for red hearts lying about |
| 6 coins, full health, no key, treasure room locked | Red heart 3, key 5 | Key |
| 15 coins, half a heart | Item worth 6 for 15, red hearts 3 | Red hearts first, whatever the item is |
| 3 containers, all full, no soul hearts | Deal worth 9 for 2 containers | Yes: it leaves 1 heart, enough for the very best only. Worth 8: no |
| 4 containers, all full | Deal worth 9 for 1 container | Yes |

**Going there.** A shop is worth a trip if something he would buy costs no more than he has. Unseen, assume hearts, a bomb or a key: 5 coins, or 3 when hurt. The first floor's is free to look at. Later ones cost a key, so the treasure room comes first. Contents stay in `FloorMap`, so he can come back with more coins.

**Deals and angel rooms** [wiki]. Paying health for one deal ends angel rooms for the run. If the first devil room is never entered, the next deal room is an angel room. So the first devil room is a choice of its own: look (and give up that guarantee) or walk past. Start with "enter and buy only what passes the limits", count what was on offer, then decide.

**Parts, in this order**
1. `offer` decision, menu and log, for a shop he happens to stand in. Prices, limits and set choice tested offline on logged shops and the examples above.
2. The trip to a known shop, as an errand like S5.
3. Devil and angel rooms: entering, paying, leaving. Payments must stay classed as intentional damage (`agent/damage.py`).
4. Black market and restock machines, only if 1-3 pay off.

**Judge by:** coins left at the end of a floor with a shop, health gained per floor, value bought per deal and deaths within two rooms of one, then stage reached. Coins are scarce on stages 1-2, so expect little there. Deals may matter more, though 22 in 250 floors is few.

**Built (12-23).** `agent/shopping.py`, numbers in `agent/config/shop.toml`, SPEC §10.1.4. Added on the way: he never pays health for an item worth less than 5, he saves up while exploring if a good item is at most 5 coins out of reach, and he walks around deals he doesn't want. Item values for coins, Goat Head, Eucharist and the like were raised. Part 4 is not built.

**Open:** does walking onto a priced pickup buy it when injected movement does the walking. Price codes logged: -1, -2, -3 and -10, which isn't in the enum and took one soul heart. A deal outside devil rooms and black markets still counts as a hit in the damage log. For the user: whether the 1-heart exception should hold from Depths on (now it doesn't).

**The user's second round (12-23), built too:** always the best item, also among deals; Greed has to be fought, the room is locked; bomb shopkeepers with bombs to spare; bomb the donation machine when health is very low or for a very good item; find the shop before leaving a floor (up to Depths). Watch in the game: exploring for the shop means more rooms per floor, so more hits as well as more pickups. Compare hits and stage reached with `--no-abilities`.

### S14 in detail: special rooms

One table row per room type, one decision when a door is known: enter or not, and once inside, what to do. It uses S6's costs (health, keys, coins, bombs) and S11's item values. "Seen" is floors out of 250 in the same log, counting only doors he stood next to, so real rates are higher. Costs and contents are from wiki.gg unless marked otherwise. Limits are first guesses [DEFAULT].

| Room (RoomType) | Seen | Cost to enter | What is inside | First rule |
|---|---|---|---|---|
| Curse (10) | 168 | Health at the door, in and out; flight saves the way in only [VERIFY how much, it is in the logs] | Red chests, spiders, sometimes an item or devil beggar | 4+ hearts in total (3+ with flight), boss dead or health to spare. Red chests can hurt, so they need a rule too |
| Sacrifice (13) | 46 | Nothing. Each use of the spikes: a full heart, also when flying | By use: 1-2 a coin or nothing, 4 a chest (50%), 6 a chest (67%) or the angel room, 7 a soul heart or an angel item (33%), 8 troll bombs, 9 and 11 an angel fight | Don't use it. Later: up to 7 with health to burn, never 8 |
| Challenge (11) | 38 | Total health at least his containers | An item, then 3 waves | 4+ hearts and an item worth 5+. Boss challenge rooms want 1 heart or less: never |
| Miniboss (6) | 28 | Shut until it is beaten | A sin, then a drop | Treat as a fight: go in at 3+ hearts. They sit in ordinary-looking places, so first check what the bot does today |
| Library (12) | 11 | 1 key | Books | With a key to spare after the treasure room, if he holds no active or a poor one |
| Vault (20) | 9 | 2 keys | Chests, some behind more locks | 3+ keys and the treasure room done |
| Planetarium (24) | 5 | Key [VERIFY how many] | One strong item | Always, before any other use of a key. Don't skip treasure rooms to raise its odds (base 1%, about 20% per skipped one) |
| Dice (21) | 5 | 2 keys; the number shows before he steps on it | 1 rerolls what he holds, 2 the room's pickups, 3 the floor's pickups, 4 the floor's pedestals, 5 the floor itself, 6 rerolls 1, 3 and 4 together | Don't enter. Later: 4 if poor items were left lying, 3 maybe. Never 1 or 6 with a good build |
| Arcade (9) | 4 | 1 coin; needs 5+ coins at the end of the previous floor | Machines and beggars | 5+ coins, see below |
| Bedroom (18), dirty one (19) | 2 | 2 bombs | Bed: full heal, or 3 soul hearts without red ones | Hurt, with 3+ bombs |
| Secret (7, 8) | S9 | 1 bomb | Pickups, items, machines | Built (S9) |
| Ultra secret (29) | – | Red key and the like | Items | Skip |
| Devil (14), angel (15) | 22, 1 | Free | Items | S6 |
| Error (3) | – | Only by teleport | Items, pickups, a trapdoor | Take what is there, leave by the trapdoor |
| Crawl space (16), black market (22) | – | A hatch under some rocks | Pickups or an item; priced items | Only if he falls into one: he must find the way out |
| Boss rush (17) | – | Mom beaten in time | One of several items, then many bosses | Skip |
| Alt-floor doors (27), Mirror and Mine rooms | – | Key, 2 bombs or 2 hearts | Harder floors | Skip |

**The user's rules (12-23). They replace the table and the list below where they differ.**
- *In general:* get the value of a floor before leaving it: more items mean shorter fights and so fewer hits. Don't take a trapdoor while something worth having is left. If enemies appear in a room already cleared (an angel, say), he can just leave: they are gone when he comes back.
- *Curse, sacrifice:* best when health is high or red hearts lie around to restore it. A curse room can sometimes be bombed into from the secret room; so can a locked room, with a bomb and no key.
- *Challenge:* the normal ones hold chests, not items; worth it when desperate for coins, bombs, keys or health. Boss challenge rooms always hold items. Both are good with a way to teleport out (card, pill, active). Where enemies will appear shows on the ground beforehand.
- *Miniboss:* no special rule, but if he knows of one beforehand (map item or card), don't go in without a reason.
- *Library:* touch every new book until he has had 3 (Bookworm). Rerolling gives more books. Each book can be used once on the spot (Book of Sin, Revelations) without leaving with it.
- *Planetarium:* one key. Mars on the blocklist: he can't steer it.
- *Dice:* whatever is sensible.
- *Arcade:* spare bombs are well spent there, but not on devil beggars.
- *Bedroom:* there is always a hatch under the carpet: a crawl space in the clean one, the way to the next floor in the dirty one. Bombs one at a time. Having no red containers is a reason to enter (3 soul hearts), not only being hurt.
- *Error room:* rare; he must not get stuck.
- *Crawl spaces:* enter them, they pay. They probably need their own controller. *Black markets:* as devil deals and S6.
- *Boss rush:* skip unless he can teleport out. *Alt floors:* a task of their own (S17).
- *Beggars:* keep 15 coins, unless past Depths II.
- *Blood donation, devil beggar:* use health that would go to waste (hearts lying around), whatever his health; also the blood machine when he is close to the price of an item he needs; not "just because". A devil beggar takes 6 half hearts for the first payout and 3-4 for each further one: don't start one he can't finish. Free while invincible (cards, Book of Shadows).
- *Key master, bomb bum:* skip, except with a golden key or bomb (they pay out at once): the last thing to do on a floor.
- *Donation machine:* never donate, sometimes blow it up (S6).
- *Crane game:* for an item worth 6 or more. 5 coins a try, 25% to pay out; then a new item, or it breaks.
- *Shell game, devil shell game, slot machine:* skip.
- *Fortune teller:* with a lot of money, desperate for health, or when money has little other use.
- *Confessional:* see the wiki. *Restock machine:* like the D6; in a shop only if enough money is left to buy something then.

**Machines and beggars** (in arcades, secret rooms, shops): one more menu, "play or not", with a limit on tries. First rules:
- Beggar (coins): only with coins left after a shop.
- Blood donation machine and devil beggar (health): only at 5+ hearts with the boss dead.
- Fortune and slot machines: only with coins nothing else can use.
- Key master and bomb bum: skip.
- Donation machine: never.
- Shell game, crane game and the others: skip until seen in logs.

**Built 12-23** (SPEC §10.1.4; `agent/rooms.py`, `agent/machines.py`, `agent/config/rooms.toml`): all of the rules above except these.
- *Crawl spaces:* he walks around the hatch. Needs a recording of someone walking through a few (`--mode record`): none is in the logs. If he falls into one, a guess at the way back up.
- *Under a bedroom's carpet:* not bombed, for the same reason (a crawl space, or the next floor).
- *Dice rooms:* skipped: 2 keys before he can see the number.
- *Crane:* skipped, the mod can't read which item it holds [VERIFY with REPENTOGON].
- *Free uses while invincible,* and rerolling books for more of them: not built.
- *Changed on the way:* with 3+ hearts he sees the whole floor before the boss, so floors take longer. Miniboss rooms are entered (the bot used to avoid them by a room type a player can't see), and the walls inside a secret room no longer tell him what is behind them. The first two change the floor evals, so measure against new runs.

**Parts, in this order**
1. Room types as a table (cost, limits), a `route` option for each door that passes, and a check that he can always get out again.
2. Planetarium and library: just an item behind a key, S11 does the rest.
3. Curse rooms with red chests: by far the most common.
4. Challenge rooms: wave fights, whose doors shut behind him.
5. Vault, arcade, bedroom, with S6's costs.
6. Machines and beggars, sacrifice, dice.

**Judge by:** for each type, visits, health in and out, items and hearts gained, deaths inside; then stage reached. A type that costs more health than it gives goes back to "skip".

**Fair knowledge:** a door's type counts once he has seen the door or the map shows it. What is inside counts only after entering.

### S15 in detail: actives that need a skill

The simple ones the user named are built (S11). These need more than a line in `use.toml`. Raise an item's value in `item_values.toml` once its rule works. Item rules are from wiki.gg.

| Active | Idea (user) | What it takes | First rule |
|---|---|---|---|
| Spindown Dice (723) | Keep a list of items worth spinning down | Each pedestal becomes the item with the next lower id; hidden and locked ones are skipped [VERIFY which are locked on this save]. So the result is known beforehand: compare the two values, no list to write by hand. All pedestals in the room change at once, so add up the gains, after taking what should be kept | Spin when the total gain is 3 or more. In the 100-run log 71 of 554 pedestals would gain that much, for example The Virus to Magic Mushroom, Blue Map to 20/20, Leo to Cancer |
| Glowing Hourglass (422) | Undo rooms that cost a lot | Works 3 times a floor. It takes back everything since he came into the room (health, pickups, items) and puts him in the room before. Needs health on entry, and a check that the room gave nothing worth keeping | In the fight, before he dies: 3+ half hearts lost here and 2 or fewer left. Never twice in the same room in a row. 98 of 1,605 logged fights cost 3+ half hearts |
| Dad's Key (175) | Treat it as a key | Opens every door in the room he is in, secret rooms too; 2 rooms to recharge. The route has to count a locked door as open when it is charged, and press inside the door | Treasure room, planetarium or vault first, then shop. Then secret rooms: no bomb needed, but his guess must be right |
| Mr. Boom (37) | Treat it as a bomb | A big bomb every 2 rooms (185 damage). The bombing plan has to count it as one more bomb that comes back, press the active button, and keep further away [VERIFY fuse and blast size] | Use it before real bombs for tinted rocks, blocked ways and secret walls. Not in fights |
| We Need To Go Deeper! (84) | A sure crawl space | On a floor tile with decoration (grass, paper) it opens a crawl space, once per floor; elsewhere a trapdoor down. The mod must report those tiles [VERIFY whether the API shows them], and he must be able to walk through a crawl space and out (S14) | After S14's crawl space part |
| Red Key (580) | Strong, maybe not worth it now | Needs the door outlines, which cells are free, and routes through rooms that didn't exist before. About 10% of red rooms are special [wiki]. A room off the map's edge leads to the error room | Last. `agent/secrets.py` already scores empty cells |

### S16 in detail: chests, and bombs and keys for pickups

**What he does today** (code read 12-23; the same on `main` and in the worktree `strategy-abilities` unless noted)

| | Today |
|---|---|
| Brown chest (50) | Walks into it like any pickup. None he could walk to was left closed |
| Grab bag (69) | Taken the same way |
| All other chests | Never opened on purpose: not in `take` in `items.toml`, so `ItemPolicy.wants` says no. They aren't on any planner menu either |
| Bombs (`strategy-abilities` only) | Tinted rocks (S3), secret rooms (S9), blocked doors (S4), shopkeepers and the donation machine (S6). Never to reach a pickup or to open a stone chest |
| Keys | Locked doors only. A key block (`GRID_LOCK`, 11) is just a rock to the path search |
| A pickup he can't walk to | `_cleanup` gets `no_path` and ignores it. Trips for hearts (S5) also need a free path |

**What that leaves behind** (100-run endless log `20261222-014228`, v22, before S3-S6; cleared rooms as last seen, 250 floors)

- **One bomb away: 151 rooms,** 72 of them with 2 or more such pickups, 94 with a chest, key, bomb, grab bag, item or non-red heart. He held a bomb in all 151, 2 or more in 90. Contents: 88 coins, 50 brown and 17 golden chests, 30 bombs, 29 hearts, 23 keys, 12 pills, 10 cards.
- **Golden chests: 54 left closed.** 14 in walking reach, 8 of those with a key in hand.
- **Red chests: 11** (5 in walking reach). **Stone chests: 11** (1 in walking reach). Others: 3 mimics, 2 spiked, 1 eternal.
- **Key blocks: 17 rooms,** 11 with a key in hand. In 8 rooms one block was all that shut off a pickup (batteries, a golden and a brown chest, a bomb, a coin). Rare, so do it last.

**Bug in the S4 code, fixed 12-23 (part 1).** `plan_breach` found no rock to bomb when two rocks touch at a corner: with rocks counted as passable, the path slips diagonally between them and never enters one. So it returns None, for doors too. Seen on a small test grid (rocks at (2,1) and (1,2), goal (1,1)). It got no plan for 123 of the 126 pickups in the log shut off that way, against 1 of 149 behind a rock he has to go through. Rocks he cuts the corner of must count as in the way.

**Chest rules** (contents from wiki.gg; limits are first guesses [DEFAULT])

| Chest (PickupVariant) | Costs | Inside | First rule |
|---|---|---|---|
| Brown (50), wooden (56) | Nothing | 2-3 pickups 78% / cards and pills 90%, an item 10% | Always. Add 56 to `take` |
| Golden (60) | 1 key | Item 20%, 2-6 pickups 58%, trinket 10%, card 10% | With a key to spare (below) |
| Old (55) | 1 key | 1-3 soul hearts 43%, 3 trinkets 42%, item 15% | Same, and before a golden one when hurt |
| Eternal (53) | 1 key each time; it shuts again | Nothing 25% of the time, but pays out at least once | Once, with 2+ keys to spare |
| Mega (57) | 1-7 keys | 2 treasure items, or 5 golden chests' worth | With 4+ keys to spare |
| Stone (51) | 1 bomb | Same as golden | Like a tinted rock, after those |
| Red (360) | Nothing, but may hold troll bombs or spiders (28% + 13%) | Soul hearts, pills, items, 5% a teleport to a deal room | 3+ hearts, then step away at once; the dodger handles the bombs. Shared with S14's curse rooms |
| Spiked (52), mimic (54) | Half a heart | Same as brown | Skip |
| Haunted (58), Mom's (390), big (340) | – | – | Skip until seen in logs |

*Mimics are fair knowledge* (user, 12-23): their texture has blood on it, so a player can tell. He may go by variant 54.

**Keys to spare:** what is left after one for a treasure room or planetarium that is locked or not found yet, and one for a shop he wants (S6). `Shopping` already has the first half (`locked_treasures`, `reserved`): share it, don't write it twice. Average keys at the end of stages 1 / 2 / 3: 1.0 / 1.8 / 2.9, so this starts to matter from stage 2.

**Bombs to spare:** 2.2 / 3.4 / 5.5 left at the end of stages 1 / 2 / 3. Keep one, as now. Order: blocked way, tinted rock, stone chest, pickups behind a rock, secret room [DEFAULT]. Count what S3, S6 and S9 use before setting this: the numbers above are from before them.

**Is it worth it?** Add up everything the bomb or key opens, in the points of `shop.toml` and `item_values.toml`, and compare with what the bomb or key is worth there. Never a bomb for one coin; yes for a key, a chest or several things together. Things he wouldn't take (`wants`) count 0. The bomb must not go off where it could destroy what he is after [VERIFY what a blast does to pickups and chests].

**Parts, in this order**
1. Fix `plan_breach`, with a test that fails on the old code. **Built 12-23 on `strategy-abilities`** (abilities session, on the user's request): the search no longer cuts the corners of rocks (`astar(corners=)`). In the same log, 208 of 570 looks at a pickup shut off by rocks had no plan before and have one now (rooms he came back to count again). 8 have none: in 6 the way is through poop he can shoot, in 2 he couldn't get clear of the blast.
2. Golden, old and wooden chests in walking reach. The cheapest part: no bombing, only the key budget. A chest without a key gets pushed around [wiki], so never touch one without.
3. New errand `reach`: bomb the way to a group of pickups, in this room or a remembered one, using `plan_breach` and `Goal("bomb")`. One rock at a time, at most 2 bombs per group.
4. Stone chests: `bomb_spot` on the chest's tile.
5. Red chests, together with S14 part 3.
6. Key blocks: walk into the block, wait until its collision is gone, go on. Costs a key, so the key budget applies.

**[VERIFY] in the game:** whether walking into a chest or block with injected movement opens it; what a key block costs and whether neighbors open too (the only logged case, a human opening 4 in a row, used no keys, perhaps because of a golden key, which the mod doesn't send); that bombs don't open key blocks (only with Broken Padlock [wiki]).

**Built 12-23** (`agent/loot.py`, `agent/config/loot.toml`, `tests/test_loot.py`). What differs from the plan above:
- The [VERIFY] items, from the logs: walking into a chest opens it (golden: one key), a block opens by touch, blasts don't destroy pickups. A key block costs one key (user). The mod now sends `golden_key` and `golden_bomb`.
- **Golden key or bomb (user):** spending costs nothing on that floor, so he takes any gain: every chest and block, rocks (4 bombs per group), all likely secret walls, shopkeepers, the donation machine.
- **Red chests (user):** opened at 3+ half hearts, not 3+ hearts. Only when one troll bomb could kill him are they left.
- Key blocks count as walls in the grid, not rocks.
- The last key may go into a golden chest once this floor's treasure room is done. Arriving with none cost him 1 in 6 locked treasure rooms, less than a golden chest gives. No key is kept back on stage 1, where treasure rooms are never locked. S6's shop rule uses the same count now.
- The last bomb goes only for something worth 3+ points more than it (a good item).
- Eternal chests are opened once (with a golden key, until they are gone); mega chests with 4+ keys to spare; haunted, Mom's and big ones are left.
- Replay of part of the 100-run log (132 floors): 27 errands, 23 of them pickups behind rocks, nearly all for one bomb. In simulated copies of the logged 1x1 rooms from that log all 24 worked, none with him in the blast.
- To tune after real runs: all points in `loot.toml` are guesses.

**Judge by:** replay the 100-run log first (how many trips it would start, on what). Then in the game, per bomb and per key spent: what came out. Also hits taken on these errands, time per floor, and treasure rooms missed for lack of a key, which must not go up.

## 3. Training and the sim

One bet at a time, each judged on endless as well as rooms.

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| T2 | Room sequences: health carries over 3-8 rooms, death ends the episode, higher gamma, time limit near the real 120 s (R) | The sim rewards hurry: 13.4% of fight steps within 1 tile of an enemy, against 8.4% for the user | Endless stage reached; hits per room | done: no gain. `ppo-seq1-600m` clears fewer sim rooms than v25 (80.0% vs 84.7% of single rooms, 3.46 vs 3.60 of 8 in a row) with the same hits, and stalls more. Stopped at rung 0, no game time. SPEC §16 v1.15 | v25 session, 12-23 |
| T3 | Boss signature moves: jump landing, long slide, dash, burrowed travel | 5 bosses (Dingle, Pin, Widow, Monstro, Famine) cause 72% of boss contact hits | Contact hits per fight with those bosses | todo | |
| T4 | Keep-away shaping, or a hit budget (PID-Lagrangian) instead of a fixed penalty (R) | v23's fixed -2 didn't work | Close-range time, contact hits | todo, with or after T2 | |
| T5 | Takeover data on `rooms-focus-train`, then a fine-tune | Bosses, lasers, creeps, exploders | Rooms-wide | todo (needs the user to play) | |
| T6 | Schema bump, all at once: pending beams, time in current state, damaging vs slowing creep, spike timing, `explosive_tears` (R, E) | Hazard rows have no upgrade path, so each bump costs a retrain | – | done (`a0f83ae`, schema v8). Appended features no longer cost a retrain: v13, v22 and v25 load and act as before. Left out: a truer creep radius (creep is 1.3% of hits) | v25 session, 12-23 |
| T7 | Fit sim timings and speeds to the logs (SimOpt), with replay rooms as a sim test (R) | Sim gains stopped carrying over | Sim ranking matches real ranking | done: the proposed ranges, with 120 s a room, are sim v1.18's defaults (`b7ddcb8`, user's decision). v27 trains on them (T18) | v25 session, 12-24 |
| T8 | Curriculum over sim settings (PLR/ACCEL) (R) | Research only | Sim test set, then rooms-wide | todo, after T7 | |
| T9 | Vis reflex: step off the line when the charge starts (R) | Still in line for 43% of 81 beams | Vis hits | built (`a0f83ae`, `agent/beams.py`, opt-in with `--beams`). Replaying 87 logged charges with v22: a beam touches him in 31 without it, 10 with it. Not yet tried in the game. Policies trained on schema v8 see the line themselves | v25 session, 12-23 |
| T10 | Large rooms with passive enemies (r029) | SPEC §16 M5 "Deferred, revisit"; partly covered by sim v1.4 | r029 time | done, nothing left to build: v14 and v15 clear r029 in 22-33 s with no hits (v12 55-120 s). Fixed by sim v1.4 | v25 session, 12-23 |
| T12 | Homing beams (Vis Versa): show the policy the bent beam, and add bending beams to the sim | A third of the laser hits in rooms-wide (16-18 of 54-60), all in r009. The mod only sent a straight line; 0.3.7 sends points along it (`pts`) | Hits in r009 | todo, first step done 12-24: `pts` is right. All 82 observations of Vis Versa's beam in v26's room check have it; at the 6 hits he was 14 units from the points (median) but 28 from the straight line the policy sees. Next: encode the bent beam, then add bending beams to the sim | v25 session, 12-24 |
| T13 | Why half of the sim's 8-room runs end on the time limit | In the real game none of v25's 29 failed rooms did. It distorts the sim score and may waste training | Time limits near 0, or a reason why not | done: they were stuck, not slow. Enemies pushed into walls and shooters nobody could hit (fixed, sim v1.16), a 60 s limit in the scorer instead of 120 s (fixed), and standoffs, mostly with Hosts, which the game's controller breaks up (T14). v25 unfinished at 120 s: 10.1% -> 5.8%. SPEC §16 v1.16 | v25 session, 12-23 |
| T14 | Make standoffs cost something in training: he stays off and hurts nothing, mostly near Hosts | Sim: 40% of corridor rooms with Hosts unfinished at 120 s. Game: `approach` had to step in in 6% of v22's fights. Waiting is nearly free (SPEC §16 v1.16) | Sim rooms unfinished at 120 s (v25 5.8%) with no more hits per room; then `approach` use in the game | doing: v26 trained, better in the sim (unfinished 3.5% against v25's 5.7%, 8-room sequences 4.14 rooms against 3.60), no clear difference in the game: room check 1.47 hits per room against 1.53 (p = 0.65), gauntlet 6.69 of 8 rooms against 6.81 (p = 0.71), `approach` in 5.0% of the gauntlet's fights against 5.7% (v22 10.8%). 75 endless runs playing since 12-24 06:16 | v25 session, 12-24 |
| T15 | Exploding enemy shots in the sim (Gurgle, Roundy, some of Pin's and Boils') | About 50 of v25's 926 hits in 75 runs (5%), more than lasers in normal rooms | Explosion hits per 100 rooms | done: on in sim v1.18 (`b7ddcb8`, user's decision), `lob_prob` 0.1 and `boss_lob_prob` 0.15 | v25 session, 12-24 |
| T16 | Boss rooms and spawns in the sim: a shot speed of their own for bosses, fewer companions, enemies that split or spawn others in normal rooms | A sim boss room starts with 6 enemies, a real one with 1-2; 23% of the enemies in logged normal fights turn up later, none in the sim (T7, `docs/spikes.md`) | `eval.fights --compare` | todo, needs code; with or after v1.18 | |
| T17 | Tears at a closed Host keep it shut, in the sim too | In the logs a closed Host opened after about 500 updates while tears kept hitting it, after 49-76 with him near and not firing (C23). The sim's Hosts open by distance alone (`env.py`, GUARD_NEAR), so firing at a closed one costs nothing there; may be part of why v26's fewer standoffs don't show in the game | `approach` steps against Hosts | done: on in sim v1.18 (`b7ddcb8`, user's decision), `guard_tear_hold` 12. It does not explain why v26's fewer standoffs do not show in the game | v25 session, 12-24 |
| T18 | Train v27 on sim v1.18 | v26 got better in the sim, not in the game: the sim had weak bosses, too many lasers and long warnings (T7) | Sim v1.18's fixed rooms (v25 75.0% cleared, 1.97 hits per room; v26 78.3%, 1.93; v22 69.8%, 2.30), then the game against v25 on the same code | doing: `ppo-v27-600m` from v25, lr 1e-4, 600M steps, since 12-24 11:05. If it stalls on the bosses, `boss_hp_mult` to 5-16 | v25 session, 12-24 |
| T11 | Charge weapons as the main attack: Brimstone, Mom's Knife, Monstro's Lung, later Chocolate Milk, Tech X and the rest (user, 12-23; SPEC §8 and M6). **Details below the table** | All blocklisted: he holds a direction and never releases on purpose. Brimstone, the Knife and the Lung were on 0 pedestals in the 100-run log, so the gain is small until he takes deals (S6) | Room suite with the weapon given, against the same rooms with normal tears | todo. Try the scripted version first | |

### C11 and T11 in detail: items that charge

Today `shoot` is a direction or nothing, which is enough: holding charges, `none` releases (SPEC §7, §8). What's missing is knowing the charge and choosing the moment to let go. Item rules are from wiki.gg; times assume 15 decisions per second.

**What is there already**
- The blocklist in `items.toml`: Brimstone, Mom's Knife, Monstro's Lung, Chocolate Milk, Cursed Eye, Tech X, Spirit Sword, Neptunus, Revelation, C Section.
- `weapon_charge` and `charge_level` in the observation. `charge_level` is always 0, and the sim only ever has normal tears, so no policy has learned either one.
- Familiars aren't in the observation at all. SPEC §10.1.5 plans friendly entities and a charge-and-release family in the sim.

**Main weapons (T11)**

| Item | How it works | When to let go |
|---|---|---|
| Brimstone (118) | Full charge, then a beam through enemies and rocks for about 0.6 s | Charged and an enemy on the row or column. More enemies on the line is better. Rocks don't matter |
| Mom's Knife (114) | Hurts what it touches while held (2x damage); thrown, 6x from about a third of the charge. More charge only adds range | An enemy on the line, with just enough charge to reach it. Never needs a full charge |
| Monstro's Lung (229) | Only fires fully charged: a burst of 14 tears | Charged and an enemy on the line and close, since the burst spreads and has short range |

**Side attacks (C11).** Normal tears keep flying while these charge, so letting go costs a tear or two.

| Item | How it works | Idea |
|---|---|---|
| Maw of the Void (399) | 2.35 s of shooting, then a black ring around him for about 2 s, 30 ticks of his damage | Keep the charge until an enemy is within ring range, then let go for a step or two. Don't walk up to enemies for it at first |
| Montezuma's Revenge (680) | Same 2.35 s, then a short beam **behind** him for about 1.3 s | Let go when an enemy is close behind him on the line. It suits running away: turn to shoot away from the chaser, then let go |
| Lil Brimstone (275) | Charges while he shoots, fires when he lets go: 24 damage in a thin beam | Let go when charged and an enemy is on the familiar's line, not his own: it trails behind him |
| Lil Gurdy (384) | Charges, then dashes the way he shoots and bounces; 5 to 20 damage by charge | [VERIFY] whether it needs a release. If so, let go at full charge, aimed at any enemy |
| Lil Abaddon (679) | 1 s charge, then a ring around the familiar: up to 52 damage | [VERIFY] what sets it off. The ring is where the familiar is, so what counts is an enemy near it |

With several of these, one release sets off all that are charged: let go when their summed worth beats the tears lost.

**Parts, in this order**
1. **Spike in the game:** give each item, hold fire, let go after different times, log what comes out. Settles the [VERIFY]s, the charge times, whether he can turn while charging, and how many steps `none` must last. Vanilla has no charge for the main weapon, so count the steps held against `MaxFireDelay`; `EntityKnife.Charge` covers the Knife, and REPENTOGON has `Weapon:GetCharge()`.
2. **Mod:** send which of these items he holds, and position and state of the charging familiars.
3. **C11, a scripted release** (like `agent/dodge.py`, around any fighter): it counts the charge and only ever turns `shoot` into `none` for a moment. Movement stays the policy's. Start with Maw, the simplest.
4. **T11, scripted trigger:** the policy moves, the script holds fire and picks direction and release. Feed the policy `weapon_normal`, since it never saw `weapon_charge`. Its positions suit steady tears, so this may lose to normal tears.
5. **T11, trained:** charge weapons in the sim, a real `charge_level`, then a fine-tune. Batch schema changes with T6. Only if step 4 isn't enough and he meets these items often.

**Taking them.** An item leaves the blocklist, and gets a real value in `item_values.toml`, once its rule beats normal tears. Lil Brimstone and Lil Abaddon are at 6 there and Montezuma's Revenge at 3, before any release rule: check them after step 3.

## 4. Measuring

| ID | What | Why | Judge by | Status | Who |
|---|---|---|---|---|---|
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
| V11 | Gauntlet suite: replace Mirror and Mineshaft rooms without enemies | 13 legs in 12 of 40 gauntlets; 2 of 11 variants seen, both empty. An empty leg counts as not cleared, for both sides alike | No `empty` legs | done (`75da04b`, user's decision): second version, stages 3-5 with a boss at the end of each, 5 items at the start, no Mirror or Mineshaft rooms, none that were empty before, no Mom on stage 5. Estimated 4.5-5 of 8 rooms for v25 (6.8 on the first). Its first results, v25 and v22, are queued | v25 session, 12-24 |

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
| E1 | Compare room evals room by room | `d5cad2e`: `eval.aggregate --vs` pairs rooms. A gain of 5 points and 10% fewer hits is found 36-39% of the time at 59 rooms x 3 (hits: 1% before), 81-88% with both wide suites x 3 (`docs/spikes.md`, "Paired room evals") |  | done: `eval/paired.py` (`d5cad2e`), used by `eval.aggregate` for room suites |  |
| E2 | Automatic report for full runs | `python -m eval.run_report <results> [--vs <later>]`, also in the dashboard. Matches every damage bucket of E's hand-made table for v22. For C6: `--vs` against `20261222-014228-ppo-v22-200m`; its counts are per 100 rooms, since longer runs meet more of everything. |
