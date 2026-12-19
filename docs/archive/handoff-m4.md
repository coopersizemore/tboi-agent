# Handoff: starting M4 (JAX simulator v1 and PPO)

Paste this into a new Claude Code session at the repo root.

---

We're starting **M4: JAX simulator v1 and PPO** for tboi-agent, an agent that plays The Binding of Isaac: Repentance+ through a Lua mod. M0–M3 are on `main` (M3 work was done on `m3-bc`, which `main` fast-forwards to). The goal of M4 is a low-level fighter trained in a fast simulator that beats the M3 behavior-cloning (BC) policy in the **real-game room suite**.

## Read first
1. `CLAUDE.md` (hard rules and commands) and `docs/SPEC.md`, especially:
   - §11 simulator: JAX constraints, state, building blocks, physics, randomization, calibration
   - §12.1 network, §12.3 PPO, §13.2 reward, §14 eval
   - §16 M3 (what was learned, with the results table) and M4 (exit criterion)
2. The project skills in `.claude/skills/`. Use them instead of re-deriving things:
   - `tboi-agent-project`: layout, commands, schema rules, workflow, git
   - `isaac-game-knowledge`: measured physics, geometry, damage, enemy behavior (the sim's raw material)
   - `isaac-agent-debugging`: auditing real-game runs
   - `isaac-modding-api`: only if the mod needs a new raw field
3. `docs/spikes.md`: what has been measured, including the schema v5 review.

## Where things stand

### What M3 built
- **Dataset** `train/dataset.py`: human demo sessions → (observation, action) arrays. It keeps only steps where the room controller is in COMBAT or WAIT (the low level's steps), and splits train/val by **room visit**.
- **Training** `train/bc.py` + `train/configs/bc.toml`: JAX behavior cloning, run in WSL2. Class-weighted per-head cross-entropy, mirror augmentation (`train/augment.py`), best-val checkpoint exported to `runs/<name>/policy.npz`.
- **The network** `agent/policy_net.py` is written **once against an array module** (`xp` = `numpy` or `jax.numpy`). The jitted training step and the Windows NumPy inference run the same `forward`, so there is no export drift. Per SPEC §12.1: per-slot MLPs with masked max/mean pooling for entity sets, a small conv on the 9×15 tile window, a trunk, and factored heads (move 9, shoot 5). **There is no value head yet**: PPO needs one. Add it as an extra head and keep `save`/`load` backward compatible: missing descriptor keys fall back to `Arch` defaults, and a test already covers that pattern.
- **Live fighter** `agent/policy_combat.py`: `PolicyCombat` is a drop-in replacement for `BaselineCombat` as the room controller's low level. It is chosen with `--policy runs/<name>` on `agent.run`, `eval.run_rooms` and `eval.run_eval`. The bridge hands every controller the encoded observation through `Controller.on_encoded`, so the policy sees exactly what training saw. A sim-trained policy plugs in the same way: save it with `policy_net.save` and pass `--policy`.
- **Room eval** `eval/run_rooms.py`: 50 fixed challenges (40 rooms, 10 bosses). `--repeat 3` is a full measurement, with each run in its own results dir, and the aggregate command is printed at the end.
- **Dashboard** `uv run python -m ui`: every CLI has a form entry in `ui/commands.py`. **Any new CLI (sim benchmark, PPO training, ...) needs an entry there**; `tests/test_ui.py` checks the flags exist.

### Results: the bar to beat
- **Scripted bot**, room suite (`eval/baselines/rooms-scripted/`): 3 runs of all 50 challenges, 49 scored per run, **140/147 cleared, 0.92 hits per room**. Bosses 26/30.
- **BC default policy `runs/m3-first-prev-false`**, room suite:
  - run 1 (`eval/results/20261219-012804-m3-first-prev-false`): **23/49 cleared (normal rooms 23/39, bosses 0/10), 5.1 hits per room**, 26 deaths
  - runs 2 and 3 were in progress at handoff. Find them with `ls -td eval/results/*-m3-first-prev-false`, then pool and compare:
    `python -m eval.aggregate eval/baselines/rooms-scripted/2* --vs <run1> <run2> <run3>`
- So BC is far below the scripted bot. The M4 exit is "the sim-trained policy improves on **BC** in the real-game room suite", which is a low bar on clears. The interesting target is approaching the scripted bot.
- `runs/` and `data/` are gitignored and exist only on this laptop. If `runs/m3-first-prev-false` is lost, retrain with the `bc.toml` defaults on `data/bc/m3-first`. That gives a similar policy, not an identical one.

### Lessons from M3 that matter for M4
1. **Offline metrics did not predict in-game results.** Several BC variants looked better on val accuracy or on "start recall" and cleared fewer rooms. Expect the same for sim reward. Only real-game room-suite runs decide, which is the M4 exit criterion's "sim/real rankings agree".
2. **The copycat trap.** The encoder gives the policy its own velocity and previous action. Enemy and projectile velocities are also stored **relative to the player**, so a standing enemy "moves" when the player does. BC exploited this: "standing still → keep standing still", and the policy froze in the game. PPO optimizes reward rather than imitation, so this exact failure shouldn't recur, but the sim must produce these inputs exactly as the encoder does or the policy won't transfer. `Arch(self_motion=False)` exists as an option: it converts to absolute velocities and recomputes tca/dca.
3. **BC as a PPO initialization is weak.** It never clears a boss and takes about 5 hits per room. SPEC §12.3's KL penalty toward BC could hold PPO back. Plan PPO **from scratch first** (the SPEC already lists this as the sanity check), and treat BC-init as an experiment, with a small or quickly annealed KL weight.
4. **Policy ranking data already exists for the sim/real check.** These BC policies have real-game results on the first 10 room challenges (SPEC §16 M3 table): `m3-first-prev-false` 5/10 twice, `m3v2-cw10-prevoff` 2/10, `m3v2-cw20-prevoff` 2/10, `m3-cw5-prevoff` 1/10, `m3-cw5-prevon` 0/10. Run them in the sim, and the ranking should roughly agree. The scripted bot can't run in the sim (it reads `World` objects, not the encoded observation).

### Facts the sim needs (measured; details in `isaac-game-knowledge` and SPEC §7.1)
- One decision = `DECISION_INTERVAL` = 2 game updates, at 30 updates per second, so 15 decisions per second.
- Tile = 40 world units. A 1×1 room is 15×9 tiles including walls (13×7 interior).
- An entity moves 2 × `Velocity` world units per update. The encoder scales velocities by `VELOCITY_PER_UPDATE` = 2 and reports them in tiles per update.
- Player movement (`agent/physics.py`, fitted from about 5,700 steps): holding a direction, |Velocity| settles near 4.2 × MoveSpeed. On release it decays by about 0.775 per update, so momentum lasts about one decision step.
- Enemies telegraph attacks: `attacking` (NpcState 7–12) is on at 83% of projectile spawns, usually starting at least 5 decision steps before the shot.
- Damage, invincibility frames and intentional-damage flags: SPEC §13.1. Reward defaults: §13.2.
- Calibration data: the demo sessions in `data/demos/` (mod 0.3, about 119k raw observations over 8 sessions, with full player, enemy and projectile trajectories), plus the bot's eval sessions in `data/eval/`.

### Environment
- **WSL2 is set up:** distro `Ubuntu`, `uv` in `~/.local/bin`, and the training venv at `~/.venvs/tboi-agent`, created with `UV_PROJECT_ENVIRONMENT=~/.venvs/tboi-agent uv sync --group train`. JAX 0.12.1 sees the **RTX 3080 Laptop GPU (16 GB)**. The repo is used in place from `/mnt/c/Users/coope/personal_projects/tboi-agent`. That was fine for BC because data is loaded once and kept on the GPU; a GPU-resident sim won't care either.
- **Running WSL commands from Claude Code:** Git Bash rewrites `/mnt/c/...` paths and expands `$vars` before WSL sees them (both bit us in M3). Put the commands in a script file and run it from the **PowerShell** tool: `wsl -d Ubuntu -- bash /mnt/c/.../script.sh`. BC training takes about 40 s, mostly jit compile.
- **The L40S VMs** in the SPEC aren't set up. The laptop GPU should be enough for sim v1.
- Tests: 167 passing on Windows (`uv run pytest`), and `uv run ruff check agent train tests eval ui bridge` is clean. `ruff check .` also flags old skill scripts under `.claude/`; ignore those.

## First steps
1. Run the tests and lint. Pool the three BC room-suite runs against the scripted baseline (command above) and record the numbers in SPEC §16 M3 and in a `eval/baselines/rooms-bc/` folder (README plus the results), like `rooms-scripted/`.
2. **M3 exit gap:** SPEC M3's exit also asks for 3 floor-suite runs of the BC policy. They haven't been run. Ask the user whether to run them (`python -m eval.run_eval --policy runs/m3-first-prev-false`, three times) or to waive them. Recommend one run at most: at 23/49 on single rooms, BC won't come close to leaving Basement 2.
3. **Ask the user these decisions before building** (give a recommendation for each, not a menu):
   - **Sim v1 scope.** Recommend 1×1 rooms only, randomized rocks and pits, and 3–4 archetypes first: chaser (contact), fly erratic, stationary shooter with an aimed shot, and hopper (landing zone). Add spread/ring emitters next, then charge weapons and boss-like cyclers.
   - **PPO order.** Recommend from scratch first, then BC-init as a comparison.
   - **Reward.** Keep the SPEC §13.2 defaults unless the user wants hits weighted by hearts.
   - **Compute.** The laptop GPU for v1. Measure env-steps per second, then decide whether the L40S VMs are needed.
   - **When to go to the real game.** Recommend as soon as a from-scratch policy clears easy sim rooms: 10 room challenges first (`--only 10`), then a full `--repeat 3`.
4. Create a branch `m4-sim` from `main`.

## Suggested build order (adjust after the decisions)
1. **Sim state and step (`sim/`):** a pytree of fixed-size padded arrays plus masks, and a pure `step(state, action, key)` that is jit- and vmap-safe (SPEC §11.2–11.5). Start with the player (movement model above, tile collisions), tears, and one archetype.
2. **Observation in the §7 schema, with a parity test.** This is the piece most likely to break transfer, so make it exact. Recommended approach: a CPU-side converter from one sim state to the mod's **raw message format** (the dict shape in `tests/fixtures.py raw_obs`). Run `bridge.encode.Encoder` on it and assert the jitted sim observation matches field by field. That checks units, relative velocities, tca/dca, sort order, slot overflow and the tile window against the real encoder for free. Golden tests already exist for the encoder (`tests/golden/`).
3. **Throughput benchmark** (SPEC §11.2: measure early, then set a target), and a scenario library (`sim/scenarios/`) of hand-made test rooms as regression tests.
4. **Replay:** feed sim episodes into `tools/replay.py`, so a sim room and a real room can be compared side by side (SPEC §11.8).
5. **PPO (`train/ppo.py`):** PureJaxRL-style, fully jitted, many parallel envs. Use `agent/policy_net.forward` with `jnp` plus the new value head, so the result exports with `policy_net.save` and runs in the real game with `--policy`. A curriculum driven by success thresholds.
6. **Real-game check:** `eval.run_rooms --policy runs/<ppo-run> --only 10`, then `--repeat 3`, compared with `eval.aggregate` against BC and scripted. Also run the BC policies listed above in the sim to check that the rankings agree.
7. **Calibration (`train/calibrate.py`):** fit movement, tear speed and range, and enemy projectile speed and size distributions from `data/demos` to narrow the domain-randomization ranges.
8. **BC-initialized PPO** as a comparison.

## Working agreements
- Never invent Isaac API names: verify with `enums.lua`, IsaacDocs, or the game's `tools/LuaDocs/`. Keep Lua thin. **No JAX on the Windows side**: `train/` modules import JAX inside functions so their NumPy helpers can be tested on Windows (see `train/bc.py`).
- `bridge/schema.py` is the single source of truth. The sim imports it. Any schema change bumps `SCHEMA_VERSION` and regenerates the golden files.
- For a bug fix, write a regression test and confirm it fails on the old code. Several M3 tests were checked this way by breaking the code on purpose.
- **Explain results in plain language.** The user asked for less data-science jargon: say what the bot did in the game and what a number means, not just its name.
- The user runs the game and reports back tersely ("it sits still", "prevoff did better"). Read the logs before asking for more. The `isaac-agent-debugging` audit scripts, and a quick replay of the session through the code, answered every M3 report.
- **Git:** commit on `m4-sim` when the user asks, fast-forward `main` and push both when asked. End messages with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. **Stage only the files you changed** (`git add <files>`, never `git add -A`): the user works in the same tree, and in M3 an `add -A` swept their dashboard into an unrelated commit.
- Keep the docs current as you go: SPEC (decisions and results), CLAUDE.md (commands), the project skill (layout), and `ui/commands.py` for new CLIs.
