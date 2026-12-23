---
name: isaac-agent-debugging
description: How to find out from the logs why the tboi-agent bot misbehaved in the real game — auditing sessions, attributing hits to modes, finding pinned/stuck stretches, replaying a logged decision — plus the known pitfalls of the scripted tiers. Use when the user reports the bot getting hit, stuck, dithering, ignoring items or dying, when eval results look bad, or before changing baseline_combat / room_controller / navigation / strategy.
---

# Debugging the Isaac agent

The user reports a symptom in a sentence. The logs hold every raw observation, event and action, including the bot's mode and target (`dbg`). Work from the logs to a specific cause, prove it with a regression test, then fix. `docs/TASKS.md` lists known problems, their evidence and who is on them: check it first, and add what you find.

**Which tool:** for full runs (floor or endless evals), start with `python -m eval.run_report <results dir>`: damage by area and mode, plate rooms, bosses, stuck runs. For a trained-policy room eval, start with `eval.triage` (each hit classed sim-missing / sim-partial / demo-coverage / policy). For stuck, pinned or mode questions on any run, use the audit below. For why he went somewhere, took or left an item, or used one: `python -m tools.decisions <session>`. With `--policy`, mode `combat` means the policy was in control.

## 1. Audit first

```
python .claude/skills/isaac-agent-debugging/scripts/audit_run.py data/eval/<ts> [data/agent/<ts> ...]
```

For each session it prints the mod version, the episodes (seed, ending, highest stage), and every hit: room type, agent mode, damage class, source entity, and whether Isaac was pinned. It also lists pinned stretches (holding a move without moving, and what blocked him) and the longest rooms. Sessions older than the `dbg` field show mode `?`.

Read it with these questions:
- **Which mode took the hits?** `combat` means the fighter's dodging; `cleanup`/`navigate`/`puzzle` means the room controller walked into something; `wait` means a threat it doesn't model (intangible jumpers).
- **Same source hitting repeatedly** about 30–50 frames apart means the bot isn't escaping a chaser, or is pinned.
- **Pinned stretches blocked by a grid type** point to the move scorer's obstacle handling. Blocked by an enemy: bodies block movement too.
- **Very long rooms**: dithering, an unreachable or unhittable target, or the agent idling (e.g. the eval had already finished).

Check the obvious explanation before the clever one. One "stuck for 883 steps" episode was simply the eval having finished, with the game restarted on the same seed and the controller idle.

## 2. Zoom in on a moment

For a specific stretch, iterate the raw log yourself (`bridge.logger.read_raw`). Pair each `act` (direction `out`) with the `obs` of the same frame. **Frames restart every run**, so track the episode via `game_started` events, or frame lookups silently mix runs. Print the player position, the action, the nearby NPCs (`type`, `x`, `y`, `coll`, `active`, `vuln`) and the grid around the player (`World().update(obs)`, then `grid.types` / `grid.walkable`).

To see **what the current code would decide** there, replay an `AgentController("play")` over the log up to that frame. Feed `on_event` for events and `act` for control-mode obs; call `world.update` only for record-mode obs. Then inspect `room.combat.debug` (target, firing spot) and score each move with `_Threats(world, can_fly).cost(predict(...), r)` plus the walk term. Decisions only match the logged actions if the code hasn't changed since the run, so read mismatches as "the code changed", not as a bug.

To track an entity across frames (fuses, lifetimes), match by nearest position, but fast or kicked objects break naive matching: sanity-check the distributions before trusting a number.

## 3. Regression test

Rebuild the logged situation as a test (procedure in `tboi-agent-project`: fixtures, and confirm it fails on the old code). Small jiggles in enemy positions (a few units per step) reproduce real-game near-ties.

## 4. Changing the scripted tiers

Read [references/scripted-pitfalls.md](references/scripted-pitfalls.md) first: fixed bugs not to reintroduce, and known open issues (e.g. the hitbox-overlap freeze). The scripted bot is the baseline (`eval/baselines/rooms-scripted/`, `m2-scripted/`): a behavior change means re-running that baseline's 3 evals, or leaving the bug in. The user's priority for it is **never stuck**, even at the cost of hits; don't over-tune it blind without in-game feedback.
