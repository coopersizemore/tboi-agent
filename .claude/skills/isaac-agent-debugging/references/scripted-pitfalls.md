# Scripted-tier pitfalls and open issues

Read before changing `agent/baseline_combat.py`, `agent/room_controller.py`, `agent/navigation.py` or `agent/strategy/`. Each item came from a real-game audit.

## Known pitfalls (already fixed, so don't reintroduce them)

**Combat move scoring (`baseline_combat.py`)**
- The motion model ignores collisions. Score a move by **where the player actually stops**: the last free point of the rollout. Judging by the predicted end point "through" a rock made pushing into pots look best.
- When a rollout is blocked, the player **stays at the stop point for the rest of the horizon and keeps taking danger there**. Cutting the rollout short dropped that danger and made "push into the wall" the safest-looking move; the bot sat in a corner while troll bombs went off.
- Check the **hitbox** (center ± 0.7r corners) against obstacles, not just the center point.
- **Hysteresis**: keep the current chase target unless another is about 1.5 tiles closer on foot, and the current firing spot unless another scores 2 better. Otherwise near-ties flip every step and the bot dithers in place (39 move changes in 39 steps in the reproduction).
- **Line of fire**: shoot only when the tear's axis path is free of rocks, walls and closed doors (poop and fire don't count). Firing spots must be reachable and lined up with a clear line. Measure distance by walking around rocks (distance field), not straight-line.
- Danger must be **graded** (stronger closer in) so every spot in a blast has a way out. A flat in-radius cost gave no escape direction.
- Active **intangible** enemies (Monstro mid-jump, leapers) are a landing zone: keep clear, don't ignore them.
- Machines/beggars and fires are obstacles: `room_cost` marks slots impassable, fires shootable, and adds extra cost next to fires.
- The distance field walks **through** poop/fires (shootable cost), but the mover can't. If the route to the firing spot crosses one, line up with it and shoot it (`_blocker_on_path`). Before that, the bot stood 800 steps outside a poop-sealed pocket.
- Off-axis "hopeful" shots only when the enemy is within 2 tiles of the line and the tear has a tile of clear flight past it. Otherwise they splash on rocks.
- Combat plans with spikes impassable (`avoid_spikes`). A 25-per-tile A* spike cost still lost to the walk term, so the bot walked over spikes to a firing spot.
- Judge a move's **walk term at the best point it passes through** (plus a quarter of the end point's). By end point alone, every move past the mouth of a 1-tile gap overshot it or hit the rock beside it, and standing still won: 3600 steps next to a Horf.
- **Stall fallback**: 6 s of neither moving a tile nor lowering target HP bans the current firing spot for the room (`BaselineCombat.banned`).
- **Combat watchdog (room controller)**: 4 s of combat without moving a tile or lowering target HP switches to `approach` mode for up to 10 s. It followed the A* path to the nearest enemy (shooting blockers) and ignored danger (changed 2026-12-22, see "Approach" below). The 10-update rollout can't follow winding routes: in a room of 1-tile corridors it stood still for 2300 steps, and behind a poop-sealed pocket for 1800. The user's priority for the baseline is **never stuck**, even at the cost of hits.
- The navigator's straight-line look-ahead checks the **hitbox corners**, not just the center line. Otherwise it steers along a corridor while the hitbox still overlaps the corner rock.

