# CLAUDE.md — Isaac Agent

An AI agent that plays The Binding of Isaac: Repentance+ through a Lua mod. **Read `docs/SPEC.md` before making design decisions.** It is the source of truth for architecture, interfaces and build order.

## Key rules
- **Start at M0 (SPEC §16).** Resolve the `[VERIFY]` items that block architecture first. Write findings to `docs/spikes.md` and update SPEC.md.
- **`[VERIFY]`** in the spec means unconfirmed. Check against the vanilla docs (https://wofsauge.github.io/IsaacDocs/rep/) or REPENTOGON docs (https://repentogon.com/docs.html) before relying on it. Never invent Isaac API names; if something isn't in the docs, say so.
- **Vanilla API is the baseline.** REPENTOGON code goes only in `mod/adapters/repentogon.lua` behind `if REPENTOGON then`, with a vanilla fallback (SPEC §4.4).
- **Lua compatibility:** write code that runs on both vanilla's Lua and REPENTOGON's Lua 5.4. No `<const>`/`<close>`.
- **`bridge/schema.py` is the single source of truth** for observation and action layout. The sim and the encoder both import it. Any schema change bumps `SCHEMA_VERSION` and updates the golden tests.
- **Keep the Lua side thin.** Extract raw values; do normalization and encoding in Python.
- **The Windows side never imports JAX.** Inference uses `agent/policy_numpy.py`. JAX code (`sim/`, `train/`) runs in WSL2 or on Linux VMs.
- **Sim code must be jit/vmap-safe:** fixed-size padded arrays plus masks, no data-dependent shapes, no Python per-entity objects.
- **Real-game eval is the source of truth** for policy quality; sim metrics are a proxy.

## Environment
- Windows: game, mod, bridge, agent (`uv` group `windows`).
- WSL2 / Linux (L40S VMs): `sim/`, `train/` (`uv` group `train`, JAX with CUDA).
- Game settings on this laptop: Windows power mode "Best performance" while plugged in (the likely fix), and the game windowed. Fullscreen on the 4K panel ran the game at 15–20 fps instead of 30 (docs/spikes.md). Check a session with `python -m tools.perf`.
- Game launched with `--luadebug`. Only this project's mod (and optionally REPENTOGON) is enabled while it's on.

## Commands
- **Dashboard:** `uv run python -m ui` → http://127.0.0.1:8000. Launches every command below from a form (live output, stdin box for `mode`/`task`/console commands, Stop sends `quit`), browses sessions (analysis, replay with a hit timeline), evals (pool/compare), training runs (curves, config diffs) and cross-run insights. New CLI → add one entry to `ui/commands.py` (a test checks its flags exist). Deps: `uv sync --group windows --inexact`. Job logs: `data/ui/jobs/`; per-session analysis cache: `<session>/.ui_analysis.json`.
- Install the mod (junction into the game's mods folder): `powershell -ExecutionPolicy Bypass -File scripts/install_mod.ps1`
- Reload the mod in-game after edits: console command `luamod isaac_agent`
- Bridge server: `python -m bridge.server --mode record` (you play, demos logged to `data/demos/<timestamp>/`) or `--mode control --pattern square`
- Replay a session: `python -m tools.replay data/demos/<timestamp>` → open `replay.html`
- Regenerate golden files after an intended encoder change: `python -m tests.golden.regen`
- Convert an old session to the current schema: `python -m tools.reencode data/demos/<timestamp>` (writes `<timestamp>-v<N>`; the original is untouched)
- Scripted agent in the game: `python -m agent.run --task walk|fight|play` (type `task <name>` to switch, `mode record` to take over)
- Floor eval: `python -m eval.run_eval --harvest 10` once to fill `eval/suites/basement.toml`, then `python -m eval.run_eval` → `eval/results/<ts>/summary.md`
- Room eval (one room per challenge, every 5th a boss, 2×depth items): `python -m eval.catalog --runs 30` once (harvests rooms/items from the game into `eval/catalog/catalog.json`), `python -m eval.room_suite --name rooms --rng 0` (eval suite) and `python -m eval.room_suite --name rooms-train --purpose train --rng 1 --holdout eval/suites/rooms.toml` (for demos), then `python -m eval.run_rooms` (bot) or `python -m eval.run_rooms --human --suite eval/suites/rooms-train.toml` (you play; logged to `data/demos` for BC)
- Wide room suites (every floor of a run, alt floors included): `python -m eval.catalog --runs 10` (start from an UNSEEDED run: `restart` keeps a seeded run's seed), then `python -m eval.room_suite --name rooms-wide --floors full --count 60 --rng 0 --holdout eval/suites/rooms.toml` (held-out eval: judges policies, never picks sim features) and `rooms-wide-train` (`--purpose train --count 120 --rng 1`, holdout both; for triage and takeover). Results record their suite; `eval.aggregate` won't compare across suites.
- A full room-suite measurement is 3 runs of all 50 challenges: `python -m eval.run_rooms --repeat 3 [--policy ...]` (each run gets its own results dir; the aggregate command is printed at the end).
- Pool eval runs / compare against the scripted baseline: `python -m eval.aggregate eval/baselines/m2-scripted/* --vs <ts1> <ts2> <ts3>` (floors); room suite: `eval/baselines/rooms-scripted/2*`
- Game speed per minute of a session (fps, render frame times, mod Lua cost): `python -m tools.perf data/<kind>/<ts>`
- Tests: `uv run pytest` (includes the mod in a fake game under Lua 5.3/5.4, `tests/test_mod_fake.py`) · Lint: `uv run ruff check .`
- Provenance: eval summaries and training runs (`config.json`, `summary.md`, the policy's meta) record the git commit and whether the tree had uncommitted edits (`tools/provenance.py`). Commit before a run you'll want to compare.
- Archive, don't delete: `python -m tools.archive` (dry run; `--apply` moves) sends what the code's schema can't use to `_archive/` folders, each move logged in `MANIFEST.jsonl`: runs whose policy is on another schema (`runs/_archive/schema-vN/`), BC datasets likewise, re-encoded session copies (`data/<kind>/_archive/`). A full `python -m tests.golden.regen` runs it with `--apply` (`--no-archive` skips). Old docs go to `docs/archive/` by hand. Tools skip `_archive` folders.
- Sim tests (JAX, in WSL2; skipped on Windows): `~/.venvs/tboi-agent/bin/python -m pytest tests/test_sim.py tests/test_sim_parity.py`. The parity test runs the real encoder on sim states: an encoder change must be mirrored in `sim/obs.py`.
- Build the BC dataset (human COMBAT/WAIT steps, split by room visit): `python -m train.dataset data/demos --name <name>` → `data/bc/<name>/{train,val}.npz` + `summary.md`. It encodes from the raw logs, so no re-encode is needed first.
- Train BC (in WSL2): `~/.venvs/tboi-agent/bin/python -m train.bc --data data/bc/<name> --name <run> [--set train.lr=3e-4]` → `runs/<run>/{policy.npz, summary.md, metrics.jsonl}`. Config: `train/configs/bc.toml`. Load on Windows with `agent.policy_numpy.NumpyPolicy.load`.
- WSL2 environment (once): `UV_PROJECT_ENVIRONMENT=~/.venvs/tboi-agent uv sync --group train` from the repo under `/mnt/c/...`. The venv lives in WSL's home so it doesn't clash with the Windows `.venv` in the same folder.
- The best fighter policy so far is PPO `runs/ppo-v22-200m/best.npz` (sim v1.13; rooms-wide 147/177 without Mother, bosses 17/33, 1.56 hits per room; scripted 142 / 16 / 1.65; `eval/baselines/rooms-wide-ppo-v22/`). The previous ones: `ppo-v20-200m` (147 / 17 / 1.68) in `eval/baselines/rooms-wide-ppo-v20/`, `ppo-v17-200m` (140 / 16 / 1.86) in `eval/baselines/rooms-wide-ppo-v17/`; `ppo-v13-200m` in `eval/baselines/rooms-ppo-v13/` (room suite 133/147) and `rooms-wide-ppo-v13/`. The current default BC policy is `runs/m3-first-v7`: `m3-first-prev-false`'s data and settings, retrained on schema v7 (`data/bc/m3-first-v7`; SPEC §16 M3 has the comparison). Policies from a schema whose only later changes are appended player features (v6 on v7) load upgraded, acting as before; older ones refuse to load: retrain them. BC datasets must match the code's schema: rebuild with `train.dataset`. Fight with a trained policy instead of the scripted combat bot: add `--policy runs/<run>/policy.npz` (or the run dir) to `agent.run`, `eval.run_rooms` or `eval.run_eval`; `--sample` samples actions instead of taking the most likely. Results go to `eval/results/<ts>-<run>/` and record the fighter.
- Train PPO in the sim (in WSL2): `~/.venvs/tboi-agent/bin/python -m train.ppo --name <run> [--set ppo.total_steps=20000000] [--set sim.n_enemies=[1,2]] [--set ppo.init="runs/m3-first-v7/policy.npz"]` → `runs/<run>/{policy.npz, best.npz, summary.md, metrics.jsonl}`. Config: `train/configs/ppo.toml` (`[sim]` takes any `sim.config.SimConfig` field). The export plays in the game with `--policy runs/<run>` (or `runs/<run>/best.npz`).
- Evaluate policies in the sim (WSL2): `~/.venvs/tboi-agent/bin/python -m train.sim_eval runs/<a> runs/<b> [--rooms 1024]`: clear rate, hits per room and deaths on the same fixed sim rooms (the sim half of the sim/real ranking check); saved to `eval/sim_evals/<ts>.json`. Prefix `XLA_PYTHON_CLIENT_MEM_FRACTION=0.12` while a training run holds the GPU.
- Takeover / DAgger (M5): add `--takeover` to `eval.run_rooms` (train suites only, e.g. `--suite eval/suites/rooms-train.toml`) or `agent.run` (or type `takeover` to toggle): the agent plays, any move/shoot key you press overrides it for that step plus 8 key-free steps. Logged to `data/takeover/<ts>/` as corrections; `python -m train.dataset data/demos data/takeover --name <n>` keeps them (`source` 1). Fine-tune an existing policy on them: `train.bc --set train.init="runs/<run>" --set train.anchor_kl=0.1 --set train.correction_weight=3`.
- Failure triage: `python -m eval.triage eval/results/<ts>...` → `triage.md` (each bot hit: sim-missing / sim-partial / demo-coverage / policy; failed challenges). Checkpoint ledger: `python -m eval.ledger` → `eval/ledger.md` (every policy, pooled real-game results per challenge set, sim/real ranking from the latest sim_eval). SPEC §16 M5 has the loop.

## Reference
- The installed game's `resources/scripts/enums.lua` is the most authoritative source for callback, enum and flag names and values. The game folder's `tools/LuaDocs/` (not in this repo) lists class members offline. Game dir: `C:\Program Files (x86)\Steam\steamapps\common\The Binding of Isaac Rebirth`.
