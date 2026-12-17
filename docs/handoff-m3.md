# Handoff: starting M3 (demos and behavior cloning)

Paste this into a new Claude Code session at the repo root.

---

We're starting **M3: demos and behavior cloning** for tboi-agent, an agent that plays The Binding of Isaac: Repentance+ through a Lua mod. M0–M2 are done and on `main`.

## Read first
1. `CLAUDE.md` (hard rules) and `docs/SPEC.md`, especially:
   - §2.1 tiers: the learned policy owns only the low level, meaning movement and shooting while enemies are active
   - §7 schema, §12 training, §14 eval, §16 M3
   - §18 open questions
2. The project skills in `.claude/skills/`. They are written from the M0–M2 sessions, so use them instead of re-deriving things:
   - `tboi-agent-project`: layout, commands, schema rules, workflow, git
   - `isaac-modding-api`: verified API, the fake-game harness for Lua changes
   - `isaac-game-knowledge`: measured physics, damage sources, enemies
   - `isaac-agent-debugging`: `audit_run.py`, the scripted bot's known weaknesses
3. `docs/spikes.md`: what has already been measured.

## Where things stand
- **Mod 0.2.0, schema v4.** Mod 0.2 extracts extra raw fields that the encoder doesn't use yet: enemy state/animation/champion/projectile cooldown, projectile flags/damage, hazard effects, slot machines, player tear flags, pickup wait/price. Which of them go into the policy input is the M3 schema review (SPEC §5.3).
- **Scripted baseline (M2)** is in `agent/`:
  - `BaselineCombat` (`act(world) -> (move, shoot)`, `reset()`) is the low level
  - `RoomController` calls it in COMBAT mode (`agent/room_controller.py`, around lines 145–181)
  - `ScriptedStrategy` is the high level
  - `AgentController` drives the bridge
- **Floor suite:** `eval/suites/basement.toml` has 10 fixed seeds. Isaac, normal difficulty; success = leaving Basement 2.
- **The user has just finished the 10-seed eval of the scripted bot.** Find it as the newest `eval/results/<ts>/summary.md`, with logs in the matching `data/eval/<ts>/`. Earlier partial evals (`20261216-2*`) showed:
  - about 2/10 seeds reaching Basement 2, then dying there
  - contact hits from chasers as the main damage source
  - some full-heart spike hits (`grid/8`) in combat and during pickup cleanup
- **Demos:** only 3 human sessions exist in `data/demos/`, all recorded with **mod 0.1**, so they lack the 0.2 raw fields. Real M3 data still has to be recorded.
- **Not built yet:**
  - `train/`, `sim/`, `agent/policy_numpy.py`
  - the room suite (SPEC §14.1; only the floor suite exists)
  - `takeover` mode (that's M5)
- **WSL:** an `Ubuntu` WSL2 distro exists (it was stopped). Nobody has checked yet whether it has the GPU, `uv` or a checkout of this repo. The `train` uv group in `pyproject.toml` lists jax[cuda12], flax and optax.
- **Python on Windows:** if `uv` isn't on PATH, use a plain venv with `numpy pytest ruff lupa`. Tests: about 78, all pass.

## First steps
1. Run the tests and lint. Then audit the new eval with `python .claude/skills/isaac-agent-debugging/scripts/audit_run.py data/eval/<ts>`. Record the scripted baseline numbers somewhere durable, such as a "Baselines" note in SPEC §14.3 or `docs/`, so BC can be compared against them:
   - seeds passed, floors reached
   - hits per room by mode
   - deaths, stuck and timeout counts
2. **Ask the user these decisions before building** (give a recommendation for each, not a menu):
   - **Spike fix first?** Spike hits come from the combat scorer's low spike cost (6/pt) and cleanup's direct walk to pickups. If the bot is fixed, the baseline eval must be re-run before comparing. Recommend: fix it, since it's small, then re-run the eval.
   - **Demo protocol:**
     - how many hours or runs to record
     - which floors to play
     - avoid the eval seeds (no leakage)
     - start recording now with mod 0.2. Raw logs can be re-encoded after the schema review (`tools.reencode`), but fields never extracted can't be.
   - **BC scope:** train only on frames where the room controller would be in COMBAT (low-level only, per SPEC §2.1). The scripted mid and high levels keep everything else. Recommend yes.
   - **Scripted-bot logs (`data/agent`, `data/eval`)** as extra or pretraining data: allowed or human-only?
   - **Room suite:** build it in M3, as the exit criterion says ("both suites"), or defer it to M4?
3. Create a branch `m3-bc` from `main`.

## Suggested build order (adjust after the decisions)
1. **Schema review → v5.**
   - Decide which mod 0.2 raw fields the encoder uses, such as enemy state/animation as an "about to attack" signal and projectile flags.
   - Bump `SCHEMA_VERSION` in `bridge/schema.py` and in the mod.
   - Regenerate the golden files; re-encode existing sessions.
   - Keep slots fixed-size and masked: the sim in M4 imports the same schema.
2. **Dataset builder:**
   - NumPy only, so it runs on Windows and in WSL.
   - Session dirs → (obs, action) pairs. Check in `bridge/logger.py` how record-mode human input is stored.
   - Label only COMBAT frames, computed offline with `World` and the room-controller mode logic.
   - Split by run, not by frame.
   - Report the class balance: "none" dominates the shoot and move heads.
3. **Training in WSL2 (`train/`):**
   - Set up WSL: confirm the GPU with `nvidia-smi` and `uv sync --group train`. Ask before installing system packages.
   - Model per SPEC §12.1: per-slot MLPs with masked pooling, a small conv net on the tile window, a trunk, and factored heads.
   - Per-head cross-entropy with class weighting.
   - YAML configs, with outputs in `runs/<name>/`.
4. **Export and NumPy inference:**
   - `train/export.py` writes the `.npz` plus an architecture descriptor.
   - `agent/policy_numpy.py` runs the forward pass in NumPy.
   - Add a parity test: JAX vs. NumPy outputs on fixed inputs, with the golden file committed.
   - Budget: at most a few ms per decision. There are about 33 ms per decision in total, and the current agent already uses about 2 ms on average.
5. **Integration:**
   - A `PolicyCombat` with the same `act(world)`/`reset()` interface as `BaselineCombat`, chosen by a `--policy runs/<name>/policy.npz` flag on `agent.run` and `eval.run_eval`.
   - Keep the masks: `use_active` stays masked until M6.
   - Hand off to the user for in-game testing with exact steps (see the project skill).
6. **Evaluate:**
   - BC vs. scripted on the floor suite, plus the room suite if it's built.
   - Real-game eval is the source of truth; held-out accuracy is only a proxy.
   - That comparison is the M3 exit.

## Working agreements
- Never invent Isaac API names: verify with `enums.lua`, IsaacDocs, or the game's `tools/LuaDocs/`. Keep Lua thin and compatible with both Lua 5.3 and 5.4. No JAX on the Windows side.
- For a bug fix, write a regression test and confirm it fails on the old code (`git show HEAD:<file>`).
- Commit on `m3-bc` as you go. End messages with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Fast-forward `main` and push when the user asks.
- The user runs the game and reports back tersely. Read the logs before asking them for more.
- Update the skills when you learn something durable, such as new verified API members or measured mechanics.
