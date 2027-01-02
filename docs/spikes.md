# M0 spike results

**Summary (2026-12-16):** spikes 1, 2, 3, 4 and 6 pass on vanilla Repentance+. Spike 5 (REPENTOGON) is deferred. Two follow-ups for the next session: set `PauseOnFocusLost=0` and recheck alt-tab, and recheck that the spacebar no longer fires the active item in control mode. **M0 is complete for the vanilla path; M1 can start.**

One section per M0 item (SPEC §16), plus the `[VERIFY]` items settled from documentation. When an item is resolved, update SPEC.md in the same change.

**Status key:** ✅ resolved · 📄 resolved from docs, confirm in game · ⏳ needs an in-game run · ❌ failed or blocked

## Sources

| Source | Where | Notes |
|---|---|---|
| Game's own enums and scripts | `<game>/resources/scripts/enums.lua`, `json.lua`, `socket.lua`, `main.lua` | Most authoritative for names and values, since they come from the installed build |
| Offline Lua docs bundled with the game | `<game>/tools/LuaDocs/` (Doxygen HTML) | Older than IsaacDocs, but lists class members |
| IsaacDocs | https://wofsauge.github.io/IsaacDocs/rep/ | Community notes, bugs, version history |
| REPENTOGON docs | https://repentogon.com/docs.html | |

`<game>` = `C:\Program Files (x86)\Steam\steamapps\common\The Binding of Isaac Rebirth`. Saves are in `Documents\My Games\Binding of Isaac Repentance+\`.

## Running the spikes

> Since M1 the spike server is replaced by `python -m bridge.server` (same terminal commands). The commands below are kept as a record of M0.

```powershell
# once: link mod/ into the game's mods folder
powershell -ExecutionPolicy Bypass -File scripts/install_mod.ps1

