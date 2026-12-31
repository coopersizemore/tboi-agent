# CLAUDE.md — Isaac Agent

An AI agent that plays The Binding of Isaac: Repentance+ through a Lua mod. **Before making design decisions, read the section index at the top of `docs/SPEC.md`, then the sections it points to for your topic** (not the whole file: it is about 30k tokens). It is the source of truth for architecture, interfaces and build order. What each sim version added and how each policy was trained and did: search `docs/sim-history.md`. **Read `docs/TASKS.md` before starting or suggesting work:** it holds what to try next, what is running, and who has what.

## Key rules
- **`docs/TASKS.md` is the shared task list** (several sessions work on this repo at once). Mark a task `doing` before touching code, record the result when you finish, and add new findings and ideas as rows. Its header has the rules. It holds open work only: finished tasks are in `docs/tasks-done.md`, long plans in `docs/task-details.md`. An ID in a code comment that isn't in TASKS.md is there.
- **Fair knowledge:** the bot decides only from what a player could see. The mod's data shows undiscovered secret rooms; never use that for decisions. Logging it to score the bot is fine.
- **Start at M0 (SPEC §16).** Resolve the `[VERIFY]` items that block architecture first. Write findings to `docs/spikes.md` and update SPEC.md.
- **`[VERIFY]`** in the spec means unconfirmed. Check against the vanilla docs (https://wofsauge.github.io/IsaacDocs/rep/) or REPENTOGON docs (https://repentogon.com/docs.html) before relying on it. Never invent Isaac API names; if something isn't in the docs, say so.
- **Vanilla API is the baseline.** REPENTOGON code goes only in `mod/adapters/repentogon.lua` behind `if REPENTOGON then`, with a vanilla fallback (SPEC §4.4).
- **Lua compatibility:** write code that runs on both vanilla's Lua and REPENTOGON's Lua 5.4. No `<const>`/`<close>`.
- **`bridge/schema.py` is the single source of truth** for observation and action layout. The sim and the encoder both import it. Any schema change bumps `SCHEMA_VERSION` and updates the golden tests. Append new features and list them in `FEATURES_ADDED`: older policies (v6 on) then load and act as before. Changing or removing features costs a retrain.
- **Keep the Lua side thin.** Extract raw values; do normalization and encoding in Python.
- **The Windows side never imports JAX.** Inference uses `agent/policy_numpy.py`. JAX code (`sim/`, `train/`) runs in WSL2 or on Linux VMs.
- **Sim code must be jit/vmap-safe:** fixed-size padded arrays plus masks, no data-dependent shapes, no Python per-entity objects.
- **Real-game eval is the source of truth** for policy quality; sim metrics are a proxy.
- **Games load `data/mod`, a copy of `mod/` at a release** (`tools/mod_release.py`), so mod changes can be merged at any time. `python -m tools.mod_release --status` says what is installed and what the game's link points to: while that is a checkout's `mod/`, don't edit it or merge mod changes into `main` while evals play.
- **Changes to the bot reach the evals as releases:** merge to `main` as you go; `python -m eval.evalq cut` makes them the next release (tests, mod, a check against the release before). Jobs play the latest release, not HEAD. Fighters are only compared within a release.
- **Never name the current default fighter in docs or code:** it is in `eval/fighters.toml`, which the queue changes by itself after a clear win. Commands take `--policy default`.
- **Train on generic mechanics, not on one boss's pattern** (user's decision): attacks in the sim are procedural.
- **Evals are played on hard**, all logged ones so far. Set a new game or save to hard too, or its results don't compare.

## Environment
- Windows: game, mod, bridge, agent (`uv` group `windows`).
- WSL2 / Linux (L40S VMs): `sim/`, `train/` (`uv` group `train`, JAX with CUDA).
- WSL from Git Bash: put the commands in a script file and run `MSYS_NO_PATHCONV=1 wsl -d Ubuntu -- bash /mnt/c/<full path>.sh`. Without the variable Git Bash rewrites the path, and `cygpath` gives a `/tmp` path that doesn't exist in WSL.
- Game settings on this laptop: Windows power mode "Best performance" while plugged in (the likely fix), and the game windowed. Fullscreen on the 4K panel ran the game at 15–20 fps instead of 30 (docs/spikes.md). Check a session with `python -m tools.perf`.
- Game launched with `--luadebug`. Only this project's mod (and optionally REPENTOGON) is enabled while it's on.

## Commands
**The everyday ones. All others, with their options and what to compare with what: `docs/commands.md`** (by topic; search it for the module name). Look there before running a command that isn't listed here, and before comparing results.

- Dashboard: `uv run python -m ui` → http://127.0.0.1:8000 (launches the commands, shows evals, queue and training runs).
- Tests: `uv run pytest` · Lint: `uv run ruff check .` · Sim tests (WSL2 only, skipped on Windows): `~/.venvs/tboi-agent/bin/python -m pytest tests/test_sim.py tests/test_sim_parity.py`
- Eval queue: `python -m eval.evalq` (status, default fighter, verdicts), `add candidate runs/<run>/best.npz`, `start`, `give [--now]` / `resume` (the game to the user and back), `cut` (next release of the bot), `train` (recipes and what each waits for).
- Play in the game: `python -m agent.run --task play --policy default`
- Mod: after a commit `python -m tools.mod_release`, then the console command `luamod isaac_agent` in the game.
- Look at results: `python -m eval.run_report eval/results/<ts> [--vs <later ts>]` (full runs), `python -m eval.triage eval/results/<ts>...` (causes of hits), `python -m tools.decisions data/eval/<ts>` (strategy), `python -m tools.replay data/<kind>/<ts>` (one session).

Rules that go with them:
- **Measure a policy through the eval queue**, not with a one-off command. Commit first. Size a new protocol with `python -m eval.power`, never by feel. `evalq watch` belongs to the session that oversees the queue (`/oversee`); other sessions leave it alone.
- **Train through the queue, too:** only runs the user has approved in `train/recipes.toml`, each a batch of several changes, never one run per change.
- **Comparing:** always also compare with v22, so small lucky gains don't add up. Runs with and without abilities (`--no-abilities`) can be compared, never pooled.
- **Games:** Steam's save slot 1 is the user's; the bot never plays there. Commands go to game 1 unless you add `--game <n>`; free a game the queue uses first (`evalq give --game <n>`).
- **An encoder change** must be mirrored in `sim/obs.py` (run the sim tests), then `python -m tests.golden.regen --no-archive`. Without the flag it also archives BC datasets and runs on an older schema.
- **Archive, don't delete:** `python -m tools.archive` (dry run; `--apply` moves).
- **A new CLI** gets an entry in `ui/commands.py` (a test checks its flags exist) and a line in `docs/commands.md`.

## Reference
- The installed game's `resources/scripts/enums.lua` is the most authoritative source for callback, enum and flag names and values. The game folder's `tools/LuaDocs/` (not in this repo) lists class members offline. Game dir: `C:\Program Files (x86)\Steam\steamapps\common\The Binding of Isaac Rebirth`.