**Room controller**
- **Key blocks are `wall` in the grid classes, not `rock`** (collision class 4): look for `GRID_LOCK` in `types`, and ask `walkable` whether one is open (it stays in the grid).
- A pickup he had no path to is in `ignored` for the rest of the visit: whatever opens a way must clear that set, or he bombs the rock and leaves the pickup.
- **Rocks counted as passable let the path slip between two that touch at a corner** (fixed 2026-12-23): `plan_breach` then saw nothing to bomb. A search that plans to remove an obstacle must pass it as `corners` to `astar`.
- A fresh pedestal has `Wait > 0`: stand on it. Mark a collectible "touched" (the guard against active-item swap loops) only when it was actually pickable. A swap for an active worth more is exempt: that is how he undoes a bad blind swap.
- Door traversal: walk to the tile inside the door, then push toward the door center. Give up after about 40 steps → `door_failed` → the strategy blacklists that door.
- `WAIT` (room not clear, nothing to shoot) times out after 30 s, so a stuck spawn can't hold the bot forever.
- Paths avoid spike tiles outright when another route exists. Pickups reachable only over spikes are skipped, except pedestal items of quality 2+ with 3+ hearts (`ItemPolicy.worth_spikes`, the user's rule). Once on the spikes he finishes the crossing: their damage takes him under the limit, and turning back would waste it. A short direct approach must not cut a spike's corner. The last check is `Dodger.steer(keep_off=...)`: it looks at where he slides, which no path check does. A new mode that means to walk onto plain spikes must be exempted in `RoomController._dodge`.
- Trinkets, pills and cards **swap** with the held one. Take them only into a free slot (mod 0.3+ reports `trinket0/1`, `max_trinkets`, `card`, `pill`). Older logs fall back to a touched set. Lil batteries only when the active item isn't full.
- `items.toml` `[trinkets] blocklist` (matched without the golden flag): Cursed Penny teleports on every coin, which pulled the bot out of the boss room four times.
- Navigator progress is measured **along the A* path**, not straight-line. A detour that first leads away (spike maze) used to trip "stuck" after 3 s.
- The STUCK random walk only picks moves whose hitbox stays off spikes for 48 units (it killed the bot at one heart in a spike maze).
- Fires (entities) are reported as blockers a tile early, and `_shoot_blocker` backs off to 64 units from a fire while shooting it: stopping next to a red fire, the player slid into it.
- **TNT barrels set each other off** (up to about 90 units apart): judge a place by `bombing.blasts`, never by the distance to one barrel. Routes don't step diagonally past a poop or barrel (`corners` in `Navigator._walk`): he wedged between two that touch.
- A trapdoor is **shut (state 0) while the player is near** and opens at about 90-130 units. On a shut one, walk 140+ units away first (the bot hovered on one for 150 frames).
- **Plates before unhurtable enemies**: with only `vuln=False` enemies left and an unpressed plate, go to the plate (PUZZLE). Fighting them for `GUARDED_LIMIT` (90 s) first killed 8 of 100 endless runs. After `PUZZLE_TRIES` failed walks it fights again (a Host may guard the way).
- **Retracting spikes** (`agent/spikes.py`): he slides ~29 units after a release, so braking starts before the last floor tile. Don't let a route double back on the spikes to pass time, or bolt when the next tile is due down within a few updates: both got him hit.
- **Dodging with the fighter off** (`agent/dodge.py`): a safe *place* isn't enough, so score the time spent in danger too (he stood still beside a live bomb). An open door with a bomb in it is shut. Don't pause for a dodge on a timed spike crossing.
- **Sticky nickels** (`skip_coins` in `items.toml`) can't be picked up; he pushed at one for 30 s.
- **Approach goes to a firing spot, not to the enemy** (`agent/firing.py`): walking to 1 tile got him shot, mostly by Horfs, and enemies he can't walk to (wall creeps, across pits) gave only random walks. The "4 s on one tile" stall check misses a policy that drifts about, so 15 s of hurting nothing counts too. Keep the last resort (right up to the enemy after 3 fruitless tries): never stuck.

**Strategy**
- Stop exploring once both the treasure and boss rooms are known; go treasure → boss → trapdoor. Locked doors only count with a key.

- **Errands** (`ScriptedStrategy._errands`; `dbg.why` names the current one): spending the bomb changes the inputs of the choice, so the bomb goal is held until its event (`self.bombing`), or he drops it and stands by it. Plan the breach with barrels first: the barrel is often not next to the rock on the shortest way.

**Eval harness**
- After the last seed the controller is idle (`done`). The status line says so; F8 "skip" only works while a seed is playing.

## Still open

The scripted bot is the comparison baseline: `eval/baselines/rooms-scripted/` (room suite, 140/147 cleared, 0.92 hits per room) and `eval/baselines/m2-scripted/` (floors, recorded at `8752b8c`). (Both predate the 2026-12-22 plate, spike, dodge and approach changes.) A behavior change to the scripted tiers invalidates the matching baseline: re-run its 3 evals after the fix, or leave the bug in.

The items below come from the M2 floor-eval audits (2026-12-16/17).

- **Hitbox overlap freeze** (found 2026-12-17, deliberately not fixed): `_Threats.cost` checks hitbox corners at 0.7·r = 7 units, but Isaac's real collision lets him stand about 6 units from a rock or poop edge. Then his *current* spot already fails the corner check, almost every move reads "blocked at step 1" with identical cost, and the hysteresis bonus keeps the last move. Q160 in eval `122454`, ep 16: 190 frames frozen at (250,346) under a poop, holding N, while a fly swarm killed him. Fix idea: ignore obstacle tiles the hitbox already overlaps at the start, and block only on the center entering them.
- **Boss rooms** caused 15 of the 19 baseline deaths (The Haunt, Monstro, Famine, boss projectiles).
- **Contact hits while moving** are most hits (only about 3 of 26 came while pinned). The scripted dodge is weak against chasers. That's the baseline M3+ policies must beat; don't over-tune it blind without in-game feedback.
- **Dead-end pockets**: chased into a 1-tile pocket in the top row by fatties and killed (2026-12-16, ep 8), and again on 2026-12-17 (a 1-tile notch between pots, exit closed by a Fatty and an invulnerable Stoney that ate every tear, about 1000 frames). Firing spots don't account for escape routes.
- **Camo Undies**: the camouflage (NullItemID.ID_CAMO_BOOST, +0.5 speed) drops on a fire *button* press, which the game does not read through MC_INPUT_ACTION: in the 2026-12-21 rooms-wide-train evals (mod 0.3.2) speed stayed 1.5 for whole rooms of shooting (r012 d.10, r081 d.434; r119 has Libra, which masks the speed). Mod 0.3.4 removes the null effect itself when the agent shoots and sends a `camo_dropped` event; confirm in game that the event fires and speed falls to 1.0. Older note: the scripted bot also once never picked it up: the only Camo Undies pedestal in the suite (CDYY, treasure room) was never picked up. The bot reached about 15–20 units from it, `PICKUP_REACH` (24) marked it touched, and it left. Every other pedestal was taken from that distance. Check it by hand.
- The troll bomb blast radius is unmeasured (the fuse: see `isaac-game-knowledge`).
