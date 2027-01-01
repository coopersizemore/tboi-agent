# Finished tasks

Rows moved out of [TASKS.md](TASKS.md), word for word, with what came of them. Look here for a result, a commit or the reason behind a rule. Nobody needs to read it from top to bottom.

- **IDs are never reused**, and code comments point to them ("TASKS S14" is either there or here).
- `built` rows are finished as work but not yet confirmed in real runs. TASKS.md lists those under "Built, to be confirmed".
- "Below the table" and "above" in a row mean the details section further down this file.
- A finished task that needs work again gets a new row in TASKS.md that names the old ID.

First moved here on 2026-12-24.

## Controller (C)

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
| C12 | Bomb a way through when rocks block the only path to unexplored rooms or the boss | v25's first stuck run (FBSZ V8MY, stage 3): 3 bombs in hand, a rock wall across the room, the door given up after one step, then idle until the time limit (`docs/spikes.md`) | Stuck runs; doors given up while holding bombs | built, 12-23: S4 did not open that wall (it flipped between two plans, and missed the chain of barrels); fixed. v25's other two stuck runs were doors failed by a timer that ran on after he left the doorway; fixed too (`docs/spikes.md`). Left: see it in the game (H3) | v25 session, 12-23 |
| C13 | Standing next to plain spikes to open a chest, he was pushed onto them | Game 2, stage 6, room 25: 1 heart, in `cleanup` (12-24) | Hits from plain spikes in cleared rooms | done (`696d917`): the dodger treats plain spikes as walls. Offline, 1,864 walks in 547 logged rooms: accidental spike hits 33 → 0, with random pushes 185 → 73. Also covers the stage 5 accident of 12-24 (035943 f26120), checked on the log. Not yet played | v25 session, 12-24 |
| C14 | TNT and rows of barrels or poops: he shot TNT from too close and wedged himself between touching ones | Logged rooms, offline | Hits in TNT and plate rooms, stuck steps | done (`b642719`): shoots TNT from a safe place, counts chains, no diagonal between touching ones. Offline hits 78 → 38, stuck steps 7,285 → 1,666. Not yet played | v25 session, 12-24 |
| C16 | After the last boss: walk into the big chest when nothing leads on (it always has sub 0, which reads as opened) | First win ever, 12-24, seed F3SL 87FM with the strategy layer: Satan dead, then in and out of the room for 6 min | Runs that go on after a win | done (`547bd1d`, `531c64b`): in evals a won run ends as `success` after 5 s at the chest, untouched, since the ending's prompts stop the game; `agent.run` walks into it. Not yet seen in the game | v25 session, 12-24 |
| C17 | Stone shooters (type 202) fire on in cleared rooms | First win, session 20261224-035943: 5 half hearts in 5 crossings on stage 3, about 990 steps stuck or blocked over 4 crossings on stage 6, aiming at a fire | Hits and stuck steps in cleared rooms | done (`9bda944`, `56c9f10`). Stuck part: a fire at a bend, he now shoots it from a place 2-4 tiles off or walks round it; the fires of the stage 6 room are blue and can't be shot out, there he walks round (offline 45 s, 1 hit instead of 11). Crossings: shots of stone shooters are foreseen from their animation after two alike; offline 22 → 4 hits in 304 walks (11 if nothing was learned before). Applies without the strategy layer too. Not yet played | v25 session, 12-24 |
| C18 | Walks onto a priced pedestal during a fight and buys it | Once, 20261224-045223 run 2 (f2478): a heart container, and D6 swapped for The Nail | Deals taken in rooms not clear | done (`9bda944`): priced items are walls while he fights; changes 1 of 130 logged fight steps, the one before the purchase. Not yet played | v25 session, 12-24 |
| C20 | With two boss rooms on a floor (Curse of the Labyrinth), go back to the one with the way down | 12-24, seed F3SL 87FM, stage 7: he left the second boss room for hearts, then walked between the first one and the room next to it until stopped | Loops | done (`7322a72`): boss rooms he waited in for nothing no longer count as the way down; the endless eval ends a run as `stuck` after 60 room changes among 4 rooms or fewer. Then a floor simulator (`tests/floor_sim.py`) found five more dead ends, fixed (`70b9171`): 56 of 600 made-up floors stuck → 0. Two of those also apply without the strategy layer, only where he would have stood still. Not yet played | v25 session, 12-24 |
| C21 | Brushes spiked rocks (grid type 25) when he places a bomb beside them | 20261224-051906 f65065 and f65188: 4 half hearts in one secret room | Damage in `bomb` mode | done (`56c9f10`, `b77f2c1`): the dodger and the choice of bombing spot keep off spiked rocks (they hurt outside bombing too, 4 hits logged); offline 137 → 0 of 300 walks touch one. Bridges made of a spiked rock count as spikes (a full heart per crossing, 3 of 3). Also: keeps off all poop, since red poop can't be told apart (6 hits on 12-24; offline 34 → 3 of 258 walks); troll bombs go off from age 44 on; super troll bombs follow him; blue and purple fires can't be shot out and count as walls. Results before and after differ in the controller. Not yet played | v25 session, 12-24 |
| C23 | Long `approach` stretches against Hosts | v26, 20261224-061631-p8125, stage 3, room 147: 870 steps | `approach` steps per fight | done (`b02c82e`): his own shots kept Hosts shut. A closed one opened after about 500 updates while tears kept hitting it, after 49-76 with him near and not firing (logs, not an experiment). `approach` now holds fire while nothing can be hurt. Also: an old walk's clock called him stuck on his firing spot (13 cases). Applies without the strategy layer and in room evals. Not yet played: check `approach` steps and hits by type 27 | v25 session, 12-24 |
| C24 | Crash in the timed-spikes route search: a waiting time overwrote the grid's width, and a route ran through an open door off the grid | 12-24 07:37, v26's endless run 5 on stage 5 (20261224-061631-p8125); the queue started the job again and replayed the seed | Crashes | done: replaying the log crashes the old code, not the new. In `a4e6174` and every version since `37a6fc5`, so the jobs of that night can hit it again | v25 session, 12-24 |
| C25 | Beams of what can't be killed (Brimstone Heads, type 203) in cleared rooms | 3 hits on stage 10, 12-24, seed FARS AC1Q | Hits by type 203 | done (`0a5436b`): learned from the animation like stone shooters' shots, and beams hurt about 10 updates past their timeout. Offline 9 → 0 hits in 120 crossings. Of the 3 logged hits the first volley and one behind a head's corner remain. Not yet played | v25 session, 12-24 |
| C26 | Brushes a blood donation machine while collecting | v26, 20261224-073746-p8125, stage 1: 4 half hearts in one room | Machine hits outside play | done (`0a5436b`): keeps off machines and beggars outside fights unless he plays one. During fights the fighter still touches them (3 in 14 sessions). Not yet played | v25 session, 12-24 |
| C27 | The dodger expects corners of solid tiles to stop him where he slips past | Third beam hit of C25; `56c9f10` worked around the same error for spiked rocks | Path model against logged walks | done (`3bd1931`): the path model is now a circle of his full radius that corners turn aside. Where the two models differ, on 7 held-out sessions, errors over 8 units went from 43% to 15%. No clear change in offline hits (docs/spikes.md). Not yet played | v25 session, 12-24 |
| C28 | Bombs his way to loot at one heart left | 12-24, strategy run 3 (FARS AC1Q) died on stage 10 touching a spiked rock on such a trip | Deaths outside fights | decided 12-24 by the user: no, he keeps bombing for loot at one hit left | v25 session, 12-24 |
| C35 | He flips between two pickups at equal distance: keep the chosen one until it is taken or given up, and after giving up try the next one | 80K2 79VR, stage 2 boss room: 450 steps left and right, then left without the boss item. `main` of 12-25 still does it on replay | Replay of that room; pickups left behind | built 12-26 (`ad7355a`), not seen in the game: he keeps the chosen pickup until it is taken, given up or no longer wanted, also when it slides. Replay of 80K2 79VR: 3 changes of target instead of 449 | night subagents session, 12-26 |
| C36 | He pushes at pickups he can't reach: give up after about 3 s without moving, and remember it for the floor | Y796 7W6Q: a key across a pit, 3 visits of about 450 steps; 9Z93: 461 steps at an item behind an empty pedestal | Steps in `cleanup` without moving | built 12-26 (`71f2e4e`), not seen in the game: 45 steps of walking at it within 10 units and he gives it up, for the rest of the floor unless a bomb or key opens a way. Counted as `pickup_unreachable`. Replays: Y796 given up after 46 steps and skipped on the next two visits (it was a coin there, not a key), 9Z93 after 67. The replays use logged positions, so what he does after giving up shows only in the game | night subagents session, 12-26 |
| C37 | Fights that make no progress: judge it by the lowest total enemy health so far (over about 30 s), then stay on one target | Any damage resets `COMBAT_STALL` and `COMBAT_DRY`, and Boils grow back: about 11% of fights over 900 steps have Boils, 1% of the others. 4Y6B 37JT ended as stuck after 3,599 steps (Night Crawlers, 1 half heart) | Fights over 900 steps; stuck runs | built 12-26 (`0e94e7e`, `bf378b8`), not seen in the game: after 450 steps without a new low of total enemy health he approaches one enemy and stays on it until it dies, or picks another after 450 more. Never with a boss there: the scripted approach would replace the fighter until it is dead. Would fire in 53 of 1141 logged fights of 450 steps or more, 40 of them 900 or longer; 4Y6B 37JT from step 593 on. Logs can't show whether such fights then end sooner. Not covered: a second wave of a kind already seen | night subagents session, 12-26 |
| C38 | The dodger's forecast of a stone shooter's next shot disappears when a wall is behind the shooter | `Dodger._coming` checks for walls along the path traced back from the muzzle too: 0 forecast points early in the cycle, 14 to 22 without that check. Found with C29 | A test with a shooter in the wall; hits by stone shooters | done 12-26 (`3c96141`): walls stop the forecast shot from the muzzle on, not behind it. It rarely matters: over 4 logged sessions the forecast differed in 163 dodger calls and the move in 1; the turret loop's hits are the same. Don't expect fewer hits by stone shooters from it | night subagents session, 12-26 |
| C40 | Poison Mind (301), Black Maw (225) and Black Bony (277) explode when they die, but aren't in `EXPLODING_ENEMIES`: the fighter's `explodes_on_death` reads 0 for them, and whole-room items don't wait for them. Table change only, same layout, no retrain | User's question, 12-27. Deaths with an explosion on the spot, 129 logged sessions: 170/176, 20/22, 175/185. Damage events with the first two as source and the explosion flag: 58 and 6. Poot Mine (875) 2/2, too few | Explosion hits per death of these types | done (user, 12-27): all three added, test in `test_encode.py`. Evals on older code played without it. Not yet seen in the game | exploders session, 12-27 |

