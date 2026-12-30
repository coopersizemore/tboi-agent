---
name: isaac-modding-api
description: How the Binding of Isaac Repentance(+) Lua modding API behaves in practice for this project's mod (mod/*.lua) — verified API members, callback behavior, Lua version limits, console commands, input injection, and the workarounds already in place. Use this whenever editing or reviewing anything in mod/, adding a field to extraction, calling an Isaac API function, using enums/flags (TearFlags, ProjectileFlags, DamageFlag, EntityType, GridEntityType...), running console commands from Python, or debugging the mod/bridge connection — even if the user just says "add X to the observation" or "the mod does Y".
---

# Isaac modding API (as used by tboi-agent)

The mod (`mod/main.lua`, `extract.lua`, `input.lua`, `bridge_client.lua`) runs inside the game and talks to the Python bridge over a TCP socket. Most mistakes here are invented or misremembered API names and Lua-version slips. They only show up when the user next launches the game, which is slow and annoying for them. So verify before writing, and test the mod in the fake game before handing it over.

## Verify every API name before using it

Sources, most to least authoritative:
1. The installed game's `resources/scripts/enums.lua`: `C:\Program Files (x86)\Steam\steamapps\common\The Binding of Isaac Rebirth\resources\scripts\enums.lua`. Every enum, flag and callback ID. Grep it directly.
2. IsaacDocs (vanilla): `https://wofsauge.github.io/IsaacDocs/rep/<Class>.html` (e.g. `EntityNPC.html`, `Room.html`). Fetch the page; it notes bugs and units.
3. REPENTOGON docs (`https://repentogon.com/docs.html`). Only for code in `mod/adapters/repentogon.lua` behind `if REPENTOGON then`, always with a vanilla fallback.

4. Offline Doxygen docs in the **game folder** (not the repo): `<game dir>/tools/LuaDocs/` (e.g. `class_cpp_container_1_1_entity_list-members.html`). Older than IsaacDocs, but good for checking that a class member exists.

If a member isn't in these sources, say so; don't guess a name. `references/verified-api.md` lists every member already verified for this project, with its type and notes. Check there first, and add to it when you verify something new.

## Lua environment

- Vanilla runs **Lua 5.3** (confirmed by the `hello` message: `lua_version = "Lua 5.3"`); REPENTOGON runs Lua 5.4. Write the common subset: integer ops `//`, `&`, `|`, `<<` are fine, but no `<const>`/`<close>`, and no `goto` tricks.
- Integers are 64-bit, so `ProjectileFlags` (up to `1<<57`) and `GetEntityFlags()` fit and JSON-encode fine.
- **`TearFlags` are `BitSet128` objects, not numbers.** `enums.lua` builds them with `BitSet128(lo, hi)`. Test with `(p.TearFlags & TearFlags.TEAR_SPECTRAL) ~= TearFlags.TEAR_NORMAL`, wrapped in `pcall`. `EntityPlayer` has no `HasTearFlags`.
- The game's `json.lua` writes numbers with `tostring()`, so NaN/inf produce invalid JSON. `extract.lua`'s `r2()` rounds and zeroes them; route every float through it.
- `socket` only loads when the game runs with `--luadebug`: `pcall(require, "socket")`, and show an on-screen error if it fails. Only this project's mod (plus optionally REPENTOGON) should be enabled while `--luadebug` is on.

## Callbacks: behavior that matters

- `MC_POST_UPDATE` runs 30×/s of game logic. It does **not** run while paused, in menus or on the death screen. That's why `OnRender` also drains the socket: the eval harness restarts runs from the death screen. It also connects there (mod 0.3.3) once updates have stopped for 1 s, so a bridge started while the game sits on the death screen or a paused prompt can reach it; not before the first update since load or after `MC_PRE_GAME_EXIT` (the title menu).
- `Isaac.ExecuteCommand` must run outside the update callback: the mod queues commands and runs them in `MC_POST_RENDER`. It often returns `""` even on success, so check game state, not output text.
- `MC_EXECUTE_CMD` doesn't fire for built-in commands, and returning non-nil from it crashes the game. Don't use it.
- `MC_ENTITY_TAKE_DMG`: always return `nil`. Any non-nil return blocks the damage and also skips later callbacks.
- `MC_PRE_MOD_UNLOAD` fires for every mod being unloaded: compare against our own mod table.
- `MC_INPUT_ACTION` is how control mode injects input. Use the player's own `player.ControllerIndex` (keyboard reported `4294967294`), never a hard-coded 0. Actions 8–11 (bomb, active item, pill/card, drop) are blocked in control mode, so the human's keys can't interfere; `act.press` lets the agent press the first three (mod 0.4.0). "Triggered" must be true for one update only, or one press drops two bombs.
- Raw keyboard polling (the F5–F8 hotkeys): `Input.IsButtonPressed(Keyboard.KEY_F5, 0)`, edge-detected by hand. Confirmed working in game.

