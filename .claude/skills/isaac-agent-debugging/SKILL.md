---
name: isaac-agent-debugging
description: How to find out why the tboi-agent bot misbehaved in the real game, and the design lessons for its scripted tiers — auditing sessions from raw logs, attributing hits to agent modes, finding pinned/stuck stretches, reconstructing a decision at a logged moment, writing a regression test from it, and the known pitfalls of trajectory-scoring combat, navigation and floor strategy. Use this whenever the user reports the bot getting hit, stuck, dithering, ignoring items, dying, or eval results look bad; when tuning baseline_combat / room_controller / strategy; or before M3+ policy work that compares against the scripted baseline — even if they just say "it got stuck on a pot" or "look at the eval logs".
---

# Debugging the Isaac agent

The user watches the bot in game and reports symptoms in a sentence. The logs hold everything needed to explain it: every raw observation, event, and action the bot sent, now including its mode and target. Work from the logs to a specific cause, prove it with a test that fails on the old code, then fix.

## 1. Audit first

```
python .claude/skills/isaac-agent-debugging/scripts/audit_run.py data/eval/<ts> [data/agent/<ts> ...]
```

For each session it prints the mod version, the episodes (seed, ending, highest stage), and every hit. For each hit it shows the room type, the agent's mode at the time, the damage class, the source entity name, and whether Isaac was pinned. It also lists pinned stretches (holding a move without moving, and what blocked him) and the longest rooms. Sessions recorded before the `dbg` field existed show mode `?`.

Read it with these questions:
- **Which mode took the hits?** `combat` means the fighter's dodging; `cleanup`/`navigate`/`puzzle` means the room controller walked into something; `wait` means a threat it doesn't model (intangible jumpers).
- **Same source hitting repeatedly** about 30–50 frames apart means the bot isn't escaping a chaser, or is pinned.
- **Pinned stretches blocked by a grid type** point to the move scorer's obstacle handling. Blocked by an enemy: bodies block movement too.
- **Very long rooms**: dithering, an unreachable or unhittable target, or the agent idling (e.g. the eval had already finished).

Check the obvious explanation before the clever one. One "stuck for 883 steps" episode was simply the eval having finished, with the game restarted on the same seed and the controller idle.

## 2. Zoom in on a moment

For a specific stretch, iterate the raw log yourself (`bridge.logger.read_raw`). Pair each `act` (direction `out`) with the `obs` of the same frame. **Frames restart every run**, so track the episode via `game_started` events, or frame lookups silently mix runs. Print the player position, the action, the nearby NPCs (`type`, `x`, `y`, `coll`, `active`, `vuln`) and the grid around the player (`World().update(obs)`, then `grid.types` / `grid.walkable`).

To see **what the current code would decide** there, replay an `AgentController("play")` over the log up to that frame. Feed `on_event` for events and `act` for control-mode obs; call `world.update` only for record-mode obs. Then inspect `room.combat.debug` (target, firing spot) and score each move with `_Threats(world, can_fly).cost(predict(...), r)` plus the walk term. Decisions only match the logged actions exactly if the code hasn't changed since the run, so read mismatches as "the code changed", not as a bug.

## 3. Turn it into a regression test

Rebuild the situation with `tests/fixtures.py` (a room grid with the obstacle, NPCs at the logged tiles, the player position), assert the property that was violated, and **confirm the test fails on the old code** (`git show HEAD:agent/<file>.py > agent/<file>.py`, run it, restore). Twice in this project a first-draft test passed on old and new code alike. Small jiggles in enemy positions (a few units per step) reproduce real-game near-ties.

## 4. Known pitfalls (already fixed, so don't reintroduce them)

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
- **Combat watchdog (room controller)**: 4 s of combat without moving a tile or lowering target HP switches to `approach` mode for up to 10 s. It follows the A* path to the nearest enemy (shooting blockers) and ignores danger. The 10-update rollout can't follow winding routes: in a room of 1-tile corridors it stood still for 2300 steps, and behind a poop-sealed pocket for 1800. The user's priority for the baseline is **never stuck**, even at the cost of hits.
- The navigator's straight-line look-ahead checks the **hitbox corners**, not just the center line. Otherwise it steers along a corridor while the hitbox still overlaps the corner rock.