## Strategy (S)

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
| S13 | Hide what a player couldn't see under Curse of the Blind | Confirmed: the real item id is in the logs under the curse | Same choice whatever the item is (tested) | built | abilities session, 12-22 (worktree `strategy-abilities`). `World.pickups` gives "?" items no id, so no rule and no decision log sees one. Also covers the "?" choice in some treasure rooms (mod 0.4.0 compares the sprite). He takes unknown items, and takes his old active back if the swap was bad. **Sprite check still to be seen in the game** |
| S14 | Special rooms: planetarium, dice, vault, arcade, curse, challenge, sacrifice, library, bedroom, miniboss, error and the rest, with their machines and beggars. **Details below the table** | The bot enters only normal, treasure, boss and opened secret rooms. Curse rooms were seen on 168 of 250 floors, sacrifice on 46, challenge on 38, the others on 28 or fewer each | Per room type: health in, health out, what it got | built, merged 12-23; not tried in the game. Left over: crawl spaces, see "Built" below | special rooms (abilities session), 12-23 |
| S16 | Chests of every kind, and spending bombs and keys to reach pickups: bomb the rock in the way, open key blocks (user, 12-23). **Details below the table** | On 250 floors he left 54 golden chests (8 he could walk to with a key in hand) and 151 rooms with a pickup one bomb away, while holding a bomb each time | Chests opened and pickups gained per bomb and key; treasure rooms missed for lack of a key; then stage reached | built, merged 12-23, all 6 parts; not tried in the game. See "Built" below | abilities session, 12-23 |
| S20 | Card or pill swapped by walking over another one | 45 times in all play logs | Swaps for something worse | built (`5cd3602`, user's rule): a card or pill he would swap his own for is walked around, in fights too. Not yet played | v25 session, 12-24 |
| S24 | Curse rooms: do they pay? | 13 logged strategy runs (12-24). Stages 1-6: 31 visits, 51 half hearts at the doors for 16 of soul, 1 container, 1 item, 21 coins, 7 keys, 3 bombs; 15 brought nothing. Stage 7 on: 6 visits, 22 half hearts for 2 of soul, 9 coins, 3 keys, 1 bomb | Health lost at curse doors, stage reached | built (`5cd3602`, user's rule): none from stage 7 on, unless the way in costs nothing (through a secret room's wall). Not yet played | v25 session, 12-24 |
| S25 | A red heart stays when he pays for a deal | User's rule, 12-24: always, unless there are plenty of soul hearts (6 half hearts left) and the item is very good (worth 8 or more) | Deals that leave him on soul hearts alone | built (`5cd3602`), `[deal]` in `shop.toml`. Not yet played | v25 session, 12-24 |
| S33 | Price leaving a curse room too, and never take a door that kills him: use the free way back, or a teleport card | YVD9 12ZL, stage 7: in for free through a secret room's wall, out by the door (costs 2) at 1 half heart, with The Hermit in hand and the hole open. `main` of 12-25 still picks that door on replay | Deaths at curse doors: none; replay of that moment | built 12-26 (`ce04ad2`), not seen in the game. S28 didn't cover it. He leaves by an open wall that leads on, whatever his health, and never by a door that takes all he has left; with neither he uses a teleport card, pill or active (`escape` in `use.toml`). Replay of YVD9 12ZL: the hole instead of the door. With no way out at all he stands there until the eval's room limit ends the run as stuck. `tests/floor_sim.py` shows this as `stuck` on seed 1268 (late): half a heart left after the fight in there, and the simulator never lets him die | night subagents session, 12-26 |
| S35 | Use teleport cards (Hermit, Stars, Moon, Joker) to save his life: in a tough fight at 2 half hearts or less, or trapped | 8 of 37 strategy deaths held one; `escape` works only in challenge rooms and the boss rush | Deaths with a teleport card in hand | built 12-26 (`6c9125f`), not seen in the game: in a tough fight at `teleport_health` = 2 half hearts or less he uses whatever `escape` lists (the four cards, also Fool, Teleport, Teleport 2.0, Telepills; Emperor only once the boss is dead). Not against Mother or Mega Satan. Replay of 12 deaths with one in hand: pressed in 11, 14 to 349 steps before death; in 6 of those the card would already have gone in an earlier fight he survived. At 2 half hearts nearly every fight counts as tough. If cards look wasted: `teleport_health` = 1. After a teleport out of a boss room he goes back at the same health if nothing else is left | night subagents session, 12-26 |
| S41 | Cleanup of the strategy code, from the analysis of 01-01 (user): one rule for swapping the held active, one price for a bomb, the item and shop menus out of `room_controller.py`. First of six steps: S41 to S45, then T25 | The swap rule was written four times and the shop's left out the margin; a bomb had two price tables; `room_controller.py` has 1,941 lines | Logged menus replayed with the old and the new code: the same choices but for the shop margin and the bomb price | done 01-01. Menus: `agent/strategy/item_menus.py`, the controller is down to 1,801 lines; two whole sessions replayed (27,293 decisions) gave the same log. Swaps: `item_values.gain`; the margin in shops changed none of 25,209 logged item and shop menus. Bombs: one table, [2.5, 1.0, 0.5, 0.1], in `shop.toml`: the user's review for the third on, S16's rule for the second. That changes 55 of 7,527 logged offers (a card, heart or key instead of a second bomb) and 35 route choices of 26,134 in two sessions (from the third bomb on, more freely spent on pickups behind rocks). Not played yet. Left: keys have two tables (buying 3 / 1.5 / 0.5, spending 1.5 / 0.6 / 0.3); the limits for low health, about eight, are still separate | strategy analysis session, 01-01 |
| S32 | The route planner still goes in circles on one random floor | `tests/floor_sim.py` seed 2085 with the strategy layer and the fixed rule: `loop`; 1 of 1500 seeds (1000 to 2499), none with `weigh=True` | `walk(Floor(2085))` finds nothing wrong | done 12-26 (`61c8e77`): in a cleared boss room without a trapdoor he preferred an ordinary room to retrying a failed door, one room further the other way round (`way_through` in `rules.py`). The retry now comes first in both. Seeds 1000 to 2499: no problems, with the fixed rule and with `weigh=True`; 2085 is in `FOUND` | night subagents session, 12-26 |
| S34 | After a revive, don't go straight back into the room that killed him: hearts and other rooms first, that room last | Y796 7W6Q, stage 5: nine revives (looks like Dead Cat) and 23 half hearts in one room, with two other doors untried | Revives spent per room | built 12-26 (`45165d1`), not seen in the game: a room where his health drops to 0 and he goes on is left out of routes and errands while it isn't cleared, until no other room or boss is left to go to. Forgotten on a new floor. Replay of Y796 7W6Q: room 23 instead of back through the killer room, from the first revive on. Simulator with one deadly room: 14% fewer lives lost, no new loops from it. Doesn't see the death of a character who always has 0 health | night subagents session, 12-26 |

## Training and the sim (T)

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| T2 | Room sequences: health carries over 3-8 rooms, death ends the episode, higher gamma, time limit near the real 120 s (R) | The sim rewards hurry: 13.4% of fight steps within 1 tile of an enemy, against 8.4% for the user | Endless stage reached; hits per room | done: no gain. `ppo-seq1-600m` clears fewer sim rooms than v25 (80.0% vs 84.7% of single rooms, 3.46 vs 3.60 of 8 in a row) with the same hits, and stalls more. Stopped at rung 0, no game time. `docs/sim-history.md` v1.15 | v25 session, 12-23 |
| T6 | Schema bump, all at once: pending beams, time in current state, damaging vs slowing creep, spike timing, `explosive_tears` (R, E) | Hazard rows have no upgrade path, so each bump costs a retrain | – | done (`a0f83ae`, schema v8). Appended features no longer cost a retrain: v13, v22 and v25 load and act as before. Left out: a truer creep radius (creep is 1.3% of hits) | v25 session, 12-23 |
| T7 | Fit sim timings and speeds to the logs (SimOpt), with replay rooms as a sim test (R) | Sim gains stopped carrying over | Sim ranking matches real ranking | done: the proposed ranges, with 120 s a room, are sim v1.18's defaults (`b7ddcb8`, user's decision). v27 trains on them (T18) | v25 session, 12-24 |
| T10 | Large rooms with passive enemies (r029) | `docs/sim-history.md` "Deferred, revisit"; partly covered by sim v1.4 | r029 time | done, nothing left to build: v14 and v15 clear r029 in 22-33 s with no hits (v12 55-120 s). Fixed by sim v1.4 | v25 session, 12-23 |
| T13 | Why half of the sim's 8-room runs end on the time limit | In the real game none of v25's 29 failed rooms did. It distorts the sim score and may waste training | Time limits near 0, or a reason why not | done: they were stuck, not slow. Enemies pushed into walls and shooters nobody could hit (fixed, sim v1.16), a 60 s limit in the scorer instead of 120 s (fixed), and standoffs, mostly with Hosts, which the game's controller breaks up (T14). v25 unfinished at 120 s: 10.1% -> 5.8%. `docs/sim-history.md` v1.16 | v25 session, 12-23 |
| T15 | Exploding enemy shots in the sim (Gurgle, Roundy, some of Pin's and Boils') | About 50 of v25's 926 hits in 75 runs (5%), more than lasers in normal rooms | Explosion hits per 100 rooms | done: on in sim v1.18 (`b7ddcb8`, user's decision), `lob_prob` 0.1 and `boss_lob_prob` 0.15 | v25 session, 12-24 |
| T17 | Tears at a closed Host keep it shut, in the sim too | In the logs a closed Host opened after about 500 updates while tears kept hitting it, after 49-76 with him near and not firing (C23). The sim's Hosts open by distance alone (`env.py`, GUARD_NEAR), so firing at a closed one costs nothing there; may be part of why v26's fewer standoffs don't show in the game | `approach` steps against Hosts | done: on in sim v1.18 (`b7ddcb8`, user's decision), `guard_tear_hold` 12. It does not explain why v26's fewer standoffs do not show in the game | v25 session, 12-24 |

