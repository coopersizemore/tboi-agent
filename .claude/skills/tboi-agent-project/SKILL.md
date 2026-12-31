---
name: tboi-agent-project
description: Working practices for the tboi-agent repo that CLAUDE.md doesn't cover — the Controller interface, schema/mod version bumps, making bug-fix tests discriminate, handing changes to the user for in-game testing, the shared task list (docs/TASKS.md), and the git branch workflow. Use when deciding or suggesting what to work on next, starting or finishing a task, changing the observation/action schema or the mod's raw fields, adding a Controller or wrapper, writing a regression test, giving the user steps to try in the game, or committing/branching.
---

# Working on tboi-agent

Complements CLAUDE.md (rules, everyday commands), `docs/commands.md` (all commands) and `docs/SPEC.md` (architecture, milestones). Not repeated here.

## Data flow

```
game ── mod/ (Lua) ──TCP JSONL 127.0.0.1:8123── bridge/ (encode, log) ── Controller (agent/, eval/)
                                                       │ logs (data/)
                          sim/, train/ (JAX, WSL only) → runs/<run>/policy.npz → agent/policy_numpy.py
```

Non-obvious couplings:
- `agent/policy_combat.py` reads the encoded obs from `Controller.on_encoded`. Any wrapper controller (`EvalController`, `RoomEvalController`, new ones) **must forward `on_encoded`** to its inner agent, or the policy sees nothing.
- `train/bc.py` imports JAX inside `train()` only, so its helpers run in the Windows test suite. Keep new `train/` modules the same way where practical. `agent/policy_net.py` is written once against `xp` (NumPy or `jax.numpy`).

## The Controller interface (`bridge/server.py`)

Anything that drives the player implements:
- `act(msg, step) -> (move, shoot)`
- `on_encoded(obs)`: encoded obs, just before `act`/`observe`
- `on_event(msg)` · `take_commands() -> [console cmds]` · `user_command(line) -> bool`
- `status() -> str` (on-screen/terminal status line) · `debug() -> dict` (logged as `dbg` each act)
- `presses() -> [buttons]`, `decisions() -> [log lines]`: wrapper controllers must forward both, like `on_encoded`
- `HOTKEYS = {"F6": "<terminal command>", ...}`; F5 always toggles record/control. Existing: `agent.run` F6 walk / F7 fight / F8 play; evals F8 skip seed/challenge, F7 retry (human room eval).

## Versioning

- **Encoded layout change** (schema.py or encoder output): bump `SCHEMA_VERSION` in `bridge/schema.py` **and** `mod/main.lua` (the `hello` handshake rejects mismatches), regen goldens, mirror the change in `sim/obs.py`.
- **Raw-only addition in the mod**: bump `MOD_VERSION` in `mod/main.lua`; schema untouched. Old sessions can be re-encoded, but fields that were never extracted can't be recovered, so extract early.
- Before adding a raw field to the observation: measure how often it varies and whether it predicts anything (method: `docs/spikes.md`, "schema v5 review"), and keep it generic enough for the sim to produce.
- BC demos must be on the current schema (re-encode after a bump).

## How work gets done

0. **Shared task list: `docs/TASKS.md`.** Several sessions run at once. Before starting, find the task (or add a row), check nobody has it, and set `doing` with your session topic and date. When done, write the result in the row (`built` if only tested offline, else `done`) and move it to `docs/tasks-done.md`; TASKS.md holds open work only and says when a cleanup is due. Re-read the file right before editing it, and change only your rows. If another session's uncommitted edits share a file with yours, stage only your own hunks.
1. **Check `docs/spikes.md`** for what's already measured before measuring again. Record new measurements there and in the `isaac-game-knowledge` skill; verified API in `isaac-modding-api`'s references.
2. **Small, testable layers**, with unit tests built on `tests/fixtures.py` (`raw_obs`, `npc`, `projectile`, `grid_1x1`, `tile_center`; G0 = (60, 140), 15×9 room).
3. **Make bug-fix tests discriminate**: confirm the new test **fails on the old code** (`git show HEAD:path > path`, run it, restore). Several tests here passed on both old and new code until they were rebuilt from the real logged situation.
4. **Test without the game first**: pytest + ruff; `python .claude/skills/isaac-modding-api/scripts/fake_game.py` for Lua; replay the agent over recorded sessions to catch field mismatches and time it. Budget ~33 ms per decision (agent now ~2 ms mean, ~11 ms worst).
5. **Hand off with exact steps**: say whether Lua changed (then commit, `python -m tools.mod_release`, and a `luamod isaac_agent` reload; the release step is skipped if `mods/isaac_agent` links to `mod/`, see `--status`) or only a Python restart is needed, what to run, what they should see, and what to report (the status line is most useful). Their in-game report is ground truth.
6. **Audit real runs before guessing**: `python .claude/skills/isaac-agent-debugging/scripts/audit_run.py <session>...`.
7. **Floor evals**: one 10-seed run is too noisy; compare pooled groups of 3.

## Environment gotchas

- Run WSL training from a Windows shell: `wsl -d Ubuntu -- bash -lc 'cd /mnt/c/Users/coope/personal_projects/tboi-agent && ~/.venvs/tboi-agent/bin/python -m train.bc ...'` (BC ~5 s/epoch on the RTX 3080).
- If `uv` isn't on PATH, a plain venv with `numpy pytest ruff lupa` runs the Windows tests.
- Git Bash and PowerShell: forward slashes, quote paths with spaces (game under `Program Files (x86)`). Git's LF→CRLF warnings are harmless.

## Git

- Commit only when asked or told "commit as you go".
- Other sessions share the main checkout: stage the files you changed by name, never `git add -A`, and wait if `.git/index.lock` exists. Task IDs collide between branches: check `main`'s TASKS.md and tasks-done.md before taking a new one.
- Milestone work: branch (e.g. `m2-scripted-bot`), commit, then fast-forward `main` and push when asked. Requested follow-up fixes: commit to `main` and push.
- Never commit `data/`, `runs/`, `eval/results/`, `.claude/settings.local.json`. `.claude/skills/` is committed on purpose.

## The user

Directs at a high level; the spec is mostly AI-written. Explain decisions plainly with a recommendation, not a menu. Reports from the game are terse ("it's saying F8 is unbound"); investigate the logs before asking for more.