**Room controller**
- A fresh pedestal has `Wait > 0`: stand on it. Mark a collectible "touched" (the guard against active-item swap loops) only when it was actually pickable.
- Door traversal: walk to the tile inside the door, then push toward the door center. Give up after about 40 steps → `door_failed` → the strategy blacklists that door.
- `WAIT` (room not clear, nothing to shoot) times out after 30 s, so a stuck spawn can't hold the bot forever.
- Paths avoid spike tiles outright when another route exists. Pickups reachable only over spikes are skipped, except pedestal items with more than 2 hearts of health. A short direct approach must not cut a spike's corner.
- Trinkets, pills and cards **swap** with the held one. Take them only into a free slot (mod 0.3+ reports `trinket0/1`, `max_trinkets`, `card`, `pill`). Older logs fall back to a touched set. Lil batteries only when the active item isn't full.
- `items.toml` `[trinkets] blocklist` (matched without the golden flag): Cursed Penny teleports on every coin, which pulled the bot out of the boss room four times.
- Navigator progress is measured **along the A* path**, not straight-line. A detour that first leads away (spike maze) used to trip "stuck" after 3 s.
- The STUCK random walk only picks moves whose hitbox stays off spikes for 48 units (it killed the bot at one heart in a spike maze).
- Fires (entities) are reported as blockers a tile early, and `_shoot_blocker` backs off to 64 units from a fire while shooting it: stopping next to a red fire, the player slid into it.
- A trapdoor is **shut (state 0) while the player is near** and opens at about 90-130 units. On a shut one, walk 140+ units away first (the bot hovered on one for 150 frames).

**Strategy**
- Stop exploring once both the treasure and boss rooms are known; go treasure → boss → trapdoor. Locked doors only count with a key.

**Eval harness**
- After the last seed the controller is idle (`done`). The status line says so; F8 "skip" only works while a seed is playing.

## 5. Still open (as of the last audit)

The scripted bot at `8752b8c` is the **frozen M2 baseline** (`eval/baselines/m2-scripted/`). Fixing a bug in `baseline_combat.py` changes the baseline: re-run the 3 baseline evals after such a fix, or leave the bug in.

- **Hitbox overlap freeze** (found 2026-12-17, deliberately not fixed): `_Threats.cost` checks hitbox corners at 0.7·r = 7 units, but Isaac's real collision lets him stand about 6 units from a rock or poop edge. Then his *current* spot already fails the corner check, almost every move reads "blocked at step 1" with identical cost, and the hysteresis bonus keeps the last move. Q160 in eval `122454`, ep 16: 190 frames frozen at (250,346) under a poop, holding N, while a fly swarm killed him. Fix idea: ignore obstacle tiles the hitbox already overlaps at the start, and block only on the center entering them.
- **Boss rooms** caused 15 of the 19 baseline deaths (The Haunt, Monstro, Famine, boss projectiles).
- **Contact hits while moving** are most hits (only about 3 of 26 came while pinned). The scripted dodge is weak against chasers. That's the baseline M3+ policies must beat; don't over-tune it blind without in-game feedback.
- **Dead-end pockets**: chased into a 1-tile pocket in the top row by fatties and killed (2026-12-16, ep 8), and again on 2026-12-17 (a 1-tile notch between pots, exit closed by a Fatty and an invulnerable Stoney that ate every tear, about 1000 frames). Firing spots don't account for escape routes.
- **Camo Undies**: the camouflage drops on a fire *button* press. The mod now answers entity-less input queries too (mod 0.3), but this is still unconfirmed: the only Camo Undies pedestal in the suite (CDYY, treasure room) was never picked up. The bot reached about 15–20 units from it, `PICKUP_REACH` (24) marked it touched, and it left. Every other pedestal was taken from that distance. Check it by hand.
- On/off spike state values, the troll bomb fuse and the blast radius are unmeasured (see `isaac-game-knowledge`).

## Measuring physics or timing from logs

Positions and velocities per step are in raw obs. The player moves 2 × Velocity per update; NPCs, projectiles and tears move 1 × Velocity. For fuses and lifetimes, track entities across frames by nearest position. Fast-moving or kicked objects break naive matching, so sanity-check the distributions before trusting a number.