T1 is under "Runs".

## Measuring (V)

| ID | What | Why | Judge by | Status | Who |
|---|---|---|---|---|---|
| V1 | Health budget: `eval.run_report` gives half hearts lost per fight by stage and at a fixed stage mix, gained per floor, and closeness by health; compares same-seed runs pairwise. Design: SPEC §14.4 | Hits per room punishes a bot for getting further | Reproduces the prototype's numbers in `docs/spikes.md` | done: `eval.budget`, also in `eval.run_report` and the queue's verdicts. Its fight numbers are lower than the prototype's, which merged runs (`docs/spikes.md`) | v25 session, 12-23 |
| V2 | Gauntlets: 24 fixed runs of 8 real rooms, health carried over | Rooms-wide is saturated and refills his health | Ranks v22 and v25 like endless does | done: 36 of 40 counted on both sides (12-24). v25 clears 6.81 of 8, v22 6.58: -0.22 (-0.53 to +0.08), p = 0.24; half hearts lost per room 1.01 and 1.15; all 8 rooms 44% and 36%. Same order as endless, not clear either. The interval is tighter than planned, but the runs are easier than planned (expected about 4-5 rooms), so there is little room left to improve: see V11. v26 plays it next | v25 session, 12-24 |
| V3 | `run_eval`: play a list of seeds from an earlier result, and several setups per seed in shuffled order | Two endless baselines went stale | `ppo-seq1` on v25's 53 seeds | done: `--seeds-from`, `--arm`, `finish`. First use: `ppo-seq1` on v25's 75 seeds | v25 session, 12-23 |
| V8 | One eval queue that owns the game (`eval/queue.py`), standard protocols (`eval/protocols.toml`) and a dashboard page for both | Every eval so far ran from a throwaway script, with its own run count and stopping point | No more throwaway scripts; verdicts without a session looking at them | built (`eval/evalq.py`): **use it for every eval from now on.** `python -m eval.evalq` or the dashboard's Queue page. Left: see it through its first real jobs | v25 session, 12-23 |
| V11 | Gauntlet suite: replace Mirror and Mineshaft rooms without enemies | 13 legs in 12 of 40 gauntlets; 2 of 11 variants seen, both empty. An empty leg counts as not cleared, for both sides alike | No `empty` legs | done (`75da04b`, user's decision): second version, stages 3-5 with a boss at the end of each, 5 items at the start, no Mirror or Mineshaft rooms, none that were empty before, no Mom on stage 5. Estimated 4.5-5 of 8 rooms for v25 (6.8 on the first). Its first results, v25 and v22, are queued | v25 session, 12-24 |
| V15 | Gauntlet: a death just as the room clears, or just after, was missed. The game sat on the death screen, then the eval went on in a new run with full health | Game 3 stood still on 12-25 at 00:03 (g29-6, last half heart lost as it cleared). 2 gauntlets in the results so far: v26's g26 and v22's g29 | Tests from the logged case | done: such a death ends the gauntlet and restarts at once; a room cleared at the cost of his last health counts as a death. `eval.gauntlet` also cuts old results there, which the queued jobs need (they play older commits). v26 6.67 of 8 rooms instead of 6.69, no verdict changed. A runner started before this scores the old way: `evalq judge` the 12-25 gauntlets after they finish | stall session, 12-25 |
| V16 | Dashboard overhaul: evals and sessions on one page, comparison of two bots with the reasons, checks per fighter, full runs first; data folders named after fighter and eval, old ones too where safe (user, 12-25) | The page grew by addition; timestamps say nothing in lists | The user finds which bot is better and why without the terminal | done, 12-25: Evals page (sessions and evals together, full runs first, room suites folded), Compare page (verdict, survival curve, and why: losses by part of the bot, area and stage), checks per fighter with queue buttons; Insights is gone. A replay window from the end of a 12 h log opens in 8 s instead of minutes. New data folders are named `<stamp>-<fighter>-<eval>`; 179 old ones renamed (`tools/rename_data.py`, log in `data/RENAMES.jsonl`). Still to do by whoever ends the queue: run `python -m tools.rename_data --apply` again for the folders it was using | dashboard session, 12-25 |
| V21 | The dashboard reads `eval/protocols.toml` only when it starts (`ui/server.py`, one `Store`) | Until it is restarted, jobs added on the Queue page get the old sizes and options, and "judge" uses the old rules. Found with V19 | A changed protocol shows on the Queue page without a restart | built 12-26 (`a7502cd`): the dashboard looks at the file's time and size on every request and rereads it when changed; a broken file keeps the last good one. In effect from the dashboard's next restart | night subagents session, 12-26 |
| V23 | The interim look with no finished baseline says "the baseline played without the strategy layer": the baseline is just empty (`with_abilities([])` is False). Say there is none, and look once it exists | The three endless jobs of 12-25 23:42 all logged it at 25 runs. v25's run is the baseline, so v27 and v28 may get no early stop at 50; the final verdicts are not affected | The message, and a look at 50 | todo | **Done 12-30 (V24):** looks compare the seeds both sides have finished, also while the baseline is playing |
| V22 | Record the protocol in the job's state when it starts | After a runner restart, a half-played job goes on by the file as it is then: a changed `abilities` or stopping rule would mix two settings in one eval. Found with V19 | A job resumed after a restart keeps its protocol | built 12-26 (`1962580`): the job's state holds `as_started`, its protocol entry; it is played on and judged by that. 4 new tests fail on the old code. In effect from the runner's next restart. Not recorded: fighters, and the protocols it is compared with. The three endless jobs of 12-25 have no entry until the new runner has taken them up again: don't change their protocol before that | night subagents session, 12-26 |

## Runs

| ID | What | Status | Who | Notes |
|---|---|---|---|---|
| M1 | Endless eval of v24 (`eval/results/20261222-175406-ppo-v24-1200m`) | done | v25 session, 12-22 | Stopped at 28 of 100 runs to free the game for v25. Mean stage 3.29 vs v22's 2.50 (p = 0.004; 0.01 without v22's 12 stuck runs); reached stage 4+: 12 of 28 vs 15 of 100; furthest stage 7; none stuck. Hits per room 0.28 vs 0.295. Not a clean policy comparison: code at `0879b4b` also has the Labyrinth boss-room fix, the blocklist and the exploder table, which v22's run lacked. It is the "before" for C1-C5. |
| T1 | v25: v24 + sim v1.14 (exploders, aligned beams, wall creeps, pit lakes), 1.2B steps | done | v25 session, 12-22 | Trained (`runs/ppo-v25-1200m/best.npz`). Sim v1.14, 1,024 rooms: v25 79.3% clear / 1.24 hits, v24 76.7% / 1.41, v22 73.7% / 1.55. Rooms-wide, 3 runs: 151/180, bosses 20/36, 1.53 hits (v22 147 / 17 / 1.59; paired p = 0.54 clears, 0.59 hits): not clearly better, but the default since 12-23 (user). Lasers 60 → 54 hits, explosions 16 → 15. Endless, 75 runs against C6's 53 of v22, same code: mean stage 3.48 vs 3.13 (p = 0.26), stage 4+ in 34 of 75 vs 19 of 53, half hearts per normal fight 0.35 vs 0.44 (p = 0.012, one of nine lines). Not clearly further, not worse: stays the default (`eval/baselines/endless-ppo-v25/`). |

