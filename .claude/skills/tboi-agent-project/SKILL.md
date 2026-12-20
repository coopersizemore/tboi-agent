---
name: tboi-agent-project
description: How the tboi-agent repository is organized and worked on — architecture (Lua mod ↔ Python bridge ↔ agent tiers ↔ JAX sim/training), where things live, the commands to run, the schema-versioning rules, the test/lint/verify loop on this Windows machine, how changes are handed to the user for in-game testing, and the git workflow they expect. Use this at the start of any non-trivial work in this repo, whenever adding a module, changing the observation/action schema, running tests, giving the user steps to try in the game, or committing — even if the user only says "build M3", "add a feature" or "commit this".
---

# Working on tboi-agent

An agent that plays The Binding of Isaac: Repentance+ through a Lua mod. `docs/SPEC.md` is the source of truth for architecture and milestones, and `CLAUDE.md` has the hard rules. Read both before design decisions. This skill is the practical layer: how the pieces fit, and how work actually gets done here.

## The pieces

```
game (Windows) ── mod/ (Lua, inside the game) ──TCP JSONL 127.0.0.1:8123── bridge/ (Python, Windows)
                                                                              │
             agent/ (scripted tiers: world model, combat, room controller, strategy)
             eval/  (floor suite runner)   tools/ (replay, re-encode)   data/ (logs, gitignored)
                                                                              │ logs
             sim/, train/ (JAX, WSL2 or Linux VMs only: BC, PPO, export to .npz) → agent/policy_numpy.py
```