## Lockstep and timing

In control mode the mod blocks inside `MC_POST_UPDATE` until it receives an `act` whose `frame` matches. Late acts for older frames are dropped (`stale_acts`). The timeout is 1 s: then it applies a no-op and flags `timeout` on the next obs. The game logic stays deterministic and simply waits for Python.

There is no vanilla API to speed the game up (no time scale, no extra updates per frame). Lockstep can only slow the game down.

## Rendering text

`Isaac.RenderText(str, x, y, r, g, b, a)` takes screen coordinates. Fixed coordinates fall off-screen in fullscreen (the user reported this). Anchor to `Isaac.GetScreenHeight()` (via `pcall`, with a fallback), as `OnRender` does.

## Console commands (sent from Python as `{"t":"cmd","name":"exec","args":{"command":...}}`)

- New run on a seed: `restart 0` (0 = Isaac; values outside 0–40 crash the game), **then** `seed XXXX XXXX`. `seed` restarts immediately with the current character.
- `goto s.boss.<variant>`, `goto d.<variant>`, `spawn <Type>.<Variant>.<SubType>`, `giveitem c<id>`, `stage <n>` (nonexistent stages can crash).
  - `goto` prefixes (IsaacDocs): `d.` = normal rooms of the **current stage's** room file (so `goto d.10` differs between stage 1 and 3), `s.` = the special rooms file, `x.` = special rooms packed in the stage file (e.g. `x.boss.N`). The room appears at grid index -3 (`GridRooms.ROOM_DEBUG_IDX`). The room eval picks the prefix from the room's `StageID` (0 → `s.`).
  - `stage N` with no letter forces StageType 0 (Basement/Caves/Depths); `a`-`d` pick the alt floors.
- Mod commands (not console): `{"t":"cmd","name":"catalog","args":{"what":"rooms"|"items"}}` makes the mod send `catalog_rooms` (every room on the floor) or `catalog_items` (item config, 100 ids per event). Used by `eval/catalog.py`. A Controller's `take_commands()` can return such dicts next to console strings.
- `agent_health <containers> <red> <soul> [black [bone [eternal]]]` (mod 0.4.2, `mod/health.lua`; an `exec` command like `agent_seed`): replaces his health. Half hearts, except bone and eternal hearts, which count as the game counts them. The `cmd_result` output gives the health that resulted.
- After a seeded run dies, the game can restart the same seed (seen in eval logs). Don't mistake that for a new eval seed.

## Extraction conventions (keep Lua thin)

- Extract raw values only; all normalization happens in `bridge/encode.py`. Adding a raw field is cheap and old sessions can be re-encoded, but data never extracted can't be recovered. When in doubt, extract it.
- New raw fields don't change the encoded schema. Bump `MOD_VERSION` in `main.lua`, which goes out in `hello` and is logged. Bump `SCHEMA_VERSION` (and regenerate the golden files) only when the encoded layout changes.
- The room grid is sent only when it changes (key = room idx + types + states + colls). `extract.reset()` forces a resend: call it on connect, `MC_POST_GAME_STARTED` and `MC_POST_NEW_LEVEL`. The Python encoder and world model drop their grid on those events, and a restart into an identical start room would otherwise never resend it.
- Fireplaces are **entities** (`ENTITY_FIREPLACE = 33`, variant 1 = red fire that shoots), not grid entities (`GRID_FIREPLACE` is unused).
- Machines and beggars are `ENTITY_SLOT = 6`. `ToNPC()` is nil for them, so they need their own branch.
- Hazard effects (shockwaves, Mom's foot, landing targets, fire jets...) come from `EntityEffect` variants. Skip ones the player spawned, except explosions.
- Wrap anything that might be missing in `pcall`: `level:GetRoomByIdx`, `Isaac.GetItemConfig():GetCollectible`, `GetScreenHeight`.

## Testing mod changes without the game

`scripts/fake_game.py` runs the real mod files under Lua 5.3 and 5.4 against stubbed game objects, wired to the real Python bridge. Run it after every Lua change, and add stubs for any new API call first (see its docstring). Install `lupa` with `uv pip install lupa` if needed. It catches syntax errors, nil-method calls and protocol breakage. It does **not** prove the real API behaves as the stub does, so verify names against the sources above.

After it passes, commit, then `python -m tools.mod_release` (in the main checkout) copies that commit's `mod/` into `data/mod`, which the game loads; `--status` says what is installed and where the game's junction points. With `scripts/install_mod.ps1 -Dev` the game loads the checkout's `mod/` directly instead. Either way the user reloads in game with the console command `luamod isaac_agent` (or restarts the game), then restarts the Python side.