## For the user (H)

| ID | What to do | Why, or what should happen | For | Status | Result |
|---|---|---|---|---|---|
| H1 | Merge `strategy-abilities` into `main` | Nothing in S1-S7, S9-S11, S13, S14, S16 has run in the real game | done, 12-23 (`fcffa34`) | On `main`, mod 0.4.0. The game still runs the old mod until `luamod isaac_agent` or a restart: not while an eval is playing. Endless runs in the eval queue leave the strategy layer off (`abilities` in `eval/protocols.toml`) |
| H2 | Give him an active, a card and bombs. **Do this one first** | He really presses the buttons: the item goes off, the card is used, a bomb is laid, each once and not twice | S1; everything below depends on it | done, 12-24 | Active and bombs work: D6 pressed once, full to empty, Ipecac became Seraphim; 11 bombs laid, one per press. The card was used in the next run |
| H4 | Let him into a shop with 15+ coins, and into a devil room | Walking onto it buys it. He takes the best thing, leaves 2 full hearts after a deal, and doesn't brush against deals he doesn't want | S6 | done, 12-24 | Shop: a heart for 5 coins. Devil room: took Guppy's Collar, kept 3 hearts, left the other deal. **Bug, fixed:** he then stood there 6 minutes, as the door back calls the boss room an ordinary one |
| H18 | Lil Gurdy and Lil Abaddon: hold fire, then let go after different times | Whether letting go sets them off, or full charge does | C11 | done, 12-27 | Measured by `tools.charge_spike`, not by hand. Letting go sets off both: Gurdy dashes after any hold, better the longer it was; Abaddon's ring needs 34 updates of fire (docs/spikes.md) |