- **mod/**: `main.lua` (callbacks, lockstep, hotkeys, on-screen status), `extract.lua` (raw state), `input.lua` (`MC_INPUT_ACTION` injection plus human input capture), `bridge_client.lua` (socket). Keep it thin: raw values only. See the `isaac-modding-api` skill.
- **bridge/**: `schema.py` (**single source of truth** for observation and action layout), `encode.py` (raw → arrays), `server.py` (`Bridge`, `Controller` interface, `serve()`), `logger.py` (sessions), `wire.py`.
- **agent/**: `world.py` (raw obs → objects plus a floor map), `physics.py` (fitted movement), `astar.py` (A*, distance fields, `room_cost`), `navigation.py`, `baseline_combat.py`, `room_controller.py` (modes, `ItemPolicy`, `Goal`), `strategy/` (`base.py` protocol, `scripted.py`), `damage.py`, `controller.py` (`AgentController`: walk/fight/play), `run.py` (CLI), `config/items.toml`.
- **eval/**: `run_eval.py` (`EvalController`: harvest seeds, restart → seed → play → score), room eval (`catalog.py` harvests rooms/items from the game, `room_suite.py` generates suites, `run_rooms.py` `RoomEvalController`: restart → seed → stage → giveitem → goto → clear; bot or `--human`), `suites/basement.toml` (10 seeds, stop at stage 3), `results/` (gitignored), `aggregate.py` (pool runs, compare groups with Fisher/permutation tests), `baselines/m2-scripted/` (the frozen scripted floor baseline: 3 runs' results, tracked), `baselines/rooms-scripted/` (the room-suite baseline: 3 runs of the 50-challenge suite, 49 scored each: 140/147 cleared, 0.92 hits per room), `baselines/rooms-bc/` (M3 BC policy, schema v5: 70/147 cleared, bosses 0/30, 4.91 hits per room; the M4 bar).
- **train/** (M3/M4): `ppo.py` (M4: PPO on the sim, PureJaxRL-style, jitted rollout + GAE + clipped updates; `configs/ppo.toml`, `[sim]` = `SimConfig` fields; exports with `policy_net.save` incl. the value head), `dataset.py` (demos → BC arrays, split by room visit), `augment.py` (left/right and up/down mirroring, NumPy or JAX), `bc.py` (JAX training; imports JAX inside `train()` only, so its helpers are tested on Windows), `configs/bc.toml`. The network is `agent/policy_net.py`, written once against `xp` (NumPy or `jax.numpy`); `agent/policy_numpy.py` loads the exported `runs/<run>/policy.npz`.
- `agent/policy_combat.py`: `PolicyCombat`, a trained policy as the room controller's `combat` (selected with `--policy` on `agent.run`, `eval.run_rooms`, `eval.run_eval`). It reads the encoded observation the bridge passes through `Controller.on_encoded`, so wrappers (`EvalController`, `RoomEvalController`) must forward `on_encoded` to their agent.
- **sim/** (M4, JAX, WSL only): `config.py` (measured constants, `SimConfig` ranges and reward; no JAX), `state.py` (`State` NamedTuple of fixed-size arrays; no JAX), `room.py` (layouts, tile collisions, flood fill), `env.py` (`reset`/`step`, jit+vmap safe), `obs.py` (the §7 observation, mirroring `bridge/encode.py`), `raw.py` (sim state → the mod's raw message, NumPy only). `tests/test_sim_parity.py` runs the real `Encoder` on `raw.to_raw(state)` and requires it to equal `obs.observe(state)`: any change to the encoder must be mirrored in `sim/obs.py`. JAX never runs on the Windows side; sim tests are skipped there.

### The Controller interface (`bridge/server.py`)

Anything that drives the player implements `Controller`:
- `act(msg, step) -> (move, shoot)`
- `on_encoded(obs)`: the encoded observation of every `obs`, just before `act`/`observe`
- `on_event(msg)`
- `take_commands() -> [console cmds]`
- `user_command(line) -> bool`
- `status() -> str`
- `debug() -> dict`, logged as `dbg` on every act
- `HOTKEYS = {"F6": "<terminal command>", ...}`; F5 always toggles record/control.

`PatternController`, `AgentController` and `EvalController` implement it. A trained policy becomes one more Controller.

## Schema and versioning rules

- Encoded layout changes (in `schema.py` or the encoder output) → bump `SCHEMA_VERSION`, run `python -m tests.golden.regen`, and update the mod's `SCHEMA_VERSION` to match (the `hello` handshake rejects mismatches).
- Raw-only additions in the mod → bump `MOD_VERSION` in `main.lua`; the encoded schema is untouched. Old sessions can be re-encoded later (`python -m tools.reencode <session>`), but fields never extracted can't be.
- Current state: schema v6 (v6, 2026-12-19: enemy/projectile velocities in their own unit, 1 × Velocity per update, so relative velocities and tca/dca are right; same layout as v5. v5, M3 schema review: enemy `attacking`/`jumping`/`height`/champion/exploder, projectile homing/explodes/curved/fall_accel, player tear flags and fire cooldown, hazard effects, slots as rocks; SPEC §7.1), mod 0.3. To pick up a new raw field: measure how often it varies and whether it predicts anything (`docs/spikes.md` "schema v5 review" has the method), keep it generic enough for the sim to produce, then bump the schema.
- Re-encode older sessions after a bump (`tools.reencode`); human demos for BC must be on the current schema.
- The sim and the encoder both import `schema.py`. Sim code must be jit/vmap-safe (fixed-size padded arrays plus masks).

## Commands

| What | Command |
|---|---|
| Dashboard (runs all of the below from a page) | `uv run python -m ui` → http://127.0.0.1:8000; registry in `ui/commands.py` (add new CLIs there; `tests/test_ui.py` checks the flags exist) |
| Install the mod (junction) | `powershell -ExecutionPolicy Bypass -File scripts/install_mod.ps1` |
| Reload the mod in game | console: `luamod isaac_agent` (or restart the game) |
| Record human demos | `python -m bridge.server --mode record` → `data/demos/<ts>/` |
| Pattern test | `python -m bridge.server --mode control --pattern square` |
| Scripted agent | `python -m agent.run --task walk\|fight\|play` → `data/agent/<ts>/`; F5 mode, F6 walk, F7 fight, F8 play |
| Harvest eval seeds | `python -m eval.run_eval --harvest 10` (writes them into the suite TOML) |
| Floor eval | `python -m eval.run_eval [--seeds N]` → `eval/results/<ts>/summary.md` + `results.jsonl`; logs to `data/eval/<ts>/`; F8 skips a seed |
| Room eval catalog | `python -m eval.catalog --runs 30` (game open; `--show` prints it) → `eval/catalog/catalog.json` |
| Room eval suites | `python -m eval.room_suite --name rooms --rng 0`; train: `--name rooms-train --purpose train --rng 1 --holdout eval/suites/rooms.toml` |
| Room eval | `python -m eval.run_rooms [--suite ...] [--only N]` (bot, `fight` task); `--human` you play, logged to `data/demos/` for BC; `--policy runs/<run>/policy.npz` fights with a trained policy (also on `agent.run`, `eval.run_eval`); `--repeat 3` plays the suite 3 times, each run into its own results dir (a full measurement), and prints the aggregate command. F8 skip, F7 retry (human) |
| Pool / compare evals | `python -m eval.aggregate <ts...> [--vs <ts...>]`; vs. the baseline: `python -m eval.aggregate eval/baselines/m2-scripted/* --vs <ts1> <ts2> <ts3>`. One 10-seed run is too noisy: always 3 runs |
| Takeover / DAgger (M5) | `--takeover` on `eval.run_rooms` (train suites only) or `agent.run`, or `takeover` typed in the terminal: your move/shoot keys override the agent (that step + 8 key-free steps). Bridge-only, no mod change. → `data/takeover/<ts>/`, acts/steps marked `takeover` |
| Failure triage | `python -m eval.triage eval/results/<ts>...` → `triage.md`: each bot hit as sim-missing / sim-partial / demo-coverage / policy, from enemy behavior measured in the session |
| Checkpoint ledger | `python -m eval.ledger` → `eval/ledger.md`: every run, pooled real results per challenge set, sim/real Kendall tau from the latest `eval/sim_evals/*.json` (written by `train.sim_eval`) |
| BC dataset | `python -m train.dataset data/demos --name <name>` → `data/bc/<name>/` (human COMBAT/WAIT steps labeled with the room controller's own `fight_mode`; split by room visit; mod ≥ 0.2 only; re-encoded copies skipped). Add `data/takeover` for corrections (`source` 1); `train.bc` fine-tunes with `train.init`, `train.anchor_kl`, `train.correction_weight` |
| Train BC (WSL2) | `wsl -d Ubuntu -- bash -lc 'cd /mnt/c/Users/coope/personal_projects/tboi-agent && ~/.venvs/tboi-agent/bin/python -m train.bc --data data/bc/<name> --name <run>'` → `runs/<run>/` (~5 s/epoch on the laptop's RTX 3080). Env: `UV_PROJECT_ENVIRONMENT=~/.venvs/tboi-agent uv sync --group train` in WSL |
| Replay a session | `python -m tools.replay data/<kind>/<ts>` → `replay.html` |
| Re-encode a session | `python -m tools.reencode data/<kind>/<ts>` → `<ts>-v<N>` |
| Regenerate golden files | `python -m tests.golden.regen` |
| Tests / lint | `uv run pytest` · `uv run ruff check .` |
| Mod in a fake game | `python .claude/skills/isaac-modding-api/scripts/fake_game.py` (also part of pytest: `tests/test_mod_fake.py`) |
| Game speed of a session | `python -m tools.perf data/<kind>/<ts>` (fps per minute; 30 = full speed) |
| Audit bot runs | `python .claude/skills/isaac-agent-debugging/scripts/audit_run.py <session>...` |

The Python environment: if `uv` isn't on PATH in the shell, a plain venv with `numpy pytest ruff lupa` works. Shells here are Git Bash and PowerShell on Windows: use forward slashes and quote paths with spaces (the game is under `Program Files (x86)`). Git warns about LF→CRLF on every commit; that's harmless.

## How work gets done here

1. **Read before deciding.** Check `docs/SPEC.md` for the milestone's exit criteria, and `docs/spikes.md` for what's already been measured.
2. **Verify game facts.** API names come from `enums.lua` or IsaacDocs; game behavior from the logs (see `isaac-game-knowledge`). Write down new findings: verified API in the modding skill's references, measurements in `docs/spikes.md` and the game-knowledge skill.
3. **Build in small, testable layers.** For the agent that meant world → physics → A* → navigation → combat → room controller → strategy → controller, each with unit tests built on `tests/fixtures.py` (`raw_obs`, `npc`, `projectile`, `grid_1x1`, `tile_center`; G0 = (60, 140), 15×9 room).
4. **Make tests discriminate.** For a bug fix, check that the new test **fails on the old code**: `git show HEAD:path > path`, run the test, restore. Several tests written in this project passed on both old and new code until they were rebuilt from the real logged situation.
5. **Test without the game first:**
   - pytest and ruff
   - `fake_game.py` for Lua changes
   - replay the agent over real recorded sessions to catch field mismatches and measure ms/step: the budget is about 33 ms per decision; the current agent takes about 2 ms on average and about 11 ms at worst
6. **Hand off for in-game testing with exact steps.** Say whether a `luamod isaac_agent` reload is needed (Lua changed) or only a Python restart, what to run, what they should see, and what to report back (the on-screen/terminal status line is most useful). The user tests in the real game and reports what they see; treat those reports as the ground truth.
7. **Audit after real runs.** Run `audit_run.py` over the new sessions before guessing (see `isaac-agent-debugging`).

## Git

- Commit only when asked or when the user said "commit as you go". End messages with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- The user works on `main`. For a milestone, branch (e.g. `m2-scripted-bot`), commit, then fast-forward `main` and push when they ask. For follow-up fixes they've asked for, commit to `main` and push.
- Never commit `data/`, `runs/`, `eval/results/` or `.claude/settings.local.json`; `.claude/skills/` is committed on purpose.

## The user

They direct the project at a high level and say the spec is mostly AI-written. Explain decisions plainly, with a recommendation, not a menu. They run things in the game and report back tersely ("it's saying F8 is unbound"). Investigate from the logs before asking them for more.