# each session
python -m bridge.spike_server --mode record                    # spike 1, 2 (human capture)
python -m bridge.spike_server --mode control --pattern square  # spike 2 (injection), 3
```

Launch the game from Steam with launch option `--luadebug`, with every mod except **Isaac Agent Bridge** disabled. Start a run. The mod connects on its own within about 2 s and shows a status line on screen. Type `mode control`, `pattern spin`, or any console command (`giveitem c118`) into the server terminal. Logs go to `data/spikes/*.jsonl`. After editing `mod/main.lua`, reload it in-game with the console command `luamod isaac_agent`.

---

## 1. Vanilla + `--luadebug`: socket and JSON round trip ✅

**Test.** Start the server, launch with `--luadebug`, start a run.
**Pass if:** the server prints `hello: {...}` and then once-a-second stats lines. The on-screen text reads `Isaac Agent: connected | mode record`.
**Also record:** `lua_version` from `hello` (expect `Lua 5.3`) and `controller_index`.
**Fail case:** without `--luadebug` the on-screen text says `socket unavailable`. That confirms the flag is needed.

**Result (2026-12-16): pass.** Connects within about 2 s of starting a run, `hello` arrives, stats lines flow. `lua_version = "Lua 5.3"`, `repentogon = false`. The mod reconnects after the server restarts (it sent `hello` again at frame 2243 and after each run restart).

## 2. Input injection and human capture ✅

**Capture (record mode).** Walk and shoot with the keyboard. The stats line shows `human N/none:…` counts.
- Compare `human_ci`, `human_0` and `human_any` in the log. Which index sees the keyboard? IsaacDocs says the keyboard index was 0 before 1.9.7.19, −2 in 1.9.7.19, and both −2 and 0 since 1.9.7.20. `ControllerIndex` may read `4294967294`.
- When you hold two shoot directions, which one does the game fire? `bridge/schema.py:input_bits_to_action` assumes up > down > left > right.

**Injection (control mode, `--pattern square`).** Isaac should walk a square (N, E, S, W, about 1 s each) while turning his shots.
- If Isaac doesn't move: check the `input_polls_nil` counts in the log. If most polls come with no entity, set `OVERRIDE_NIL_ENTITY = true` in `mod/main.lua` and `luamod isaac_agent`.
- Check that diagonal movement works (`pattern random`) and that the pause menu still works in control mode.
- Check whether the real keyboard still moves Isaac in control mode. It shouldn't, since the override returns a value for every movement and shoot poll.

**Result (2026-12-16): pass.**
- **Capture.** Keyboard walking and shooting show up as `N/none`, `none/N` and so on. `player.ControllerIndex` reads **4294967294** (the documented 1.9.7.20+ keyboard quirk, so this install is on 1.9.7.20 or later). In all 531 samples with keys down, `human_ci`, `human_0` and `human_any` were identical, so any of them works for keyboard play. **Decision:** read with `player.ControllerIndex` (it names the player's own device and keeps working if a controller is used).
- **Injection.** Isaac walks the square and turns his shots. The real keyboard does not move him. Movement and shoot polls always came with a player entity (`input_polls_nil` was 0; about 48–104 polls per decision step), so `OVERRIDE_NIL_ENTITY` stays off.
- **Found:** the spacebar still used the active item in control mode. Fixed: in control mode the mod now also returns "not pressed" for `ACTION_BOMB`, `ACTION_ITEM`, `ACTION_PILLCARD` and `ACTION_DROP` for the player (pause and menus untouched). **Recheck this next session.**
- Still open: no samples with two shoot keys held at once, so the shoot-priority assumption in `input_bits_to_action` is untested. Check while recording demos in M1.

## 3. Lockstep blocking and latency ✅

**Test.** In control mode the mod blocks in `MC_POST_UPDATE` until the action arrives. The stats line prints `mod wait ms mean/p95/max`, which is the time the game is frozen per decision step.
- Pass if updates/s stays near 30, there are no `TIMEOUTS`, and wait p95 is a few ms.
- Kill the server mid-run (Ctrl+C). The game should keep running, show `disconnected`, and reconnect when the server restarts.
- Run with `--delay-ms 50`: wait should rise to about 50 ms and updates/s drop accordingly. With `--delay-ms 1500`, expect `TIMEOUT` on screen, the game advancing one step per second, and the late actions ignored.

**Result (2026-12-16): pass.** From the logs: **30.0 updates/s** while running continuously (the on-screen "28" comes from 1-second stats windows that include pauses). Lockstep wait **mean 0.34 ms, p95 about 1.1 ms, max 1.6 ms**, so lockstep costs almost nothing at 15 decisions/s. Zero stale actions. Killing the server keeps the game running and it reconnects.
- The two `timeout` flags in the logs were left over from the Ctrl+C test (the flag survived the reconnect), not new timeouts. Fixed: reconnecting now clears it.
- Not yet run: `--delay-ms 50` / `--delay-ms 1500` to exercise the slow-policy and timeout paths. Low priority.

## 4. Window focus ✅

Not covered by any docs page. **Test.** While the server runs, alt-tab away for 10 s and come back. The server prints `STALLED` if updates stop, and `resumed after N s` when they restart. Also check the game's options menu for a pause-on-focus-loss setting. Check both record and control mode.

**Result (2026-12-16): the game pauses on focus loss.** Every alt-tab (and every time you click into the terminal to type a command) stops game updates: frame counts freeze while rendering keeps going (`rframe` advanced about 60/s through the gaps). The cause is a setting: `Documents/My Games/Binding of Isaac Repentance+/options.ini` contains **`PauseOnFocusLost=1`**. Set it to `0` (edit with the game closed, since the game rewrites the file on exit) so unattended runs and typed commands don't pause the game. **Recheck with it off next session.** If the setting doesn't stop the pause, the fallback is a watchdog that refocuses the game window.

## 5. REPENTOGON ⏳ (deferred: vanilla works, revisit for charge weapons in M6)

From the docs:
- 📄 `EntityPlayer:GetWeapon(slot)` (slot 0–4, nil if empty) and `Weapon:GetCharge()`, `GetMaxCharge()`, `SetCharge()`, `GetWeaponType()`, `GetFireDelay()` exist. The charge methods have no description.
- 📄 REPENTOGON's docs link the Lua 5.4 manual; vanilla's link 5.3.
- Not documented: `--luadebug` compatibility, and the `-repentogonoff` flag.

**Test (later).** Install REPENTOGON after backing up saves (SPEC §3, §4.2), run spikes 1–3 again, and check `hello.repentogon == true` and `lua_version == "Lua 5.4"`.

Result: _pending_

## 6. Console commands ✅

📄 Syntax from IsaacDocs (debug console tutorial), recorded in SPEC §5.5. `Isaac.ExecuteCommand` returns the console output as a string. The spike mod sends it back as a `cmd_result` event.

**Test.** Type these into the server terminal:
- `restart 0`, then `seed GGGG GGGG`. Does `seed` restart immediately? Is the character still Isaac? Is the seed the same on repeat?
- `goto s.boss.1010`, `goto d.5`. The `new_room` event prints the room type and shape.
- `spawn 10.0.0` (Gaper), `giveitem c118` (Brimstone).
- Check `tile_px` in `new_room` events (expect 40).

**Result (2026-12-16): all pass.**

| Command | Output string | What happened |
|---|---|---|
| `restart 0` | `""` | New run as Isaac (`game_started`, frame reset to 0) |
| `seed GGGG GGGG` | `""` | Restarts the run **immediately** on that seed, same character. So to start "Isaac on seed X", run `restart 0` then `seed X` |
| `goto s.boss.1010` | `"Changed room."` | Boss room (`room_type` 5 = `ROOM_BOSS`), not clear |
| `spawn 10.0.0` | `"Spawned entity."` | Gaper spawned |
| `giveitem c118` | `""` | Got Brimstone |

Several commands return an empty string even when they work, so success has to be checked through game state, not the output text.

- **Tile size confirmed: `tile_px = 40.0`.** A 1×1 room's grid is **15×9** (`grid_w`, `grid_h`) including walls, exactly the egocentric window size in SPEC §7.1.

---

## Resolved from docs (no game run needed)

| Item | Finding | Source |
|---|---|---|
| Vanilla Lua version | 5.3: confirmed, `_VERSION = "Lua 5.3"` (spike 1) | install dir, IsaacDocs |
| Callback names | `MC_POST_UPDATE`=1, `MC_POST_RENDER`=2, `MC_ENTITY_TAKE_DMG`=11, `MC_INPUT_ACTION`=13, `MC_POST_GAME_STARTED`=15, `MC_POST_GAME_END`=16, `MC_POST_NEW_LEVEL`=18, `MC_POST_NEW_ROOM`=19, `MC_PRE_MOD_UNLOAD`=73 | enums.lua |
| `MC_INPUT_ACTION` | `(entity\|nil, InputHook, ButtonAction)`; bool for `IS_ACTION_PRESSED`(0)/`IS_ACTION_TRIGGERED`(1), float for `GET_ACTION_VALUE`(2); about 1,470 calls/s; does not affect `Input.*` reads by mods | enums.lua, IsaacDocs |
| `MC_ENTITY_TAKE_DMG` | `(entity, amount, flags, EntityRef source, countdown)`; before damage is applied; half-hearts for players; non-nil return skips later callbacks | enums.lua, IsaacDocs |
| ButtonAction | LEFT 0, RIGHT 1, UP 2, DOWN 3, SHOOTLEFT 4, SHOOTRIGHT 5, SHOOTUP 6, SHOOTDOWN 7 | enums.lua |
| Room API | `IsClear`, `IsAmbushActive`, `GetAliveEnemiesCount`, `HasTriggerPressurePlates`, `GetGridWidth/Height`, `GetGridPosition` exist | LuaDocs |
| Entity API | `IsActiveEnemy`, `IsVulnerableEnemy`, `IsBoss`, `IsFlying`, `IsInvincible`, `HitPoints`, `MaxHitPoints` exist | LuaDocs |
| Projectile height | `EntityProjectile.Height`, `FallingSpeed`, `FallingAccel` exist | LuaDocs |
| Fireplaces | Entities (`ENTITY_FIREPLACE`=33); `GRID_FIREPLACE` is marked unused | enums.lua |
| Pressure plates | `GRID_PRESSURE_PLATE`=20; pressed state is in `GridEntity.State`, values undocumented (log in M1) | enums.lua, IsaacDocs |
| Weapon types | `HasWeaponType` exists; `WeaponType` lists Brimstone, Laser, Knife, Bombs, Rockets (Epic Fetus), Monstro's Lung, Ludovico, Tech X, Bone, Notched Axe, Urn of Souls, Spirit Sword, Umbilical Whip | enums.lua |
| DamageFlags | `DAMAGE_SPIKES` 1<<7, `DAMAGE_DEVIL` 1<<10, `DAMAGE_CURSED_DOOR` 1<<16, `DAMAGE_IV_BAG` 1<<18, `DAMAGE_FAKE` 1<<21 (and more) | enums.lua |
| Tile size | 40 units: confirmed in spike 6 | IsaacDocs, game |

## Notes for M1

- The game's `json.lua` (JSON4Lua) writes numbers with `tostring`, so NaN or inf produce invalid JSON. The bridge reports such lines as `bad_json`. The extractor should guard against NaN. The encoder is also slow (recursive `table.insert`); profile it once full observations exist.
- LuaSocket's `receive("*l", prefix)` keeps partial lines across timeouts. The mod relies on this.
- `Isaac.RenderText` draws the status line in `MC_POST_RENDER`; console commands also run there, outside `MC_POST_UPDATE`.

## M3 prep: raw-data audit (2026-12-16)

Damage sources in the recordings so far (2 human sessions + the bot's first floor run, 37 hits): projectiles 17, enemy contact 14, grid spikes and curse doors (self-inflicted, `NO_PENALTIES`) 9, creep 1, spiked chest 1, blood donation machine 1 (the bot walked into it).

- **Spike states** (on/off spikes resolved 2026-12-22: 0 = up, hurts; 1 = down, safe; see the last section). `GRID_SPIKES_ONOFF` (9) showed `State` 0 and 1 while the room was uncleared, and only 1 once cleared. So 1 is probably "retracted" (timed spikes go down when the room is cleared). Regular spikes (8) also show 0 and 1, but grid snapshots are only sent on change, so the counts aren't time-weighted. Check in game: stand next to on/off spikes and watch `State` against the sprite.
- **Devil-deal payments** arrive as `DAMAGE_SPIKES | DAMAGE_NO_PENALTIES` with source grid variant 28, in room type 14. They are classified intentional.
- Grid type 28 appeared in a devil room. It isn't in `GridEntityType` in enums.lua [VERIFY what it is].

## M3: schema v5 review (2026-12-17)

Measured over about 250k observations from mod 0.3 sessions: the 18k-step human demo `20261216-234922` plus 4 of the M2 baseline eval runs. Scripts were one-off.

- **NpcState telegraphs shots.** Matching each new projectile to the nearest NPC of its `SpawnerType`:
  - the shooter is in STOMP/ATTACK..ATTACK5 (7–12) at **83%** of 6,511 spawns, against an **8%** base rate over all active NPC-frames
  - the state began at least 3 decision steps before the shot 91% of the time, at least 5 steps 82%, at least 8 steps 52%
  - it went into v5 as `attacking`
- **States seen:** MOVE 4 dominates, then IDLE 3, INIT 0, APPEAR 1, ATTACK 8, JUMP 6, SPECIAL 16, ATTACK2/3, SUMMON 13/14, DEATH 18.
- **Height:** `PositionOffset.Y` < −2 in only 1% of NPC-frames (leapers, jumping bosses).
- **Projectile flags:**
  - 93% of projectiles have no flags
  - the rest:
    - `NO_WALL_COLLIDE` (8192)
    - `NO_WALL_COLLIDE | ORBIT_CW` (10240)
    - `SLOWED`
    - `SMART` (homing)
    - `GREED`
    - `EXPLODE | ACID_GREEN`
    - `EXPLODE`
    - `CANT_HIT_PLAYER | HIT_ENEMIES` (2147483776): harmless to the player, so the encoder now drops these
- **Projectile fields:**
  - `Damage` is **0.0 for every enemy projectile**, so it carries no information
  - `HomingStrength` is above 0 on all of them, so it isn't a homing signal (use the `SMART` flag)
  - `CurvingStrength` is 0.01 on about 11% of shots, mostly Monstro (type 20) and type 305. A rough trajectory match showed no clear turning [VERIFY]
- **Hazard effects:** only `BOMB_EXPLOSION` (EffectVariant 1) appeared, in 1,339 rows. Basement content has no shockwaves or targets.
- **Status-effect `eflags`:** charm, fear, freeze and the like are rare. The common values are APPEAR (4), NO_DEATH_TRIGGER (1<<18) and similar bookkeeping flags.
- **Player:** `Size` is 10 in every frame. No spectral, piercing or homing tears appeared in these runs.
- **Rates in the re-encoded v5 demo (enemy-slots / projectile-slots):** attacking 13%, jumping 1.4%, champion 3.4%, explodes_on_death 3.1%, height>0 4.2%; projectiles homing 3.2%, explodes 2.6%, curved 1.1%.

## Room eval: where room and item data come from (2026-12-18)

- The game's `tools/ResourceExtractor/ResourceExtractor.exe` can't unpack the current archives. It wants `<input>/resources/packed` and reads `filelist.txt` from the **working directory** (it found 0 names otherwise). With names it crashes (access violation / heap corruption) on `repentance.a`, and even on `config.a` + `rooms.a` alone. Its file list predates Repentance anyway (no `resources-dlc3` paths). Dead end.
- Vanilla Lua can't enumerate room configs, but `Level:GetRooms()` gives every generated room's `RoomConfigRoom` (type, variant, shape, `StageID`, spawn entity types). So `eval/catalog.py` harvests rooms from floors the game generates (`restart 0`, `stage 1/3/5`) and the item table from `ItemConfig:GetCollectible(id)`. Every harvested room is loadable again with `goto` on the same stage.
- Verified in game (2026-12-18, 27 challenges: a 3-room bot run and 24 human rooms, 4 of them bosses): `goto d.<variant>` / `x.boss.<variant>` / `s.boss.<variant>` loaded the requested variant every time, and every replayed curse-free seed came up with `curses` 0 at `stage N`, as harvested.

## Game slowdown during long sessions (2026-12-18)

Report: "the game slowed down as I got further into the room challenge". Measured with `python -m tools.perf <session>` (game updates per wall second; 30 is full speed).

- **It isn't the mod or the bridge.** In the room-eval demo our Lua callbacks take 2.0–4.1 ms per obs (every 2 updates) all session, and Lua memory stays at ~952 KB (the game's `log.txt` prints it on every new room). Each render frame takes ~30–35 ms (16.7 at 60 Hz), so ~28 ms of every frame goes to the game itself, outside our callbacks.
- **It doesn't follow game content.** fps is the same (17–18) for 0–5 and 40+ entities, cleared or uncleared rooms, 2 or 6 items, many or few tears.
- **It isn't new, or specific to the room eval or record mode.** The same drift is in older 0.3.0 sessions: the 12-17 bot eval fell from 29 to 20 fps over 50 min; the 12-17 bot eval at 12:24 fell to 22, climbed back to 29, then fell again; the 12-18 morning demo went 28 → 15 → 29 → 15 over 40 min. The 12-16 demo held 25–29. It comes and goes, so it isn't a leak (a leak only grows).
- **The machine:** a laptop (i9-11950H, RTX 3080 Laptop GPU behind Intel UHD graphics, i.e. Optimus) driving a 3840×2400 59 Hz panel; the game runs fullscreen (borderless) with VSync on and `MaxRenderScale=2`; Chrome, Discord and Spotify running. At the menu the NVIDIA GPU sat at P5 / 600 MHz at 43% load. Likely causes, untested: the GPU or CPU clocking down (power management, heat), the full-resolution frame copy through the Intel GPU, other GPU users.
- **Why it matters:** the game slows down instead of dropping frames, so a slow game is a slow-motion game, not a harder one. Demos stay valid for BC (each step is still 2 updates). It costs wall time and makes the game feel sluggish to play, and it lowers the bot's eval throughput.
- **Fix (2026-12-18):** the user switched the game to **windowed** and Windows to **"Best performance" when plugged in**, both at once. The next three bot room evals (`data/eval/20261218-125305`, `-132154`, `-135517`, ~30 min each) ran at 29.9–30.0 fps mean, never below 28.9. Both were changed together, but windowed alone had given only a mild improvement before (user report), so the power mode is the likely fix: the CPU or GPU was clocking down under "Balanced", and a human session with the new settings hasn't been measured yet. Before the change, the 3-room bot run at 12:27 already ran at 25–29 fps against 15–20 for the human session right after it, so record mode vs. control mode may also play a part. Check the next human session with `tools.perf`.

## M4: sim constants from the demo logs (2026-12-19)

Measured on 3 human demo sessions (`data/demos/20261218-122924`, `-194200`, `20261219-000635`) to set the sim's defaults (`sim/config.py`). Scripts were throwaway; the method is nearest-position tracking between consecutive observations (2 game updates apart, same room).

- **Only the player moves 2 × `Velocity` per update.** Displacement per update ÷ `Velocity`, median (p10–p90): player 1.99 (1.92–2.16), NPCs 1.00 (0.80–1.21), enemy projectiles 1.00, player tears 1.00. The M2 "2 × Velocity" measurement was on the player only. `Game():GetFrameCount()` (the obs `frame`) counts game updates, so this isn't a time-base mix-up.
  - **Consequence for the encoder (fixed in schema v6, same day):** `bridge/encode.py` scaled every raw `Velocity` by `VELOCITY_PER_UPDATE` = 2. That's right for the player's own velocity. For enemies and projectiles it doubles their speed, and the "relative" velocity comes out as (2·v_entity − v_player)/40 tiles per update instead of (v_entity − v_player)/40. `tca`/`dca` are computed from that, so they are off too: for a projectile moving faster than the player, `tca` comes out at roughly half the real time. The sim copies the encoder exactly (`sim/obs.py`, enforced by `tests/test_sim_parity.py`), so policies transfer either way. v6 scales the player by 2 and everything else by 1; BC was retrained on it (`runs/m3-first-v6`).
- **Tears:** `Velocity` = 10 × ShotSpeed along the firing axis, plus 0.49 × the player's `Velocity` along the axis and 0.96 × across it (685 tracked tears at ShotSpeed 1, Range 260; linear fit). Size about 7.1. Travel distance p90 268 ≈ Range; lifetime about 24 updates at Range 260 (many end early on walls or enemies). Height stays at about −23.8 with `FallingSpeed` 0.18, then drops at the end of the range.
- **Enemy projectiles:** |Velocity| p10/p25/p50/p75/p90 = 5.1 / 7.6 / 8.9 / 10 / 10 world units per update; `Size` 5 on 99.7% of them; height p10/p50/p90 = −51 / −23 / −11; `FallingAccel` 0 on most.
- **NPC speed** (|Velocity|, world units per update, p50/p90) and `Size`: Gaper 3.0/4.7, 13; Globin 3.7/4.8, 13; Attack Fly 2.7/4.3, 17; Pooter 0.7/2.0, 17; Horf 0/0.2, 13; Hopper/Trite 1.9/7.1, 13; Spider 1.2/8.8, 13; Fatty 1.9/2.1, 13; Monstro 0.3/0.7, 40.
- **Player invincibility after a hit:** 58–60 updates (from the `iframes` field right after it jumps).
- **Hoppers** (type 29; demo and eval logs, rooms with exactly one hopper; a hop = a run of |Velocity| > 2.5): var 0 (Hopper), 189 hops: duration p25/p50/p75 12/16/18 updates, distance 50/71/80 units (p90 91), peak |Velocity| 6.3/7.1/7.3, rest between hops 10/12/14 updates, direction toward the player with median cosine 0.63. var 1 (Trite): peak |Velocity| up to ~14.5, distance up to ~160, rest ~20. All of them stay at collision class 2 (PLAYEROBJECTS) and NpcState 4 (MOVE) during hops, never JUMP (6), and `off_y` is always 0. So in the real game a hop looks like a speed burst only; there's no telegraph in the raw data.

- **Chargers, Host and other guarded enemies** (2026-12-19, every eval/demo log with NpcState; per-entity tracks by spawn frame; |Velocity| in world units per update):
  - Charger (23), 302 tracks: wanders in state 4 (MOVE) at 2.5 p50 / 3.4 p90, charges in state 8 (ATTACK, anim `Attack Hori/Up/Down`) at 6.2 / 6.5. At the start of a charge the player is lined up within 16 units (p50) on an axis (p90 69), 90 units away (p50, p90 263). A charge lasts 16 updates (p50), 56 (p90): until a wall. 20 HP, size 13.
  - Famine (63): charges (state 8) at 18 for ~67 updates; Dingle (261) has many attack states, its dashes show in state 4 (p90 15.6).
  - Host (27), 15 tracks: closed in state 3 (`Idle`, `vuln` false, 98% of closed steps); opens into state 8 (`Shoot`, `vuln` true) for exactly 60 updates. It opens with the player 120 units away (p50, p90 219) and not necessarily lined up (22 / 65). 14 HP.
  - Active, solid and `vuln` false, by step count: Host 27, Death's Head 212, Stoney 302, Poky 44, Eternal Fly 96, Constant Stone Shooter 202, The Haunt 260, Stone Head 42, Wall Hugger 218, Pitfall 291. Steps where every active enemy is like that and the room isn't clear: almost all Host.

- **Creep** (2026-12-20; 46 sessions, ~1M observations; raw `creep` list, effect type 1000, `var` = variant): creep is on screen in 4.3% of steps, median 10 blobs (p90 27, max 96). "On" = player within size + half its own size. Off creep, moving player speed p90 4.31.
  - Red (22, enemy trails, mostly Clotty/Gusher-like walkers): size p10/50/90 1/9/25, timeout p90 93 updates; 20 acid hits while on it. Green (23): size ~40, 19 hits. White (25): size 40, speed p90 on it 2.38 (~55%), no hits. Black (26): size 16, speed p90 3.66 (~85%), no hits. Slippery (94): size 18, speed p90 4.13 (unchanged), 1 hit. Yellow (24): too rare to measure (33 steps).
  - Sim v1.5 groups them by effect: damaging (red/green, raw var 22), slowing (white/black, var 25; slow factor drawn from 0.5–0.85) and slippery (var 94; friction 0.93, an estimate: same top speed, long slide). The observation has no creep-type feature (schema unchanged), so the policy tells them apart only by what happens.

- **Bosses that break the room eval** (2026-12-20, rooms-wide):
  - *The Lamb* (`s.boss.5130`, Dark Room): winning ends the run. A "victory lap?" prompt pauses the game (and the mod) about a second after the room clears, until a key is pressed; it stalled an overnight eval for 7.4 h. It doesn't wait for the room to clear: in v15's win (rooms-wide run 1) the game froze at the kill, the last obs showing The Lamb (273.10) at 0 of 600 HP in state 16 with the room not yet clear, and stayed paused 98 min until No (the default) was pressed. So restarting on the win can't beat it. `eval.run_rooms` now treats a stall of 3 s on a boss challenge with no enemy HP left in the last obs as a win and sends `restart` while paused (`Controller.on_stall`; the mod reads commands in MC_POST_RENDER). Not yet confirmed in the game that `restart` works with the prompt up. Blue Baby (`s.boss.3391`, The Chest) was won 3 times with no prompt.
  - *Mother* (`s.boss.6000`, Corpse II): the boss room is clear and empty on arrival, with a trapdoor (grid type 17) in the middle; the fight is in the room below. Every policy before this fix scored rooms-wide r040 "empty" (unscored). `eval.run_rooms` now walks a boss challenge that arrives clear with a trapdoor into it (direct steering, the fighter off), then scores the room it lands in (4 s grace for the boss to appear). Confirmed since: the trapdoor leads to Mother's arena (every policy from v14 on has been hit by Mother there). r040 counts in all totals from v14 on; drop it only against the scripted and v13 baselines, which predate the fix.

- **Who shoots while moving** (2026-12-20; eval logs 20261219-* and 20261220-*; new shots = rise in projectiles per spawner type between consecutive obs, credited to the live NPCs of that type; "moving" = fastest of them > 0.5 units/update): 34,802 enemy shots, 48% fired while moving; bosses 18,696 (41% moving), others 16,106 (57%). Moving shooters include types 15 (84%), 229, 50, 11, 901, 243, 26, 14 (all 87-100%); still ones 300, 255, 914, 202, 240, 30 (0-4%). Volley size per obs p50/p90: Monstro (20) 13/18, 219 7/9, 229 6/6, 901 6/8, 102 5/8. Boss Size p50 by type: 13 (62, 79, 50, 73, 273), 20-25 (69, 908, 81, 261, 72, 102, 64), 30-45 (84, 45, 900, 901, 914, 402), Monstro 40, 36: 80. Script: throwaway (scratchpad `shooters.py`).
- **Boss movesets** (2026-12-20; eval logs 20261218-* to 20261220-*, 372 boss fights, 217,888 obs of the boss with the most HP; scratchpad `bosses.py`, `bosshit.py`):
  - NpcState share (run length p50/p90 in obs of 2 updates): ATTACK 8 26% (21/50), IDLE 3 24% (13/40), MOVE 4 21% (19/54), ATTACK3 10 9% (53/81), ATTACK2 9 7% (27/65), STOMP 7 3%, ATTACK4 11 2%, APPEAR 1 2%, SUMMON 13 2%, JUMP 6 2%, SPECIAL 16 1%. Distinct states per fight p50 5, p90 8.
  - Airborne (`off_y` < -10, collision class 0 or invisible) 8.5% of obs, runs p50 7 / p90 24 obs; distance to the player at landing p25/p50/p75 77/117/180. Faster than 6 units/update 8.2%, runs p50 4 / p90 17 obs. Not hurtable 8.0%, runs p50 8 / p90 29.
  - Minions appeared (non-boss count up by 2+) in 252 of 372 fights.
  - By HP quarter (0-25 ... 75-100%): speed p50 0.57 / 0.74 / 0.56 / 0.37, p90 5.4-5.9; new shots per obs 0.17-0.19 in every quarter. No measurable enrage.
  - Bot hits from bosses (triage, rooms-wide v13 run 1 and v14 run 1): contact 171, boss-pattern shots 68, homing shots 34, segmented 14. Over all logs, 627 boss contact hits: 35% with the boss airborne in the 12 obs before, 25% dashing, 15% walking fast (2.5-6), 19% walking slowly, 6% standing.

## M4: first PPO policy in the game, and why it transfers poorly (2026-12-19)

`runs/ppo-first/best.npz` (sim: 86% clears, 0.91 hits per room) on the first 10 room challenges (`eval/results/20261219-141627-ppo-first`): **6/10 cleared, 3.9 hits per room**, one boss cleared (r005). BC on the same 10: 5/10 at ~6 hits per room; scripted 30/30 at 0.40. User: "less random, not very good at aiming, goes between dodging and chasing but not consistently". Hits (audit_run): mostly contact (5 Attack Fly hits in a row, Gemini, Fatty, Dip, One Tooth), then projectiles (a pinned run of 6).

Real-game observations vs. what the sim produced while the same policy played (3,755 real combat steps vs. 25,600 sim observations; a feature is "outside" when beyond the sim's range by 5%):
- **Every real step has inputs the sim never produces**, so the weights reading them were never trained: `has_active` = 1 on 100% of steps (the suite gives items) and `active_charge` on 87%; soul hearts on 11%; projectile `fall_speed` ≠ 0 on 99.7% and a different `height` on 96% (the sim's are constant); `fall_accel` 25%, `curved` 14%; enemy `is_boss` / `is_champion` ~10% of enemy rows; room shapes other than 1×1 on 10% of steps; poop (`shootable`) in the window on 10% and spikes on 6%.
- **Density:** real rooms average 3.4 enemies and 1.32 projectiles per step; the sim's 2.2 and 0.23. Real projectiles are mostly far misses (dca p50 5.0 tiles vs. the sim's 2.2).
- **Aiming degrades in the game:** an enemy is in the line of fire on 32% of shots in the game against 54% in the sim, though a lined-up enemy exists about as often (55% vs. 64% of steps).

## Lasers and bombs (2026-12-20)

Source: every room-eval and floor-eval session's damage events and the obs before them (bot hits, tier `low`), 2,521 hits. `DamageFlag.DAMAGE_LASER` = 1<<3, `DAMAGE_EXPLOSION` = 1<<2 (enums.lua).

- **Lasers: 496 hits (20%).** Sources: Vis Versa (836) 107, Eyes (60) 64 + 38, Death's Head (212.3) 56, Monstro II (43) 52, The Fallen (81) 51, Satan (84) 29, Pin (62.2) 26, 285 23, The Lamb (273) 22, Reap Creep (900) 16. Damage: 2 (a full heart) ×280, 1 ×216.
- Shape: variant 1 (thick, `Size` 16) 85%, variant 2 (thin, `Size` 5) 15%; none circular among the hits. 70% of the beams are exactly on an axis; the others are aimed at the player (median 18° off).
- Length: they run to the room's wall and over rocks (about 3,971 ended at the wall, 5 at a rock), ending about 18 units past the wall's edge.
- Lifetime about 25-40 updates. Attack-state lead before a laser (updates): Eye 10, Death's Head 22, Monstro II 20, Vis Versa 30, Satan 20, Brimstone Head 28, The Fallen ~118. Non-boss gap between lasers 24-90 updates.
- **Explosions: 177 hits (7%).** Boom Fly (25.0) 52; the player's own tears (2.0) 45, all Ipecac in room `d.656`; butt bombs (4.9) 24; Kamikaze Leech (55.1) 12; troll bombs (4.3) 6; super troll bombs (4.4) 2. Damage 1 ×130, 2 ×53.
- **Troll bombs:** dropped by Little Horn (404); Bumbino is 916. Fuse about 30 updates (some about 60), mostly stationary; first seen a median ~100 units (2.5 tiles) from the player.
- Event frames and obs frames use different counters, so "how long before the hit was the bomb or beam visible" can't be read from them directly.
- What sim v1.9 takes from this: `docs/sim-history.md` "Sim v1.9".

## Sim v1.14: exploders, aligned beams, wall creeps, pit lakes (2026-12-22)

Checks the claims of the research report in `reports/` against logged sessions (7 floor and room evals).

- **What explodes when it dies** (deaths with an explosion effect on the spot): Boom Fly 25.0 107/109, 25.2 34/34; Leeches 55.1 55/55, 55.2 15/15; Mulliboom 16.2 40/40; **Ticking Spider 250.0 56/56**, which costs the most explosion hits of any exploding enemy (29). Not exploders: 25.1 2/38, 25.3 1/6, Black Bony 227.1 2/21 (the report lists it), Mulligans 16.0 and 16.1 17-18%. Boom Fly variants 4-6 weren't seen. `EXPLODING_ENEMIES` was type 25 only, every variant.
  - Added 2026-12-27 (C40), from 129 sessions, enemies matched between frames by type and position: Poison Mind 301.0 170/176 (it also leaves creep), Black Maw 225.0 20/22, Black Bony 277.0 175/185. Poot Mine 875.0 2/2, too few to add.
- **Beams that wait for the player to line up:** Vis 39.0 starts its charge a median 11 units off the player's row or column (p90 21), charges 28 updates standing still, and fires along the axis it had at the start in 95%. Vis variant 1 has 2 beams, variant 3 has 4; Vis Versa 836 charges 30, Death's Head 212.3 22, Rage Creep 241 16. **Not aligned:** Eye 60 (median offset 26, p90 112, charge 10) and Red Ghost 285 (every ~116 updates), so timed beams stay in the sim.
- **Wall creeps:** center 25 units from the wall tile's center (5 inside the floor's edge), `flying`. Wall Creep 240 follows the player along the wall at 2.5-5 units/update and fires one shot straight inward (charge 10, rest 20-56). Blind Creep 242 crawls at 1.2 and fires 3 shots, 16 degrees apart, on a timer. Rage Creep 241 fires a beam inward.
- **Why the bot stalls on them:** in every stuck room the creep sits across a wide band of pits, so `path_none` = 1. The policy has learned that enemies it can't walk to aren't worth shooting. Lined-up logged steps with the inputs changed, share that shoot at the creep:

  | Policy | As logged | Pits shown as floor | Path shown | Both |
  |---|---|---|---|---|
  | v22 | 3% | 9% | 40% | 72% |
  | v24 | 33% | 53% | 47% | 79% |

  The sim only had single scattered pits, and v24 playing in it saw `path_none` with enemies alive on 1.7% of steps. With v1.14: 11.0%.

## On/off spikes (2026-12-22)

From the 100-run endless eval (`20261222-014228-ppo-v22-200m`):

- **State 0 is up, 1 is down.** All 7 hits came in state 0. With Isaac's center on the tile and no invincibility: 5 hits in 17 steps at state 0, none in 77 at state 1.
- **Cycle:** 60 updates up, 60 down. In most rooms all tiles flip together, first 28 updates after entry. In "wave" rooms neighbors flip about 12 updates apart; first flips are at most 58 updates after entry.
- **They stop** (down) once the room's plate is pressed (13 of 13 visits). In cleared rooms without a plate they can go on cycling (12 of 34).
- **Timed crossings** (`agent/spikes.py`), in a closed loop with the fitted player physics on the 20 blocked doors and plates of those runs: the old navigator was hit in 42 of 60 crossings (speeds 1.0, 1.3, 1.7), the new one in 0 of 200 (speeds 0.85-2.0; at 1.0 and 1.4 also with movement 10% off). Not yet confirmed in the game.

## Hits in cleared rooms (2026-12-22)

From the 100-run endless eval (`20261222-014228-ppo-v22-200m`): 87 hits, 114 half hearts, with nothing dodging because the fighter is off. Shots 23, Wall Huggers 17, troll bombs 13, fires 11, spikes 9, Eternal Flies 7, red poop 3, a few singles. Several of the shots were still in the air when the last enemy died; others came from stone shooters. 7 of the 8 plain-spike hits were deliberate crossings for an item.

- **Troll bomb fuse:** last seen at age 49-79 updates before exploding (187 troll and super troll bombs, variants 3 and 4), usually 55-65. The exception is Big Horn's (411): 10 bombs, from 45. In cleared rooms the shortest was 49 (58 bombs), so `agent/dodge.py` treats a bomb as live from 48. In a fight, use 45 or less. He used to push bombs along, or wait beside one in a doorway.
- **Wall Hugger (218):** about 7.4-7.5 units/update along the walls and around corners. Predicting the wall-following 16 updates ahead lands within 16 units 71% of the time, a straight line 37%.
- **Eternal Fly (96):** about 3.3 units/update, but it reports velocity 0. Take speeds from positions.
- **Sticky nickel** (coin subtype 6): can't be picked up; cost about 30 s or more in 7 rooms.
- **`Dodger`, offline:** the controller walked through 3,864 logged cleared-room stretches (endless + deep) while the logged threats replayed. Before: 93 hits, 110 half hearts (the logs themselves: 96 hits). After: **26 hits, 39 half hearts**, with the same doors reached (3662 of 3665) and no extra time. Left over: spikes 13 (unchanged), Wall Huggers 10, three singles. The replayed threats don't react to him and bombs can't be pushed. Not yet confirmed in the game.

## Paired room evals (2026-12-22)

Task E1. `eval.aggregate --vs` now compares room suites room by room (`eval/paired.py`): each room's runs are averaged per side, a sign-flip test on the per-room differences gives p, and a bootstrap over rooms gives the 95% interval.

**Why pooling failed.** Over 7 policies (v17 to v24) x 3 runs on rooms-wide, the variance of hits is 2.98 between rooms but 0.82 between repeats of one room (clears: 0.103 and 0.052). The pooled tests count the first as noise.

**Measured power.** Method: resample the 15 runs of v19 to v24 per room, 1,000 simulated evals per line, then remove hits and turn failures into clears at the given rates. Share of evals with p < 0.05:

| Design (rooms x runs per side) | True change | Clears: Fisher | Clears: paired | Hits: pooled permutation | Hits: paired |
|---|---|---|---|---|---|
| 59 x 3 | none | 0% | 3% | 0% | 4% |
| 59 x 3 | +5 points, -10% hits | 11% | 39% | 1% | 36% |
| 59 x 3 | +8 points, -20% hits | 58% | 74% | 34% | 91% |
| 59 x 6 | +5 points, -10% hits | 37% | 69% | 8% | 63% |
| 178 x 1 | +5 points, -10% hits | 11% | 40% | 1% | 35% |
| 178 x 2 | +5 points, -10% hits | 39% | 74% | not run | 65% |
| 178 x 3 | +5 points, -10% hits | 60% | 88% | 16% | 81% |

(The pooled permutation column is from a first pass with 400 evals per line and 179 rooms.)

- **3 runs of rooms-wide still miss a 5-point or 10% change about 6 times in 10.** "No clear difference" there means "not a big one". 80% power on such a change takes both wide suites x 3 (534 rooms).
- **More rooms don't beat more repeats** for finding a difference: 178 x 1 and 59 x 3 have the same power. More rooms do make the result less tied to 59 particular rooms.
- False alarms stay at or below about 5%, also with uneven runs (3 vs 1) and when two equal policies are each better in different rooms.
- The interval covers the truth about 94% of the time, but 88% for hits on 11 boss rooms: read it as a bit too narrow there. If it excludes 0 while p is above 0.05, trust p.
- Repeated looks (a 4th run because the first 3 were unclear) still raise the false-alarm rate; nothing corrects for that.

**Past comparisons redone** (rooms-wide unless noted; all rooms):

| Comparison | Clears | p (Fisher before) | Hits per room | p (pooled before) |
|---|---|---|---|---|
| v13 -> v22 | +6.8 points | 0.028 (0.243) | -0.61 (-0.91 to -0.34) | < 0.001 (0.005) |
| v17 -> v22 | +3.9 points | 0.181 (0.432) | -0.29 (-0.52 to -0.08) | 0.011 (0.170) |
| v20 -> v22 | +0.0 points | 1.000 (1.000) | -0.12 (-0.29 to +0.05) | 0.205 (0.579) |
| v20 -> v22, rooms-wide + rooms-wide-train | +2.8 points | 0.202 (0.655) | -0.17 (-0.34 to -0.01) | 0.041 (0.344) |
| v22 -> v24 | +0.6 points | 1.000 (1.000) | -0.02 (-0.19 to +0.14) | 0.840 (0.931) |
| scripted -> v22 | +2.8 points | 0.525 (0.788) | -0.08 (-0.41 to +0.23) | 0.638 (0.762) |
| v22 -> v22 with shield, rooms-wide-train | -4.2 points | 0.065 (0.428) | -0.07 (-0.28 to +0.14) | 0.583 (0.820) |

Same direction as before in every case, no adoption changes. v22 over v20 is now supported on hits when both suites are used, though that is one of several comparisons looked at here.

## Approach mode (2026-12-22)

From the endless evals of v22 (`20261222-014228`, 100 runs) and v24 (`20261222-175406`, 28 runs):

| Mode, room | Stretches | Steps | Hits | Hits per 1,000 steps | Something got hurt |
|---|---|---|---|---|---|
| `approach`, normal enemies | 261 | 2,803 | 38 | 13.6 | 139 |
| `approach`, only unhurtable ones | 42 | 1,185 | 40 | 33.8 | 2 |
| `stuck`, normal enemies | 139 | 4,006 | 20 | 5.0 | 31 |
| `stuck`, only unhurtable ones | 30 | 857 | 14 | 16.3 | 0 |

- **Sources:** 17 of the 38 `approach` hits were shots with a Horf nearest; 10 of the 20 `stuck` hits came with a wall creep nearest.
- **Horf (12):** 319 shots, 95% from under 192 units, aimed within 10 degrees, speed 10, at least 28 updates apart. Tears reach 260, so 5+ tiles away is safe.
- **15 s of hurting nothing** with targets there happened 6 times in 669 rooms (v24), never against a boss.
- **Firing spots and dodging (`agent/firing.py`), offline:** whole fights from the start in the 15 logged rooms with only Horfs or Blind Creeps, 3 random firing phases each. The enemies stand still and fire at the measured timing; the trained policy is the fighter.

  | Fighter | Code | Cleared in 100 s | Hits per fight |
  |---|---|---|---|
  | v22 | old | 26 of 45 | 2.27 |
  | v22 | new | 45 of 45 | 0.67 |
  | v25 | old | 34 of 45 | 1.80 |
  | v25 | new | 44 of 45 | 0.38 |

  These rooms were picked because the bot stalled in them, so this isn't the gain for a whole run. Moving enemies aren't covered. A decision in `approach` takes 6.9 ms on average, 21 ms at most. Not yet confirmed in the game.

## Player bombs (2026-12-22)

From the human demos: 48 bombs placed by the player.

- **Fuse:** 44-45 updates in 46 of 48 (outliers at 27 and 29). `agent/dodge.py` treats his own bombs as live from 42.
- **Reach on rocks:** centers up to 80 units away always broke, 1 of 4 at 90-99, none from 100. `agent/bombing.py` plans with 60. A secret door opened with a bomb 29 units from it.
- **Not measured:** how far the blast hurts Isaac (he keeps 115 away), and TNT barrels' blast and chaining (assumed the same as a bomb's).

## Guessing secret rooms (2026-12-22)

`python -m tools.secret_eval` on the endless eval (`20261222-014228-ppo-v22-200m`), guessing only from rooms and doors he had seen. 220 floors had a secret room next to a visited room: the true cell ranked 1st on 131, 2nd on 45, 3rd or lower on 37, and wasn't a candidate on 7.

- A first guess touching 3 or more rooms was right 116 of 186 times (62%), one touching fewer 15 of 61 (25%). A second guess with 3 or more: 28 of 76 (37%).
- Tinted rocks were still standing on 65 of the 250 floors, and hearts lay in rooms on 94.
- Replaying all 100 runs through the new code (the player follows the log, not the errands, so these are starts, not results): 27 trips for hearts, and 8 times only blocked doors were left. In the five rooms checked where a wanted heart got no trip for lack of a path, it was sealed off by rocks, pits or spikes.

## What makes a fight tough (2026-12-22)

2,266 fights of full runs (endless v22, deep v24), half hearts lost per fight; the per-enemy table is fitted on the other runs plus 11 room-suite sessions. "AUC": how often a normal room that cost a heart or more is ranked above one that didn't.

| Normal rooms, ranked by | AUC | Damage in the worst-ranked 25% |
|---|---|---|
| Number of enemies | 0.55 | 29% |
| Their total health | 0.64 | 42% |
| Health / his damage per second | 0.62 | 37% |
| **Cost per enemy type** (`tools/danger.py`) | **0.80** | **61%** |

- "4 or more enemies" held for 69% of the normal rooms. Four flies cost 0.05 half hearts.
- Predictions are close: fights put at 1-1.5 half hearts cost 1.31 on average, those at 0.1-0.25 cost 0.19. Above 2.5 they are too high (3.5 against 2.5).
- Mid-fight, counting an enemy by (health left)^0.75 fits the damage still to come (predicted 0.38, real 0.38). His damage per second added nothing.
- Room suites replay the same rooms, so scores that include them look better than they are (AUC 0.87).

## What dying enemies do to him (2026-12-22)

26,808 enemy deaths in 13 sessions (full runs and room suites, v17-v24).

- **Explosions** (`EXPLODING_ENEMIES`): hit him in 50% of deaths less than 80 units away (64 of 127), 14% at 80-120 (18 of 130), 3% beyond 120 (4 of 156). Mostly 1 half heart, some 2.
- **Shots on death** are mild: after deaths that left 3 or more shots, one hit him 1-6% of the time at any distance up to 240. Most often: Sucker (4 shots), Corn Mine (8), Charger 23.1 (4), Boom Fly 25.1 (6), Full Fly 249 (6). Measured for enemies dying one at a time, not for a whole room at once.
- So items that damage the whole room wait while an enemy they would blow up is within 120 units (`[hurts]` in `agent/config/use.toml`). In 105 logged tough fights with such enemies, 40 damage would have been safe at once in 71, within 3 s in 28, and never in 6.

## Items on pedestals (2026-12-22)

- **Curse of the Blind doesn't hide the item from the mod:** `SubType` was the real id on the 49 filled pedestals logged under the curse. `World.pickups` hides it now. [VERIFY in the game] that `blind` (sprite comparison) and `Touched` behave as expected, and whether the curse hides shop items.
- Value for this bot (`item_values.toml`) of what lay there in 100 endless runs, the starting D6 aside: 3.5 on average in treasure rooms (248 items, 49% worth 3 or less), 5.2 in boss rooms (308 items, 18%). Two other endless sessions gave 2.9-3.3 and 5.1-5.5.
- **Book of the Dead** and reversed Death summon one helper per enemy already killed in the room. Of 1,877 logged tough fights, 66% were still tough after 1 kill, 39% after 3 (19 s left, median), 27% after 5.
- **Chests, key blocks and blasts in logs** (2026-12-23, all sessions; the biggest ones only in part). Walking into a golden chest (60) opened it all 7 times where keys were logged, for one key each; `sub` goes 1 to 0, or the chest is replaced by a pedestal. Red (360) and spiked (52) chests open the same way, without a key. Stone chests (51) open from a bomb (one seen from 77 units). A **key block** (`GRID_LOCK` 11) has collision class 4, the same as walls, State 0; touched, State 1 at once and passable 20 updates later, one block at a time. The only 4 seen opened took no key (12 before and after, probably a golden key). **Blasts don't destroy pickups:** of 264 within 80 units about 2% were gone 12 updates later, some of those picked up; many are pushed. A block costs one key (user).
- **What a kept key is worth** (2026-12-23, 416 floors of the two endless logs): arriving on stages 2-6 with 0 keys he got into 49 of 62 locked treasure rooms, with 1 key 68 of 71, with 2 or more 93 of 93. Stage 1 treasure rooms were never locked (150 seen).
- **Prices in logs** (2026-12-23): coins for shops (item 15, some 10 or 7; red heart 3; soul heart, bomb, key, pill, card, battery 5; grab bag 7; sales about half), also once an item for 15 in a devil room. Health codes seen: -1, -2, -3 and **-10, which isn't in `PickupPrice`**: twice it took one soul heart and no container (3 red + 5 soul hearts before). Codes -1 and -2 also appeared in a treasure room.
- **Buying** is walking onto it: coins or health and the item change on the same step, from about 25 units away. A deal takes containers with what is in them, without a damage event; only price -10 arrives as one, of 2 with `SPIKES | NO_PENALTIES` (12-24). A sold pedestal stays, empty (`sub` 0), sometimes with its price.
- **Bombing in shops** [wiki.gg, not measured]: a donation machine drops 6-14 coins, once per run, nothing if jammed, and raises the chance of Greed on the next floor by 3.3%. A shopkeeper drops 2 coins, 2 spiders or nothing, about a third each, and raises the devil/angel chance by 10% for the floor. In the logs: shopkeepers are NPC type 17 (inactive, 5 HP, size 1), the donation machine is slot variant 8. Shops stop after Depths.
- The D6 does **not** keep the price of what it rerolls (user).
- **Challenge rooms, secret room walls, machines** (2026-12-23, 16 sessions with human play): `ambush` goes up when the loot is taken, `clear` only goes down 1-3 s later; doors to all neighbors are listed inside a secret room, walled up or not; one payment per bump at a machine, 20-40 frames apart. Details in the game-knowledge skill, `references/special-rooms.md`.
- **S14 rules on logs** (open loop, parts of the human and bot logs; "wanted" at some point / "not wanted" at some point, a room can be in both): curse 28 / 56, challenge 3 / 7, vault 2 / 2, library 2 / 1, arcade 3 / 5, sacrifice 0 / 30 (too little health). The menu takes 0.3 ms (median), 35 ms at the 99th percentile, 120 ms at worst.
- **Special rooms seen**, floors out of 250 (doors he stood next to): curse 168, shop 174, sacrifice 46, challenge 38, miniboss 28, devil 22, library 11, vault 9, dice 5, planetarium 5, arcade 4, bedroom 2, angel 1.

## Beams known ahead (2026-12-23)

Who fixes a firing line when the charge starts, and how long before the beam (`BEAM_EMITTERS` in `bridge/schema.py`; timings in updates from the first observation of the charge, 5 logged sessions). 80-100% of charges fire, along the predicted axis in nearly all.

| Emitter | Beams | Charge |
|---|---|---|
| Vis 39.0 | 1 | 28 |
| Vis 39.1 / 39.3 | 2 / 4 | 30 |
| Vis Versa 836 | 1, homing | 30 |
| Death's Head 212.3 | 1 | 22 |
| Rage Creep 241 | 1, straight off its wall | 16 |
| Red Ghost 285 | 1 | 14-16 |
| 79.12 (Gemini family) | 1 | 16 |
| Monstro II 43.0 (state 8) | 1 | 20 |
| The Fallen 81.0 (state 10) | 4 | 20 |

- **The Lamb 273 is left out:** only a third of its charges fire.
- The logged beams are 13-16 wide (`Size`) and stay about 40 updates (a Rage Creep's 52).
- **Full runs (v22, 53 seeds): 22 of 32 laser hits came from beams known 14-28 updates ahead** while he stood on the line: Vis 10 of 12, Monstro II 7 of 7, 79.12 4 of 4, Rage Creep 1. On the line when it fired: Vis 37% of charges, Monstro II 67%, 79.12 33%.
- **Rooms-wide: a third of the laser hits (16-18 of 54-60) are Vis Versa's, all in one room (r009),** mostly 45-90 units off the beam as logged. The beam is homing: it bends after him, and the mod only sent a straight line. Leaving the line doesn't help there. Mod 0.3.7 sends points along bent beams (`pts`, [VERIFY] in the game).

## Health between fights (2026-12-23)

v22 on 53 random-seed runs, 1,180 gaps between fights, in half hearts: +0.27 on average; up in 14% (median 2, p90 4), down in 4%. At the start of a fight he has 3 / 6 / 9 (p10 / 50 / 90). A fight lasts 9 s (median; p95 43 s, p99 82 s), and a run has 12 / 27 / 50 fights. The room sequences of sim v1.15 use these.

## How he is on reaching stage 4 (2026-12-24)

Task V4, first step (`python -m eval.arrivals`): the first moment on stage 4 in the endless runs of v22 (19 of 53 got there) and v25 (34 of 75), all without the strategy layer. 53 states to start late runs from.

| On arrival | p10 | p25 | p50 | p75 | p90 |
|---|---|---|---|---|---|
| Health, half hearts | 3 | 5 | 8 | 9 | 11 |
| Red heart containers, halves | 6 | 8 | 8 | 10 | 10 |
| Coins / bombs / keys | 2 / 2 / 0 | 4 / 3 / 1 | 7 / 5 / 3 | 9 / 7 / 4 | 14 / 9 / 6 |
| Items held, the active included | 5 | 6 | 6 | 7 | 7 |
| Damage / speed | 3.5 / 1.0 | | 4.0 / 1.0 | | 5.2 / 1.3 |

- **Items can be read from the logs** although the mod doesn't send them: the pedestal empties as he lifts one, the count goes up at the end of the animation (swapping the active makes it dip in between). All 277 were identified, and in all 53 runs they add up to the count he had. 27 of 53 still held the D6; no other item was there in more than 6 runs. 30 held a trinket.
- **Health on arrival matters:** with 4 half hearts or less 2 of 11 runs got to stage 5, with more 28 of 42. A late start at full health would not be the same test.
- Left for V4: setting his health, containers and stats in the game. Giving the same items restores most of the containers, but not the health he had lost.

## The sim's ranges against real fights (2026-12-24)

Task T7. The same measures from both sides, v25 playing: 1,973 logged fights of its 75 endless runs (stages 1-7; 926 hits), its rooms-wide session (180 fights, every floor; 275 hits), and 768 sim rooms (v1.17, 120 s limit; 1,079 hits). Speeds in world units per update, times in updates (30 a second), three values = p10 / p50 / p90. A tear to kill = the enemy's full HP / his damage. All measures: `python -m eval.fights --compare eval/sim_evals/fights/*.json`. The first version of this section read the sim's side off its config ranges; what that got wrong is below.

**The gaps:**

| What | Rooms | Sim, measured | Endless runs | Rooms-wide |
|---|---|---|---|---|
| Tears to kill the toughest boss | boss | 6 / 14 / 35 | 24 / 58 / 132 | 80 / 115 / 445 |
| Tears to kill everything | normal | 4 / 12 / 29 | 8 / 20 / 48 | 8 / 24 / 153 |
| His damage | normal | 2.6 / 6.1 / 9.2 | 3.5 / 3.5 / 5.2 | 3.5 / 3.8 / 6.9 |
| **Hits by lasers** | normal | **42%** | 6% | 21% |
| | boss | **34%** | 9% | 17% |
| Hits by contact | normal | 31% | 53% | 41% |
| | boss | 22% | 59% | 32% |
| Contact hits by something faster than 13 | normal | 50% | 17% | 16% |
| | boss | 14% | 39% | 12% |
| Enemy time above speed 6 | normal | 2% | 11% | 9% |
| | boss | 2% | 17% | 11% |
| Shots faster than 10.1 | normal | 3% | 5% | 43% |
| | boss | 8% | 15% | 14% |
| Of the shots that hit | boss | 22% | 71% | 41% |
| Shots per minute | boss | 279 | 93 | 337 |
| Shots with under 10 updates of warning | normal | 26% | 47% | 56% |
| | boss | 20% | 13% | 30% |
| Of those, none at all | normal | 24% | 21% | 17% |
| | boss | 19% | 7% | 21% |
| Shots that explode | normal | 0 | 1.7% | 0.5% |
| Enemies that turn up during the fight | normal | 0 | 23% | 35% |
| | boss | 17% | 76% | 93% |
| Hits by creep | boss | 2% | 9% | 0 |

**Where the config-based figures were wrong:**
- **Lasers were missing from the list, and they are the biggest gap in what hits him.** Nothing in the ranges shows it: the sim's beams cause 37% of all hits, against 7% in endless runs and 20% on every floor.
- **"The sim always warns 10-16 updates ahead, hoppers excepted": wrong.** 24% of normal-room and 19% of boss-room shots come without an attack state: hoppers, and also the rings of landing bosses (jump state). What the sim lacks is the short warning, 1-9 updates: 2% of its normal-room shots, 26% of the logged ones.
- **"Fast enemies fit, frequency unknown": half right.** Very fast ones cause too many of the sim's contact hits (50% above 13, against 17%), and speeds of 6-13 are too rare (2% of enemy time above 6, against 11%).
- **"Bosses shoot too slowly" holds, but the sim's bosses also shoot three times as often** as those of endless runs. That is right for the later floors, so it can stay.
- Boss toughness, dash speed, firepower and exploding shots were right (boss tears 7 / 15 / 36 worked out, 6 / 14 / 35 measured).

**Which enemies the logged gaps come from:** boss dashes above 13: Widow, Dingle, Gurdy Jr.; short or no warning: Maw, Gusher, Bony, Horf, Pooter, Spitty (4-8 updates, or a state we don't count as an attack); exploding shots: Gurgle, Roundy, some of Pin's and Boils'; fast boss shots: Mega Maw, Dingle, Gurdy; fast enemies: Squirts (above 20 seen), Chargers.

**Proposal for sim v1.18.** Nothing is changed yet: whether and when is the user's decision. Ranges, all existing `SimConfig` fields:

| Field | Now | Proposed |
|---|---|---|
| `damage` | 2-10 | 2.5-7 |
| `enemy_hp` | 5-25 | 5-35 |
| `boss_hp_mult` | 3-8 | 6-24 |
| `boss_dash_speed` | 6-13 | 6-18 |
| `proj_speed` | 5-10 | 4.5-11.5 |
| `telegraph` | 10-16 | 6-18 |
| `laser_shooter_prob`, `laser_armed_prob`, `trig_laser_prob` | 0.2, 0.12, 0.65 | 0.06, 0.04, 0.2 |
| `boss_move_probs`, 5th (laser) | 0.35 | 0.15 |
| `boss_summon_n`, `boss_summons` | 1-3, 2-6 | 2-4, 3-10 |
| `creep_enemy_prob` | 0.12 | 0.25 |
| `max_steps` | 900 (60 s) | **1800 (120 s, the game's limit)** |

Tried on 512 sim rooms with v25 (`--set` only, no training):

| | Sim now | Proposal | Endless runs | Rooms-wide |
|---|---|---|---|---|
| Tears, toughest boss | 6 / 14 / 35 | 25 / 54 / 133 | 24 / 58 / 132 | 80 / 115 / 445 |
| Tears, normal room | 4 / 12 / 29 | 5 / 18 / 38 | 8 / 20 / 48 | 8 / 24 / 153 |
| Hits by lasers, normal / boss | 42% / 34% | 20% / 10% | 6% / 9% | 21% / 17% |
| Contact hits above 13, boss | 14% | 44% | 39% | 12% |
| Shots under 10 updates of warning, normal / boss | 26% / 20% | 39% / 32% | 47% / 13% | 56% / 30% |
| Seconds, boss | 8 / 21 / 93 | 15 / 44 / 176 | 16 / 33 / 73 | 32 / 63 / 140 |
| Hits per fight, normal / boss | 0.84 / 2.5 | 0.90 / 4.3 | 0.35 / 1.4 | 1.2 / 2.8 |
| Deaths | 11% | 19% | | |

- **Time limit:** at 60 s, 18% of the rooms would be cut off (9% now); at 120 s, 9%; at 240 s, 5%. So 120 s keeps the share where it is in training today. More doesn't pay: what is left after 120 s is mostly rooms he doesn't finish at all (5% now).
- **Risk:** boss rooms get harder than the real ones (4.3 hits against 1.4-2.8), partly because v25 never trained on this, partly because a sim boss comes with 5 other enemies where a real one starts alone or with 1. If a first run stalls, lower `boss_hp_mult` to 5-16 first.
- **Needs code, in this order:** a shot speed of its own for bosses (one shared range makes normal rooms' shots too fast: 24% above 10.1, against 5% in endless runs, though 43% on every floor); fewer companions in boss rooms; enemies that split or spawn others outside boss rooms (19% of normal-room contact hits); exploding shots (T15); more enemies moving at 6-13.
- **What this can't tell:** whether training on it carries over to the game. The sim's shooter of a shot is the nearest enemy (the state doesn't store it), what was seen first is up to 2 updates late on both sides, and a room with a boss counts as a boss room. Each trial is one set of rooms with one policy.
- **Checks:** the tool gives the first version's hit counts on the same logs; with every laser switched off the sim's laser hits go from 36% to none, with explosions off likewise; 5.5% unfinished at 120 s, as `train.sim_eval` found (5.7%).

## Boss rooms and spawns (12-24, task T16, sim v1.19)

v25 playing 768 sim rooms (120 s limit) before and after, against 13 endless sessions (6,465 normal and 781 boss fights; v22, v25, v26) and the 3 `rooms-wide-train` sessions (282 / 72). Three values = p10 / p50 / p90. Files: `eval/sim_evals/fights/*-t16.json`, `sim-v1.18.json`, `sim-v1.19.json` (`python -m eval.fights --compare`).

| Boss rooms | Endless | Train suite | Sim v1.18 | Sim v1.19 |
|---|---|---|---|---|
| Enemies at the start | 1 / 2 / 7 | 1 / 2 / 8 | 3 / 6 / 10 | 1 / 2 / 5 |
| Beside the boss: mean / none | 1.16 / 62% | 2.17 / 67% | - | 1.18 / 57% |
| Boss shot speed | 4.6 / 7 / 12 | 5 / 7 / 11 | - | 4.7 / 7.8 / 11.2 |
| Shots over 10.1 | 16% | - | 20% | 19% |
| Enemies that turn up later | 73% | 81% | 31% | 54% |
| Hits per fight | 1.38 | - | 4.14 | 3.75 |
| Unfinished at 120 s | 3% | - | 17% | 12% |

| Normal rooms | Endless | Train suite | Sim v1.18 | Sim v1.19 |
|---|---|---|---|---|
| Enemies that turn up later | 23.0% | 35.5% | 0 | 22.0% |
| ... where one had just died / beside a living one | 8.8% / 5.2% | 10.5% / 7.6% | 0 / 0 | 12.0% / 6.8% |
| Fights with such an enemy | 34% | 49% | 0 | 33% |
| Shot speed | 6.1 / 8.7 / 10 | - | 4.7 / 7.5 / 11 | 5.6 / 7.6 / 9.7 |
| Shots over 10.1 | 4.2% | - | 22% | 2.1% |
| Tears to kill everything | 7 / 20 / 46 | - | 6 / 19 / 40 | 6 / 20 / 48 |
| Hits per fight | 0.38 | - | 1.02 | 0.98 |

- **The late enemies in the logs** are not all splits and spawns: of endless normal rooms' 23%, 9 points come from enemies that existed before and only then became active (or appeared away from everything). The sim makes up the whole 22% with splits and spawns, keeping their ratio about as logged, so it has somewhat more of both.
- **Splits, logged:** 4.5% of enemies, in 14% of fights; 1 child 34%, 2 51%, more 15%; a child has 0.33 of the parent's HP (p25-p75 0.19-0.53). **Spawners:** 2.4% of enemies, in 9% of fights; most put out 1-2 in a fight, a median 121 updates apart, one at a time.
- **Boss shots** are per shot, by the shooter's boss flag; lobbed ones left out.
- **Still off:** boss rooms are harder than logged (3.75 hits against 1.4), with a boss that shoots twice as often (as before, right for later floors); bosses don't split (15% of logged boss-room enemies turn up where one died, sim 3%); of v25's sim hits in normal rooms 17% are lasers (logged 5%) and 21% explosions (15%); the sim's share of boss rooms (a third) is far above a run's.

## What past evals could show (2026-12-23)

The numbers behind SPEC §14.4. Rooms-wide: 6 policies (v19-v25 without v23) x 3 runs. Endless: v22 before the controller fixes (100 runs) and after (53), v24 (28), v25 (first 7).

- **Rooms-wide:** 37 of 60 rooms always cleared, 3 never, 20 mixed. The 10 hardest rooms give 45% of the hits, the 20 hardest 72%. One run is 28 minutes of play. Hits per normal room: 1.24, 1.29, 1.17, 1.19, 1.17, 1.20 (v19, v20, v21, v22, v24, v25); per boss room: 3.67, 3.36, 3.83, 3.17, 3.17, 2.83.
- **It is much harder than a run:** 1.9 half hearts lost per normal room, against about 0.5 per normal fight in full runs.
- **Health lost per normal fight, by stage (1, 2, 3, 4, 5+), v22 after the fixes:** 0.33, 0.32, 0.67, 0.67, 0.74. v25's first 7 runs show the trap: the plain average looks unchanged (0.52 against 0.51), yet at v22's mix of stages it is 0.39 (too few runs to conclude anything).
- **Smallest change 53 runs a side can show** (80% power, two-sided 5%):

  | Measure | Change |
  |---|---|
  | Stage reached | 26% (0.8 stages) |
  | Reached stage 4 | 72% |
  | Half hearts lost per normal fight | 21%; 27% with the stage mix fixed |
  | Half hearts lost per boss fight | 38% |
  | Half hearts gained per floor | 37% |

- **On a change known to be real** (the controller fixes, 100 → 53 runs) no measure was much sharper than another: z = 2.6 for stage, 2.8 for rooms per run, 2.1 for health lost at a fixed stage mix, 1.5 for hits per room. The budget lines are worth having because they say *which part* changed, more than for power.
- **Same seeds help:** in the scripted basement suite (10 seeds x 3) the seed explains 28-35% of the variance in stage reached. At a third, pairing is worth about 1.5 times the runs. Rough: few seeds, early floors, another fighter.
- **He is already more careful when low:** v22's share of steps within 1.5 tiles in normal fights is 10.6% starting at 3 half hearts or less, 15.9% at 4-6, 15.4% at 7+.
- The health numbers above come from a prototype that merged some runs ending on stage 1 (43 of 53 told apart). `eval.budget` tells all runs apart; it counts only fights in rooms that weren't clear, so its numbers are lower: 0.25, 0.27, 0.62, 0.60, 0.62 by stage, 0.44 at the fixed mix, 1.55 per boss fight, 2.7 gained per floor.
- **How many gauntlets** (8 rooms on one health bar): stringing together recorded rooms-wide rooms (stages 2-7, 6 half hearts, a boss last) gives v22 4.1 rooms and v25 5.3. The difference per gauntlet has a spread of 2.1 rooms, so 24 gauntlets show 1.2 rooms, 40 show 0.9, 60 show 0.8. 40 it is, about 75 minutes. Rough: real gauntlets start on easier floors, and the two policies' rooms-wide results aren't clearly different themselves.
- **First real gauntlet legs (12-24, the first 23 legs: g01 twice, g02 once):** `stage` to the floor he is on starts a new level, and health carries over: the same in 18 of 20 changes of room, and the other two came with The Body (+3 hearts). 3 legs came back `empty`: the Mirror Room (d.10001, twice) and a Mineshaft room (d.10086) have no enemies. The suite has 13 such Mirror and Mineshaft rooms in 12 of its 40 gauntlets; the other 9 room variants weren't seen yet. An empty leg counts as not cleared, so those runs can reach 7 of 8 at most (g22 6), the same for both sides of a comparison.
- **Stuck run FBSZ V8MY (v25, stage 3):** a wall of rocks, some of them bombable, crosses the room that leads on. He carried 3 bombs, but the controller only knows walkable paths, so it gave up on the door after one step, for the rest of the floor, and stood idle until the time limit (task C12).
- **v25's stuck runs, replayed 12-23 (C12).** Three in the first 59 runs, two causes:
  - *The door timer (YXCS 8MV4, 30QQ 6HWF):* he reached the doorway, was called away by a coin or a fight, and the 40 steps for pushing into a door ran on. The door failed as soon as he set out for it again, from across the room. Now only steps in the doorway count.
  - *The rock wall (FBSZ V8MY):* `plan_breach` (S4) did not get him through when the room was played in the tests' one-room game: with bombs it flipped between a bomb and a barrel every 3 steps, without bombs it missed that one shot barrel sets off all five. Now it keeps a plan until the rocks change and looks at everything a barrel sets off: through in 51 steps, no bomb spent. Not yet seen in the real game. It is part of the strategy layer, so endless runs in the eval queue (`--no-abilities`) don't have it; the door timer fix applies to all.

## First games with the strategy layer (12-24, game 2, mod 0.4.0)

One run of 2.5 floors with v25 (`data/agent/20261224-003922-p8125`), after a short one with a D6 use.
- **Works:** item, bomb and card/pill presses (over all six game 2 sessions of 12-24, every one of the 5 card or pill presses emptied the slot), a tinted rock, 5 pickups behind rocks, 4 chests, secret rooms, a shop heart, a devil deal that left 3 hearts.
- **A deal room's door back calls the boss room type 1, not 5.** The floor map took that over, lost the boss room and its trapdoor, and he stood idle for 5,400 steps. A visited room now keeps its own type.
- **`giveitem` while he still holds up a picked item:** the queued item lands afterwards and replaces it (the D6 became Teleport!). Wait for the animation.
- **Coins pile up:** 45 at the end, while he gave 6 half hearts to a blood machine because hearts lay around (they gave most of it back).

**What the user saw in a longer run (`20261224-013602-p8125`, stages 1-6), and what was behind it:**
- **Sacrifice spikes take soul hearts first:** 10 → 8 → 6 half hearts of soul, red untouched. He now stays off them while he has any, except for the step that brings the reward (the 6th).
- **He gave up after 2 of 6 sacrifices:** he overshot the center to and fro through the 2 s of invincibility, and navigation called that stuck. He now brakes on the tile.
- **Bombed a wall after the secret room was found:** the list of guesses never looked. A golden bomb still goes on for the super secret room.
- **Shopkeepers:** bombed with as few as 3 bombs. Now from 10 bombs on, or with a golden one.
- **Bridges:** a bomb throws a rock into the gap straight behind it. Over all logged bombs: filled 2 of 2 when rock and gap were in line with the bomb, 0 of 9 otherwise. A filled gap is grid type 7, state 2, collision 0. He now plans for it (pickups, blocked doors). [VERIFY] his own first one.
- **Retracting spikes in a wave slower than he walks** (stage 6, 10 tiles, 12 updates a tile, he takes 5): no route without a wait on the spikes, so he went untimed and lost a heart. Now he may wait on a tile that stays down until the next one does.
- Pushed onto plain spikes while opening a chest right next to them (1 heart, C13): fixed, see "Sliding onto plain spikes" below.

## What full clears cost (12-24, `eval.full_clear`)

Rooms he still went into for the first time after he knew boss room, treasure room and shop:
- **Game 2 with the strategy layer, 6 floors, 21 extra rooms:** 0.43 half hearts lost by hits per room, 0.33 spent on purpose, 0.38 gained, 0.10 items. Net -1.3 per floor, and -0.7 walking back. No deaths. Far too few to judge.
- **v25's 75 endless runs** can't be compared: without the strategy layer he goes straight to the boss, so stages 1-6 have no extra rooms at all.
- **But from stage 7 on he did keep exploring, for a treasure room that doesn't exist there:** 3 runs had seen the boss door, went into 19 more rooms (1.79 lost, 0.37 gained per room) and died, all 3. Fixed: from stage 7 on he goes to the boss, also with the strategy layer. This changes the bot in the eval queue's endless runs too, only for runs that get to stage 7 (5 of v25's 75).

## What an audit of the first strategy runs found (12-24, game 2)

Three sessions (`data/agent/20261224-003922-p8125`, `-013602-p8125`, `data/eval/20261224-022925-p8125`), and all older play sessions for how often.
- **He fell down trapdoors.** No path avoided them. On 68 of 621 logged floors he went down while still collecting, mostly leaving hearts, keys and pills of the boss behind. On stage 5 of the second session he walked over one in an ordinary room, on the way to bomb a shopkeeper, 4 rooms into the floor. Now a trapdoor is a wall unless it is the goal (or the only way out). Only with the strategy layer: `--no-abilities` runs keep the old way, so they still compare with their baselines.
- **Cursed Penny:** on the blocklist since 12-21, but he walked over it between two coins. From then on each coin sent him to a random room, 6 times by stage 3, and he never got into the devil room. He now walks around what is on a blocklist.
- **Paying with health:** a price in heart containers makes **no damage event** at all (5 deals, codes -1). Price -10 is spikes under the item: `SPIKES | NO_PENALTIES`, source grid variant 28, 2 half hearts, soul first. In all logs 85 hits by real spikes have no `NO_PENALTIES`, and the 7 with it were 5 sacrifices and these 2 payments. So that pair now counts as intentional in any room. He can pay twice: the human stood on the spikes, was hurt, and got the item only on the second hit.
- **A bomb for a heart he no longer needed:** he set out to bomb a way to a half heart, another heart healed him on the way, and he bombed at full health (first session). The job is now decided again once he has healed, unless a bomb is already out.
- **A secret room's wall opens on one side only.** The floor map took a secret room opened from one neighbour as open from all, and he pushed against a shut wall for 57 steps, 16 in another run (2 of 3 long runs). It now remembers which side was opened.

## Sliding onto plain spikes (12-24, task C13)

- **Plain spikes hurt once his center is on the tile**, not when his body touches it. All 29 logged hits (v20-v25 endless runs, game 2) fit a center within 20 units of the tile's center by the time of the hit; at 21-27 units he stood unhurt in several hundred steps.
- **C13 in the log:** the opened chest left a second one, half on the spike tile. Walking the last bit straight at it, only the line between the centers was checked, not his drift to the left.
- **The same thing caused 7 hits in v22's and v25's 128 endless runs** (5 in cleared rooms, 2 in `approach`, one of those the last hit of a run): corners cut or slid around, once while dodging (the guard does not overrule a dodge). The other plain-spike hits there were items bought with a heart (C9); so was game 2's hit in the treasure room of seed F3SL 87FM (Technology, quality 3, walled in by rocks and one spike tile, 6 half hearts).
- **Fix:** `Dodger.steer(keep_off=...)` replaces a move after which no follow-up keeps his center off plain spikes, unless the spikes are the way (item crossings, the only route, sacrifices).
- **Offline:** walks between all pairs of open doors in 547 logged cleared rooms with plain spikes, with pickups (1,864 walks, fitted physics): 33 hits before, 0 after. With random pushes of up to 8 units: 185 before, 73 after. All doors reached both times, no extra time. Not yet seen in the game.

## Rooms where spawners outpace him (12-24, task C8)

v22 (53 runs) and v25 (75 runs) on endless, after C5. No run got stuck in one, and every room was cleared or ended in death.

| | rooms | deaths | median time | longest |
|---|---|---|---|---|
| Baby Long Legs | 22 | 1 (came in with half a heart) | 9-11 s | 48 s |
| Crazy Long Legs | 39 | 1 (came in with half a heart) | 5-6 s | 16 s |
| Rag Man | 16 | 1 (after 142 s) | 28-41 s | 142 s |

Two Rag Man fights took over two minutes (one won, one lost); the rest were over within 46 s.

## TNT with the fighter off (12-24)

TNT cost v22 and v25 (128 endless runs) 14 hits of a full heart each while the fighter was off: 9 after shooting a barrel in the way, 4 in random walks, 1 from a chain that a troll bomb set off.

- **Reach:** hurt in 37 of 39 blasts within 84 units, unhurt in 28 of 30 at 84-104 (bombs and barrels, all sessions of 12-22 and 12-23).
- **Barrels set each other off up to about 90 units apart** (e.g. two tiles across and one down), 2-4 updates per link.
- **What went wrong:** (1) he kept away from the barrel he shot, not from those it set off, and from none of them in time; (2) a troll bomb far enough away set off barrels beside him; (3) in a room that isn't clear, `blocked` mode was never dodged; (4) routes slipped diagonally between two barrels or poops that touch at a corner, he pushed there until "stuck", and (5) the random walk then fired into the barrels. All 3 times v25 got stuck while navigating were (4).
- **Fixes:** a barrel in the way is shot from a place 115 units (95 if there is none) from everything that goes off, then he waits for the rest; the dodger counts the barrels a bomb sets off; `blocked` is dodged; no diagonal steps past something shootable; the first two random walks in a room hold fire near TNT.
- **Offline**, walks between doors or to the plate in logged rooms (fitted physics, barrels as above), before and after:

  | rooms | walks | hits | steps in total | of them "stuck" |
  |---|---|---|---|---|
  | TNT and a plate (25 layouts) | 114 | 78 -> 38 | 16,640 -> 8,701 | 7,285 -> 1,666 |
  | TNT, no plate (every 2nd of 267) | 690 | 1 -> 0 | 22,618 -> 22,409 | 150 -> 0 |
  | Poop (every 9th of 1,200) | 476 | - | 19,858 -> 16,027 | 2,040 -> 30 |

  The 38 left are in two layouts where no tile he can reach is far enough from the barrels. Not yet seen in the game.

## What the first complete strategy run shows (12-24, game 1)

`data/eval/20261224-035943` up to frame 64,450 (Satan dead, 36 minutes), and the first runs of `20261224-045223`.
- **A red chest cost a whole run on stage 1.** In a curse room it sent him to the devil room, whose only door leads back into the curse room. The route planner treats curse rooms as dead ends, so he stood still for 3,469 steps until "stuck". Now the rooms next to the devil or angel room he stands in are passable.
- **His own bombs hurt him 6 times (12 half hearts)**, from 107-115 units away, all after Magic Mushroom; in 423 other logged bombs none beyond 87. That he was bigger is the likely reason, not proven. He now runs to 130 where he can, and to the middle of the tile.
- **Red chest between four fires** (curse room, stage 10): he paid the door and left, because the chest was not on the menu. Now he shoots a way through.
- **Bookworm detour:** D6 (7) left behind for Book of Belial (6), as a swap needs a gain of 2. For his own old active 1 is enough now.
- **Curse room doors** cost 1 half heart each way, 2 each way from stage 7 on (seen once, stage 7).
- **Stone shooters (type 202) go on firing in cleared rooms.** Stage 3: 5 half hearts in 5 crossings, one of them for a half heart. Stage 6: about 990 steps `stuck` or `blocked` over 4 crossings, aiming at a fire. Both fixed, see the next section.
- **Red poop** hurt him twice on stage 7 (flag `DAMAGE_POOP`, 4 half hearts), both times in `blocked` mode in a room that wasn't clear. Not fixed.
- **Time:** 31% of the steps were in rooms already clear when he came in.

## Stone shooters, a fire at a bend, and an accidental deal (12-24, C17 and C18)

- **Stuck part:** not the shooters but a fireplace at a bend. He lined up with it from where he stood and backed off to 64 units, but no tile in line with it on his side was that far away, so he swung back and forth until "stuck". Now he picks a tile to shoot it from (2-4 tiles off, clear line, reachable), and walks around the fire if there is none. The old way remains if neither exists.
- **Crossings:** a shot shows up about 20 units from the shooter, too late to dodge for someone passing next to it. But stone shooters fire at a fixed animation frame (14-15 for variant 0, 9-11 for variant 10, every 28 updates for variant 0). The dodger now learns this from what it sees (type, variant, direction, animation -> frame and velocity), needs two like shots, and drops anything that is aimed (Grimaces). On tonight's logs and v25's, 188 of 202 foreseen shots (93%) came as foreseen. Learned again each run; the first volley is not foreseen. (The table keeps what was learned from walk to walk; starting from nothing on every walk, the 22 hits at speed 1.0 become 11 and the 23 at speed 1.3 become 6.)
- **Offline** (logged rooms, 5 tears per fire, volleys as logged), before and after. *Wrong for the stage 6 room: its fires are blue and no tear puts those out, see "Things that hurt to touch" below.*

  | rooms | walks | hits by shots | steps | of them "stuck" |
  |---|---|---|---|---|
  | A fire on the way (31 layouts; 4 are the stage 6 room) | 104 | 44 -> 0 | 11,041 -> 6,197 | 1,590 -> 0 |
  | Stone shooters, speed 1.0 (every 3rd of 220) | 304 | 22 -> 4 | 11,428 -> 10,444 | 330 -> 0 |
  | Stone shooters, speed 1.3 | 304 | 23 -> 6 | 9,537 -> 8,140 | 600 -> 0 |
  | Other rooms with fires (every 25th of 2,964) | 394 | 0 -> 0 | 11,673 -> 11,673 | 0 -> 0 |

- **The deal bought in a fight:** the fighter chose the move; it doesn't see prices. With shopping on, what has a price is now a wall while he fights: a move is replaced only if no follow-up to it would keep him from touching the item (28 units; the deal was taken at 17-27). Over the 130 logged fight steps with something for sale nearby or in the room, that changes one: the step before the purchase.
- **Three spike hits on code without the C13 fix:** the stage 1 treasure room (both sessions) is the C9 purchase of Technology across one spike tile. Stage 5, frame 26,120, was an accident: he slid down onto the spikes below his way to the plate. On that log the C13 fix steers up at that step and at an earlier one.

## Loops of the route planner, looked for offline (12-24)

`python -m tests.floor_sim 0 300` walks the real planner through made-up floors: no fights, doors that fail, red chests and teleports that put him anywhere. On the first 150 seeds, with and without the strategy layer (600 floors), 56 ended with him standing still or walking in circles although there was a way down. After the fixes: none there, and none in 2,800 floors of new seeds. The shares say little about the game: the doors fail far more often here. It finds C20 too: 10 loops in 90 seeds before that fix, none after.
- **Doors that failed** were never tried again, once even force had failed. With nothing else left, he now tries them all again after 10 s of standing still.
- **Boss room known, but no way to it** (after a teleport): the unexplored rooms he could reach were off the list, so he stood still.
- **Force was not used** on the way back to a cleared boss room, nor out of a boss room without trapdoor.
- **A door that fails from one side only:** on this side an errand called him, past the door the way on was cut off and he turned around, for ever. No errand now where he can't come back from.
- **A secret room opened from a library or the like:** its only way out is through that room, which counted as a dead end (as with the devil room behind a curse room).

Left: teleported into a secret room that is shut on all sides, he doesn't bomb his way out. Whether the game can put him there is not checked.

**Second long run** (`20261224-051906` to frame 72,280, stage 7): he paid a curse room's door twice, 4 half hearts for the second visit, to bomb a wall with nothing behind it (fixed). **Spiked rocks** (grid type 25) cost 2 half hearts each time he brushed one while placing a bomb next to it, twice in one secret room; not fixed.

## Things that hurt to touch, chasing bombs and lasting fires (12-24, C21 and an audit of v26)

Hits outside fights in `20261224-051906`, `-060939` (to frame 60,566 of run 6) and `-061631-p8125` (to run 10), with today's code replayed on each.

- **Spiked rocks (type 25) and red poop hurt when his hitbox touches them**, about 30 units from the center (two half hearts each). Rocks: 4 hits in the 12-23 and 12-24 sessions, 3 while bombing and 1 in a fight. Red poop (damage source 0/14): 6 hits in the 12-24 sessions, 4 of them in these three (stages 7 and 8). The log doesn't say which poop is red, so outside fights he now keeps off every standing poop. Offline, before and after: 137 -> 0 of 300 walks beside spiked rocks touched one; 34 -> 3 touches in 258 walks through logged poop rooms, with all of them arriving in as many steps.
- **Troll bombs go off from age 44-45 on, not 48-49:** 6 of the logged hits came at 44-47. `FUSE_MIN` is 44 now.
- **Super troll bombs (var 4) follow him exactly**, at about 4.5 units per update; he walks 8.7. 14 full-heart hits in about 130 runs, 10 of them in cleared rooms. The dodger took them to go straight on. Offline (200 chases, fuse 45-70, up to 12 random rocks): hits 61 -> 34, left by the door 79 -> 70. What is left is mostly him in a corner: he plans 24 updates ahead.
- **Tears don't put out blue and purple fires (type 33, var 2 and 3):** 29 tears hit one, none took health off it (red and orange ones: 29 of 35 hits did). A bomb puts a blue one out; the purple ones of a boss fight go out together at a phase change. They now count as walls: no more shooting at them for 10 s, and a red chest between four blue ones is left. In the stage 6 room of C18 he still needs about 45 s for one crossing (his only row is a line of fire), with 1 hit instead of 11.
- **Not covered:** shots that curve or burst at the wall (one hit each), Slides and Sliders (type 44: 5 hits, 3 of them in one plate room), shots in plate rooms (3 hits).

## Closed Hosts and stale "stuck" clocks (12-24, C23; C22 left)

- **He kept a Host shut by shooting it.** All 12-24 sessions, updates until a closed Host (type 27) opens: 503 on average if a tear was at it within the last 10 updates, 106 if none for 80. With him within 240 units and no tear for 20 updates it is 49-76; farther away it hardly ever opens. In `20261224-061631-p8125` (stage 3, 12-24) he fired at one from 3 tiles for about 100 s. In that session, `-060939` and `-023337`, 1,867 of 3,428 approach steps had only closed Hosts to go for, and he fired in 94% of them. APPROACH now holds fire while nothing can be hurt, for its first three tries. (An association in the logs, not an experiment; the fighter itself still fires between approaches.)
- **"Stuck" while standing where he should:** the walk clock (45 steps without getting closer) ran on while he stood on his firing spot, and from one approach to the next. One step off the spot, or a new approach to the same tile, was "stuck" at once: 30 steps of random walk. 13 cases in the three sessions; at least the two of Famine (stage 1) and three more came after standing at the spot.
- **C22, super troll bombs in corners, tried offline without success** (34 of 200 chases hit): preferring the middle of the room 31-35, looking 36 or 48 updates ahead instead of 24: 35 and 39.

## Hosts under fire and exploding shots, for the sim (12-24, T17 and T15)

Logs: v25's 75 endless runs and ten finished 12-24 sessions. The sim has both now, off by default (`docs/sim-history.md`, v1.18).

**Closed Hosts (type 27, variants 0 and 3), him within 240 units:**

| Updates since a tear was at it (closer than 40 units) | Updates watched | Opened | Per 100 updates |
|---|---|---|---|
| 0-12 | 13,510 | 52 | 0.4 |
| 12-34 | 3,852 | 38 | 1.0 |
| 34 and more | 6,382 | 122 | 1.9 |

- Suggested `guard_tear_hold`: 12 updates. The rate goes on rising after that, so 34 would be the cautious other end. Still an association, not an experiment.
- **It doesn't explain why v26's fewer standoffs don't show in the game.** 512 fixed sim rooms, 120 s, standoff steps per room and rooms unfinished:

| | v25 | v26 |
|---|---|---|
| All rooms, off | 98, 5.9% | 69, 3.7% |
| All rooms, hold 12 | 110, 6.4% | 71, 3.9% |
| Only corridors with Hosts, off | 684, 42% | 392, 23% |
| Only corridors with Hosts, hold 12 | 752, 47% | 462, 28% |

- It costs both policies something, in Host corridors about 70 steps each, and v26 stays as far ahead as before. The tears he wastes on closed Hosts there double (v25 17 to 37 per room, v26 12 to 31), so in training the existing penalty for them would teach him to hold fire.
- One sample of rooms: differences of 1-2 rooms in 100 are noise. Logged normal fights with a Host are rare (34 of 1,757) and last 5 / 19 / 39 s (p10 / p50 / p90), 6% over 60 s, so corridors full of Hosts are far harder than what he meets.

**Shots with the EXPLODE flag:** 1,048, by 14 enemy types.
- **When:** lobbed over everything, 25 / 29 / 39 updates in the air (p10 / p50 / p90), 2.9 / 4.7 / 7.0 units per update, one at a time (892 of 941 throws), roughly at him (median 12 degrees off). They go off on landing; 15% end earlier, in the air. In flight they pass over him: 12 of 12 times.
- **Blast radius 75 units,** the same as a bomb (`BOMB_BLAST_RADIUS`). Of those that landed while he could be hurt, 80 of 88 closer than 70 units hit him, 33 of 68 at 70-80. Beyond that hits are rare and probably another explosion's. Always half a heart.

## Curse rooms, golden bombs and spiked bridges, all strategy sessions so far (12-24)

7 sessions with the strategy layer (13 runs, at least 5 of them on the same seed, F3SL 87FM, so several rooms count more than once).
- **Curse rooms, stages 1-6, through the door:** 31 visits. Paid 51 half hearts at the doors and 6 to troll bombs. Got 16 half hearts of soul, one container, 21 coins, 7 keys, 3 bombs, one item; nothing in 15 of 31.
- **From stage 7 on:** 6 visits, paid 22 half hearts. Got 2 half hearts of soul, 9 coins, 3 keys, a bomb; nothing in 4 of 6. One of them was the second visit that no longer happens (guess at a wall).
- **Secret rooms:** 33 found with 55 ordinary bombs, 19 s of walking and bombing per room found. The one golden bomb: 13 walls in 135 s, the secret room on the 2nd and the super secret room on the 3rd. The other 10, about 80 s, could find nothing: no floor (of 61) had more than one of each. He now stops there.
- **A spiked rock that falls into a gap leaves spikes on the bridge** (pit state 3 instead of 2): 2 half hearts per crossing, 3 of 3, damage source grid 7. The planner didn't know: 6 half hearts for three chests. Such bridges now count as spikes, and no bomb goes on one for a pickup.

## Beams known ahead for the dodger, and machines (12-24)

- **Brimstone Heads (type 203) fire at frame 28 of their shooting animation, always** (27 of 27 logged beams that started at a head), straight ahead and all at once. The dodger learned such things only for shots; now for beams as well: two alike from the same animation, then the line is avoided before the third. Three full hearts in one room (`20261224-060939`, stage 10, idx 71) are the case. On that log: the first hit came from the first volley ever seen and stays; before the second (two heads face each way, so one volley was enough) he now moves differently; the third stays: the beam was in sight, but the dodger expected the corner of a head to stop him short of it. It learns again each run.
- **Beams outlast their timeout:** these stay 26 updates and hurt at timeout -14. It runs from 13 to 0, then down by 2 per update to -18. The dodger took them for gone at 0; now it adds 10 updates.
- **Blood donation machines take half a heart at a touch**, from about 30 units. Going after a key and the coins it dropped, he paid 4 half hearts in one room (`20261224-073746-p8125`, stage 1). Outside fights he now keeps off machines and beggars unless he is playing one. Three more such hits came in fights (since 12-23).
- **Stood still for 235 s** in a cleared dead end (same session, stage 3, on `a4e6174`): on that log today's planner goes for the door after about 9 s.

## How he passes corners (C27, 2026-12-24)

The dodger's path model took him for a square of half-width 0.7 x his radius that stops at any
solid tile. The logs show a circle of his full radius (`size`) that is pushed out of a tile the
shortest way and keeps its speed along it:

- Beside a flat face (8 sessions) the gap from his center to the tile is 10 or more at size 10;
  it is 8.5 at size 8.53. Smaller gaps are nearly all open doors and shrinking poop.
- At a free corner his center stays 9 to 10 from the corner point, so both gaps can be 7 at once.

Prediction error 6 updates ahead, on the logged moves, only where the two models differ by more
than 4 units and no enemy is near:

| Sessions | n | Square: mean, over 8 units | Circle: mean, over 8 units | Circle closer |
|---|---|---|---|---|
| 7 used to find the rule | 950 | 9.6, 45% | 6.9, 30% | 622 |
| 7 others | 1269 | 8.6, 43% | 4.9, 15% | 997 |

`agent/dodge.py` `_slide` now moves him that way. On the logged beam hit (20261224-060939, frame
61152) the old model stopped him at a corner; the new one follows the log to within 0.2 tiles.
Offline loops, with his motion following the measured rule: no clear change in hits (rooms with
fires 0 and 0, red poop rooms 4 and 4 fire hits, stone turrets 25 before and 29 after in 400
runs, all 4 from one situation where he is stuck either way, chasing bombs 30 and 30 of 320). So this makes the prediction right; it is not shown to
save health. It costs 0.3 to 0.7 ms more per call of `_paths`. Spikes keep the 0.7 square.

## Super secret rooms, and items left behind after a boss (12-24)

**Where super secret rooms are.** 337 floors in 9 sessions of 12-24, 270 with a hidden super secret
door beside a room he had been in, 265 of them not yet open. The true cell was a candidate on 262. The mod's hidden
doors were only used to score.

- On 237 floors it touched a single room, always an *ordinary* one (on the other 25, two rooms): never
  a shop, treasure, sacrifice, library or other special room (0 of 662 such cells).
- It is mostly near the boss room. Right, by map cells to it: 2: 40%, 3: 32%, 4: 23%, 5: 16%, 6: 11%,
  7 or more: 4% (all cells touching one room).
- Ordinary room, nearest to the boss first: 1st guess 49% right, 2nd 26%, 3rd 13%, 4th 15%. Both halves
  of the floors agree (50% and 48% for the first).
- For the ordinary secret room the first guess among what is left at the end of a floor is right 16%
  of the time (23 of 141), so a super secret guess is the better use of a spare bomb. What the rooms hold isn't measured
  yet: only 8 visits, one or two pickups each.

**Items left behind.** 20261224-194547, seed 30QQ 6HWF, stage 3: the boss died at step 122049 with two
fires and a fly still there. The fighter went on in the cleared room and walked into the hole; there
is no decision about the item (A Pony) in the log. In the five longest sessions of 12-24, 21 of
about 230 new floors were reached in fight mode. In the treasure room before, the D6 and the Book of Revelations
changed places about 20 times under the fighter's feet.

**Difficulty.** Every session looked at (53, from 12-20 on) was played on hard (`difficulty` 1), not on normal as SPEC
M2 planned. Games 1 to 3 are on hard, so results compare with each other.

## What an ordinary room holds and costs (12-25, S31)

1823 ordinary rooms with a fight, first visits, in the five sessions of 12-24 and 12-25 with the strategy layer on (v25, hard; the last one was still being played).

- **Holds**, per room: 0.25 keys, 0.25 bombs, 0.43 coins picked up, 0.25 half hearts of red health, 0.08 of soul. 28% of rooms had something else: a chest, card, pill, trinket or sack. Much alike on stages 1 to 6. An item in 1 of 200.
- **Costs**, half hearts lost per room on stages 1 to 6: 0.26, 0.18, 0.40, 0.36, 0.49, 0.37. Nothing at all in about three of four. Not less with few hearts: 0.40 with 1 or 2 half hearts left, and 8 of those 50 rooms killed him; with 3 to 5, 2 of 358.
- **The "item per 11 extra rooms" comes from special rooms**, which are errands with a price of their own. Rooms he entered after knowing boss, treasure room and shop: 174 of 423 were ordinary ones, with one item among them.
- **Weighed against the fixed rule** (`explore_from = 6`), four of those sessions replayed, at every moment with all three known and an ordinary room left (194): both go on 122, both stop 27, only the weighing goes on 45, only the fixed rule 0. The logged run itself doesn't change in a replay, so this says what he would choose, not how it would end.

## Holding fire long enough to charge an item (12-26, C11)

First 20,000 decisions each of two endless runs of 12-25 (v25 and v27, hard), fighter's steps (`combat`, `approach`) only: 20 minutes of fight.

- He shoots on 72% (v25) and 79% (v27) of them, but in short holds: 80 to 105 a minute end before 70 updates, the charge of Maw of the Void. Mostly pauses of a single decision.
- Holds of 70 updates or more, per minute of fight, if pauses up to this many decisions are bridged: 0: 2.0 / 3.1; 1: 5.2 / 6.3; 2: 6.5 / 7.6; 4: 8.0 / 8.0; 8: 7.1 / 8.0. So a rule that only lets go has little to let go of; `agent/release.py` also holds fire through pauses of up to 4.
- **He rarely has such an item.** In the 6 endless runs with the strategy layer of 12-25 (213,000 decisions logged so far), he never held Maw of the Void, Montezuma's Revenge or Lil Brimstone.
- A pause of one decision does lose the charge (next section).

## What items that charge do (12-27, C11, H18, T11)

`tools/charge_spike.py` in game 3, mod 0.4.3: Isaac's starting stats, one item at a time, empty room. A first look at 8 items, then `--fine` at 6. Times are updates (30/s), distances units.

| Item | Full after | When he lets go | Charges again |
|---|---|---|---|
| Maw of the Void 399 | 76 (75: nothing) | Ring around him, radius 80, for 58; follows him | At once |
| Montezuma's Revenge 680 | 76 (75: nothing) | Beam for 36, 136 long from 14 in front of him, size 16 | At once |
| Lil Brimstone 275 | 34 (32: nothing) | Beam from the familiar the way he shot, to the wall, size 8, for 14 | After 22 |
| Lil Abaddon 679 | 34 (32: nothing) | Ring around the familiar, radius 80, for 28 | After 22 |
| Lil Gurdy 384 | No need | Dashes the way he shot after any hold, 10 included, and bounces. Speed 19 after 60, 26 after 120; dash 20 after 10, 80 after 60, about 110 after 120 | After the dash |
| Brimstone 118 (MaxFireDelay 32) | 34 (32: nothing) | Beam the way he shot, size 16, for 14 | At once |
| Monstro's Lung 229 (MaxFireDelay 46.3) | 50 (48: nothing) | 14 tears | At once |
| Mom's Knife 114 | 45 (30: 70%) | Flies 168 far at full charge, 45 at a quarter | Not looked at |

- **Letting go sets off all of them** (H18), and one decision without fire is enough. A one-decision pause at 60 lost Maw's and Montezuma's charge.
- **Turning keeps the charge.** The attack goes the way he shot last.
- **Except Montezuma's Revenge:** its beam goes opposite to the way he last *moved*, whatever he shoots. Shooting N, S, E or W while standing changed nothing; walking a few steps did each time.
- **Shooting again cuts Brimstone's beam short**, from 14 updates to about the length of the pause. The rings, Montezuma's and Lil Brimstone's beam go on.
- **Familiars trail:** 40 to 55 behind him after 10 updates of walking.
- Not measured: damage (no enemies), other fire rates, and whether the rings hurt all the way inside.

## The Frail's beams and the beam reflex (T19, 2026-12-26)

Five logged fights of 12-24, 20 beams, 27 hits. The logged fighter was replayed closed loop, with a turn rate fitted to the same beams: without the reflex it gives the logged totals (19 of 20 beams touch him, 27 hits), though not every hit's timing. With `--beams`: 18 beams, 24 hits. Five fights are too few to call that a difference.

- **Short beams, in pairs** (12 beams, 11 hits): state 10, on for about 28 updates, no turning, the second one 50 updates after the first. The charge shows 48 or more updates ahead. Every hit landed as the beam appeared.
- **Long beams** (8 beams, 16 hits): state 8, charge 28 updates ahead (animation from 40), on for about 75 updates, turning towards him. Hits repeat about every 31 updates.
- **Why the reflex doesn't help:** `pin/2` is not among its charge triggers (`BEAM_EMITTERS`, `CHARGE` in `agent/beams.py`), so it only reacts once the beam is there, and it takes a turning beam for a line that stays put.
- **Smallest missing piece:** a charge trigger for The Frail with the line aimed at him, not along an axis. The aim looked settled about 28 updates ahead (long) and 16 (short). The repeat hits also need the turn to be foreseen. Untested.

## It Lives' beams, and how Eyes aim (T19, T22, 2026-12-30)

From the three endless runs of 12-25 (v25, v27, v28; 225 runs): every room with It Lives (78) or The Frail (62.2), and for v28 also every room with an Eye (60). Observations are 2 updates apart; beams were followed by place and angle. A beam that hit at once is often missing from the observation nearest to the hit, so the source of a hit is taken from the damage event.

- **It Lives has two kinds of beam,** 184 laser hits, almost all a full heart:
  - **Its Eyes (60.0): 144 hits,** 479 beams, thin (variant 2, Size 5), on for only 2 to 4 updates, charge 10 to 12, along no axis.
  - **A cross of four thick beams from 78.10: 40 hits,** 43 crosses, from the middle of the room, starting on the diagonals. It stands still for about 10 updates, speeds up, then spins at a steady 2 degrees per update, either way, never changing direction. It lasts about 110 updates (54 to 180), 1.5 to 1.8 degrees per update averaged over all of them.
- **An Eye fixes its aim when the charge starts.** The beam's line passes a median 0.4 units from where he stood 10 updates before, against 11 from where he stands as it fires. So stepping aside during the charge works: in It Lives fights he had moved a median 6.7 units sideways in the 12 updates before when hit, 18.9 when missed.
- **Eyes elsewhere do the same** (v28, 125 beams, 58 laser hits): 0.4 units at 10 updates; 6.0 units when hit, 36.8 when missed.
- **The Frail's beams** (34 beams, 44 hits) are as in the section before: 35% turn, nearly always towards him, at up to about 0.8 degrees per update.
- **Vis Versa (836) was in none of the 225 runs.** Bent beams (T12) matter for the room suites, not for full runs.
- **What the sim lacked, up to v1.19** (added in v1.20 and v1.21, `docs/sim-history.md`): `_spawn_laser` aims at the player at the moment of firing, so an aimed beam (30% of them, `laser_cardinal_prob`) can't be dodged and teaches nothing. No sim beam turns. The policy isn't told an Eye's line either: it sees `attacking` and `state_time`, but `beam_pending` covers only beams along an axis.

## Bosses that patrol a wall (T20, 2026-12-30)

The Haunt (260.0, Size 26) in the same three endless runs, 27 fights in which it spent a fifth of its steps or more at the top.

- **It flies along the top wall and touches it:** y 168 to 171, 26 to 30 units from the wall's face (the wall row is centered at y = 120, its face is at 140), for 45 to 94% of its steps, the more the longer the fight.
- **From corner to corner:** x 86 to 554, 26 units from either side wall, turning back every 60 to 70 updates in long fights. Median speed in the strip 1 to 7 units per update, quartiles up to 11, single stretches 10 to 15.
- **It attacks on the way** (states 8 and 9).
- **Who stands in the strip is run over:** most of its contact hits came with him at y 150 to 215.

## Where the health goes in full runs, by source (r1 and r2, 2026-12-31)

All 75 runs of r1's release check and the first 37 of r2's, both with v28: 2,902 hits, 4,020 half hearts. 58% in normal rooms, 24% in boss rooms, the rest elsewhere. The tasks from it: C42-C49, S37-S40, T23, T24.

| Source | Half hearts | Hits | Notes |
|---|---|---|---|
| Eyes' beams (60.0) | 297 | 152 | the largest; T22 |
| Beams from the sky (effect 19) | 145 | 75 | Isaac's fight and Holy Eyes; seen 18 to 20 updates ahead; T23 |
| Needle | 108 | 96 | dash |
| Chubber's worm (39.22, thrown by 39.2) | 107 | 54 | speed about 14, hits a median 6 updates after it appears; T24 |
| Boom Fly | 99 | 97 | explodes on death, mostly by his own shot; C46 |
| Bony's shots | 79 | | |
| Baby's shots | 72 | | |
| Red creep | 54 | | |
| Squirt | 48 | | dash, speed about 16 |

- **Per room seen**, the dearest are Eyes (1.93 half hearts), Wall Huggers (1.5) and Chubbers (1.43).
- **Explosions** (295 hits, 401 half hearts): about half of the hits are enemies that explode on death, killed by him from inside the blast. The rest: troll bombs, his own bombs, exploding shots, TNT and his own items.
- **Bishop (805):** the enemies it shields are reported with `vuln` true and `invinc` false. The white champion (color 6) is reported correctly. While one lives, 19 of about 3,360 tears that landed on other enemies took health (132 sessions, 2027-01-02; the few were Holy Leeches, Fat Sacks, Wizoobs, Candlers and a Maw). A Bishop itself is always hurtable, also beside a second one. The bot marks the others as invulnerable (C47).
- **Slots:** a blast moves the wreck to another tile, and its `coll` stays 4, so the raw data so far can't tell a wreck from a working machine.
- **3 Dollar Bill** changes the held list every few seconds: it lends him other items' effects, blocklisted ones too.
- **How sure:** one fighter on two releases, r2's runs incomplete. Sources come from the logged entity; "likeliest secret wall was right" was matched approximately.

## Which errands are worth doing at once (34 endless sessions, 3,295 floors, 2027-01-02)

- **Secret room guesses** (a cell touching 3 or more rooms, seen from a room next to it, 2 bombs or more): right 57% at the end of a floor (2,050 of 3,571), 43% while exploring (1,698 of 3,926).
- **What makes an early one good:** the boss room known and no second such cell: 79% (217 of 274). Only one of the two: 54% and 42%. Neither: 31%. The number of rooms seen says little.
- **Vaults** with 2 keys left after paying, one room away: 21 of 218 never entered. Libraries: 3 of 107.

## Telling a wrecked machine from a working one, and the L rooms' missing corner (r1 and r2, 2027-01-01)

From all machines and L-shaped rooms in the logs of r1's release check and the first part of r2's.

- **Slot (1), blood donation (2) and fortune (3) machines slide when a blast reaches them**, about 17 units in the first step and mostly 47 to 60 or more in all. 110 of the 111 with a bomb going off within 80 units moved 12 or more; the other one didn't move at all. From 120 units on none of these did.
- **Bumping into a working one** moves it 9.3 units at most, and it goes back.
- **Check:** plays on machines that had slid never took a coin or heart (53 of 53).
- **Beggars** (4, 13, 18) are gone after a blast. Restock machines (10) mostly stay where they are. Neither is covered by the rule.
- **L shapes** (9 to 12): the grid is 28 x 16 as for a 2x2 room. The missing corner is 13 x 7 tiles of type 0 without collision, behind walls, in all 665 rooms; `VOID` in `agent/world.py`. The narrow shapes have such tiles outside their walls too, but no door leads to them from inside.

## Is there healing left to get before a boss? (S42, 2027-01-01)

His knowledge of the floor rebuilt at all 1,406 first entries to a boss room in the logs of r1, r2 and v29 (v28 and v29, trials included). Logs, not an experiment. Health in half hearts of every kind.

| Entered with | Entries | Died there |
|---|---|---|
| 1-3 | 93 | 28 (30%) |
| 4-5 | 245 | 21 (9%) |
| 6 | 206 | 9 (4%) |
| 7 or more | 862 | 11 (1%) |

**What was left at the 338 entries with 5 or fewer**, only healing he knew of and could use:

| Source | Entries | Half hearts |
|---|---|---|
| Red heart in reach | 19 | 20 (nearly all one half missing) |
| Heart he could bomb his way to | 10 | 11 |
| Heart for sale he could pay | 3 | 5 |
| Healing card on the floor | 2 | 4 |
| Soul heart in reach | 1 | 2 |
| Shop not seen yet, with 3 coins or more | 12 | about 14 if he buys a heart where there is one (58% of shops) |

- Together about 56, or 0.17 per entry. At most 6 of the 49 deaths had any of it. Chests are not in it: 27 could be bombed to and 27 were in reach, contents unknown.
- Another 68 half hearts lay where his bombs open no way (`loot._bomb_way`).
- **Coins at these entries:** median 4, a quarter had 17 or more. 70 of the 83 unseen shops in reach came with fewer than 3 coins.
- **Red hearts full** at 144 of the 338: only soul hearts or containers would have helped. Having sold containers to the devil before is no more common there (51%) than at entries with 6 or more (52%).
- **Exploring on doesn't heal:** normal rooms entered with 5 or fewer change his health by 0 to -0.2 on average, hearts picked up included, and with 1-3 he dies in 4 to 5% of them on stages 1 to 6, 16% from stage 7 on. Items from those rooms are not counted.
- **Where it went on those floors:** he arrived with about 6, lost 3.2 in normal fights and 0.74 to hits in rooms already cleared (crossings of spikes for something included, curse doors and sacrifices not).

## Hits in cleared rooms, and how what stays there moves (2026-12-30 to 2027-01-02)

From the logs of 22 sessions since 12-30: 1,066 hits outside the fighter's hands, 1,360 half hearts (paid plays at machines and beggars included). Spikes 155 hits (301 half hearts), Slides 149 (156), Wall Huggers 73 (77), shots 65 (77), spiked rocks 60 (81), super troll bombs 29 (57); the rest are many small causes.

**How things move**

- **Him:** the old step (`physics.predict`) moves by the new velocity only. By the mean of the old and the new one (`physics.glide`) the place he stops at is off by 0.5 units instead of 1.7 at speed 1; turning round, 1.6 instead of 5.0 at speed 1.5 and 3.1 instead of 7.2 at 2.0. `predict` stays as it is for the scripted fighter.
- **Wall Huggers (218) always keep their wall on their right-hand side** (about 1,750 logged turns, hardly an exception). Speed: v -> 0.64 v + 2.7 per update, so 7.5 on the straight; in a corner they coast for an update or two. Predicted that way, half the tracks are within 2.1 units 48 updates ahead (89% within 16 units). The old guess of the side: 54% within 16 units at 24 updates.
- **Slides (44, variant 1):** State 4 waiting or going back (7 per update), State 8 dashing along their row or column, v -> 0.8 v + 2.72 (800 dashes). They go for where he will be about 6 updates on, if that is within about 30 units of their line and up to about 170 away, at about 10% per decision. Never when he moves away from the line (0 of about 2,900). 131 of the 149 hits were dashes, most begun 4 or more updates before.
- **Super troll bombs (4):** 3.2 units per update until age 22, then 5.0 (not 4.5 throughout), and they stop against him at about 25 units.
- **Spiked rocks hurt him while he flies**, too (16 of 60 hits). On/off spikes don't.

**Why he was hit, and what it is now** (offline: he is moved by the fitted physics, the rest replays or follows the rules above; nothing of it has been seen in the game)

| Cause | Test | Before | After |
|---|---|---|---|
| Spiked rocks: slid into them | logged hits x 3 | 94 | 2 |
| On/off spikes: nothing kept him off while they were up | logged hits x 3 | 20 | 11 |
| Super troll bombs: ran into a corner | 400 chases, fuse 45 to 70 | 23 | 2 |
| Slides: dash taken for slow | 1,494 walks in 83 logged rooms | 272 | 102 |
| Wall Huggers: wrong side, and no way out of a lane | 2,017 walks in 77 logged rooms | 507 | 76 |

- **Plain spikes:** most crossings are for something worth it, so the count hardly changes (324 to 306). Two causes are gone: a fire or other threat near the spikes held him back until his immunity was used up (11 hits on the way back), and deals behind spikes were judged as if they were free (25 hits; of the logged crossings 3 are refused now).
- **Price:** with Wall Huggers about, a walk takes 36 steps instead of 29 (half a second more), and 24 instead of 17 of 2,017 took longer than 30 s. With Slides the same time. The dodger takes 6 ms in the median there, 22 at most.
- The tracks used to judge the Wall Hugger walks are the same rule he plans with, so 76 is the best case.

## Enemies that explode when they die (C46, 2026-12-30 to 2027-01-02)

727 logged deaths of the types in `EXPLODING_ENEMIES` and black champions in fights, with v28 and v29 (1,378 in all there; half of the ones that don't overlap).

| Distance at its death | Boom Fly (25.0): deaths | hit | Black champion: deaths | hit |
|---|---|---|---|---|
| under 60 | 21 | 57% | 44 | 80% |
| 60-75 | 21 | 86% | 22 | 32% |
| 75-90 | 38 | 32% | 13 | 0% |
| 90-105 | 53 | 4% | 14 | 14% |
| more | 169 | 1% | 47 | 0% |

- So a blast reaches about 85 units between centers. He mostly stands 65 to 80 away and fires the last shot from there.
- **`agent/standoff.py` (`--standoff`, opt-in):** when one more shot would kill it and he is within 88 units, he holds fire and takes the quickest way out; the same when a shot in the air is about to kill it. Not if there is no way out, and for 2 s at most.
- **Test:** v28 itself plays 485 of these windows twice; he, his shots and the health of these enemies are simulated, the rest replays; they follow the log until they died there and go straight on afterwards. Without the script 24% of the kills blast him, close to the log. Blast hits **200 -> 53**, touches 32 -> 27, shots 14 -> 14. Price: 11% more steps in these windows and 788 instead of 849 killed by their end. Time: 5 ms at most. Chasers (Leeches) really come after him, which the test doesn't show.