## Older

| ID | What | Result |
|---|---|---|
| D1 | v24: v22 + 1.2B steps | Tied v22 in rooms-wide (148 vs 147 of 177); not adopted |
| D2 | Idle in a Labyrinth floor's first boss room | Fixed in `0a8b258` (7 of the 12 stuck runs) |
| D3 | Blocklist Ipecac and Fire Mind; exploders by variant | `35daf9e` |
| D4 | Map knowledge (was S8) | **Fair** (user, 12-22): the bot may not use secret room locations from the mod. It has to work them out as a player would. Hidden data may be logged to score it, never used to decide. |
| E1 | Compare room evals room by room | `d5cad2e`: `eval.aggregate --vs` pairs rooms. A gain of 5 points and 10% fewer hits is found 36-39% of the time at 59 rooms x 3 (hits: 1% before), 81-88% with both wide suites x 3 (`docs/spikes.md`, "Paired room evals") |  | done: `eval/paired.py` (`d5cad2e`), used by `eval.aggregate` for room suites |  |
| E2 | Automatic report for full runs | `python -m eval.run_report <results> [--vs <later>]`, also in the dashboard. Matches every damage bucket of E's hand-made table for v22. For C6: `--vs` against `20261222-014228-ppo-v22-200m`; its counts are per 100 rooms, since longer runs meet more of everything. |

## Where things stood on 2026-12-22

The numbers the first controller fixes were chosen by. TASKS.md has the current ones.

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

# Details of finished tasks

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

## Decided or dropped on 12-24, evening

Questions put to the user, with the recommendation given. The answers are in `TASKS.md`, or here where they end a task: T3 and T5 dropped (user).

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

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| T3 | Boss signature moves: jump landing, long slide, dash, burrowed travel | 5 bosses (Dingle, Pin, Widow, Monstro, Famine) cause 72% of boss contact hits | Contact hits per fight with those bosses | dropped (user, 12-24). Was: todo | |
| T5 | Takeover data on `rooms-focus-train`, then a fine-tune | Bosses, lasers, creeps, exploders | Rooms-wide | dropped (user, 12-24). Was: todo (needs the user to play) | |

## Several games and faster games (moved 12-25)

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| V9 | Run the game faster than real time: extra `Game():Update()` calls per frame (`agent_speed <n>`) | Game time is the bottleneck: 75 endless runs take about 19 h | Same movement per update and same hits per fight at 1x and 2x | **Tried 12-25: 2x plays worse.** v25, rooms-wide, game 1 at 1x beside game 2 at 2x, same code (`7454489`): rooms cleared 52/60 against 44/60 (p = 0.008), hits per room 1.18 against 1.95, deaths 8 against 15. Don't use `agent_speed` for evals. Why it differs isn't known. The mod resets the speed when its connection drops, so it must be sent on the eval's own input. 2x results are in `_archive/` | v25 session, 12-23 |
| V10 | Two games at once: `scripts/launch_game.ps1`, `--game 2`, and a queue that plays a job in each (`docs/several-games.md`; mod 0.3.9) | Game time is the bottleneck; the user got two copies open on 12-23, each at about 0.23 of a core and 540 MB | Same policy on the room suite, one game open against two: fps, clears and hits per room within noise | done. **Checked 12-25**, v25 rooms-wide: game 1 alone 51/60 cleared, 1.57 hits per room; beside a second game 52/60, 1.18 (p = 1.0 and 0.014). Alone is in line with every other v25 room check (1.50 to 1.57, some alone, some beside others), so no sign that several games make play worse. The 1.18 run is the odd one, unexplained. Compare arms that play under the same conditions. The alone run froze for 5 h (black window, resumed on a keypress) | parallel games session, 12-23 |
| V18 | Queue page: numbers of the evals being played | User, 12-25 | Seen on the page while three games played | done: each playing job shows the run in progress (seed, stage and health at the last choice of where to go, hits, fps), its results so far, whether the strategy layer is on, and its latest runs (`ui/groups.py` `live`, `/api/queue/live`) | queue stats session, 12-25 |
| V20 | Dashboard lists the session folders once per page, not once per eval | `find_session` read `data/eval` again for each of 182 evals: about 60% of the time of the slow pages | Same output, faster | done 12-25: sessions 1.52 → 0.52 s, evals 1.21 → 0.25 s, form options 1.39 → 0.39 s, output identical (`eval.triage.list_sessions`). A database was considered and not needed: all result rows parse in 0.13 s | data storage session, 12-25 |
| V19 | The queue runner reads `eval/protocols.toml` only when it starts | The runner has been up since 12-24 19:45, so it missed `eaf6935` (12-25 16:09): the endless jobs of 12-25 22:30 play with `--no-abilities`, though they were meant to have the strategy layer on | A changed protocol reaches the next job without a restart | built 12-26 (`ea929d8`): the runner reads the file again before each job; a job with results keeps the protocol it started with; a file that can't be used is logged and the last good one stays. 5 new tests fail on the old code. In effect from the runner's next restart; until then restart it after a change. The leftovers are V21 and V22 | night subagents session, 12-26 |

