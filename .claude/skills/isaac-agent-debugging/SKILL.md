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

**Room controller**
- A fresh pedestal has `Wait > 0`: stand on it. Mark a collectible "touched" (the guard against active-item swap loops) only when it was actually pickable.
- Door traversal: walk to the tile inside the door, then push toward the door center. Give up after about 40 steps → `door_failed` → the strategy blacklists that door.
- `WAIT` (room not clear, nothing to shoot) times out after 30 s, so a stuck spawn can't hold the bot forever.

**Strategy**
- Stop exploring once both the treasure and boss rooms are known; go treasure → boss → trapdoor. Locked doors only count with a key.

**Eval harness**
- After the last seed the controller is idle (`done`). The status line says so; F8 "skip" only works while a seed is playing.

## 5. Still open (as of the last audit)

- **Contact hits while moving** are most hits (only about 3 of 26 came while pinned). The scripted dodge is weak against chasers. That's the baseline M3+ policies must beat; don't over-tune it blind without in-game feedback.
- **Spikes**: the bot took full-heart spike hits in combat and during pickup cleanup. The A* cost map has high spike costs, but the combat scorer's spike cost (6 per point) and cleanup's direct "walk to the pickup when within a tile" can still cross spikes. Check whether pickups sit on spikes.
- On/off spike state values, the troll bomb fuse and the blast radius are unmeasured (see `isaac-game-knowledge`).

## Measuring physics or timing from logs

Positions and velocities per step are in raw obs. Velocity is per half update (displacement per update = 2 × Velocity). For fuses and lifetimes, track entities across frames by nearest position. Fast-moving or kicked objects break naive matching, so sanity-check the distributions before trusting a number.