## Review of the planner's choices (12-30)

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| V7 | Offline review of the planner's choices, then the 2 x 2 test with `ppo-seq1` | One set of runs answers both questions | SPEC §14.4 | done 12-30. The 2 x 2 test was dropped with `ppo-seq1`. The user judged 100 choices blind (the 12-24 page) and matched 70. Item values, the shop's points for bombs, cards and pills, and the price of soul hearts changed; today's rules then match 79 of the 100, against 70 before the change. No local LLM (SPEC §10's gate): what differs looks fixable in tables and rules (S36) | review session, 12-30 |

## Counting wins and boss fights (12-30)

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| V25 | Count a final boss killed as a win, and a boss room as one fight (`eval/counting.py`) | A big chest that ignored him on stage 11 didn't count: v28 showed 2 wins in 75 where 8 reached stage 11 and none died. A boss room entered again counted as another fight: It Lives read 28 of 53, is 28 of 33 | v28's results of 12-25 recounted | done 12-30: report, budget, dashboard, summaries, ledger and aggregate. Boss fights entered with 3 half hearts or fewer: 25 of 32 won (read 24 of 57). Verdicts of v27 and v28 against v25 still hold. A stage 10 chest that ignored him is still not a win: old rows don't say whether he held a photo | project assessment session, 12-30 |

## Cleanup of 12-30

Word for word, with what came of each. What is left over has a row in TASKS.md.

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| C10 | Tell red poop from normal poop | 3 hits in cleared rooms; the mod doesn't send the grid variant | Red poop hits | doing **12-30:** done: mod 0.4.2 sends the poop variant (`ed39bcf`) and he keeps off red poop outside fights (`World` obstacles that hurt) | v25 session, 12-24 |
| C26b | Keep off machines and beggars in fights, use them only in cleared rooms (user, 12-24; left over from C26) | The fighter still walks into them: 3 times in 14 sessions | Coins or health paid in fights | doing **12-30:** built (`2f770f6`): in fights he keeps off machines and beggars, unless the only way round is a hit | v25 session, 12-24 |
| C29 | Stuck in a stone turret room and shot from about step 470 on | Offline loop of C27, turret rooms 12/13/19/20 between doors 1 and 3, before and after C27 | Hits by stone shooters | todo, a decision: close it, or a timed crossing. Looked into 12-26, nothing changed. The dodger refuses the way across two rows of shooters, since no single follow-up move is safe for 24 updates; after `DODGE_LIMIT` (300 steps) he walks through and takes about one hit per crossing. The loop fires in a cleared room, which the shooters in the logs mostly stop doing, so only walks to an unpressed plate are real. **Recommendation:** close it unless such hits show up in the endless runs; then time the crossing, as for spikes that go in and out **12-30:** closed 12-30 (user). Taken up again as a new row (timed crossing) if the r1 runs show such hits; it is under "Built, to be confirmed" | night subagents session, 12-26 |
| C30 | He stands still in a plate room when the plate nearest in a straight line is walled in, though pressing another would open the way | Gauntlet `g27-2` (`d.438`, v25, 12-25): all 1800 steps in `puzzle` mode, timed out | No timeouts in `puzzle` mode | built: he takes the plate with the shortest walk (`_next_plate`); test in `test_spikes.py` fails on the old code. Not seen in the game: whether the other plates open the walled one **12-30:** on `main` (`a7a3b87`) | plate-room session, 12-25 |
| C31 | Spiked rocks look like any other rock to the fighter (no channel in the observation) | 1 of 15 logged brushes on 12-24 was in a fight, 14 while bombing (fixed in `56c9f10`, newer than the code the running evals play) | Damage with source 0 within 40 units of a grid type 25 | built on `mod-next`: he keeps off them in fights, unless that gets him hit. A channel for the policy: with the next schema change **12-30:** on `main`. The channel for the policy is T21 | user (seen in run 13 of the v26 eval) and v25 session, 12-24 |
| C32 | Leftovers in a cleared room (fires, a fly) kept the fighter on, and it sees neither the hole nor pedestals: he fell down the hole past an unseen item, and swapped actives in passing | 21 of about 230 floors ended in fight mode on 12-24; seed 30QQ 6HWF left A Pony without a decision, D6 and book changed places 20 times (docs/spikes.md) | Floors left in fight mode; items left without a decision | built on `mod-next`: he keeps off the hole, off actives he would swap for, off choices and blocklisted items until the fight is over. In a room that isn't cleared the hole stays allowed (Mother) **12-30:** on `main` | user (seen in run 13 of the v26 eval) and v25 session, 12-24 |
| C33 | Friendly NPCs (My Shadow's chargers) counted as enemies outside the fighter: he fought them in every cleared room until `CLEAR_FIGHT_LIMIT`, up to 40 s each | User, 12-25; `20261225-224343-p8125` (v27, seed F3SL 87FM): 14,972 of 22,754 steps in cleared rooms had such a "target", 474 with the fix | No `combat` steps in cleared rooms with only friendly NPCs | built: `World.enemies` leaves out FRIENDLY ones; test in `test_agent.py` fails on the old code. In the endless runs from 12-25 23:42 on; seed F3SL 87FM comes up again there, to compare. Black Powder isn't involved: the mod doesn't send player creep **12-30:** on `main` (`dd926b0`) | friendly-NPC session, 12-25 |
| C39 | Runs ended as `chest_unopened`. After Isaac and ??? the game ignores a touch made as the big chest appears, for as long as he stays on it (one Sheol case too). After 3 s on it he now steps two tiles off and walks in again | 31 of the first 204 runs with the layer on. Reproduced on game 1, 12-27: stuck at 10 units for 20 s, stepped off and back, the run ended | No `chest_unopened` in full evals. The four endless runs on `6e7e540` still have it: their wins and stage 11 are understated | built, and seen working in the game on Blue Baby's chest (game 3, 12-27); `chest_retry` counts it **12-30:** confirmed: no `chest_unopened` in the first 37 runs of the r1 release check, against 33 in the 225 runs of 12-25 | oversee session, 12-27 |

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| S19 | What seeing the whole floor costs him: `eval.full_clear`, also in the full-run report (user, 12-24) | 6 floors of game 2: net -1.3 half hearts per floor, no deaths. From stage 7 on he looked for a treasure room that isn't there: 3 runs of 3 died, fixed (`docs/spikes.md`) | Health on entering the boss room, items, stage reached, with `explore_from` at 6 against 99 | report built, 12-24. Next: full runs with the strategy layer to feed it **12-30:** done: the report has run on 225 full runs. v28, 460 floors: 3.2 extra rooms per floor, 0.21 half hearts lost in each, net -0.1 per floor, 2 of 54 deaths there. Whether to explore less is S31 | v25 session, 12-24 |
| S26 | With the Polaroid always up to the Cathedral, with the Negative always down to Sheol (user's rule, 12-24) | 4 runs went on from the Womb, all down to Sheol: 3 with the Polaroid, 1 with the Negative | Stage type after stage 8 or 9 against the photo he holds | built (`7d07c49`, `8af1019`); **does nothing until mod 0.4.1 is loaded** (V12), since the mod didn't send the beam of light. With the Polaroid he waits up to 10 s for the beam. Without a photo he goes down, as before. He takes whichever photo is nearer, mostly the Polaroid (6 of 7), since both are worth 6 **12-30:** mod 0.4.3 is loaded since 12-30, so the rule can act now; still to be seen in the runs | v25 session, 12-24 |
| S28 | One price for health, used for every trade: deals, black markets, curse and sacrifice rooms, spikes, blood machines, hearts for sale (user, 12-24) | Each place has thresholds of its own now, the same on floor 2 as on floor 4 | Logged choices replayed (`tools.decisions --check`), then health on arriving at stages 4 to 8, and stage reached | doing **12-30:** built, on `main` (`a2d6103`, `d5cbdf4`): `agent/health_value.py`, `config/health.toml`; the price of soul hearts was adjusted after the user's review (V7) | v25 session, 12-24 |
| S29 | A win is when the game itself ends the run: through the big chest after Isaac or Satan, on to the Chest or Dark Room with the photo (user, 12-24) | Evals stop at the big chest and call it a win | Runs that go past stage 10, and `game_end` recorded once per win | doing. Results from before count wins by the old rule **12-30:** done (`79120fa`): 30 of the 225 runs of 12-25 went on to stage 11; how wins are counted since 12-30 is V25 | v25 session, 12-24 |
| S30 | Look for the super secret room: always beside one ordinary room, mostly near the boss | He tried 2 such walls on 145 floors, with bombs to spare on 110. First guess right 49%, second 26% (265 floors, docs/spikes.md) | Super secret rooms found per floor, and what they held against the bombs spent | built on `mod-next`: with 2 bombs or more, none kept for a tinted rock, and the boss room known, up to 2 walls within 4 map cells of it **12-30:** on `main` | user (seen in run 13 of the v26 eval) and v25 session, 12-24 |

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| T14 | Make standoffs cost something in training: he stays off and hurts nothing, mostly near Hosts | Sim: 40% of corridor rooms with Hosts unfinished at 120 s. Game: `approach` had to step in in 6% of v22's fights. Waiting is nearly free (`docs/sim-history.md` v1.16) | Sim rooms unfinished at 120 s (v25 5.8%) with no more hits per room; then `approach` use in the game | doing: v26 trained, better in the sim (unfinished 3.5% against v25's 5.7%, 8-room sequences 4.14 rooms against 3.60), no clear difference in the game: room check 1.47 hits per room against 1.53 (p = 0.65), gauntlet 6.69 of 8 rooms against 6.81 (p = 0.71), `approach` in 5.0% of the gauntlet's fights against 5.7% (v22 10.8%). endless done 12-25 (75 runs): stage 3.87 against v25's 3.48 on the same seeds (p = 0.10, likely 0.04 worse to 0.84 better; v25's runs are from older code), 3.13 for v22 (p = 0.02). The default stays v25 **12-30:** closed: v26 is better in the sim, not clearly better in the game. The standoff cost stays in the sim, so later fighters trained with it | v25 session, 12-24 |
| T16 | Boss rooms and spawns in the sim: a shot speed of their own for bosses, fewer companions, enemies that split or spawn others in normal rooms | A sim boss room starts with 6 enemies, a real one with 1-2; 23% of the enemies in logged normal fights turn up later, none in the sim (T7, `docs/spikes.md`) | `eval.fights --compare` | doing **12-30:** done: sim v1.19 (`822d5ff`, `e34318f`); v28 trained on it | v25 session, 12-24 |
| T18 | Train v27 on sim v1.18 | v26 got better in the sim, not in the game: the sim had weak bosses, too many lasers and long warnings (T7) | Sim v1.18's fixed rooms (v25 75.0% cleared, 1.97 hits per room; v26 78.3%, 1.93; v22 69.8%, 2.30), then the game against v25 on the same code | doing: `ppo-v27-600m` from v25, lr 1e-4, 600M steps, since 12-24 11:05. The laptop was shut down at 406M steps; the rest ran as `ppo-v27b-194m` (from its last weights, lr from 3.2e-5), done 21:26. **Sim, same 1024 rooms:** 77.2% cleared, 1.83 hits, 13.0% deaths (v26 78.3 / 1.93 / 14.3, v25 75.0 / 1.97 / 14.8, v22 69.8 / 2.30 / 17.7). Runs of 8 rooms on one health bar: 2.76 cleared (v26 2.50, v25 2.36, v22 1.80). Better at health, level with v26 on clears. v27's game results (12-25): gauntlet 4.92 of 8 rooms against v25's 4.10 (p = 0.029) and v22's 4.00 (p = 0.019), **clearly better**; room check 1.38 hits per room against 1.57 and 1.67, no clear difference. Endless is due, on the new code after the merge **12-30:** done: endless on 12-25 to 12-27, stage 6.77 against v25's 6.27 (p = 0.251), no clear difference; it loses clearly less health per fight (0.325 against 0.374, p = 0.012) | v25 session, 12-24 |

| ID | What | Why | Judge by | Status | Who |
|---|---|---|---|---|---|
| V12 | Load the next mod version. Branch `mod-next` has 0.4.1: the beam of light and the photo he holds (S26) | `mod/` is what the running games load, so mod changes wait on the branch until no job is playing | `hello` says 0.4.1 in both games; `lights` in the log after It Lives | built, tested in the fake game. Next: pause the queue (`give`), merge, `luamod isaac_agent` in both games, `resume`. Do it before the next endless jobs. C10, S18 and V4 can go in the same version (H24) **12-30:** done: mod 0.4.3 is what the games load since 12-30 (release r1). Mod changes now reach the games through `tools.mod_release` | v25 session, 12-24 |
| V13 | More than two games: up to four (`docs/several-games.md`; user's decision, 12-24). Games 3 and 4 keep their saves in Documents, outside Steam's three slots | More jobs at a time; about 0.3 of a core and 1.4 GB of reserved memory per game with its eval | The launcher's check finds the local saves in the real game; then fps of 3 and 4 games at least 28 updates/s | built 12-24, in `main`. Game 3 works in the real game: it loaded its own saves, and three games at once made 28.9, 28.3 and 29.4 updates/s (2.4 min, training in WSL going). Steam Cloud was still on after game 3 closed. Since 22:20 on 12-24 game 3 plays queue jobs, at 30.0 updates/s beside 29 in the other two. Left: a fourth game. After that, to gain more: play one long job in several games (now a job is never split) **12-30:** done: four games at once since 12-30, about 28 updates/s each a few minutes in; long evals are split into parts across the games (V24) | parallel games session, 12-24 |
| V14 | Queue watchdog: also unstick a game that died while the runner was restarting. `press_space.ps1` finds a game by its live connection and the runner only presses for a game it has seen connected, so a game on the death screen waits for ever; fall back on the process id in `data/games/<n>.json` | On 12-24 at 13:49 game 2 was in a fight when the runner was restarted; Isaac died and it stood still until a hand-sent space at 13:54 | Test: a restarted runner with a known process and no connection presses space, and never in another game's window | built, merged into `mod-next`; the script told games 1 and 2 apart when it was run (12-24 22:16). The case itself hasn't come up again. Until it is in `main`: pause with `give` and let the run end before restarting the runner **12-30:** done, on `main` (`92a3e39`). A related case is open in `docs/several-games.md`: a game left on the death screen after `give` and `resume` (12-30) | v25 session, 12-24 |
| V17 | An interrupted eval counts on: "seed 21/75" instead of "1/55" | User, 12-24 | The status line after a restart | built on `mod-next` (`--played`, sent by the queue). Jobs added from older code still count from 1 **12-30:** done, on `main` | user (seen in run 13 of the v26 eval) and v25 session, 12-24 |
| V29 | Why did r2 come out behind r1 with v28 (stage 6.32 against 7.12, p = 0.052)? | **Traced 01-01, no cause found; most likely chance.** Both releases' encoders give v28 the same action on 60,000 logged combat steps. Today's values change 91 of about 92,600 logged r1 choices. Game speed alike (about 28 updates/s). The gap is more deaths by stage 4 (28 against 16) and damage per normal fight on stages 2, 3 and 7. On r2, v29 (same seeds) is level with r1's v28 (stage 7.15 / 7.01, normal fights 0.22 / 0.22), though it is another fighter; S31's fixed arm (v28, 18 new seeds) reached 7.17 | Would need v28 on r2 again on the same seeds | done: no change made |  |

## v29's sim changes (12-31)

| ID | What | Evidence | Judge by | Status | Who |
|---|---|---|---|---|---|
| T22 | Aimed beams that fix their aim before they fire: the sim aims them at the moment of firing, so they can't be dodged there. Show the policy the fixed line too (`beam_pending` is only for beams along an axis; `BEAM_EMITTERS` lacks the Eye) | Eyes (type 60) fix the line about 10 updates ahead: it passes within 0.4 units of where he stood then (604 beams). He is hit when he moved about 6 units sideways in the 12 updates before, missed at 19 to 37. They made 144 of 184 laser hits against It Lives (225 runs), and 105 of v28's 284 laser hits in all rooms (docs/spikes.md, 12-30) | Hits by Eyes per beam, in It Lives fights (138 of 479) and elsewhere (v28: 43 of 125); laser hits per 100 rooms | doing, first of v29's changes **12-31:** built 12-31: sim v1.20 and schema v9 (SPEC §7, `docs/sim-history.md`). The line is fixed when the charge starts, half of the aimed beams are flashes, and the policy sees the line (`aim_*`). v28 plays v1.20's rooms at 81.6% cleared, 1.54 hits per room. In v29 | v29 recipe session, 12-30 |
| T19 | Long boss beams that stay on and turn slowly, in the sim as a generic attack: he learns to leave the beam, not just its first line | The Frail (`pin/2`): 0 won of 5, entered at about 5.6 half hearts, all 5 runs ended there. 27 beam hits, 13 within 2 s of the one before (full-run scan, 12-25). Endless of 12-25: It Lives (`moms_heart/1`) cost v28 5.4 half hearts per fight, about a quarter of its boss damage, and 75 of the 93 hits there were lasers. **Checked 12-30** (docs/spikes.md): 40 of the 184 laser hits there, in all three fighters' runs, are of this kind, a cross of four thick beams that spins at about 1.7 degrees per update for about 110 updates; the other 144 are T22 | Sim rooms with such beams; The Frail and other beam bosses in full runs | todo, for v29. Two kinds: beams that turn after him (The Frail) and crosses that spin steadily. The policy has no memory and sees only a beam's angle, so it needs the turn rate as an appended hazard feature. Checked 12-26: `--beams` (T9) barely helps, 18 of 20 beams still touch him against 19 (docs/spikes.md) **12-31:** built 12-31: sim v1.21 and schema v9. A boss's laser may turn after him or be a cross that spins; some other emitters do the same. The policy sees how fast each beam turns (`turn`), read correctly on the logged It Lives and Frail fights. In v29 | v29 recipe session, 12-31 |
| T20 | Bosses that patrol along a wall, with contact damage, in the sim as a generic movement: he learns to keep away from that wall | The Haunt: 3 won of 8, about 6 half hearts per fight. All 19 contact hits of its last phase came in the strip along the top wall, where he spent 38% of that phase (same scan) | Contact hits by such bosses in the sim; The Haunt in full runs | todo, for v29 **12-31:** built 12-31: sim v1.21. A fifth of the bosses fly along one of the four walls, corner to corner, shooting, touching it as logged. With T19, v28's sim rooms get harder: 77.7% cleared, 1.59 hits per room, 12.9% deaths, against 81.6 / 1.54 / 9.5 on v1.20. In v29 | v29 recipe session, 12-31 |
