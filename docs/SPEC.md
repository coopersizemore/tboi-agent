# Isaac Agent — Technical Specification

An autonomous agent that plays **The Binding of Isaac: Repentance+** through a Lua mod. Combat is handled by a learned policy trained in a massively parallel JAX simulator, bootstrapped from human demonstrations, and evaluated in the real game.

> **Conventions in this doc**
> - **[VERIFY]** marks a claim about the game, Lua API or REPENTOGON that has not been confirmed in code yet. Check it against the docs (links in §4 and §5) before you build on it, then remove the tag or correct the claim.
> - **[DEFAULT]** marks a design choice made with no strong evidence behind it. Change it freely and update this doc.
> - This doc is the source of truth for architecture and interfaces. If the implementation has to diverge, update this doc in the same change.

---

## Section index

**Read this, then only the sections your topic needs.** To open one, search for its heading (`^#+ 14.4`, `^### M5`) and read from that line to the next heading. When you add or move a section, update this table.

| § | What it holds | Read it when |
|---|---|---|
| 1 | Goals, success metric, non-goals | Judging whether something is in scope |
| 2 | Diagram, the three tiers and who decides what, hardware | New to the project, or moving a job between tiers |
| 3 | Version pinning, `--luadebug` rules, save backups | Setting up or updating the game |
| 4 | REPENTOGON: install, version and Lua differences, vanilla-first policy | Using anything beyond the vanilla API |
| 5 | Lua mod: 5.1 modes, 5.2 callbacks, 5.3 raw fields, 5.4 lockstep, 5.5 console commands, 5.6 damage tags | Editing `mod/` |
| 6 | Bridge protocol: transport and message types | Editing `bridge/server.py`, or adding a message |
| 7 | Schema: 7.1 observation, 7.2 action heads, 7.3 active items | Changing the encoder, the schema or `sim/obs.py` |
| 8 | Weapon classes and the item blocklist | Charge weapons, or items that break the fighter |
| 9 | Room controller: modes, A*, handoff, approach, dodging without the fighter | Editing `agent/room_controller.py`, navigation or dodging |
| 10 | Strategy: approach, errands, the `Chooser` interface | Any strategic decision or new chooser |
| 10.1 | Items: run state, item database, value table; 10.1.4 chests, shops, deals and the price of health | Item values, buying, trades of health |
| 11 | Simulator design: state, archetypes, emitters, physics, randomization, calibration | Editing `sim/` (what each version added: § 16 M4 and M5) |
| 12 | Network, BC, PPO, DAgger, run outputs | Editing `train/` or the policy network |
| 13 | Intentional and unintentional damage, reward terms | Damage tagging or rewards |
| 14 | Suites, metrics, baselines; 14.4 the eval queue, its protocols and decision rules | Planning or judging an eval, editing the queue |
| 15 | Repository layout, code conventions | Finding where something lives or belongs |
| 16 | Milestones M0-M7: exit criteria, decisions, results | See below |
| 17, 18 | Risks, open questions | Planning ahead |

**§ 16 is about half of this file, mostly history.** M0-M3: spikes, bridge, scripted baseline, BC. M4: the first sim versions and PPO. M6: charge weapons and active items. M7: the planner. **M5 alone is a third of the file:** don't read it through, search it for what you need:
- A sim version (`Sim v1.4` to `Sim v1.21`): what it added, why, its settings, and how to switch it off again.
- A policy (`ppo-v22`, `ppo-seq1`): how it was trained, and its sim and real-game results.
- The improve and evaluate loop: `The loop (proposed`. Why fine-tuning cycles stopped: `plateauing`. Shield prototype: `Dodge shield`.

---

## 1. Goals and non-goals

### Goals
- **Primary success metric:** clear floors while minimizing **unintentional** damage taken (definition in §13).
- Use a **three-tier control architecture** (high-level strategy, a mid-level scripted room controller, a low-level learned combat policy).
- Use **one shared observation/action schema** across the real game, the recorded demos and the simulator, so a policy never knows which one it is running in.
- Make the simulator **massively parallel** (thousands of environments on one GPU) so RL is practical.
- Make evaluation in the real game **reproducible** (fixed seeds, fixed room suites).

### Non-goals (for now)
- Pixel or vision input. All state comes from the Lua API.
- A faithful re-implementation of Isaac in the sim. The sim teaches **generic dodging and fighting**, not specific enemies.
- Greed mode, co-op, online, challenges, and characters other than **Isaac**.
- Bombs, cards, pills and active items in the **learned** policy (bombs are used by the scripted mid level; active items are a planned extension, §7.3).
- Run-breaking weapon items (blocklist in §8).

---

## 2. Architecture

```
┌─────────────────────────── Windows (native) ───────────────────────────┐
│                                                                        │
│  Isaac (Repentance+)                     Python: bridge/ + agent/      │
│  ┌───────────────────────┐   TCP/JSONL   ┌──────────────────────────┐  │
│  │ Lua mod  (mod/)       │◄─────────────►│ Bridge server            │  │
│  │  - state extraction   │  localhost    │  - schema encode/decode  │  │
│  │  - input injection    │               │  - lockstep loop         │  │
│  │  - commands / resets  │               │  - demo logger           │  │
│  │  - damage tagging     │               └────────────┬─────────────┘  │
│  └───────────────────────┘                            │                │
│                                         ┌─────────────▼─────────────┐  │
│                                         │ Controller stack          │  │
│                                         │  High:  strategy (scoring │  │
│                                         │         planner + tables) │  │
│                                         │  Mid:   room controller   │  │
│                                         │         (scripted, A*)    │  │
│                                         │  Low:   combat policy     │  │
│                                         │         (NumPy inference) │  │
│                                         └───────────────────────────┘  │
└────────────────────────────────────────────────────────────────────────┘
               ▲ exported weights (.npz)        │ demo logs, eval results
               │                                ▼
┌──────────────────── WSL2 (laptop) / L40S VMs (Linux) ──────────────────┐
│  sim/   JAX vectorized simulator (thousands of parallel environments)  │
│  train/ behavior cloning, PPO (PureJaxRL-style), calibration           │
└────────────────────────────────────────────────────────────────────────┘
```

### 2.1 Tier responsibilities

| Tier | Implementation | Owns | Does not own |
|---|---|---|---|
| **High** | Scripted rules now, then a scoring planner over knowledge tables written offline (§10) | Which room to go to next, item pickup decisions, deals, shops, intentional damage (curse doors and similar), blocklist enforcement, D6 rerolls | Anything frame-by-frame |
| **Mid** | Scripted room controller (§9) | Room classification into modes, navigation (A*), puzzles (pressure plates), clearing blockages (shooting poop and fire, scripted bombs), post-clear pickup cleanup, handoff to and from the low level | Fighting |
| **Low** | Learned policy (§12) | Movement and shooting while enemies are active | Leaving the room, items, bombs |

### 2.2 Hardware and placement

| Machine | Role |
|---|---|
| Windows laptop (i9-11950H, 32 GB RAM, RTX 3080 Laptop 16 GB) | Runs the game, mod, bridge and controller stack natively. Inference is NumPy on the CPU. |
| WSL2 on the same laptop | JAX GPU training and sim development. JAX's CUDA support targets Linux, so it runs in WSL2, not on native Windows. |
| University L40S VMs (Linux) | Hyperparameter sweeps and long training runs. |

**Rule:** nothing on the Windows side imports JAX. The trained policy is exported to `.npz`, and `agent/policy_numpy.py` runs the forward pass in plain NumPy. That avoids JAX-on-Windows issues and cross-boundary networking during play. Training code is config-driven and writes checkpoints to disk, so a run moves between the laptop and the VMs by copying a command.

---

## 3. Game setup

- **Version pinning.** Record the exact game version (and REPENTOGON version, if used) in `eval/` results. A game update can change behavior and invalidate comparisons.
- **`--luadebug` launch option.** Required for the socket library. It disables the Lua sandbox, so a malicious mod could run arbitrary code. Rules:
  - When `--luadebug` is on, enable **only** this project's mod (and REPENTOGON, if used). Disable all Workshop mods.
  - Remove the launch option when you're not working on the project.
- **Back up the save folder** before installing REPENTOGON or running automated sessions. (REPENTOGON pins an older game build whose saves differ from the latest; see §4.)
- **Window focus.** The game **pauses when its window loses focus** (spike 4). This is the `PauseOnFocusLost=1` setting in `Documents/My Games/Binding of Isaac Repentance+/options.ini`. Set it to `0` (with the game closed) for automated sessions. [VERIFY] that turning it off keeps updates and injected input running unfocused.

---

## 4. REPENTOGON — what Claude Code needs to know

### 4.1 What it is
REPENTOGON is a community **script extender** ("EXE mod") for Repentance+. It injects DLLs into the game (built on LibZHL, the framework Antibirth uses) and adds a lot of Lua API, bug fixes and performance improvements. It is **not** a normal Workshop mod and does not install like one.

- Source: https://github.com/TeamREPENTOGON/REPENTOGON (GPL-2.0)
- Lua API docs: https://repentogon.com/docs.html
- Install guide: https://repentogon.com/install.html

### 4.2 Installation (Windows)
1. Download `REPENTOGONLauncher.zip` from the launcher's GitHub releases. Extract it somewhere that is **not** Desktop, Documents or a OneDrive-synced folder (for example `C:/REPENTOGONLauncher/`).
2. Run `REPENTOGONLauncher.exe`. Point it at `isaac-ng.exe` if it isn't found automatically.
3. Optional: set the Steam launch options to `"<PATH>\REPENTOGONLauncher.exe" --isaac=%command%` so Steam launches through it.
- The launcher checks for updates on startup, can repair or reinstall, opens the game logs, and **includes its own mod manager that replaces the game's mod handling**.

### 4.3 Facts that affect this project
| Fact | Impact |
|---|---|
| **Pinned game version.** REPENTOGON targets Repentance+ **v1.9.7.12.J273**, which may lag the latest Steam patch. | Newer official changes may be missing. Pin and record versions for eval. |
| **Saves differ between versions.** Loading a REPENTOGON save on the latest release can wipe achievements. | Back up saves first (§3). |
| **Lua 5.4.** REPENTOGON ships `Lua5.4.dll`; vanilla uses **Lua 5.3** (the install ships `Lua5.3.3r.dll`, and IsaacDocs links the 5.3 manual; the mod reports `_VERSION` in `hello` to confirm at runtime). | Mod code must stay in the **common subset** of both versions. Avoid 5.4-only syntax such as `<const>` and `<close>`. |
| **Detection.** REPENTOGON defines a global `REPENTOGON`, like vanilla's `REPENTANCE`. | `if REPENTOGON then ... end` selects code paths at runtime. |
| **Faster entity queries.** `Isaac.GetRoomEntities`, `Isaac.FindByType` and `Isaac.FindInRadius` were rewritten (roughly 2× faster, same behavior), and Lua 5.4's generational GC reduces stutter. | Useful for per-frame state extraction, but not required. |
| **Extra API.** For example, weapon and charge introspection: REPENTOGON documents `EntityPlayer:GetWeapon(slot)` (slot 0–4, may return nil) and `Weapon:GetCharge()`, `GetMaxCharge()`, `GetWeaponType()`. The charge methods have no description, so [VERIFY] in-game which slot holds the main weapon and what range the charge uses. | Charge level for Brimstone, Mom's Knife and similar items (§8) may be much easier to get under REPENTOGON. |
| **Can break on game updates**, and fixes may take time. | Never make REPENTOGON a hard dependency. |
| **Disable switch.** The launch options `-repentogonoff`, `-repentogoff` or `-repentogone` disable it. [VERIFY] still valid with the current launcher (not mentioned in the REPENTOGON Lua docs). | Easy A/B testing of vanilla vs. REPENTOGON paths. |
| **`--luadebug` compatibility is UNVERIFIED** (vanilla + `--luadebug` works: M0 spike 1). Older user reports said REPENTOGON crashed when `--luadebug` was set. Neither the install page nor the FAQ mentions it. | M0 spike 5. The socket bridge requires `--luadebug`. Vanilla is the baseline, so this does not block anything else. |
| **Socket library under Lua 5.4.** [VERIFY] whether the game's bundled `socket.lua` loads and works under REPENTOGON's Lua 5.4. | Part of the M0 spike. |
| Linux/Proton works (not needed here). | Only relevant if the game ever runs on Linux. |

### 4.4 Policy
- **The vanilla API is the baseline.** Everything the agent needs must work on vanilla Repentance+ with `--luadebug`.
- All REPENTOGON-specific code lives in `mod/adapters/repentogon.lua` behind `if REPENTOGON then`, with a vanilla fallback in `mod/adapters/vanilla.lua`. Both expose the **same adapter interface** (for example `adapter.get_charge(player)`, `adapter.get_entities()`).
- The bridge `hello` message reports `repentogon = true/false` plus versions, and eval results record it.

---

## 5. Lua mod (`mod/`)

Vanilla API reference: https://wofsauge.github.io/IsaacDocs/rep/ (REPENTOGON: https://repentogon.com/docs.html).

### 5.1 Modes
| Mode | Behavior |
|---|---|
| `record` | The human plays. Each decision step, the mod sends the observation **and the human's current inputs**, and does not block. Used for demos. |
| `control` | The agent plays. Lockstep: send the observation, block until an action arrives, apply it. |
| `takeover` | DAgger. The agent plays, but while the human presses movement or shoot keys their inputs override it and the step is logged as a correction. |

The bridge sets the mode. **As built (M5 prep, 2026-12-19):** takeover is a bridge-side option of `control` mode, not a third mod mode: the mod already reports the human's keys (`obs.human`) in control mode (it reads them past its own input override; 46 nonzero control-mode samples in old agent sessions confirm it). Armed with `--takeover` or `takeover on|off` in the terminal, any move/shoot key gives the human that step and the next `TAKEOVER_HOLD` = 8 key-free steps (~0.5 s, so standing still on purpose is possible); then the agent resumes. No held "takeover key": holding an extra key while playing with WASD + arrows is awkward. No mod change.

### 5.2 Callbacks
Names and signatures confirmed against the game's `resources/scripts/enums.lua` and IsaacDocs (details in `docs/spikes.md`).
- `MC_POST_UPDATE` (game logic, 30 updates/s; not called while paused): runs the decision loop every `DECISION_INTERVAL` updates ([DEFAULT] 2).
- `MC_INPUT_ACTION (entity, InputHook, ButtonAction)`: input override. In `control` mode, return the agent's action for movement and shooting `ButtonAction`s 0–7 (`ACTION_LEFT/RIGHT/UP/DOWN`, `ACTION_SHOOTLEFT/RIGHT/UP/DOWN`): a boolean for `IS_ACTION_PRESSED` / `IS_ACTION_TRIGGERED`, a float in [0,1] for `GET_ACTION_VALUE`. In `control` mode also return "not pressed" for the player's `ACTION_BOMB`, `ACTION_ITEM`, `ACTION_PILLCARD` and `ACTION_DROP`, so the human can't fire them by accident (spike 2 found the spacebar still used the active item). Since mod 0.4.0 the agent can press the first three itself: `act.press` lists any of `bomb`, `item`, `pillcard`, held for that decision step and "triggered" for its first update only. [VERIFY] in the game. Return `nil` for everything else so menus and pause still work. It fires on every input poll (~1,470 calls/s), so it must only return a cached action. `entity` can be nil. Overrides do **not** affect mod code that reads `Input.*`, so `takeover` mode can read the human's keys while the agent's action is injected.
- `MC_ENTITY_TAKE_DMG (entity, amount, flags, source: EntityRef, countdownFrames)` filtered to `ENTITY_PLAYER`: called **before** damage is applied; for players `amount` is in half-hearts. Always return `nil`: any other value cancels the damage or skips later callbacks. [VERIFY] whether it fires for hits that Holy Mantle or invincibility frames then block (§13).
- `MC_POST_NEW_ROOM`, `MC_POST_NEW_LEVEL` (fires after the new room's callback), `MC_POST_GAME_STARTED (continued)`, `MC_POST_GAME_END (gameover)`: lifecycle events.
- Human input capture for `record` mode: `Input.IsActionPressed(action, controllerIndex)`. The keyboard's index changed across Repentance+ patches (0 before 1.9.7.19, −2 in 1.9.7.19, both −2 and 0 since 1.9.7.20; `player.ControllerIndex` may read 4294967294 for keyboard; −1 checks all controllers). Spike 2: on this install `ControllerIndex` reads 4294967294 for the keyboard, and indexes `ControllerIndex`, 0 and −1 all returned the same keyboard state. **Use `player.ControllerIndex`.**

### 5.3 State extraction
Each decision step, build the raw observation (§7.1) from the vanilla API: player properties and stats, `Isaac.GetRoomEntities()` (filtering enemies with `IsActiveEnemy`/`IsVulnerableEnemy`, enemy projectiles, lasers, creep), room grid entities, room shape, clear and ambush state (`Room:IsClear`, `Room:IsAmbushActive`, `Room:GetAliveEnemiesCount`), doors, active item and charge. Fireplaces are **entities** (`EntityType.ENTITY_FIREPLACE = 33`), not grid entities (`GRID_FIREPLACE` is marked unused in `enums.lua`), so extraction must add them to the tile grid itself.

**Raw fields added in mod 0.2 (2026-12-16), before collecting BC demos** (raw data can be re-encoded later; data never extracted can't):
- NPCs: `state`/`state_frame` (`NpcState`), sprite `anim`/`anim_frame` (attack telegraphs), `off_y` (`PositionOffset.Y`: leapers, jumping bosses), `champion` (`GetChampionColorIdx`, -1 = none), `eflags` (`GetEntityFlags`: charmed, friendly, feared, frozen), `proj_cd` (`ProjectileCooldown`), `segment` (has a `Parent`: Larry Jr. and similar), `age`.
- Projectiles: `flags` (`ProjectileFlags`, a plain 64-bit int: explode, homing, acid, ...), `homing`, `curving`, `dmg`, `spawner`.
- `effects`: hazard/telegraph `EntityEffect`s (shockwaves, crackwaves, Mom's foot and hand, landing `TARGET`s, fire jets/waves, enemy brimstone swirls, rockets, bomb explosions); player-spawned ones are skipped except explosions.
- `slots` (`ENTITY_SLOT`: machines, beggars): solid, and blood donation machines cost health. Seen in the bot's first floor run.
- Player: `spectral`/`piercing`/`homing` (`TearFlags` is a `BitSet128`: tested with `&` against `TEAR_NORMAL`), `luck`, `player_type`, `n_items`, `can_shoot`, `holding`.
- Pickups: `options` (`OptionsPickupIndex`: taking one removes the others), `wait`, `shop`.
- Room: `variant`/`subtype` (layout id, usable with `goto`), `curses`, `bosses_alive`, `difficulty`.

Why (from the 37 hits in the M1 demos plus the bot's first floor run): every projectile and contact hit had its source visible, but an exploding projectile (no flag info), a Boom Fly's death explosion (needs identity), leaping enemies (no airborne/attack state) and a blood donation machine (not extracted) were not explained by the observation. Devil-deal payments arrive as `SPIKES | NO_PENALTIES` in a devil room and are classified intentional.

**Added in mod 0.4.0 (raw only, schema unchanged):** player `golden_key`, `golden_bomb` (S16), `can_red`, `can_soul` (can he pick such hearts up), `pill_effect` (only once the pill is identified); pickup `pill_effect` (likewise); pedestal `touched` and `blind` (it shows "?": found by comparing its sprite with the question mark's, since vanilla has no call for it); room `grid_idx` (the cell of the floor map).

The M3 schema review (v5, 2026-12-17) decided which of them enter the policy input; see §7.1. The rest stay raw-only.

**Keep the Lua side thin:** extract raw values, put them in a table and JSON-encode them. All normalization, slot assignment and windowing happens in Python (`bridge/encode.py`) so that one encoder is shared with the sim and the logs.

### 5.4 Lockstep and timing
- In `control` mode, the mod blocks on `socket:receive` with a timeout ([DEFAULT] 1 s). The game freezes while Python computes, which is intended: it keeps transitions clean.
- On timeout: apply no-op, set `timeout=true` on the next observation, and keep going (don't crash).
- The game's `json` module is always available. `socket` requires `--luadebug`. Load it with `pcall(require, "socket")` and show an on-screen error if that fails.

### 5.5 Commands (Python → mod)
These run via `Isaac.ExecuteCommand(cmd) -> string` (the output text). The mod queues them and runs them in `MC_POST_RENDER`, outside the update callback. Syntax from the IsaacDocs debug-console page:
- Restart: `restart <PlayerType>` (0 = Isaac; values outside 0–40 crash the game) and `seed XXXX XXXX` (uppercase, separate command). `seed` restarts the run immediately with the current character, so "Isaac on seed X" is `restart 0` then `seed X` (spike 6). Many commands return `""` even on success; check game state, not the output text.
- `goto s.<type>.<variant>` for special rooms (e.g. `goto s.boss.1010`), `goto d.<variant>` for normal rooms, `goto x.<type>.<n>` for rooms packed in the floor file.
- `spawn <Type>.<Variant>.<SubType>.<Champion>` (or by name, e.g. `spawn mega maw`). `stage <n>[a|b|c|d]` changes floor (nonexistent floors can crash).
- Items for scenario setup: `giveitem c<id>` (collectible), `t<id>` (trinket), `p<id>` (pill), `k<id>` (card).
- Change mode (`record`, `control`, `takeover`): handled by the mod itself, not the console.
- `MC_EXECUTE_CMD` does **not** fire for built-in commands, and returning a non-nil value from it crashes the game. Don't use it.

### 5.6 Damage tagging
In `MC_ENTITY_TAKE_DMG`, emit an event with the frame, amount, flags, source type/variant, and the **controlling tier at that moment** (`low`, `mid`, `high`, `human`). Python classifies it (§13).

---

## 6. Bridge protocol (`bridge/`)

- **Transport:** TCP on `127.0.0.1:<port>` ([DEFAULT] 8123), one client (the mod). Several games can run at once, one bridge and port each: the mod (0.3.9) reads its port from `ISAAC_AGENT_PORT`, which `scripts/launch_game.ps1` sets (`bridge/games.py`, `docs/several-games.md`). Session and results folders of a non-default port are named `<ts>-p<port>...`. 8124 is taken by the eval queue's lock. Messages are **newline-delimited JSON**. Switch to a binary format only if profiling shows JSON is a bottleneck.
- Every message has `{"v": SCHEMA_VERSION, "t": <type>, "frame": <int>, ...}`.

| Type | Direction | Payload |
|---|---|---|
| `hello` | mod → py | game version, `repentogon` flag and version, mod version, schema version |
| `obs` | mod → py | raw observation (§7.1), `mode`, `timeout` flag, and in `record`/`takeover` mode the human action |
| `act` | py → mod | `{move: 0-8, shoot: 0-4, use_active: 0-1}` (`use_active` is masked off until M6), plus an optional `press` list (`bomb`, `item`, `pillcard`; from `Controller.presses()`, never sent while the human has taken over) |
| `cmd` | py → mod | command name and arguments (§5.5) |
| `event` | mod → py | damage, room entered, room cleared, level entered, death, run end |

- A schema version mismatch on `hello` is a hard error.
- `bridge/logger.py` writes episodes as compressed `.npz` chunks (encoded arrays) plus JSONL sidecars (raw messages and events; strategic decisions, §10) under `data/demos/<date>/`.

---

## 7. Shared observation and action schema (`bridge/schema.py`)

**Single source of truth:** `bridge/schema.py` defines constants, field layout and `SCHEMA_VERSION`. The sim (`sim/`) imports the same constants and produces arrays in exactly the same layout. Golden-file tests (§15) enforce parity.

### 7.1 Observation
Coordinates are in **tile units** (1 tile = 40 world units, measured in spike 6; a 1×1 room's grid is 15×9 including walls), **relative to the player**, with velocities in tiles per update. The game's `Velocity` is per **half** update: an entity moves 2 × `Velocity` world units per game update (M2 measurement from recordings, correlation 0.998), so the encoder scales by 2 (schema v4). **Corrected in schema v6 (2026-12-19):** that holds for the player only. NPCs, projectiles and tears move 1 × `Velocity` per update, so the encoder now scales the player's velocity by `PLAYER_VELOCITY_PER_UPDATE` (2) and every other entity's by `ENTITY_VELOCITY_PER_UPDATE` (1).

| Group | Contents | Shape |
|---|---|---|
| `player` | velocity; hearts (red, soul, black, in halves); invincibility frames; stats (move speed, tears or fire delay, shot speed, range, damage); `can_fly`; `weapon_type` (one-hot: normal or charge); `charge_level` ∈ [0,1]; active item ID (hashed or embedded), active charge ∈ [0,1]; previous action | vector |
| `enemies` | K = 16 slots [DEFAULT], sorted by distance: relative position, velocity, radius, HP fraction, `is_boss`, `is_flying`, `is_invulnerable`, archetype hint (optional), mask | (16, F_e) |
| `projectiles` | M = 32 slots [DEFAULT], sorted by time to closest approach: relative position, velocity, radius, height and fall speed/acceleration (`EntityProjectile.Height`, `FallingSpeed`, `FallingAccel`), mask | (32, F_p) |
| `hazards` | H = 8 slots: creep puddles, active lasers (start point, angle, length, width), mask | (8, F_h) |
| `tiles` | egocentric 15×9 window centered on the player, one-hot channels: out-of-bounds or wall, rock (bomb-only), shootable obstacle (poop, fireplace), pit, spikes, door (open), door (closed), pressure plate (unpressed) | (9, 15, C) |
| `room` | room shape one-hot, `is_clear`, `ambush_active`, time in room (normalized) | vector |

Exact feature lists, slot counts and normalization constants live in `bridge/schema.py` (schema v9). Beyond the table above, it adds:
- player: `tile_dx`, `tile_dy`, the player's position inside its tile in [−0.5, 0.5] (v2). The tile window snaps to whole tiles while the player moves smoothly, so without this the policy can't line up with gaps.
- enemies: `is_intangible` (`EntityCollisionClass` 0: burrowed, submerged, and similar).
- projectiles: `tca` (time to closest approach, normalized by a 30-update horizon) and `dca` (distance at closest approach). Sorting puts projectiles that will pass within 2 tiles first, by `tca`, then the rest by distance.
- hazards: `is_creep`/`is_laser`/`is_bomb`, position, direction (cos, sin), length, radius and `age` (v3). Bombs include troll bombs and the player's own (both hurt the player). Vanilla has no fuse getter, so a bomb carries its age (`Entity.FrameCount`) and an assumed blast radius (`BOMB_BLAST_RADIUS` × `RadiusMultiplier`; [VERIFY] the 75-unit default against explosion damage events).
- `active_item`: the raw item id, as a separate int for an embedding.

**v9 (2026-12-30): beams off the axes, and beams that turn** (tasks T22, T19; appended features only, so policies from v6 on load and act as before; the mod is unchanged and still reports v = 7; BC datasets need rebuilding).
- enemies: `aim_pending`, `aim_dx`, `aim_dy`, `aim_cos`, `aim_sin`: like `beam_*`, for emitters that aim at where the player stands when the charge starts (`AIMED_EMITTERS`: the Eye).
- hazards: `turn`, how fast a beam's direction turned since the last observation, in degrees per update / 2, clipped at ±2. A raw beam has no id, so `bridge/tracks.py` `BeamTracks` matches beams by start, angle and time left. On the logged It Lives fights every spinning beam reads 2.0 degrees per update.

**v8 (2026-12-23): what one observation can't show** (task T6; `bridge/tracks.py` keeps the memory, `sim/env.py` `track` mirrors it).
- player: `explosive_tears` (Ipecac-like tears, or Dr. Fetus and Epic Fetus: they hurt him up close).
- enemies: `state_time` (updates since the attacking, jumping, intangible or invulnerable flags last changed, / 60); `beam_pending`, `beam_dx`, `beam_dy`, `beam_cos`, `beam_sin`: a beam being charged, its nearest point to the player and its direction, for the emitters in `BEAM_EMITTERS`, which fix their line when the charge starts (`docs/spikes.md` "Beams known ahead"). Once it fires it is a hazard row.
- hazards: `creep_hurts` (0 for the kinds that only slow or slide).
- tiles: `spikes_down` and `spikes_flip` (time to the next flip, once one was seen) for retracting spikes. The `spikes` channel still marks them in both states.
- **Appended features no longer cost a retrain.** `FEATURES_ADDED` in `schema.py` lists what each version added to every group, and `policy_net.load` gives an older policy zero weights for them. v13, v22 and v25 play exactly as before under v8 (12,000 logged steps: same action every time). Changed or removed features still refuse to load.
- The raw message is unchanged apart from optional fields (mod 0.3.7: `explosive`, and `pts`, points along bent lasers), so the mod still reports v = 7.

**v7 (2026-12-20): a walking-path hint.** Four player features appended after `homing_tears`: `path_dx`, `path_dy` (the unit direction of the first step on the shortest 8-way walking path to the nearest enemy's tile, no corner cutting, over the tiles a walker can enter), `path_dist` (that path's length in tiles / `PATH_DIST_SCALE` 20, clipped at 1) and `path_none` (1 when no enemy is reachable, with dx = dy = 0 and dist = 1). One implementation, `bridge/pathing.py`, written against `xp`, serves the encoder (NumPy) and the sim (JAX, a fixed `PATH_ITERS` = 64 relaxation sweeps). Why: in the game the policies circle and shoot at random when the nearest enemy is behind rocks or far away, and the 13×7 tile window can't show the way. Only appended player features changed, so v6 policies load on v7 (`schema.PLAYER_FEATURES_ADDED`, `policy_net.upgrade`: zero weights and identity stats for the new inputs, so they act exactly as before) and the bridge accepts mods reporting schema 6 or 7. Datasets on v6 must be rebuilt (`train.dataset` encodes from the raw logs).

**v5 (M3 schema review, 2026-12-17).** These are the mod 0.2/0.3 raw fields that the policy uses. Each one is generic, so the M4 sim can produce it from its building blocks. Measured on about 250k observations from mod 0.3 sessions (`docs/spikes.md`, schema v5 review):
- player: `radius` (hitbox), `fire_cooldown` (`FireDelay`, clipped at 0), `spectral`, `piercing`, `homing_tears`.
- enemies:
  - `attacking`: `NpcState` STOMP or ATTACK..ATTACK5. Shooters are in it at 83% of projectile spawns, against an 8% base rate, and it begins at least 5 decision steps before the shot 82% of the time. In the sim, it maps onto the emitters' telegraph timers.
  - `jumping`: `NpcState` JUMP.
  - `height`: −`PositionOffset.Y`, in tiles, clipped at 4.
  - `is_champion`.
  - `explodes_on_death`: a type table in `schema.py`, Boom Fly for now.
  - Charmed or friendly NPCs (`EntityFlag` CHARM or FRIENDLY) are left out.
- projectiles:
  - `fall_accel`.
  - `homing`: SMART or SMART_PERFECT.
  - `explodes`: EXPLODE or one of the BURST flags.
  - `curved`: orbit, curve, wiggle, boomerang or sine flags. For these shots `tca`/`dca` are only rough.
  - Shots flagged `CANT_HIT_PLAYER` are left out.
- hazards: `is_effect` (appended last), for the extracted hazard effects (explosions, shockwaves, landing targets...). It carries position and radius (`Size`).
- tiles: solid `ENTITY_SLOT`s (machines, beggars) are marked as `rock`.

Kept raw-only on purpose:
- enemy type id: the sim can't produce it, and the BC data is too small to embed about 100 types. Revisit in M5.
- animation names: the vocabulary differs per enemy.
- `proj_cd`: its meaning differs per enemy.
- status-effect `eflags`.
- projectile `dmg`: always 0 in the logs.
- `HomingStrength`: always above 0.
- `CurvingStrength`: 0.01 on many unflagged Monstro shots, with no clear turning [VERIFY].
- pocket items, trinkets, pickups and money: these belong to the high level.

**v6 (2026-12-19).** Same layout as v5; only values change. Enemy and projectile velocities use their own unit (1 × `Velocity` per update, not the player's 2 ×), so relative velocities are (v_entity − v_player) in tiles per update, and `tca`/`dca` follow. Under v5, enemy and projectile speeds came out doubled and `tca` was roughly halved (`docs/spikes.md` "M4: sim constants"). v5 policies don't load under v6 (`policy_net.load` checks the version): retrain them from the raw logs.

Raw-message details the encoder relies on:
- `Room:GetGridPosition(0)` is the **center** of tile 0: in the first M1 recording `GetTopLeftPos()` was exactly `g0 + (20, 20)` in every room (1×1, 2×2, L-shaped).
- Pressure plate `State`: 0 unpressed, 3 pressed (seen changing 0→3 when stepped on).
- [VERIFY] Creep `Size` approximates its radius (observed sizes 4.7–20). On/off spikes are encoded as spikes in both states; their `State` is 0 up, 1 down (docs/spikes.md). Since v8, `spikes_down` and `spikes_flip` say when they are safe.

The mod sends the room grid (types, states, collision classes) only when it changes; the encoder keeps the last one.

Notes:
- The egocentric window makes every room shape (1×1, L, 2×2, long) produce the same shape.
- Slot overflow: keep the nearest or most threatening entries and log overflow counts. If overflow is common, revisit K and M.

### 7.2 Action (factored heads)
| Head | Values |
|---|---|
| `move` | 9: none, N, NE, E, SE, S, SW, W, NW |
| `shoot` | 5: none, N, E, S, W. For charge weapons, a direction means "hold and charge in that direction," and `none` means "release" (§8). |
| `use_active` | 2: no, yes. **Reserved and masked to "no"** until M6. |

The action is held for `DECISION_INTERVAL` updates. The policy outputs independent categorical distributions per head (factored); the joint log-prob is the sum.

### 7.3 Extension: active items (M6)
Active item ID and charge are already in the observation, so enabling `use_active` means unmasking a head, not changing the schema. Start with a small allowlist of room-clearing or defensive actives, and let the high level decide which items the low level may fire. Most actives are fired by the high level instead (§10.1.4).

---

## 8. Weapon handling and blocklist (`agent/config/items.toml`)

| Class | Examples | Handling |
|---|---|---|
| Normal | default tears, plus homing, spectral, Tech, piercing | `shoot` works unchanged. `weapon_type = normal`. |
| Charge | `WeaponType` values `WEAPON_BRIMSTONE`, `WEAPON_KNIFE`, `WEAPON_MONSTROS_LUNGS`, `WEAPON_TECH_X`, `WEAPON_SPIRIT_SWORD` (from `enums.lua`). Chocolate Milk has **no** weapon type: it charges normal tears, so detect it with `HasCollectible`. [VERIFY] whether `WEAPON_BONE`, `WEAPON_NOTCHED_AXE`, `WEAPON_URN_OF_SOULS` and `WEAPON_UMBILICAL_WHIP` need charge handling. | `weapon_type = charge` plus `charge_level`. Hold a direction to charge, `none` to release. Vanilla `charge_level` may need approximating ([VERIFY] what's readable); REPENTOGON exposes `Weapon:GetCharge()` (§4.3). |
| **Blocklisted** | Marked (an item, no weapon type: `HasCollectible`), Ludovico Technique (`WEAPON_LUDOVICO_TECHNIQUE`), Epic Fetus (`WEAPON_ROCKETS`) | The high level never picks these up. If one is forced on the bot (dice room, D4 and similar), switch to a scripted fallback combat mode and flag the episode in eval. |

If Isaac starts with **the D6** (unlocked on the save), the high level rerolls pedestals worth little to this bot, blocklisted ones included (§10.1.3).

The weapon-type classification lives in the TOML config (stdlib `tomllib`, no extra dependency), checked through the adapter (`player:HasWeaponType(WeaponType.X)`, which exists in vanilla, or REPENTOGON's `Weapon:GetWeaponType()`).

---

## 9. Mid level: room controller (`agent/room_controller.py`)

Each decision step, classify the room into one mode. **Prefer direct API signals over heuristics.**

| Mode | Detection | Behavior |
|---|---|---|
| `COMBAT` | Room not clear **and** at least one active enemy exists | Hand control to the low-level policy |
| `WAIT` | Room not clear, **no** active enemies visible (burrowed, submerged or delayed spawns; between ambush waves) | Scripted: stay safe (move away from hazards, center-ish), with a timeout escalating to `STUCK` |
| `PUZZLE` | Unpressed pressure-plate grid entity exists (`GridEntityType.GRID_PRESSURE_PLATE = 20`; `Room:HasTriggerPressurePlates()` says whether any exist; "pressed" lives in `GridEntity.State`, whose values are undocumented: [VERIFY] by logging them in M1) | Scripted: A* to the plate. Note that some plates spawn enemies or rewards; after pressing, re-classify. The plate comes before enemies that can't be hurt (stone turrets, Pokies), unless it can't be reached. |
| `NAVIGATE` | Room clear (or no doors locked by combat), target door chosen by the high level | Scripted: A* to the target door |
| `BLOCKED` | A* to the target needs a shootable obstacle (poop, fire) | Scripted: line up and shoot it, then `NAVIGATE` |
| `NEEDS_BOMB` | A* needs a bomb-only obstacle (rock, tinted rock, and similar) | Scripted bomb placement if bombs are available and the high level allows it; else ask the high level for another target |
| `BOMB` (built 2026-12-22) | The high level's goal is a bomb (tinted rock, secret wall), or rocks block a required door | `agent/bombing.py`: walk to a spot in reach with a way out, press, get clear of the blast and any barrel it sets off, wait. A barrel whose blast opens the way is shot first, from 100+ units, before a bomb is spent. |
| `USE` (built 2026-12-22) | An active, card or pill is worth using now | `agent/use_items.py`, rules in `agent/config/use.toml`; anything not listed there is never used. Fight items wait for a tough fight: one whose remaining enemies are likely to cost 0.75 half hearts, or 15% of his health if that is less (`agent/danger.py`; the cost per enemy type is learned from the logs, `agent/config/danger.toml`). Those that damage the whole room also wait while an enemy they would blow up is within 3 tiles |
| `CLEANUP` | Room clear, collectible pickups present | Scripted: path to worthwhile pickups (the high level sets the policy, for example skip hearts at full HP), then `NAVIGATE` |
| `STUCK` | Timeout in any mode, or no progress | Log it, try a fallback (random walk plus shooting), and count it as a failure in eval |

### A* details
- The grid is the full room tile grid, not the egocentric window.
- **Retracting spikes** (`agent/spikes.py`, 2026-12-22): `World.spike_clock` tracks each tile's flips. When they are the only way, the navigator searches over tile and time, brakes to a stop on the last floor tile, and crosses in one go while they are down. Tiles that have stopped cycling while down are floor. If no crossing fits, it falls back to walking over them (never stuck).
- Costs: free = 1; shootable obstacle = passable at a cost (it triggers `BLOCKED`); bomb-only = impassable unless the `NEEDS_BOMB` path is allowed; pits impassable unless `can_fly`; spikes high cost (or impassable). Avoid hazards and active projectiles with dynamic cost if needed.

### Handoff rules
- Mid → low when the mode becomes `COMBAT`. Low → mid when there are no active enemies.
- The controlling tier is always recorded (it's used for damage tagging, §13).
- **Approach** (`agent/firing.py`, 2026-12-22): when the fighter stalls (4 s on one tile, or 15 s of hurting nothing), the controller walks to a reachable tile lined up with an enemy, in tear range and preferably 5+ tiles from all of them, and shoots from there until it is dead or 10 s pass. After 3 approaches in a row that hurt nothing it walks right up to the nearest enemy, dodging only bombs (never stuck). Enemies that can never be hurt are left alone.
- **Dodging without the fighter** (`agent/dodge.py`, 2026-12-22): in cleared rooms, on the way to a plate, and in `approach` and `stuck`, `Dodger` checks the scripted move against shots, bombs, bodies, fires and lasers 24 updates ahead. It keeps the move unless nothing safe can follow it. Off during timed spike crossings. After 45 dodged steps for one pickup it gives the pickup up; after 300 in a room it only dodges bombs. Logged as `dbg.dodge` = [wanted, played].

- **Red hearts:** a heart most of which would be wasted is left and remembered, unless health is low. The bar drops as the floor runs out (`HEART_NEED`: 3 half hearts while exploring, 4 with the boss next, any when leaving), and a heart counts by what he could ever use, so with one container a double heart isn't kept for later.

[VERIFY] with real data how often required paths actually need bombs. In a replay of the 100-run endless eval, rocks had to be cleared for a required door about 8 times.

---

## 10. High level (`agent/strategy/`)

**Approach (decided 2026-12-22; the interface is built, the scoring planner isn't): an LLM writes the strategy offline, it doesn't play it.** During a run, a deterministic planner lists the legal options, scores them and takes the best. The knowledge behind the scores is written ahead of time with Claude Code and committed as data. No paid API, and no LLM call during play unless the gate in M7 (§16) is passed. The options compared and the evidence are in `reports/Agent strategy - options and recommendation.md`.

**Today's code is still the scripted v0:** explore all reachable normal rooms, then treasure room, then boss. Take every non-blocklisted item, skip devil and angel deals (since S6: §10.1.4), avoid curse rooms and intentional damage. These rules are now `RulesChooser` (`agent/strategy/rules.py`), the first chooser behind the interface below.

**Errands (built 2026-12-22; first real games 2026-12-24, `docs/spikes.md`).** In cleared rooms v0 may leave its route for: a tinted rock, a secret-room wall, or a red heart in a room already left (`ScriptedStrategy._errands` lists them; at most `ERRAND_BUDGET` = 2,700 steps, 3 minutes, per floor). Mostly after exploring; hearts at once at 3 half hearts or less. When only unreachable doors are left, it tries them again and clears rocks. `FloorMap` keeps the last view of every room for this. Secret rooms are guessed from the visited rooms' walls (`agent/secrets.py`): a cell needs 3 touching rooms, at most 2 tries per floor, and one bomb is kept. The mod's hidden doors are filtered out of the map before any decision (`python -m tools.secret_eval` scores guesses against them). `--no-abilities` turns all of this and the button presses off; the room eval always runs without them, so its baselines stay valid.

**Interface (built 2026-12-22, S10; `agent/strategy/options.py`).** The bot lists the legal options, a chooser picks one, the bot carries it out:

```python
@dataclass
class Option:
    skill: str                # "goto", "take", "reroll", "use", ...
    args: dict
    cost: dict[str, float]    # e.g. {"bombs": 1}
    gain: dict[str, float]    # e.g. {"heal": 2}

@dataclass
class Decision:
    kind: str                 # "route", "pedestal", "use"
    state: dict               # everything else the choice may depend on
    options: list[Option]

class Chooser(Protocol):
    name: str
    def choose(self, d: Decision) -> tuple[int, str]: ...   # option index, reason
```

| Kind | Menu | Built by |
|---|---|---|
| `route` | `goto` a room, `bomb` a rock or wall, `open` a chest, `unlock` a key block, `reach` pickups behind rocks, `trapdoor`, `wait`; errands carry `errand`, retried doors `breach` | `ScriptedStrategy` |
| `pedestal` | `take`, `reroll`, `leave`: one decision per free pedestal (`this`), with all of them in `state.items` and their value (§10.1.3). Taking comes before rerolling | `RoomController._pedestals` |
| `offer` | `buy` one thing, `reroll`, `leave`: everything with a price in a cleared room is in `state.offers`; only what he can pay within the limits is an option (§10.1.4) | `RoomController._offers` |
| `use` | `use` the active, card or pill (`due`: why `use.toml` says now), `hold` | `ItemUser.menu` |

A new chooser goes in with `AgentController(chooser=...)`. `Decider` asks it only when the decision has changed, so it must depend on the `Decision` alone; an invalid index means the last option (wait, leave, hold). Not on a menu yet: which hearts, coins, trinkets, cards and pills to pick up (still `ItemPolicy.wants`). `cost` and `gain` are filled in only where they are known; the rules don't use them.

- **A decision is a menu.** Every chooser (v0's rules, the planner, a possible LLM) picks from the same list of legal options, so none can choose an illegal or invented action. A new ability adds options and leaves the existing logic alone.
- **One unit.** Scores are in expected half hearts: value gained − resources spent − health risked − time spent. The blocklist (§8) removes options before scoring.
- **Skills report back.** Each skill checks that it can start, has a time limit, and says whether it worked. Two failures blacklist that target for the floor [DEFAULT]. Combat always interrupts.
- **Every decision is logged:** state, options, scores, choice and reason, in the session's `decisions.jsonl` (about 7 MB per 100 endless runs), with `outcome` lines for doors that failed and bombs. A `use` decision, or a `route` one in a room that isn't cleared, is logged only when the choice changes. `python -m tools.decisions` summarizes a session, puts its menus to today's rules, draws a blind sample for review, and replays older sessions.
- **Fair map knowledge** (user's decision, D4 in `docs/tasks-done.md`). The planner uses only what a player could see. The mod's door data also shows secret rooms the bot hasn't found; that is logged for scoring, not used to decide. The same goes for items that show "?" (Curse of the Blind, some treasure rooms): `World.pickups` gives them the id `HIDDEN`, so no rule and no decision log sees the real one.

### 10.1 Item awareness and build strategy (design, 2026-12-21; the value table is built, the rest not started)

Goal: the bot knows which items it holds, uses them well, and avoids items that would weaken its build. A sim model for each of the ~730 collectibles doesn't scale. Item knowledge is instead split by timescale, and each tier gets the kind it can use:

| Tier | Question | What it needs to know | Source |
|---|---|---|---|
| High | Which items to take, reroll, buy or trade for | What items do, how they combine, and what each is worth to **this** bot | Item database (§10.1.2) + item value table (§10.1.3), scored by the planner |
| High / mid | When to fire the active item | Timing judgment (save it for the boss, use it when cornered) | A "when to use" entry per active in the value table (§10.1.4) |
| Low | How to fight with the current build | The build's **observable effects**, not item names | Friendly-entity observation + sim mechanic families (§10.1.5) |

#### 10.1.1 Run state
- The mod reports the held collectibles (id and count), trinkets and pocket item whenever they change, not every step, and every session logs them. Change detection is cheap: `player:GetCollectibleCount()` is already in the raw player message (`n_items`); on a change, enumerate ids up to `CollectibleType.NUM_COLLECTIBLES - 1` (the loop `mod/catalog.lua` uses). [VERIFY] `player:GetCollectibleNum(id)` for counts (`HasCollectible` is verified). Items that don't change the count (rerolled by D4, removed by a devil deal swap) need a periodic full check [VERIFY how often this happens].
- **Built in mod 0.4.2 (not yet seen in the game).** The obs carries `held = {items = "id:count,...", trinkets = "id,..."}` only when it differs from what was last sent, and again at a run's start or continue, a new floor and a reconnect. The mod looks through all ids when the item count, active, a trinket slot or the character changes, and otherwise every 60 updates, which catches rerolls. `World.items` and `World.trinkets` keep it (None: not reported). Trinkets include swallowed ones [VERIFY]. Pocket items stay in the player fields.
- Item IDs stay out of the low-level observation (§10.1.5).

#### 10.1.2 Item database (`data/items/items.json`)
Scripts build it; nobody writes it by hand. (The values in §10.1.3 are written.)
- **Metadata:** `eval.catalog` already harvests id, type, quality, hidden, name key and the quest tag through `Isaac.GetItemConfig():GetCollectible(id)` (verified). Extend it with `Tags` and max charges for actives. [VERIFY] whether item pools are readable through the API, or need `itempools.xml` from extracted resources. `Name` is a `#..._NAME` localization key, so the display name and description come from the text source below.
- **Measured effects** (`tools/item_profile.py`): give each item in a fixed test room (`giveitem c<id>`) on a fresh run and record what changes: the five stats, tear flags, weapon type, familiars spawned (variant, orbit radius and speed), tears per shot and their spread, active charge. Each item gets a mechanic-family vector (§10.1.5), or "unmapped". This covers every item with no per-item code, and can rerun after a game update.
- **Text:** a short description per item, used when writing the value table (§10.1.3). Source: the External Item Descriptions mod in the game's `mods` folder (`descriptions/{ab+,rep,rep+}/en_us.lua`), which covers all 717 non-hidden items in the catalog. A script reads the files, so the mod can stay disabled. It has no licence file, so generate the text locally and don't commit it (`data/` is gitignored). Text is a prior. Measurements override it.

#### 10.1.3 Item value table (`agent/config/item_values.toml` [DEFAULT])
What an item is worth depends on whether this bot can use it more than on its general strength: Brimstone is top-tier for a human and useless to a fighter that never releases the fire button. Values are **written offline first, then corrected by measurement**. Measuring each item from runs alone can't work: 100 endless runs showed 391 pedestals (the starting D6 aside) with 232 different items, so most items are seen once.
- **Written:** Claude Code writes one entry per item from its text and quality (§10.1.2), plus measured effects once the profiler exists: a value for this bot, tags (health, damage, flight, self-harm, changes firing), when to use it if it is an active, and a one-line reason. The user reviews it before it plays. The table is committed. Cards, pills, trinkets and special rooms get the same kind of table.
- **Measured, by family:** every eval run and session logs the held item set (§10.1.1). Regress per-room outcomes (hits, clear time, death) on item *families* (health, damage, flight, homing), controlling for floor and boss rooms, and let the results nudge the written values. Be cautious with damage items: the 100-run endless eval showed no visible link between more damage and fewer hits.
- **Targeted:** forced-item room challenges (the same rooms with and without `giveitem`) for single items whose value matters and is in doubt. Prioritize by how often they appear in treasure and boss pools.
- Measured corrections belong to a fighter checkpoint. A new policy starts from its predecessor's and is re-measured on the most common families.
- The hand-written blocklist (§8) stays, and overrides the table.
- **Built 2026-12-22 (S11), with the user's corrections of 2026-12-23.** `agent/config/item_values.toml` has all 721 items, 0-10, written from the descriptions alone. `agent/item_values.py` adjusts for the state (flying already, no space for hearts, nearly dead) and `ValueChooser` (`agent/strategy/rules.py`) decides: take what is worth 1 or more, reroll below 4, swap an active for one worth 2 more, take the best of a choose-one group. An unseen item counts as 4. The average over logged pedestals is 3.5 in treasure rooms and 5.2 after bosses. When to use an active stays in `use.toml`; one that isn't listed there is worth 1 at most, unless holding it helps (S15 lists strong ones that still need a skill). A one-use active (`once`) doesn't count as a swap: he uses it where he found it and takes the old one back. Void and Abyss work like rerolls, but Void waits while another active lies there, since it would set that off at every use. Combinations with what he already holds aren't looked at, since the held items aren't reported yet (§10.1.1).

#### 10.1.4 High-level decisions
- **Chests, and bombs and keys for pickups, built 2026-12-23 (S16); first real games 2026-12-24 (`docs/spikes.md`).** `agent/loot.py` lists per room (this one, or a cleared one as remembered) what a bomb or key could get him: `chest` (golden, old, eternal, mega with keys to spare; red unless one troll bomb could kill him), `stone` (bomb it), `reach` (bomb or shoot the way to pickups behind rocks, 2 bombs at most) and `block` (key blocks). It adds up everything the opening gives, in the points of `item_values.toml` and `shop.toml`, less what the bombs or keys are worth (`agent/config/loot.toml`). Keys for locked treasure rooms and a wanted shop are kept (`Shopping.spare_keys`), and one bomb is, unless a good item is at stake. With a golden key or bomb these cost nothing on that floor, so any gain is enough (user): also more secret walls, shopkeepers and the donation machine. Brown and wooden chests are walked into like pickups; spiked chests and mimics are walked around.
- **Buying and deals, built 2026-12-23 (S6); first real games 2026-12-24: a shop heart and a devil deal (`docs/spikes.md`).** `agent/shopping.py` turns everything with a price into facts, tries every set he can pay for (8 offers, 256 sets at most) and buys the first of the best one, then decides again. Numbers are in `agent/config/shop.toml`, in the points of `item_values.toml`: items by their value, hearts and the price of health by the model below, a key or bomb more when something known needs one, minus what the coins are worth.
  - *Health is priced by one model* (user, 2026-12-24; `agent/health_value.py`, `agent/config/health.toml`), used by deals and black markets, hearts for sale, spikes under or around a thing, curse and sacrifice rooms, blood machine, devil beggar and confessional. A heart costs `by_stage[stage] * scarcity[which heart]` points: 1.0 on stage 1, 3.0 on stage 6, 5.0 on stage 7, 7.0 from stage 11; his last heart 4 times that, the second 2.2, the third 1.5, the fourth 1, then less. Soul hearts and containers cost a bit extra; red health that hearts lying around give back costs a tenth. Coins are worth less the more he holds. A trade is made when what it gets beats the price. The only limits left: at least a full heart after it, and a red heart stays (but for 3+ soul hearts and an item worth 8+). Spike prices (-5, -10 [VERIFY -5]) count as two hits of a full heart.
  - *Item or heart* (user): the best item worth 6+ first if he has more than 2 hearts, even where a lesser one would cost less health; otherwise hearts first.
  - *Going there:* errands `shop` and `deal`. An unseen shop with 5+ coins, or 3+ when missing red health, before the boss (at once when nearly dead). Up to Depths he explores until he has found the shop, before the boss and again before leaving the floor; a locked one only with a key the treasure room doesn't need. A devil or angel room always, once the boss is dead. Back to a seen one if it now offers at least 1.5 points.
  - *Not walking into deals:* priced things cost extra in path planning, and random unsticking moves avoid deals.
  - *D6 on things for sale* (from the boss stage on): the new item comes at its own price (user), so only if he could pay the usual one. Poor items are rerolled rather than bought.
  - *Bombs* (user): a shopkeeper in the room he is in, secret rooms included, when a bomb is left over after one in reserve and one per tinted rock known. The donation machine when he has 1.5 hearts or less and is short of coins for a heart here, or for an item worth 8+ at most 8 coins out of reach. One try each, after buying.
  - Not built: giving to donation machines, black markets by trapdoor. Greed locks the room, so he is fought like anything else.
- **Special rooms, machines and beggars, built 2026-12-23 (S14); first real games 2026-12-24: a blood machine and sacrifice spikes (`docs/spikes.md`).** `agent/rooms.py` says which rooms to go into, `agent/machines.py` what to give whom; numbers and the user's rules are in `agent/config/rooms.toml`, what the game does in `.claude/skills/isaac-game-knowledge/references/special-rooms.md`. They are errands before the boss or before leaving the floor.
  - *Whole floor first* (user: more items, shorter fights): with 3+ hearts he explores every room before the boss. `[floor] explore_from = 99` turns it off. Floors get longer.
  - *Or weighed room by room* (user, 2026-12-25, S31; opt-in with `--weigh-explore` until it is measured): once boss room, treasure room and shop are known, he goes into one more ordinary room only while what it holds is worth more than what its fight costs him (`agent/exploring.py`, `[explore]` in `rooms.toml`). Both are averages over 1823 logged rooms, in the points of the shop and health models: hearts count for more when he is hurt, keys and bombs when he has none; damage costs more with few hearts and on deep floors, less when red hearts lie about. Asked again after each room and whenever his health or pockets change, never in a fight. Up to stage 6, like the fixed rule. Special rooms keep their own price.
  - *Curse, sacrifice:* what a visit, or each use of the spikes, is worth on average (`rooms.toml`, estimates) against the price of the health. No other route or errand leads through a curse room. Never an 8th sacrifice. *Challenge:* 4+ hearts, or 3+ when out of bombs or keys; boss challenge and boss rush only with a teleport (card, pill or active), used once the waves start. *Library, vault:* spare keys; in the library he touches books until he has had 3 and takes his own active back. *Planetarium:* like a treasure room. *Arcade:* 20+ coins or 3+ bombs. *Bedroom:* 3+ bombs, and 2+ hearts missing or no red containers.
  - *From inside a secret room* he bombs through to a curse room (free entry), a challenge room, or a locked room he has no key for.
  - *Machines:* beggars, and the battery bum when there is something to charge, keep 15 coins until Depths II. Blood machine, devil beggar and confessional get only health that red hearts lying around would give back (the blood machine also what a good shop item is short of). The fortune teller plays with 25+ coins or nearly dead. The restock machine rerolls poor items outside shops. A golden key or bomb goes to the key master or bomb bum last. A spare bomb for slot, blood and fortune machines and beggars he isn't playing.
  - *Ways out:* the trapdoor of an error room or black market. A crawl space's hatch is walked around; if he falls in, he goes back to where he came in and up.
  - *Hidden from the bot now* (fair knowledge): miniboss rooms look like normal ones until visited, and walls inside secret rooms are walls.
  - Not built: entering crawl spaces and moving in them (needs a recording), what is under a bedroom's carpet, dice rooms, the crane (its prize isn't in the data), free uses while invincible.
- **Item choices** (take, skip, reroll, buy, deal, swap the active) are options for the planner (§10), scored with the value table and the current build. Swap the active item only for a clear gain: 40 of 100 endless runs swapped away the D6 they started with, often for a quality-0 item. None could use it, because the mod blocks the button.
- **Active items:** when to fire one is decided by the high level or the room controller, from the table's "when to use" entry; executing it is one button press (injected presses of the bomb, active and card buttons work in the game, 2026-12-24). Only actives that need aiming or timing inside a fight go through the learned `use_active` head (§7.3 allowlist, extended by measured value).

#### 10.1.5 Low level: adapt to effects, not names
- **Observation:** a padded set of friendly entities (familiars and orbitals: relative position, velocity, radius, a blocks-shots flag, mask). It is a new array, so it bumps the schema and policies retrain. Add a build summary as appended player features (tears per shot, spread, homing strength, tears that wrap around the room, orbital count and radius); appended features let old policies load (§7.1). Extraction drops familiars today (`mod/extract.lua`).
- **Sim:** a few parametric mechanic families, randomized per episode (§11.6), instead of per-item models: shot pattern (count, spread), homing strength, piercing and spectral tears, tears that wrap around the room, orbiting familiars that block shots or deal contact damage, a damage aura around the player, charge and release (M6). The profiler (§10.1.2) maps real items onto these parameters. Unmapped items that change how firing works fall back to the blocklist and scripted path (§8).
- The policy won't learn the best play for a unique item. It learns general rules (let blockers absorb shots, aim less precisely with homing). Takeover corrections (§12.4) cover the important items the families get wrong.

#### 10.1.6 Order
1. Run-state logging (§10.1.1), the extended metadata harvest and the item text.
2. The written value table, used by the planner for take, skip, reroll and swap (M7 step 3).
3. The profiler, adding measured effects to the database; correct the table where they disagree with the text.
4. Family-level corrections from existing and new eval runs.
5. Friendly entities in the observation and mechanic families in the sim (with M6's charge weapons).

---

## 11. Simulator (`sim/`) — JAX, generic dodging and fighting

### 11.1 Purpose and scope
Teach the low-level policy **generic** skills: dodging projectiles and contact enemies, using terrain, and positioning to shoot. It is **not** a replica of Isaac. Specific enemies and bosses are approximated with parameterized building blocks plus heavy **domain randomization**.

### 11.2 JAX design constraints
- The entire env state is a pytree of **fixed-size arrays**, padded and masked. No Python objects per entity, no data-dependent shapes.
- `step(state, action, key) -> (state, obs, reward, done, info)` is pure, uses branch-free math (`jnp.where`, `lax.select`), and is `jit` + `vmap`-compatible.
- Rollouts use `lax.scan`. PPO runs entirely on the GPU (PureJaxRL-style).
- `obs` comes out already in the §7 schema layout, using constants from `bridge/schema.py`.
- Benchmark env-steps/second early (M4) and set a throughput target from the first measurement.

### 11.3 State
- **Player:** position, velocity, hearts, invincibility timer, stats, `can_fly`, weapon type, charge.
- **Enemies** `[E_MAX]` ([DEFAULT] 16): archetype ID, parameters, position, velocity, HP, radius, timers, alive mask.
- **Enemy projectiles** `[P_MAX]` ([DEFAULT] 64): position, velocity, radius, lifetime, behavior ID (straight, accelerating, homing-weak, bouncing), alive mask.
- **Player tears** `[T_MAX]` ([DEFAULT] 32): position, velocity, range/lifetime, damage, alive mask.
- **Hazards** `[H_MAX]`: creep circles, lasers (with telegraph timer).
- **Tiles:** fixed `[H, W]` grid with the same channel types as the observation. Start with single 1×1 rooms (13×7 interior) and randomized obstacles; add larger shapes later (the r029 finding and costs: §16 M5, "Deferred, revisit").

### 11.4 Behavior building blocks
- **Movement archetypes:** stationary, chase (direct), chase (pathing-lite), random wander, fly erratic (ignores terrain), charger (telegraphed dash), orbiter, hopper (periodic jump with landing zone).
- **Attack emitters:** aimed single shot, aimed spread (N shots, angle), ring burst, delayed lingering shots, spiral, laser (telegraph then beam), creep trail, contact damage only.
- An enemy = movement archetype + emitter + parameter sample. Bosses ≈ high-HP enemies cycling through 2–3 emitters.

### 11.5 Physics (approximate, calibrated, §11.7)
- Player movement: acceleration toward the input direction, friction, max speed scaled by the speed stat.
- Tears: initial velocity from shot speed (plus a fraction of player velocity [VERIFY]), lifetime from range, falling at end of life.
- Collisions: circle–circle (entities and projectiles); circle vs. tile AABB (walls, rocks). Pits block walkers; flyers ignore pits and rocks per their flags.
- Damage: player hit → lose half a heart (or one heart, randomized), invincibility frames. Enemy hit → HP minus tear damage.

### 11.6 Domain randomization (per episode)
Projectile speed and size, enemy speeds, fire rates, emitter parameters, enemy counts and compositions, obstacle layouts, player stats (all five), weapon type (normal or charge), invincibility duration, and hit radius. Planned: item mechanic families (§10.1.5). Ranges start wide and are narrowed or validated with calibration data.

### 11.7 Calibration and validation (`train/calibrate.py`: not built, fits so far were one-off scripts, `docs/spikes.md`)
- Fit player acceleration, friction and max speed, plus tear speed and lifetime as functions of stats, from logged real-game trajectories (`data/demos/`).
- Fit real enemy projectile speed and size distributions, and use them to set randomization ranges (with margin).
- **Validation:** the same policies, evaluated in the sim and in the real game, should **rank the same** on hit rate and clear rate. Track this correlation as policies change.

### 11.8 Tooling
- A non-JAX debug renderer that replays saved sim episodes and real-game logs in the same view, for side-by-side comparison. Built in M1 as `tools/replay.py`: it writes a self-contained HTML page (no dependencies) with the raw room on one side and the encoded observation on the other. Sim episodes will feed the encoded side.
- A scenario library (`sim/scenarios/`) of hand-specified test rooms (for example "ring burst in open room," "charger in corridor") for regression tests.

---

## 12. Training (`train/`)

### 12.1 Policy network
- Entity sets (enemies, projectiles, hazards): shared per-slot MLP, then masked pooling (max and mean) **or** a small attention block. Must be permutation-invariant and mask-aware.
- Tiles: a small conv net over the 15×9×C window.
- Player and room vectors: MLP.
- Concatenate, then trunk MLP, then factored heads (move 9, shoot 5, use_active 2) plus a value head.
- Keep it small enough for sub-millisecond NumPy CPU inference.

### 12.2 Behavior cloning
- Data: `record`-mode demos (keyboard, character Isaac), plus `takeover` corrections later.
- Loss: per-head cross-entropy. Use class weighting or focal loss, since "none" dominates.
- Splits are by **room visit** (session, run, n-th room entered), never by frame, to avoid leakage (decided 2026-12-18). Splitting by whole runs was too coarse: free play gives one run per game (6 runs in the first 52k samples), so the val set came out at 1% of the data, all from 3 room-eval challenges. Room visits are a few hundred samples each, so a hash split lands near the target share with every session represented.
- Mirror augmentation (`train/augment.py`): rooms, physics and enemy AI are left/right and up/down symmetric, so each sample is randomly mirrored on each axis (positions, velocities, tile window, L-room corners, move/shoot labels and the previous action all flip).
- The previous action is in `player`, and humans hold keys for many steps, so BC can score high by repeating it (the copycat problem). `model.prev_action = false` hides it; val reports accuracy on the steps where the human changed action. Which variant plays better is decided in the room suite.
- Metrics: per-head accuracy on held-out runs, plus **real-game performance in the eval suite** (the one that actually matters).

### 12.3 PPO in the sim
- PureJaxRL-style, fully jitted, with thousands of parallel environments.
- Initialized from BC weights, with a KL penalty toward the BC policy that is annealed toward zero.
- Room sequences (sim v1.15, `train/configs/ppo-seq.toml`): an episode is 3-8 rooms with the same player, so a hit costs him in the rooms after it (§16 M5).
- Curriculum: few or slow enemies → dense rooms → boss-like encounters. Driven by success-rate thresholds.

### 12.4 DAgger / takeover
- In `takeover` mode the human corrects the agent in the real game. Corrections are added to the BC dataset (upweighted) and also used to fine-tune the policy after sim PPO.
- As built: takeover steps carry `takeover: true` on the act (raw log) and the step (`meta/takeover`, with `control` false); hits during them are retagged `tier: human` by the bridge. `train.dataset` keeps them with `source` = 1 (`correction`; record-mode steps are 0, `demo`). `train.bc` weights them with `train.correction_weight`, starts from any exported policy with `train.init` (its arch and input stats; a PPO value head is set aside and re-attached, so the result can go back into PPO), and `train.anchor_kl` adds KL(start ‖ new) per head to keep a small corrections set from undoing the start policy.

### 12.5 Experiment management
- Every run is a TOML config (`train/configs/*.toml`, overridable with `--set section.key=value`). Outputs go to `runs/<name>/` (resolved config, metrics, exported `policy.npz`, summary).
- The same command runs on the laptop (WSL2) or the L40S VMs.
- Exporting a policy: the network's forward pass is written once in `agent/policy_net.py` against an array module (`numpy` or `jax.numpy`), so training and Windows inference run the same code. `policy_net.save` writes weights, input-normalization stats and an architecture descriptor into one `.npz` that `agent/policy_numpy.py` loads; `train/bc.py` saves its best checkpoint this way (no separate `export.py`).

---

## 13. Rewards and damage classification

### 13.1 Damage classification (`agent/damage.py`)
A player damage event is **intentional** if any of:
- The high level explicitly authorized the action that caused it (curse-room door, sacrifice room, blood donation, IV Bag and similar), recorded as an "intent window" around that action, **or**
- The `DamageFlag`s match an allowlisted intentional source. Candidates from `enums.lua`: `DAMAGE_CURSED_DOOR` (1<<16), `DAMAGE_IV_BAG` (1<<18), `DAMAGE_DEVIL` (1<<10), and `DAMAGE_SPIKES` (1<<7) **only** when the room type is `ROOM_SACRIFICE` (13). [VERIFY] the flags for the blood donation machine and similar.

Events carrying `DAMAGE_FAKE` (1<<21) are not real damage and are dropped.

Observed in the first M1 recording: every self-inflicted hit carried `DAMAGE_NO_PENALTIES` (1<<28) plus its own flag. Curse-room door: `CURSED_DOOR | NO_PENALTIES`. Sacrifice-room spikes: `SPIKES | NO_PENALTIES`, 2 half-hearts and about 113 invincibility frames instead of about 52. Spiked chest: `CHEST | NO_PENALTIES`. Enemy creep: `DAMAGE_ACID`. Explosions: `DAMAGE_EXPLOSION`. Ordinary hits had flags 0. `MC_ENTITY_TAKE_DMG` fired once per hit, and each was followed by invincibility frames.

Everything else is **unintentional** and is attributed to the tier that was in control (§5.6).

### 13.2 Low-level reward [DEFAULT]
| Term | Value |
|---|---|
| Unintentional hit taken | −1.0 per hit |
| Damage dealt to enemies | +0.01 per point (normalized by room HP total) |
| Room cleared | +1.0 |
| Time | −0.001 per step |
| Death | −5.0, and the episode ends |

Red vs. soul hearts aren't distinguished yet; a hit is a hit.

---

## 14. Evaluation (`eval/`)

### 14.1 Suites
- **Room suite:** curated rooms (via `goto`) covering common enemy types, plus 1–2 bosses per early floor, each started from a fixed state and stats. Fast and controlled.
- **Floor suite:** full runs with fixed seeds, character Isaac, through as many floors as the bot can reach. Includes the mid and high levels.
- Number of seeds and the floor range are open (§18).

### 14.2 Metrics
- Floors cleared per run, and the death rate per floor.
- **Unintentional hits per room** (mean, p90) and per floor, split by controlling tier.
- Room clear time; `STUCK` and timeout counts; number of blocklist fallback episodes.
- Every result records the game version, REPENTOGON on/off and version, mod version, schema version and policy checkpoint.

### 14.3 Baselines
Every policy is compared against (a) the scripted baseline combat bot (M2) and (b) the BC policy.

**M2 scripted baseline** (commit `8752b8c`, mod 0.3.0, schema v4; 3 runs of the 10-seed basement floor suite, 2026-12-17; details in `eval/baselines/m2-scripted/`):

| Metric | Value |
|---|---|
| Success (leave Basement 2) | 11/30 = 37% (95% CI 22–54%); per run 6, 3, 2 of 10 |
| Floors cleared per run | 1.03 |
| Deaths | 19 (10 on stage 1, 9 on stage 2); 15 of them in boss rooms |
| Unintentional hits per room | mean 0.43, p90 0.71 (pooled 0.30) |
| Hits by tier | low 198, mid 14 |
| Stuck / door fails / timeouts | 0 / 0 / 0 |

A single 10-seed run can't rank two policies: the same code scored 6/10 and 2/10. Compare at least 3 runs per policy with `python -m eval.aggregate` (Fisher exact test on success, permutation test on hits per room, per-seed table). Room suites are compared room by room instead (`eval/paired.py`, 2026-12-22): sign-flip test and 95% interval on the per-room differences. Against 11/30, a policy needs about 20/30 to be clearly better on success, so the room suite (§14.1) carries most of the comparison.

**New scripted baselines** (2026-12-23, task C7; code `4239959`, mod 0.3.6, with the controller fixes C1-C5 and C9; 3 runs each). Use these for new comparisons; the table above is the old one.

| Suite | Before | After | p | In `eval/baselines/` |
|---|---|---|---|---|
| Basement floors: left Basement 2 | 11/30 | 18/30 | 0.12 | `m2-scripted-v2/` |
| `rooms`: cleared / hits per room | 140/147 / 0.92 | 145/147 / 0.80 | 0.25 / 0.35 | `rooms-scripted-v2/` |
| `rooms-wide` without Mother (r040): cleared / hits per room | 142/177 / 1.65 | 149/177 / 1.69 | 0.23 (clears) | `rooms-wide-scripted-v2/` |

With Mother, whom it reached for the first time and lost to 3 times out of 3, `rooms-wide` is 149/180 and 1.72. No single suite shows a clear gain.

### 14.4 Standard evals and the eval queue (2026-12-23)

**Built:** the health budget (V1), the gauntlet (V2), same-seed evals (V3), the queue with its protocols and dashboard page (V8). Still a plan: late starts (V4), item trials (V5), the offline review of the planner's choices (V7; its on/off test is the `strategy` protocol).

**How evals run now.** There are one to four games, and evals, takeovers and test sessions compete for it. So:
- *Up to four games can play at once* (`docs/several-games.md`): one runner, one job per open game. A job stays in the game that started it until it's interrupted. A verdict whose baseline is still playing is worked out when that finishes.
- *One queue has the game* (`eval/evalq.py`, the dashboard's Queue page). It plays a frozen copy of the code, picks up where it stopped after an interruption, gets the game going again after a prompt, and says when it needs a person. "Give me the game after this run" frees it without losing anything.
- *Standard protocols* (`eval/protocols.toml`), each with its size and decision rule written down before it's played: room check (30 min), gauntlet (75 min), endless (up to 19 h), and `strategy` (up to 19 h; see below). `candidate` runs the first three and drops a policy that comes out clearly worse at any step, so most candidates cost two hours, not a day.
- *Verdicts are computed, not eyeballed* (`eval/verdict.py`): better, worse, or no clear difference with the range the true one is likely in.
- *Sizes come from a calculation* (`eval.power`), not from when somebody stopped the last one. 75 endless runs on shared seeds show a difference of about 0.6 stages; 50 show 0.7, 100 show 0.5 for another 6 hours. 40 gauntlets of the second version show about 1 room (resampling real rooms-wide rooms; policies with 15% fewer hits come out about 0.6 ahead, against 0.3 in the first version, where nearly everything up to the boss was cleared).

**Changes to the bot between evals.** Results of different controller code don't compare. A protocol's `since` names the commit where that happened: baselines count only for jobs on the same side of it, and the queue finds them by itself. Since 12-24 (`5cd3602`: about 30 controller and planner fixes, the user's rules) room check, gauntlet and endless need v25 and v22 played again. The endless runs of both sides then replay v25's old seeds (`seeds_from`), so they can play at the same time in two games.

**The strategy layer in evals.** Full runs play with it by default (bombs, items, shops, special rooms: §10.1.4). A results row says so (`abilities`; none before 2026-12-23), and a verdict refuses to compare a side with it to one without, since that wouldn't be about the fighter. The queue's endless runs leave it off (`abilities = false`), as in v22's and v25's runs. To switch, play the baselines with it first. (User, 12-24: once the `strategy` runs show that it helps, floor evals have it on by default: set `abilities = true` before the new baselines play.) The `strategy` protocol does that and tests the layer itself: it plays a fighter with the layer on the seeds of its own `endless` runs, played without it (`versus`), so it needs a fighter that has those: `python -m eval.evalq add strategy v25`. The two sides may be different code, so controller changes since the `endless` runs count too. The same test on one version of the code is `--arm a=<policy> --arm b=<policy>+no-abilities`.

**When something new needs measuring,** add a `[[protocol]]`: the question it decides, a suite that exercises the new part, the one measure that decides, and a size from `eval.power`. The queue, the page and the verdicts then handle it. If the measure is new, add its judge to `eval/verdict.py`. Retire a suite when most of its rooms always come out the same, as rooms-wide's normal rooms do.

**The process since 2026-12-30** (user's decisions; where older text in this section differs, this holds).
- *Judged by its own line.* Endless has a deciding line and a guard (`line`, `guard` in protocols.toml). For fighters: half hearts lost over all fights at a fixed mix of stages and bosses; stage reached must not be clearly worse. With the strategy layer on, stage varies much more from run to run (standard deviation 2.9 against 1.7), so 75 runs show about 1.1 stages, but a change of 13% in health lost. On the runs of 12-25 the line separates v27 and v28 from v25 (p = 0.005 and 0.003; stage: 0.25 and 0.09) and not from each other (0.80). The line was chosen on those same runs, so the next evals are its first independent test.
- *Trial first.* Three full runs, checked by `eval/trial.py` for settings, mod version, crashes and behaviour unlike earlier runs. On 12-25 two long evals had to be started again because a person saw such things.
- *Parts and looks.* Endless is played in parts of 25 that several games share, baseline and candidate in turn. The looks count the seeds both sides have finished. Until then they needed a finished baseline, so they never happened when both played at once (V23).
- *Releases.* Bot changes are gathered on `main` and enter the evals together (`evalq cut`, `eval/releases.toml`). Jobs play the latest release. `cut` installs its mod (`data/mod`) and plays the default fighter on it against the release before; those runs are the next baseline. All games load one mod, so nothing may be queued or playing at a cut.
- *Training in the queue* (`eval/gpu.py`, `train/recipes.toml`). A recipe bundles several changes and needs the user's approval once. A stopped run goes on by itself from its last weights. Then come the sim comparison and `candidate`.
- *Adoption.* A clear win makes a fighter the default (`eval/fighters.toml`, committed), and what an early stop left out is played after all, since its runs are now the baseline. Ahead with p < 0.15, or better and worse at once: the user decides. References that haven't played the release don't count for or against; v22 stays one for good.
- *The room check* is no longer a step of `candidate`: it never stopped one, and shows only drops of about 20%.

**Why change.** What the past evals showed (numbers and method: `docs/spikes.md` "What past evals could show"):

| Finding | So |
|---|---|
| Rooms-wide is saturated: over 18 runs of 6 policies, 37 of 60 rooms were always cleared and 3 never. Hits in its normal rooms haven't moved since v19 (1.17-1.29); only boss rooms did (3.67 → 2.83) | It can catch a regression, not show progress |
| It refills his health before every room | It can't show what sequence training is for |
| Stage reached needs a change of about 0.8 stages to show with 53 runs a side | Confirm with it; don't steer by it |
| Fights on stage 3+ cost about twice the health of those on stages 1-2 | Hits per room punishes a bot for getting further. Compare stage by stage |
| Two endless baselines went stale because the controller changed between them (v22's first 100 runs, v24's 28) | Both sides play the same code, and the same seeds |
| Every sim gain since v20 was larger than the real one. Half of v25's 8-room sim runs end on the time limit; in the real game 0 of its 29 failed rooms did | Sim scores choose what to try in the game, never what to adopt. T13 found why: sim bugs, a wrong limit in the scorer, and standoffs that the controller breaks up in the game (§16, sim v1.16) |

**The idea: a health budget** (`python -m eval.budget <results> [--vs <later>]`). How far a run gets is the health he starts with, plus what he finds, minus what fights and mistakes cost. Each part of the bot owns one line, and is judged on that line first:

| Part | Its line | Baseline (v22, `4239959`) |
|---|---|---|
| Fighter | Half hearts lost per fight, at a fixed mix of stages; boss fights apart | 0.44 normal, 1.55 boss |
| Controller | Half hearts lost outside fights, per 10 rooms | 0.29 |
| Planner | Half hearts gained per floor, minus what its errands cost | 2.7 gained |
| Everything together | Stage reached, rooms per run | 3.13; 47 |

It separates the parts: between v22's two endless evals only the controller changed, and only its line moved much (0.60 → 0.29, p = 0.001; fights 0.46 → 0.44, p = 0.61). Between v22 and v25 on the same code only the fighter changed, and only its normal-fight line moved (0.44 → 0.35, p = 0.012; §16, v25).

A survival model fitted to the logs (S12's run simulator) turns the lines into an expected stage. If the lines improve and the stage doesn't, the model is missing something, and that is worth knowing.

**The ladder.** Each rung is cheaper than the next and can only stop a candidate; the last one adopts it.

| Rung | What | Cost | Passes if |
|---|---|---|---|
| 0. Sim | `train.sim_eval --sequence 8`: deaths and hits per room, time limits apart | minutes, no game | Better than the default |
| 1. Room check (`smoke`) | Rooms-wide, 1 run | 30 min | Not clearly worse, normal and boss rooms apart |
| 2. Gauntlet (`gauntlet`) | 40 fixed runs of 8 rooms in the real game, health carried over, from 3 hearts: the sim's test, for real. Second version (12-24, V11): stages 3, 3, 3, 4, 4, 5, 5, 5, the last room of each a boss; 5 items at the start and 2 per floor; rooms no other suite uses | about 75 min (estimate) | Not clearly worse in rooms cleared, paired by gauntlet |
| 3. Endless (`endless`) | The seeds v25 played, same controller code | 9-15 min a run, up to 75 | See "Deciding" |

**Seq policies.** `ppo-seq1` was dropped at rung 0 (2026-12-23, task T2; §16, sim v1.15), so no game time is planned for it. For a later policy trained on sequences:
- *Behaviour check:* does he take fewer risks when it matters? Share of fight steps within 1.5 tiles of an enemy, by health at the start of the fight. v22 already does this a little: 10.6% at 3 half hearts or less, 15.4% at 7 or more. Sequence training should lower both, and widen the gap. (Both are lines of the health budget.) If only the first room of a gauntlet improves, it learned something else.
- *The gauntlet mirrors the sim's test,* so it also tells whether the sim ranks policies correctly (T7's question).

**Late starts (V4).** Only 19% of v22's runs reach stage 5, so endless says little about late floors. Start runs at stage 4 or 5 with the items and health of real runs that got there, taken from the logs. Same seeds for both sides. Never mixed with stage-1 starts. Setting his health needs a mod command [VERIFY].

**Planner.**
1. *Offline first:* replay the logs through the decision log (S10). List what it would do differently, and read the 20 most costly differences by hand.
2. *Does it work at all:* one session per new button press or errand, judged by its own count (hearts fetched, tinted rocks opened, D6 kept).
3. *Does it get him further:* planner on against off with v25, the `strategy` protocol above, after step 2. (Planned as a 2 x 2 test with `ppo-seq1`, which was dropped before it got that far.)
4. *What it costs:* hits on errands, time per floor, keys and bombs left. The planner's target of 2 more half hearts per floor is a 60% rise, which about 20 runs a side should show.

**Charge items: item trials (V5).** The same 20 rooms, 3 times each, with and without the item; nothing else differs.
- *Arms:* normal tears; item held without a release rule; item with the rule (C11 or T11). The middle one shows whether the rule or the item helps.
- *Measure:* time to clear (repeats vary by about 26%, so 20 x 3 shows a 13% change), half hearts lost, share of the time it sat fully charged, share of releases that hit.
- *Take it off the blocklist* when the rule clears faster than normal tears and doesn't lose more health. With 60 rooms a side only a large rise in damage would show, so watch it in endless too.
- *Also for the planner:* the same trial on any item gives a measured value for `item_values.toml`, 15-20 minutes each. Start with the items he sees most and whose value is least certain.

**A human reference (V6).** The user plays the gauntlets once (`eval.run_rooms --human --suite eval/suites/gauntlet.toml`; it's logged to `data/human`, which no training set reads). The gap to the bot per kind of room says where training still pays; rooms where the user loses as much aren't worth chasing.

**Deciding.**
- Write down the main number, the number of runs and the looks *before* starting. For endless: 75 seeds, with looks at 25 (stop at p < 0.0005) and 50 (p < 0.014) and the last test at p < 0.045, which together keep false alarms at 5%. It also stops at 50 if the candidate isn't ahead: its chance of still ending up clearly better is about 3%. Past evals were stopped when the game was needed, which is fine for freeing the game but not for calling a winner.
- *Adopt* when the part's own line improves and stage reached isn't worse. *Keep the default* when neither moves: several "not clearly better" adoptions in a row can drift.
- Always also compare with a fixed reference (v22).
- *Fresh rooms:* rooms-wide has judged every version since v13. Make the gauntlets from rooms it doesn't use, and draw new ones about every 5 adopted versions.

---

## 15. Repository layout and conventions

```
tboi-agent/
├── CLAUDE.md
├── docs/SPEC.md                  # this file
├── docs/commands.md              # every command, by topic
├── docs/spikes.md                # M0 findings
├── docs/TASKS.md                 # what to try next, with status (open work only)
├── docs/tasks-done.md            # finished tasks: results and details
├── docs/task-details.md          # long plans of open tasks
├── scripts/install_mod.ps1       # junction mod/ into the game's mods folder
├── scripts/launch_game.ps1       # start a copy of the game on its own port
├── mod/                          # Lua mod (copied or symlinked into the game's mods folder)
│   ├── main.lua
│   ├── metadata.xml
│   ├── bridge_client.lua         # socket, JSONL
│   ├── extract.lua               # raw state extraction
│   ├── input.lua                 # MC_INPUT_ACTION override, human input capture
│   └── adapters/{vanilla.lua, repentogon.lua}   # (not yet: added when first needed, M6)
├── bridge/                       # Python, Windows-side
│   ├── schema.py                 # SINGLE SOURCE OF TRUTH for obs/action layout
│   ├── encode.py                 # raw JSON obs -> schema arrays
│   ├── server.py                 # bridge server: lockstep, record/control, stats
│   ├── wire.py                   # JSONL over TCP
│   └── logger.py                 # session dirs: raw.jsonl.gz + chunk_*.npz
├── agent/                        # Python, Windows-side
│   ├── policy_net.py             # the policy network, NumPy/JAX-agnostic (forward, save/load)
│   ├── policy_numpy.py           # NumPy inference for an exported policy.npz
│   ├── room_controller.py
│   ├── astar.py
│   ├── spikes.py, dodge.py       # timed spike crossings; dodging while the fighter is off
│   ├── firing.py                 # where APPROACH shoots from
│   ├── damage.py
│   ├── strategy/{base.py, scripted.py, options.py, rules.py}
│   ├── baseline_combat.py        # scripted combat bot (M2)
│   ├── world.py, physics.py, navigation.py   # world model, fitted movement model, path following
│   ├── controller.py, run.py     # AgentController (walk/fight/play tasks) and its CLI
│   └── config/items.toml         # allowed room types, pickup policy, collectible blocklist
├── sim/                          # JAX, Linux/WSL2
│   ├── state.py, step.py, archetypes.py, emitters.py, physics.py, rooms.py
│   ├── render.py
│   └── scenarios/
├── train/                        # JAX, Linux/WSL2
│   ├── dataset.py                # demo sessions -> BC arrays (split by room visit)
│   ├── augment.py                # mirror augmentation (NumPy/JAX)
│   ├── bc.py, ppo.py             # calibrate.py: not built (§11.7)
│   └── configs/                  # bc.toml, ...
├── eval/
│   ├── suites/                   # room and floor suite definitions (basement.toml)
│   ├── run_eval.py
│   └── results/                  # gitignored: one dir per eval run
├── tools/
│   └── replay.py                 # session -> self-contained HTML replay (raw vs. encoded view)
├── data/                         # gitignored: demos, logs
├── runs/                         # gitignored: training outputs
└── tests/
    ├── test_schema_parity.py     # sim obs vs. encoded real obs: same shapes, dtypes, ranges
    ├── golden/                   # recorded raw obs JSON + expected encoded arrays
    └── ...
```

- Python ≥ 3.11, `uv` for environments; `ruff` and `pytest`.
- Two dependency groups: `windows` (NumPy, no JAX) and `train` (JAX with CUDA, Flax/Optax). `bridge/schema.py` and `bridge/encode.py` must import cleanly in both.
- Lua: common subset of vanilla Lua and Lua 5.4 (§4.3). No globals except the mod table.
- Any change to the schema bumps `SCHEMA_VERSION` and updates the golden tests.

---

## 16. Build order (milestones and exit criteria)

No time estimates: each milestone is done when its exit criteria pass.

### M0 — Spikes (answer the [VERIFY]s that block architecture)
1. Vanilla + `--luadebug`: the mod loads `socket`, connects to a Python server and round-trips JSON.
2. `MC_INPUT_ACTION` override moves and shoots Isaac reliably; human key capture works in `record` mode.
3. Lockstep blocking in `MC_POST_UPDATE` freezes and resumes the game cleanly; measure round-trip latency.
4. Window-focus behavior (§3).
5. REPENTOGON: launches with `--luadebug`? `socket` works under Lua 5.4? Charge-level API exists?
6. Console commands: restart with seed, `goto` room, spawn.

**Exit:** a short written result per item in `docs/spikes.md`, with this spec updated.

### M1 — Bridge, schema, logger
- Full extraction → encode → schema arrays; `record` mode logging to `data/demos/`; golden tests; debug renderer replays real logs.

**Exit:** record a real run, replay it in the renderer, schema tests pass.

### M2 — Scripted baseline + room controller + eval harness
- Scripted combat bot (dodge with a repulsion field from projectiles and enemies, shoot the nearest enemy when aligned).
- Room controller modes (§9), A*, scripted strategy v0, damage classification, room and floor suites.

**Exit:** the bot completes full floors on its own in the floor suite (any quality); eval reports generate.

**M2 scope decisions (2026-12-16):**
- "Done" = the bot leaves Basement 2 (a `new_level` with stage ≥ 3). Later milestones go deeper; this is only to get floor clearing working on the simplest floors.
- Room types entered: normal, treasure, boss (`agent/config/items.toml` `[rooms] allowed`). Shops, secret, curse, sacrifice, devil/angel and challenge rooms are skipped, and walls are never bombed (`NEEDS_BOMB` not built).
- Floor suite: 10 fixed seeds, harvested from real `game_started` events (`python -m eval.run_eval --harvest 10`), character Isaac, normal difficulty, the user's current save.
- A seed fails on death, timeout (`max_steps`) or stuck (`room_steps` in one room).
- Built as: `agent/world.py` (raw obs → objects plus a floor map from door info), `physics.py` (movement model fitted to M1 recordings), `astar.py` and `navigation.py`, `baseline_combat.py` (9 candidate moves rolled forward 10 updates and scored against projectiles, enemies, creep, bombs, lasers, walls; shoots the nearest target along its aligned or dominant axis), `room_controller.py` (§9 modes except `NEEDS_BOMB`), `strategy/scripted.py`, `damage.py`, `controller.py`.
- The bridge takes any `bridge.server.Controller` (`act`, `on_event`, `take_commands`, `user_command`, `status`); `PatternController`, `AgentController` and the eval's `EvalController` implement it.

### M3 — Demos and behavior cloning
- Collect keyboard demos with Isaac. Train BC (in WSL2), export to `.npz`, run in the real game.

**Decisions (2026-12-17):**
- **Demos:** about 3 hours of human play first (Isaac, normal, Basement 1–2 plus Caves, random seeds), then more where the policy is weak. Never on eval seeds: `bridge.server` warns in the terminal and on screen when a run starts on one. Recording starts on mod 0.3; sessions are re-encoded after the schema review.
- **Scope:** BC learns only the low level: frames where the room controller is in COMBAT (§2.1). `PolicyCombat` replaces `BaselineCombat`; the scripted mid and high levels are shared.
- **First in-game test (2026-12-18, 10 rooms, `m3-first-prev-false`): 5/10 cleared, ~6 hits per room** (the scripted bot on the same 10 challenges: 30/30 over 3 runs, 0.40 hits per room). It stood still on 84% of combat steps. Cause: the copycat problem through the player's velocity, not just the previous-action input. Velocity is the result of the last key held, and when standing still the human stayed still 89% of the time, so the policy learned "still → stay still" (98%) and started moving on only 11% of the steps where the human did (`start recall`, now in `summary.md`). Removing all self-motion (`model.self_motion = false`: own velocity, previous action, and the relative part of enemy/projectile velocities) leaves move accuracy at 29%, no better than always predicting "none": with ~1 hour of demos, movement isn't predictable from the scene alone. Weighting the steps where the human changed action 5× (`train.change_weight`) raised start recall to 46–64% (23% false starts), but those policies cleared fewer rooms (table below), so the default stays 1. Hiding the previous action made the shoot head flip direction on 23% of steps (human 6%), matching the "shoots randomly" report; with it, 8%.
- **Room-eval results so far**, each a single run of the first 10 of the 50 challenges in `rooms.toml`. On those same 10, the scripted bot cleared 30/30 over 3 runs at 0.40 hits per room. (Its full baseline: 3 runs of all 50 challenges, 49 scored per run, 140/147 cleared, 0.92 hits per room.)

  | policy (`runs/<name>`) | data | settings | cleared | hits/room |
  |---|---|---|---|---|
  | `m3-first-prev-false` | m3-first (52k) | prev_action off, change_weight 1 | 5/10, 5/10 (two runs) | 6.1, 5.6 |
  | `m3-cw5-prevon` | m3-first | prev_action on, change_weight 5 | 0/10 | stopped firing |
  | `m3-cw5-prevoff` | m3-first | prev_action off, change_weight 5 | 1/10 | 6.8 |
  | `m3v2-cw10-prevoff` | m3-v2 (79k, with takeovers) | prev_action off, change_weight 10 | 2/10 | 6.1 |
  | `m3v2-cw20-prevoff` | m3-v2 | prev_action off, change_weight 20 | 2/10 | 6.1 |

  **Default (2026-12-19): `m3-first-prev-false`** (schema v5), replaced the same day by **`m3-first-v6`**: the same data (`data/bc/m3-first-v6`, the same 52k samples and split) and settings, retrained after the schema v6 velocity fix. Offline it matches (val move accuracy 0.708 vs 0.713, shoot 0.798 vs 0.790, start recall 11% vs 11%); it hasn't been run in the game yet. The v5 results below are kept for the record. Its settings are the `train/configs/bc.toml` defaults (prev_action off, change_weight 1). Weighting change steps fixed the offline freeze metrics (start recall up to 0.87) but cleared fewer rooms in the game. Offline metrics have not predicted in-game results here; only the room suite decides. Untested: `m3v2-ref-prevoff`, the default settings on the larger m3-v2 data.
  **Schema v7 (2026-12-21): `m3-first-v7`** is the default: `data/bc/m3-first-v7` rebuilt from the same four sessions (the same 47,024 / 5,470 split; the combat/wait labels shifted slightly, 44,527 / 2,497 train, since the room controller changed), default settings. Best epoch 11: val move accuracy 0.707, shoot 0.799, start recall 10%, in line with `m3-first-v6` (0.708, 0.798, 11%). Not run in the game. `data/bc/m3-first-v6` is archived (`data/bc/_archive/schema-v6/`); the `m3-first-v6` policy still loads, upgraded.
- **Built as (2026-12-18):** `agent/policy_combat.py` (`PolicyCombat`: the room controller's `combat`, moving in WAIT and moving + shooting in COMBAT; greedy by default, `--sample` to sample). The policy reads the encoder's observation, which the bridge passes to every controller through `Controller.on_encoded` before `act`, encoded with the previous action exactly as the demos are. The combat-stall watchdog (APPROACH) stays scripted and applies to both fighters. `--policy` on `agent.run`, `eval.run_rooms` and `eval.run_eval`; results record `low_level`.
- **Data:** human demos only. Scripted-bot logs are for eval and debugging, not training (copying the bot would copy its weaknesses).
- **Room suite:** built in M3 (§14.1): fixed fights against common Basement enemies plus the Basement bosses, with the scripted bot recorded as its baseline.
- **Scripted fixes:** room-controller and strategy bugs are still fixed; the scripted fighter's dodging is frozen. Re-run the baseline after any change to the shared levels.

- **Full room suite (2026-12-19, `eval/baselines/rooms-bc/`):** 3 runs of `m3-first-prev-false` (schema v5): **70/147 cleared (48%; normal rooms 70/117, bosses 0/30), 4.91 hits per room**, 74 deaths. The scripted bot: 140/147, 0.92 hits per room. Both gaps p < 0.001. This is the M4 bar; 88/147 or more would beat it on clears (Fisher p < 0.05).
- **Floor suite:** not run yet (open: run once or waive; BC dies in every boss fight, so it can't leave Basement 1).

**Exit:** BC policy evaluated on both suites vs. the scripted baseline (§14.3). Floor suite: 3 runs, compared with `eval.aggregate`.

### M4 — JAX simulator v1 and PPO
- §11 state, building blocks, physics, randomization; schema parity tests; throughput benchmark.
- PPO from scratch in the sim (sanity check), then BC-initialized PPO.
- Calibration from demo logs.

**Decisions (2026-12-19):**
- **Sim v1 scope:** 1×1 rooms only, randomized rocks, pits and closed doors. Archetypes: chaser (contact), erratic fly, stationary shooter with an aimed, telegraphed shot, then hopper (landing zone). Spread/ring emitters next, then charge weapons and boss-like cyclers.
- **PPO:** from scratch first; BC-initialized PPO afterwards as a comparison.
- **Reward:** the §13.2 defaults. The damage term is 0.01 per point with the room's HP scaled to 100, so dealing all of it is worth 1.0 in total.
- **Compute:** the laptop GPU (RTX 3080 Laptop, WSL2). Decide on the L40S VMs after measuring PPO throughput.
- **Real-game check:** as soon as a from-scratch policy clears easy sim rooms: `eval.run_rooms --only 10`, then `--repeat 3`.

**Built as (2026-12-19), steps 1–2:**
- `sim/`: `config.py` (measured constants, `SimConfig` randomization ranges and reward; no JAX), `state.py` (`State`, a NamedTuple of fixed-size arrays: player, 16 enemies, 64 projectiles, 32 tears, the 15×9 tile grid), `room.py` (layouts, solidity, box-vs-tile movement, flood fill), `env.py` (`reset(key, cfg)`, `step(state, action, key, cfg)`; jit and vmap safe, one step = 2 game updates), `obs.py` (the §7 observation in JAX), `raw.py` (a sim state → the mod's raw `obs` message, NumPy only).
- Archetypes: chaser, fly, shooter and hopper (added 2026-12-19). The hopper rests, then hops toward a spot near the player at constant speed (rest, hop duration, range and aim error randomized from the logged Hoppers and Trites: ~16-update hops of ~70 units, ~12 updates of rest). Real hoppers stay tangible and show nothing while hopping; 30% of sim hoppers are instead `ghost` jumpers (Monstro, leapers): intangible in the air, reported as `jumping` + `is_intangible` with an arc `height`, and they hurt only on landing. Walkers are stopped by rocks and pits, flyers only by walls; tears and projectiles cross pits but not rocks. Walkers and shooters spawn only where the player can reach them (flood fill), at least 3 tiles away.
- **Parity:** `tests/test_sim_parity.py` converts random sim states (default rooms, dense rooms with up to 16 enemies, more than 32 live projectiles, the player at each room edge) to raw messages, encodes them with `bridge.encode.Encoder`, and requires every observation field to match `sim.obs.observe` within 1e-4. Breaking the relative-velocity formula in `sim/obs.py` fails it.
- **Velocity units (measured, `docs/spikes.md` "M4: sim constants"):** only the player moves 2 × `Velocity` per update; NPCs, projectiles and tears move 1 × `Velocity`. The encoder used to scale them all by 2, so encoded enemy and projectile velocities, `tca` and `dca` were off. **Fixed as schema v6** (§7.1) before any PPO training; the sim keeps velocities in world units per update and `sim/obs.py` divides by the tile size. The default BC policy was retrained on v6 as `m3-first-v6`.
- **Throughput (first measurement):** about 7M decision steps per second on the laptop GPU at 16,384 parallel envs (3M at 1,024), including the observation, random actions, no policy. The policy network will dominate PPO's cost.
- **PPO (`train/ppo.py`, 2026-12-19):** PureJaxRL-style: `n_envs` sim rooms with auto-reset, a jitted `lax.scan` rollout, GAE (γ 0.99, λ 0.95), clipped PPO (0.2) with value clipping, entropy 0.01, Adam 3e-4 annealed to 0. The network is `agent/policy_net` with the new value head (`forward_value`); BC exports load without one and `add_value_head` adds it (`ppo.init`). Input normalization is fixed from a random-play rollout. A greedy sim eval on 512 fixed rooms every 25 updates writes `policy.npz` (latest) and `best.npz` (most clears, then fewest hits). `prev_action` is on for PPO: the copycat trap was an imitation problem.
  - *Time limit (fixed after `ppo-v12-400m` started):* GAE used to treat the sim's `max_steps` like a clear or a death (bootstrap 0), so running out the clock looked like a penalty-free ending. Now only clears and deaths are terminal; a cut-off room bootstraps from the value of its own last observation (`gae(..., terminated, truncated, boot_values, ...)`), and `timeout_rate` is logged. Runs up to and including `ppo-v12-400m` were trained the old way; their `config.json` has no `git` key.
- **First PPO run `runs/ppo-first` (2026-12-19, from scratch, default sim, 20M decision steps, ~5 min at ~64k steps/s on the laptop GPU):** greedy sim eval rose from 58% clears / 1.66 hits per room (update 25) to 86% / 0.88, still improving when the learning rate reached 0. On the same 1024 fixed sim rooms (`train.sim_eval`): **PPO 85.9% cleared, 0.91 hits per room, 3.6% deaths; BC `m3-first-v6` 36.9%, 3.96, 41.3%.** For reference, near-random play (update 8) cleared ~55% of training rooms, so default sim rooms are on the easy side. Real-game check pending.
- **Real game, first 10 room challenges (2026-12-19):** `ppo-first` 6/10, 3.9 hits per room (`eval/results/20261219-141627-ppo-first`); **`ppo-100m` (100M steps, sim 99% clears, 0.14 hits per room) 8/10, 2.0 hits per room** (`20261219-143145-ppo-100m`; deaths on r009 and the Loki boss, r010). BC on the same 10: 5/10 at ~6; scripted 30/30 at 0.40. User: the 100M policy visibly responds to its surroundings and aims, but struggles in unfamiliar layouts and with contact damage. The sim/real input gap behind this is in `docs/spikes.md` ("M4: first PPO policy in the game"). Next (decided): randomize the inputs the sim can't model, add poop, fires and spikes.
- **Sim v1.1 (2026-12-19), after the first real-game tests:**
  - *Input randomization:* soul hearts (lost first), active item and charge, player hitbox radius, boss and champion flags (with 3–8× / 1–2× HP), projectile height, fall speed and acceleration and the curved flag (input only: sim shots fly straight), the reported room shape (layout stays 1×1) and elapsed room time. Player stat ranges widened to cover the suite's items.
  - *Poop, fireplaces, spikes:* poop blocks walkers, tears and shots until 4 tear hits break it (grid State 0→250→…→1000 in the logs); fireplaces block the same way, have 5 HP (every variant in the logs) and burn on contact for half a heart; spikes cost a full heart while stood on. In the raw message, poop and spikes are grid cells and fireplaces type-33 entities, as the mod reports them. Red fires that shoot aren't modeled yet.
- **Sim v1.2 (2026-12-19), busier rooms:** 1–7 enemies (was 1–4), more shooters (25%), shots every 30–80 updates (was 40–90), and shooters now fire single aimed shots (50%), spreads of 2–5 shots (30%) or rings of 4–8 (20%). Enemy hitbox radius 8–24 (was 11–17) and elapsed room time 0–60 s (was 0–10 s), because real fights ran past what the sim reported. Measured against the first-10-room session with `ppo-100m` playing both: **enemies per combat step real 3.38 / sim 3.46 (v1.1: 2.2), projectiles 1.32 / 1.20 (v1.1: 0.23)**; no real room-time value and 6% of real enemy rows (was 25%) fall outside the sim's range. Poop, spikes and closed doors show up in the view far more often in the sim than in the real suite (shootables 84% vs 10%): more variety on purpose.
- **`ppo-v11-100m` (sim v1.1, from scratch, 100M steps; best at update 675), `train.sim_eval` on 1024 fixed rooms:** on v1.2 (busy) rooms, v11 69.3% cleared / 1.61 hits per room / 8.9% deaths, `ppo-100m` 64.9% / 2.13 / 16.5%, BC 13.7% / 5.54 / 56.7%. On v1.1 rooms (v1.2's busier settings undone): v11 90.6% / 0.57 / 1.7%, `ppo-100m` 92.0% / 0.93 / 5.7%, BC 25.6% / 5.02 / 49.6%. v11 takes fewer hits and dies less, but clears more slowly (157 vs 113 steps per room). `ppo-v12-100m` (v1.2, from scratch) is training. **Real game, first 10 challenges: 7/10, 1.7 hits per room** (`eval/results/20261219-152824-ppo-v11-100m`; boss 1/2; timeout on r006, deaths on r009 and r010) vs `ppo-100m` 8/10 at 2.0. User: clearly the most intelligent-looking policy so far.
- **`ppo-v12-100m` (sim v1.2, from scratch, 100M steps; best at update 750 of 762, still improving):** busy rooms 73.1% / 1.23 hits per room / 6.6% deaths (v11 69.3% / 1.61 / 8.9%); v1.1 rooms 87.6% / 0.59 / 1.7% (v11 90.6% / 0.57 / 1.7%). Better where it trained, about even elsewhere. **Real game, first 10 challenges: 9/10, 1.6 hits per room** (`eval/results/20261219-155808-ppo-v12-100m`; all 8 normal rooms, boss 1/2, the one death on r010), the best PPO result so far; the user saw an improvement. Continued as `ppo-v12-400m` (300M more steps from its `best.npz`, lr 1.5e-4).
- **`ppo-v12-400m` (2026-12-19, 300M steps from `ppo-v12-100m`, lr 1.5e-4, ~65 min at ~77k steps/s; best at update 1975):** busy rooms **90.5% / 0.47 hits per room / 1.3% deaths** (v12-100m 73.2% / 1.23 / 6.7%); v1.1 rooms 96.6% / 0.15 / 0.4%. The final `policy.npz` is the same (90.3% / 0.46). Candidate for the full room-suite measurement.
- **Sim/real ranking so far (first 10 challenges, one run each):** hits per room rank the same in both: BC (sim 5.5, real ~6) > `ppo-first` (real 3.9) > `ppo-100m` (2.1, 2.0) > v11 (1.6, 1.7) > v12 (1.2, 1.6). Clears agree except v11 (7/10) vs `ppo-100m` (8/10), a one-room difference. To be redone on full-suite results.
- **Full room suite, `ppo-v12-400m` (3 runs, 2026-12-19, `eval/baselines/rooms-ppo/`): 124/147 = 84% cleared (BC 70/147, scripted 140/147), bosses 18/30 (BC 0/30, scripted 26/30), 1.47 hits per room (BC 4.91, scripted 0.92).** vs BC: Fisher p < 0.001, permutation p < 0.001. Full-suite ranking agrees with the sim (busy rooms: PPO 90.5% / 0.47, BC 13.7% / 5.54). **M4's exit is met.** Still behind the scripted bot (p = 0.003 clears, 0.005 hits). The failures cluster on enemies the sim lacks: invulnerable or shielded ones (Host 0/3 timeouts, Death's Head, Knights) and straight-line chargers (Chargers, Dingle 0/3, Famine 0/3), plus Needles and Reap Creep. Next sim mechanics: vulnerability phases and charging.
- **Sim v1.3 (2026-12-19), chargers and guards** (measured in `docs/spikes.md`, "Chargers, Host and other guarded enemies"; no schema change, the encoder already had `is_invulnerable` and `attacking`):
  - *Charger* archetype (15% of enemies): wanders along the axes (1.5–3 units/update, turning on a timer or at walls). When rested and the player is lined up on an axis (within 12–30 units, at most 150–400 away), it charges that way at 5–14 (Charger 6.2, Famine 18) until a wall, shown as `attacking`, then rests 15–45 updates.
  - *Guards* on any enemy (20%): TIMED (closed 40–150 / open 30–90 updates; 7%), NEAR (shooters only, Host-like: opens for 30–90 updates when the player comes within 100–220 and fires soon after; 7%), NEVER (can't be hurt, doesn't count for the clear and dies with the room, like Death's Head; 6%; never enemy 0). Closed guards absorb tears without damage, hold their fire, and show `is_invulnerable`.
  - `ppo-v12-400m` on 1024 v1.3 rooms: 84.4% / 0.99 hits per room (v1.2 rooms: 90.5% / 0.47); all-charger rooms 89.2% / 1.59; guard-heavy rooms (90% guarded) 63.8% / 1.98.
- **Timeout fix (`c671dda`: time-limit cut-offs bootstrap instead of ending the return) retrained as `ppo-v12-500m-boot`** (100M steps from `ppo-v12-400m`, v1.2 rooms, lr 1e-4; best at update 475): on 1024 v1.2 rooms 929 cleared / 14 deaths / 81 timeouts (400M: 921 / 13 / 90). In timed-out rooms both keep away (nearest enemy 3.2–3.4 tiles vs 2.3–2.4 when clearing) and many deal no damage in the last 20 s (500M 34, 400M 37). The fix barely changed this: the policy can't see the clock (room time starts randomized), so the flaw made stalling only slightly cheaper. The rest is hard rooms (shooters left in 55 of 81) and the reward balance: −0.001 per step against −1 per hit. v1.3 rooms: 84.1% / 0.96 (400M 84.4% / 0.99). Training on v1.3 from it: `ppo-v13-200m` (200M steps, lr 1e-4).
- **`ppo-v13-200m`** (200M steps on v1.3 from `ppo-v12-500m-boot`, ~47 min; best at update 1050), clear / hits per room / deaths on 1024 rooms vs its start: v1.3 **88.1% / 0.54 / 1.0%** (84.1% / 0.96 / 3.1%); v1.2 90.8% / 0.32 / 0.6% (90.8% / 0.41 / 1.5%: no loss on the old rooms); all chargers 92.6% / 0.93 / 1.8% (90.1% / 1.56 / 6.1%); guard-heavy 71.6% / 0.96 / 3.9% (64.8% / 1.85 / 9.5%). Hits roughly halved against chargers and guards. Timeouts remain the main loss: 11% of v1.3 rooms, 25% of guard-heavy ones. **Real game, full suite (3 runs, `eval/baselines/rooms-ppo-v13/`): 133/147 = 90%, bosses 23/30, 1.33 hits per room, 11 deaths / 3 timeouts** vs ppo-v12-400m 124/147, 18/30, 1.47, 18 / 5 (Fisher p = 0.16, permutation p = 0.55: better on every count but not a clear difference with 3 runs). Fixed: Loki, Host (with the controller fix), Dingle, Death's Head, Famine; worse: Knights r022 1/3 (two timeouts); still failing: Reap Creep r035 0/3, Needles r026 1/3. Scripted is 140/147, 0.92. Sim and real agree: the policy that ranks first in the sim ranks first in the game.
- Tests: 16 dynamics tests in `tests/test_sim.py` (movement against `agent/physics.py`, walls, rocks and pits, tears, fire rate, contact damage and invincibility, the shooter's telegraph, death, timeout, projectile slots, the hop cycle, ghost hoppers untouchable in the air) and 13 parity tests (including all-hopper rooms with airborne ghosts). They need JAX, so they run in WSL (`~/.venvs/tboi-agent/bin/python -m pytest tests/test_sim.py tests/test_sim_parity.py`) and are skipped on Windows.

**Exit:** the sim-trained policy improves on BC in the real-game room suite, and sim/real rankings agree.

**Closed (2026-12-20).** Met by `ppo-v12-400m` (124/147 vs BC 70/147, p < 0.001; sim and real rank BC < PPO) and confirmed by `ppo-v13-200m` (133/147, the best sim policy is also the best real one). Not done, and dropped: BC-initialized PPO (from-scratch PPO beat BC by a wide margin) and a separate calibration pass (sim constants were measured from logs as each mechanic was built, `docs/spikes.md`). The best fighter going into M5 is `runs/ppo-v13-200m/best.npz`.

### M5 — Real-game loop
- `takeover` / DAgger collection, fine-tuning, a failure triage routine (missing sim mechanic vs. missing demo coverage).

**Exit:** a repeatable improve → evaluate loop, with metrics tracked across checkpoints.

**Prep built before M4 closed (2026-12-19), none of it tied to which policy M4 picks:**
- *Takeover collection* (§5.1, §12.4): `python -m eval.run_rooms --suite eval/suites/rooms-train.toml --policy runs/<run> --takeover` (refused on eval suites: corrections there leak, and assisted results aren't a measurement) or `python -m agent.run --task play --policy runs/<run> --takeover` (warns on eval seeds). Sessions go to `data/takeover/`; the status line shows `control+takeover: YOU` while you own it; room-eval summaries flag assisted challenges.
- *Dataset and fine-tuning:* `python -m train.dataset data/demos data/takeover --name <n>` keeps corrections (`source` column, counted in `summary.md`). `train.bc --set train.init="runs/<run>" --set train.anchor_kl=0.1 --set train.correction_weight=3` fine-tunes. The anchor and weight values are untested starting points. Caution: PPO policies see `prev_action`, the input behind the M3 copycat freeze; watch "acc. on change" and start recall in the fine-tune's `summary.md`, and decide in the room suite.
- *Failure triage:* `python -m eval.triage <results dirs>` → `triage.md`. Every bot hit goes in one bucket, in this order: **sim-missing** (creep, lasers, explosions, hazard effects, homing/curved/exploding shots, shooters that move, segmented enemies, invulnerable enemies), **sim-partial** (bosses, dash/charge, arcing shots, stationary contact enemies), **demo-coverage** (a modeled enemy type with < 150 human/takeover steps in the room), **policy** (covered both ways). Enemy behavior is measured from the eval session (moves, shoots, jumps, flies, dashes, boss, segmented, invulnerable), not from a table. Failed challenges list their hits by bucket and, for timeouts, the enemies left alive. Thresholds are heuristics; check a sim gap in the replay before building it.
  - First use, on the 20 first-10 challenges of `ppo-v12-100m` and `ppo-v11-100m` (33 bot hits): **sim-missing 58%** (Poky, invulnerable, 8 hits, all in the r010 boss room; Maw/Clotty, shooters that move, 6; Army Fly segments 2; Boom Fly explosions 2; a Night Crawler curved shot 1), sim-partial 9% (Dip, One Tooth dashes), policy 33% (Attack Fly, Fatty, Boom Fly contact, Mushroom shots). No demo-coverage hits: every modeled type had 2,000+ human steps.
- *Ledger:* `python -m eval.ledger` → `eval/ledger.md` (tracked): every run (kind, parent, data, commit, its own sim eval or BC val accuracy) and real-game results pooled per policy and per challenge set (baseline copies counted once; assisted and human runs left out). `train.sim_eval` now saves its table to `eval/sim_evals/<ts>.json` (tracked), and the ledger ranks the latest one against real results (Kendall's tau on hits per room and clear rate), redoing M4's sim/real check whenever either side changes.

**The loop (proposed; to confirm once M4 has picked a policy):**
1. *Measure* the candidate: `eval.run_rooms --repeat 3 --policy runs/<cand>` (`--only 10` first as a smoke test).
2. *Triage:* `eval.triage <the 3 results dirs>`.
3. *Fix the biggest bucket:* sim gaps → add the mechanic to the sim (with a parity test), continue PPO from the candidate (`ppo.init`), check `train.sim_eval`. Demo coverage or policy → collect takeover corrections on `rooms-train` with the candidate, rebuild the dataset, fine-tune with BC (`train.init`).
4. *Gate:* `train.sim_eval` with the current best and the new policy, then the real room suite (3 runs), `eval.aggregate <best> --vs <new>`. Adopt only if better (paired tests on clears and hits per room) with no regression on bosses.
5. *Record:* `eval.ledger`; commit `eval/ledger.md` and the `eval/sim_evals/` file.

**Started (2026-12-20).** Start policy: `ppo-v13-200m`. Gate (replaces step 4's significance rule, which 3 runs can't meet for small gains: `ppo-v13-200m` was better on every count at p = 0.16): adopt when the new policy clears more and takes fewer hits per room over 3 runs with no fewer bosses; if clears and hits disagree, or the difference is within one challenge, run a 4th pass before deciding. Report the paired p-values and intervals (since 2026-12-22; Fisher and permutation p before that, which missed most real differences: `docs/spikes.md`, "Paired room evals"). First triage (`ppo-v13-200m`, 203 hits): sim-partial 57% (boss patterns 54: Monstro, Dingle, Reap Creep, Famine; dashes 50, Needles 43), sim-missing 32% (explosions 22, moving shooters 14, creep 10), policy 9%, demo-coverage 1%. So the first rounds improve the sim, not demos.

**Deferred, revisit (2026-12-20): PPO in large rooms with passive enemies (r029).** PPO clears `rooms` r029 (`d.749`, LBR 28×16, 6 Chargers + 3 Hives) with 0–2 hits but slowly: 120 s (timeout), 55 s and 98 s for `ppo-v12-400m`; 83 s and 109 s for `ppo-v13-200m`; scripted 47–72 s. The Hives don't chase, so the last ones sit in the bottom-left lobe or far left, 13–17 tiles away, beyond tear range (6.5 tiles) and behind the inner wall. The policy parks in the top-right lobe against that wall. In the timeout run, from step 600 to 1800, 85% of its shots went south into the wall, and only 3% of shots had an enemy in their lane (47% in the room's first 300 steps). Cause: the sim is 1x1 only (`shape_other_prob` changes only the shape flag), so the policy has never seen a wall between itself or an enemy more than about 12 tiles away. In r029, 73–96% of steps had one. The `COMBAT_STALL` watchdog (`agent/room_controller.py` `_combat`, shared by both fighters, M3) doesn't catch it, because it needs 60 steps without moving a tile and the policy keeps drifting. In the timeout run it never fired (1799/1799 steps `combat`). In other runs `approach` fired for 29–50 steps, then ended when anything took damage, such as a Hive's fly. Room shape alone isn't the cause: r027 (also LBR) has enemies that come to Isaac, and PPO beats the scripted bot there. Across the suite, PPO lost 12 of 61 non-1x1, non-boss runs, against 1 of 39 for the scripted bot; several of those are deaths in 2x1/1x2 rooms, a separate issue. Two fixes, neither done:
- *Quick:* a "no progress" trigger for the watchdog: no enemy HP lost for about 90 steps, or every target out of tear range or line of sight, even while moving. Approach would end only when a target is in range and in line of sight. Apply it with a trained policy only, or re-run the scripted baseline's 3 evals.
- *Sim v1.4:* larger and L-shaped layouts (§11.3), chasers that follow a distance map instead of moving straight toward Isaac (`sim/env.py` `chase_v`; straight-line chasers would pile up on an L's inner corner), and a passive wanderer type that spawns far or around a corner. Measured on the 3080 (20 updates, plain 28×16 box): the sim alone is 1.4× slower, full PPO only 3% slower (the network dominates). The distance map adds a flood fill per step: benchmark it. The real costs: longer episodes and sparser reward (timeouts 28% → 44% early in training; `max_steps` 600 = 40 s is below what r029 needs), parity cases for out-of-room tiles in L rooms (`sim/raw.py`, `tests/test_sim_parity.py`), fixed input stats from a 1x1 policy when fine-tuning, and `train.sim_eval` rooms no longer comparable unless 1x1 stays as its own set. No schema change. Plan on roughly 1.5–2× the steps (an estimate) and fine-tune from v12/v13.

**Direction (2026-12-20), with the goal of full runs in mind.** The `rooms` suite comes from Basement, Caves and Depths only (`stage 1/3/5`, StageType 0), so it says nothing about the second half of a run, and triaging its failures tunes the sim toward its 50 rooms. So:
1. *A wide suite pair* (done, below): a held-out eval suite drawn from every floor of a run, which only judges policies and never picks sim features, and a disjoint training suite for triage and takeover. `rooms` stays frozen as the trend line.
2. *Sim features by how common a mechanic is across the whole game* (catalog-wide, weighted toward later floors), built as general mechanics (dash, explosion, creep, laser, pattern boss), not as the enemies that failed.
3. *Sim v1.4, large and L-shaped rooms, first* (see "Deferred" above): a gap visible already, and common in full runs.
4. *Full-floor evals* (`eval.run_eval --policy`) now and then, extended past stage 3 later.
5. Other characters and Greed mode: nothing built now; different attacks belong with M6.

**Step 1 done (2026-12-20): wide suites.**
- `eval.catalog --floors full` (default) harvests 43 floors per run: stages 1–6 in all five StageTypes (console `stage N`, `Na`, `Nb`, `Nc`, `Nd` = StageType 0, 1, 2, 4, 5; verified from `new_level`), Womb 7–8 (0, 1, 2, 4), Blue Womb 9, Sheol/Cathedral 10, Dark Room/Chest 11. Not the Void (its rooms come from other floors' files) or Home. 10 runs: 5,194 normal and 373 boss room entries. **Start a harvest from an unseeded run:** `restart` keeps a seeded run's seed (any eval leaves one), so every run repeated one seed; the harvest now stops when a seed repeats.
- `eval.room_suite --floors full`: challenge i goes to chapter ((i − 1) mod 6) + 1 (chapters: 1–4 = stages 1–8 in pairs, 5 = Blue Womb and Sheol/Cathedral, 6 = Dark Room/Chest), then a random floor of it, room and curse-free seed; items 2 per chapter. Holdouts are per floor: room = (stage, StageType, goto), seed = (seed, stage, StageType), because one harvest run shares its seed across all floors.
- `eval/suites/rooms-wide.toml` (eval, `--rng 0`, holdout `rooms`): 60 challenges, 10 per chapter, 31 floor kinds, 40 on alt floors, 11 not 1×1, 12 bosses (Satan, It Lives, Mom, Bumbino, Beelzeblub, The Lamb, Mother, Brownie, Gurdy, Clog, ???, one unnamed). `rooms-wide-train.toml` (train, `--rng 1`, holdout both): 120 challenges over 36 floor kinds; no room or (seed, floor) shared with either eval suite.
- Results now name their suite (`suite`, `suite_fp` per row; `eval/suite_id.py`). `eval.aggregate` refuses to compare runs from different suites; the ledger groups by suite and recognizes older rows by matching `eval/suites`.
- In-game check: the scripted bot on `rooms-wide` r001–r012 loaded every room (no variant mismatch, no setup failure) and cleared 8/12, dying in the Satan and It Lives boss rooms and two chapter 3/6 rooms. Next: `ppo-v13-200m` and the scripted bot on all of `rooms-wide`, 3 runs each.

**Aim (2026-12-20), `eval.triage` "Aim" section, `rooms`, 3 runs each:** tears on target `ppo-v13-200m` 30% of 14,161 (37% without r035, where Reap Creep drew 3,102 tears at 4%), scripted 43% of 10,903. Within 2 tiles they match (47% vs 45%). At 2–4 tiles PPO hits 22% vs 44%: only 35% of its shots there have an enemy lined up (scripted 66%), though lined-up shots land about as often (53% vs 63%). PPO also fires 4× as many tears from 4+ tiles (2,975 vs 753), at 2–7%. So PPO's aim is fine; at mid range it shoots while moving instead of stepping into line, which the scripted bot does by design. Clear times are still equal, since missed tears cost nothing. Decided (2026-12-20): no miss penalty for now (it would teach holding fire, and timeouts are already the sim's main loss); recheck aim after the large-room sim, which targets the long-range case.

**Sim v1.4 (2026-12-20): large and L-shaped rooms** (item 3 of the direction above; the "Deferred" r029 note).
- *Layouts:* every room sits in a fixed 28×16 grid: 1x1 (15×9), 1x2 (15×16), 2x1 (28×9), 2x2 and the four Ls (28×16), measured from logged grids (`config.LAYOUTS`, `layout_tiles`). An L's cut-out quarter (13×7 behind a wall at col 13/14, row 7/8) is `VOID`: solid to everything, but floor in the raw grid and the encoder, as the game reports it. Padding past a smaller room is `OUTSIDE`: wall in the observation, cropped from the raw message, as the encoder treats off-grid tiles. Door slots: the middle of each 13-tile wall segment, moved onto an L's inner walls. `shape_probs` (1x1 0.45, 1x2 0.08, 2x1 0.08, 2x2 0.11, each L 0.07); the narrow shape flags are still reported on 5% of 1x1 rooms (input only). No schema change.
- *Chasers* follow an 8-connected walking-distance field to the player's tile (`room.walk_field`, once per decision, 48 iterations, no corner cutting), straight at the player when the field shows no detour. Checked: straight chasers do reach the player around an L's corner (sliding along the wall gets them there, contrary to the Deferred note's guess), but a wall straight across the path with its gap to one side stops them 6.8 tiles away; the field gets there.
- *Wanderers* (new archetype 5, 8% of enemies, Hive-like, raw type 22): walk the axes at 0.8–2.2 like a charger that never charges, ignore the player, spawn at least 6 tiles away when the room allows. Big rooms get 0–3 extra enemies. `max_steps` 900 (60 s).
- Throughput: PPO ~42k steps/s (v1.3 ~77k), with the game running an eval on the same GPU.
- `ppo-v13-200m` on 1024 v1.4 rooms: 78.6% / 0.57 hits / 2.2% deaths, 358 steps per room (v1.3 rooms: 88.1% / 0.54); big rooms only: 68.7% / 0.66 / 2.7%, 455 steps. The loss is time, not hits. Training `ppo-v14-200m` (200M steps from `ppo-v13-200m/best.npz`, lr 1e-4).

**Sim v1.5 (2026-12-20): creep** (measurements in `docs/spikes.md`, "Creep").
- Three kinds: damaging (hurts like contact, iframes apply), slowing (accel × 0.5–0.85 per room) and slippery (low friction: same top speed, long slide). Two sources: 12% of walking enemies leave a trail (a blob of radius 9–30 every 6 updates, lasting 40–120 updates; kind damaging/slowing/slippery 0.6/0.25/0.15), and 15% of rooms have 1–4 permanent puddles (radius 20–48) at least 2 tiles from the spawn. Up to 32 blobs; when full, the oldest is replaced. Creep shows in the hazard rows as the encoder reports it (sorted by distance minus radius); there is no type feature, so no schema change.
- `ppo-v15-200m`: 200M steps from `ppo-v14-200m/best.npz`, chained after v14.

**Sim v1.6 (2026-12-20): enemies that shoot while they move, bigger bosses** (from the triage of `ppo-v13-200m` on `rooms-wide`, 3 runs, 387 hits).
- Triage before v1.6 (creep then counted as missing): boss patterns 122 hits (sim-partial), dashes other than axis charges 51, creep 43, shooters that move 27 (14 challenges), homing shots 22, segmented enemies 21, explosions 19. 38% of hits sim-missing, 50% sim-partial.
- Measured over eval logs (34,802 enemy shots, `docs/spikes.md`): 57% of non-boss shots and 41% of boss shots are fired while the shooter moves; the sim had none. Boss size by type p50 13-80, half 20+. Volleys up to 12-18 shots for some bosses (Monstro p50 13).
- *Armed movers:* chasers, flies, hoppers and chargers carry a gun with probability 0.3 (bosses 0.85): the shooters' volley patterns and period on their own timer, with the `attacking` telegraph; armed hoppers fire on landing. Wanderers never shoot.
- *Bosses:* radius 16-36, rings of 6-12 and spreads of 3-7 shots (`SHOTS_MAX` 12). Still no scripted attack phases.
- Triage labels now count creep and moving shooters as modeled; re-triaged v13 wide: sim-missing 20%, sim-partial 55% (boss patterns 145, other dashes 63), policy 16% (creep 43: v15 is trained on it).
- `ppo-v15-200m` on 1024 v1.6 rooms: 87.7% / 0.65 hits / 1.7% deaths (v1.5 rooms: 87.6% / 0.47). Training `ppo-v16-200m` from `ppo-v15-200m/best.npz`.
- `ppo-v16-200m` on the same 1024 v1.6 rooms: 87.0% / 0.61 hits / 2.0% deaths (v15 87.9% / 0.65 / 1.7%; v14 79.3% / 1.27 / 6.5%). A small gain: 200M steps of fine-tuning barely moved it (its in-training eval read 0.43 hits, on fewer rooms). Real-game evals queued after v15's.
- `ppo-v14-200m` in the game (3 runs each): rooms-wide 134/177 cleared, 10/33 bosses, 2.05 hits per room (v13 135/177, 10/33, 2.18; scripted 142/177, 16/33, 1.65; r040 left out); rooms 136/147, 1.28 (v13 133/147, 1.33: p 0.68 / 0.82). Its sim gain over v13 (v1.5 rooms: 80% vs 71% clears, 1.15 vs 1.33 hits) didn't carry over.

**Sim v1.7 (2026-12-20): boss movesets** (measurements in `docs/spikes.md`, "Boss movesets").
- Why: boss patterns are the largest triage bucket (145 of 387 v13 wide hits). Of 627 logged boss contact hits, 35% came just after the boss was in the air (a jump landing), 25% in a dash (> 6 units/update), 34% while it walked. Boss hits are 62% contact, 38% shots (a third of those homing). Bosses go through ~5 NpcStates per fight, spend 45% of the time in attack states, and 68% of fights get minions spawned. Speed and fire rate don't change with HP, so there are no HP phases.
- *Moves:* a boss acts as its archetype for 20-80 updates, then winds up (`attacking`, its telegraph) and does one move it knows (each with probability 0.5-0.65, at least one): **slam** (14-48 updates in the air, intangible, flies to a spot near the player, stops dead; armed bosses land with a ring of at least 6), **dash** (straight at the player in any direction, 6-13 units/update, 10-36 updates or a wall), **burst** (2-5 volleys of its pattern standing still, 8-20 updates apart; armed bosses only), **summon** (1-3 flies or chasers from its body into free slots, 2-6 per boss; they count for the clear). Fields `en_moves/move/mnext/mtimer/mcount/summons`; no schema change.
- In the air the raw NpcState is JUMP even if also attacking (one state); the sim's `attacking` is masked the same way.
- Sim mix (boss-only rooms, idle player): base 65%, windup 17%, slam 8%, burst 8%, dash 2%; airborne 13%, > 6 units/update 5% (logged 8.5% / 8.2%).
- `ppo-v16-200m` on v1.7: 1024 default rooms 86.5% / 0.72 hits / 3.1% deaths (v1.6: 0.61); boss-only rooms (1-3 enemies) 67.2% / 1.55 / 7.4% vs 69.2% / 0.95 / 3.7% with the moves off.
- `ppo-v17-200m` (200M steps from `ppo-v16-200m/best.npz`, lr 1e-4, ~1 h) on the final v1.7 (base 20-80 updates, dash 0.65): 1024 default rooms 88.1% / 0.60 hits / 2.1% deaths vs v16 86.8% / 0.75 / 2.8%; boss-only rooms 69.8% / 1.26 / 6.2% vs v16 67.3% / 1.63 / 7.9%. Real-game evals queued after v16's.
- **Real game, rooms-wide (3 runs each, r040 Mother dropped: v13 and scripted scored it "empty" before the trapdoor fix): `ppo-v17-200m` 140/177, bosses 16/33, 1.86 hits per room** (`eval/baselines/rooms-wide-ppo-v17/`); v16 138 / 13 / 2.04; v15 137 / 14 / 1.98; v14 134 / 10 / 2.06; v13 135 / 10 / 2.18; scripted 142 / 16 / 1.65. vs v13: Fisher p = 0.61, permutation p = 0.17; vs scripted p = 0.90 / 0.33. **Adopted as the best policy** under the M5 gate (more clears, fewer hits, no fewer bosses than v13). `rooms`: v14 136/147 (1.27 hits per room), v15 137/147 (1.17); v17 not run yet.
- Triage across v13-v17 wide: policy-bucket hits 60 → 75 → 41 → 33 → 21; the rest is the sim: boss patterns 110-122 hits per 3 runs, dashes 43-63, stationary contact (Eye, Vis Versa) 22-38, homing 20-24, segmented 21-25. Lost by every fighter in every run: Satan, It Lives, Bumbino, Hush (r035), Mother, and Vis Versa's room (r009); v17 also loses The Lamb, r024 (Monstro II) and r027 (Whipper) 0/3 where scripted wins 2-3/3. r015 (Mom) "left" outcomes are deaths revived by Judas' Shadow in another room.
- Sim tests: the two sim test files clear JAX's compile cache per module; together they hit WSL's memory-map limit (65530) and LLVM failed with "Cannot allocate memory".

**Sim v1.8 (2026-12-20): rock corridors with Hosts, and a cost for wasted tears** (in the game the policies still struggle to reach Hosts behind rocks, and they keep firing at closed ones).
- *Corridor rooms:* 25% of 1x1 rooms (`corridor_prob`, about 11% of all rooms) replace the scattered rocks with a maze of 1-tile corridors: a binary-tree maze on the floor tiles with even offsets (4 x 7 cells, all connected), rock pillars between cells, and each wall between two cells kept with probability 0.6-1.0 (`corridor_keep`; gaps make loops). Mirrored at random; no pits (one would seal a corridor). Each enemy there is a Host (stationary shooter, NEAR guard) with probability 0.5, spawned at least 6 tiles from the player when it can be, so reaching a line of fire takes a path.
- *Wasted tears:* `reward_blocked` = -0.01 per tear absorbed by an enemy that can't be hurt (a closed guard or an unkillable enemy). A landed tear earns about 0.05-0.1; misses cost nothing. `info["blocked"]`; `train.sim_eval` reports wasted tears per room.
- No schema change (rocks and guards were already observed: `is_invulnerable`, the tile window).
- `ppo-v17-200m` on v1.8 (1024 rooms): corridor rooms only 35.1% cleared / 0.92 hits / 5.5% deaths / 6.6 wasted tears (v13 29.7% / 1.47 / 9.0% / 9.4); with 3 minutes instead of 60 s still 38.5%, so it gets stuck rather than runs out of time. Corridors without Hosts 56.4%; Hosts with pillars only 57.0%. Default rooms 83.3% / 0.61 vs 88.1% / 0.60 with corridors off.

**Sim v1.9 and schema v7 (2026-12-20): lasers, bombs, exploding flies, a path hint, and shaping for getting unstuck** (measurements in `docs/spikes.md`, "Lasers and bombs"). In the logs, lasers are 20% of bot hits (496 of 2,521) and explosions 7% (177). The triage had counted laser hits as enemy contact, since their source is the enemy that fired.
- *Lasers:* 20% of stationary shooters (`laser_shooter_prob`) and 12% of armed movers (`laser_armed_prob`) fire a laser instead of shots, after a 10-30 update telegraph. Bosses can learn a fifth move, **laser** (probability 0.35): a windup, then one beam at the player while the boss stands still. A beam starts at the enemy and runs along the nearest axis (70%) or straight at the player. It passes over rocks and pits and stops 16 units past the first wall or door tile. It lasts 20-40 updates and is 16 units thick (85%) or 5 thin, as variants 1 and 2 are in the game. It hits when the player's hitbox touches it: a half heart, or a full heart from a boss. Up to `LZ_MAX` = 4 at once. The observation has had laser rows since v3, and `sim/raw.py` produces them for the parity test.
- *Troll bombs:* 8% of shooters and armed movers (`bomber_prob`) drop a troll bomb instead of firing. It lands 20-140 units from the player, in a random direction (on the bomber if that spot is solid). The fuse is 28-34 updates, or 55-65 for 20% of bombs. The blast is 75 units: 30% of bombs take a full heart, the rest a half heart. Up to `BM_MAX` = 4. Bomb rows (with age) have been in the observation since v3.
- *Exploding flies:* 25% of flies (`explode_prob`) explode when killed, hurting the player within 75 units for a half heart. The observation has `explodes_on_death` (the raw message calls them type 25, Boom Fly).
- *Path hint (schema v7, §7.1):* the state keeps the player's path features and path length, recomputed after every step.
- *Progress reward:* `reward_progress` = 0.01 × the change in Φ = −clip(D − 3, 0, 20), where D is the walking path length to the nearest enemy in tiles. It is potential-based, so it doesn't change the optimal policy. It pays for closing distance only between 3 and 23 tiles, and it is 0 when an enemy dies or spawns, or no enemy is reachable.
- *Aimless-shot cost:* `reward_aimless` = −0.005 per tear fired with no enemy in its lane: ahead within range + 2 tiles, and within the enemy's radius + tear radius + 20 units of the line. It is aimed at the twirling-and-firing behavior. Misses at an enemy in the lane still cost nothing.
- Triage: laser hits (`DamageFlag` 8) count as modeled, except circular lasers (partial). Explosion hits count as modeled when they come from a Boom Fly or a troll or super troll bomb; others (Ipecac, butt bombs, Kamikaze Leech) count as missing.
- `ppo-v17-200m` on 1024 v1.9 rooms: 76.9% cleared / 1.49 hits / 11.1% deaths / 3.9 wasted tears; with lasers, bombs and exploders off 82.8% / 0.62 / 2.6% (v1.8: 83.3% / 0.61). The new mechanics add about 0.9 hits per room for a policy that has never seen them.
- Training `ppo-v18-200m` from `ppo-v17-200m/best.npz` (upgraded to v7 on load; lr 1e-4, 200M steps) on v1.9, corridors included: about 22k steps/s, 2.5 h (v17's run: about 1 h; the path relaxation costs most of the difference). Its rooms-wide eval (3 runs) is queued after training.

- `ppo-v18-200m` (2.5 h at 22-40k steps/s): in-training eval 81% / 1.04 hits / 6% deaths. On 1024 v1.9 rooms 79.4% / 1.13 / 6.9% vs v17 76.9% / 1.49 / 11.1%.
- Path hint on real sessions (220k observations from three rooms-wide evals): the NumPy field cost 2.35 ms per step (p99 7.4), cut to 0.55 (p99 1.6) by `pathing.field_np`, which gives the same bits. Enemies are present but unreachable in 2.7% of steps, all of them in 14 rooms where enemies really are sealed off: rock walls splitting a 2×1, rock pockets, a fly over pits. Path length p50 3 tiles, p90 5.4; the path is more than 3 tiles longer than the straight line in 1.8% of steps. When the way is open, the hint is within 60° of the enemy 94.5% of the time.

**Sim v1.10 (2026-12-21): homing and curving shots, worm chains, orbiters** (no schema change: the observation already had projectile `homing` and `curved` flags, and segments are ordinary enemy rows). In v17's wide triage these were 20 homing-shot hits (Isaac, The Lamb) and 25 segmented-enemy hits (Mom 6, Pin 6, small leeches, Eternal Flies, Mask, Satan).
- *Measured* (1.8M projectile observations, tracked between observations by position): homing shots (SMART flags; The Lamb 273, Isaac 102, 253) turn toward the player 96% of the time, p90 6.9°/update, median speed 8.8. Curving shots (CURVE_RIGHT/LEFT; Isaac, Hush) turn at a steady 0.7-3°/update; orbiting ones (ORBIT_CW, mostly 255) 6-20°/update. Segmented enemies (any NPC with a `Parent`): worms such as Larry Jr. (19: 7-9 parts about 26 units apart) and Pin (62: 7 parts, burrows); orbiting or attached parts (Mask/Heart 93/92, Eternal Flies 96, Mom's parts 45). The game moves parts by position, so their `Velocity` reads 0.
- *Shots:* 3% of shots (25% of bosses') home: each update they turn toward the player by at most 2-8°. Of the rest, 4% (20% of bosses') curve steadily at 0.5-3°/update either way, a fifth of those at 5-15° (orbit-like loops). Raw flags SMART / WIGGLE; `pr_homing`, `pr_turn`.
- *Worms:* each walking non-boss enemy becomes a worm head with probability 0.08, at most two per room. Free enemy slots become its 3-8 body parts, each on an 18-30 unit rope to the part ahead (pulled along after the head moves, ignoring the parts' own step). Parts have the head's HP, hurt on contact, and must die for the clear. A part whose parent dies becomes a head, as Larry Jr. splits. 30% of worms burrow: 50-120 updates above ground, then 25-60 underground, where the head and its body are intangible (`is_intangible`, raw collision class 0) and can't hurt or be hurt.
- *Orbiters:* one enemy per room, with probability 0.05 per enemy, gets 1-3 invulnerable orbiters (GUARD_NEVER, so tears on them count as wasted) circling it at 30-60 units, 2-8°/update. They hurt on contact and die with their host.
- Triage: homing and curved shots count as modeled; segmented enemies as partial (each boss's own parts aren't modeled).
- Sim tests: running all of `test_sim.py` in one process can still abort in an XLA compile (WSL's memory-map limit). Run it in two halves (`-k`).
- On 1024 v1.10 rooms: v18 76.1% / 1.60 hits / 11.4% deaths; v17 73.7% / 1.87 / 14.3%.
- `ppo-v19-200m` (200M steps from `ppo-v18-200m/best.npz`, lr 1e-4, ~1.3 h): on the same 1024 v1.10 rooms 79.4% / 1.45 / 10.4% (v18 76.2% / 1.61 / 11.4%). Rooms-wide evals of v18 and v19 queued.

- **Real game, rooms-wide (3 runs, r040 dropped): `ppo-v18-200m` 139/177, 1.83 hits per room** (v17 140/177, 1.86: Fisher p = 1.0, hits p = 0.90). Its sim gain didn't carry over as a whole. Per mechanic (both re-triaged with the v1.10 classifier): lasers 84 → 62 hits, homing shots 29 → 35 (not trained on yet), boss patterns 76 → 92. Half of all laser hits come from a beam that wasn't in the previous observation: only the attack telegraph warns of them.

**Sim v1.11 (2026-12-21): stomps.** In the v17 and v18 sessions, **61 of 267 contact hits (23%)** came from an enemy that was intangible (collision class 0) in a STOMP/ATTACK state at floor height in the observation before. Sources: Lil Blub 18, Daddy Long Legs 17, Mom's foot 11, Mom 6, Satan's foot 5, Monstro II 2. That signature (`is_intangible` and `attacking`, not `jumping`, height 0) never occurs in the sim, where intangible enemies (airborne slams, burrowed worms) are always harmless. Measured: such a shadow phase lasts 8-14 decision steps (p90 36), staying 20-50 units from the player; then the enemy turns tangible in the same state (the landing).
- *Move:* a sixth boss move, **stomp** (probability 0.35): after the windup the boss becomes a shadow (`en_under`: intangible, attacking, no height; raw collision class 0, NpcState ATTACK). It follows the player at up to 4.5 units/update for 16-40 updates, holds still for the last 12 (`stomp_lock`, the window to step out), then lands: tangible, still attacking, standing for 10-20 updates. Touching it then is an ordinary contact hit.
- **Real game, rooms-wide (3 runs, r040 dropped): `ppo-v19-200m` 145/177, normal rooms 131/144, bosses 14/33, 1.70 hits per room**: the most clears of any fighter so far (v18 139 / 11 / 1.83; v17 140 / 16 / 1.86; scripted 142 / 16 / 1.65). vs v17: Fisher p = 0.59, hits p = 0.46; vs scripted p = 0.79 / 0.83. Homing-shot hits 35 → 6 and laser hits 62 → 51 (vs v18): the v1.9/v1.10 mechanics carried over this time. Stomp-shadow contact hits are still 25 of its 139 contact hits (18%). `ppo-v20-200m` trains from `ppo-v19-200m/best.npz` on v1.11.
- In the sim, `ppo-v19-200m` against one unarmed boss: stomp-only 86.0% cleared / 1.32 hits per room, slam-only 84.0% / 1.00. On 1024 default v1.11 rooms: v19 79.5% / 1.41 / 9.4%, v18 76.1% / 1.60 / 10.9%.
- `ppo-v20-200m` (200M steps from `ppo-v19-200m/best.npz`, lr 1e-4): stomp-only boss 85.7% / 0.42 hits / 0.6% deaths (v19 1.32), slam-only 83.0% / 0.91; 1024 default v1.11 rooms 79.6% / 1.31 / 9.0% (v19 79.5% / 1.41 / 9.4%). **Real game, rooms-wide (3 runs, r040 dropped): `ppo-v20-200m` 147/177, normal rooms 130/144, bosses 17/33, 1.68 hits per room**: the most clears and boss wins of any fighter (v19 145 / 14 / 1.70; v17 140 / 16 / 1.86; scripted 142 / 16 / 1.65). vs v17: Fisher p = 0.42, hits p = 0.41; vs scripted 0.58 / 0.89; vs v19 0.89 / 0.96. Stomp-shadow contact hits 25 → 15 and boss-pattern hits 98 → 72 (vs v19); lasers 51 → 60. The biggest remaining buckets: boss patterns 72 (Gurdy's and Greed's shots, Bumbino, The Fallen), lasers 60, dashes 49 (Mole, Needle, Oob, Charger 2: they dash off-axis or burst out of the ground), explosions from the player's own Ipecac tears 24. Run 1 lost 3.7 h (05:06-08:47) with the game sending nothing and no power events logged; it carried on by itself.

**Sim v1.12 (2026-12-21): aimed dashes and ambushes** (no schema change). Dashes were 49 of v20's hits; summed over the v17-v20 triages the dash bucket is Needle 29, Mole 21, Oob 19, Charger (variant 2) 18, Drip 10, Pooter 8, small leech 8, Big Spider 8, Attack Fly 7, Squirt 6, Spider 6. Measured over four eval sessions (1 obs = 2 updates; speeds in units per update):

| Enemy | Speed p50 / p90 / p99 | Burst obs p50 / p90 | Pause p50 | Aim off p50 | On an axis | Hidden |
|---|---|---|---|---|---|---|
| Needle | 1.4 / 8.0 / 8.0 | 13 / 26 | 7 | 5° | 0.25 | 56% (phases p50 5 obs; surfaces p50 100, p10 49 units from the player) |
| Mole | 0.1 / 4.8 / 11.9 | 2 / 5 | 11 | 116° | - | 51% (phases p50 11 obs; surfaces p50 72, p10 40 units) |
| Charger/2 | 2.7 / 13.8 / 17.9 | 10 / 27 | 8 | 29° | 0.95 | - |
| Oob | 3.7 / 25 / 25 | 18 / 25 | 12 | 22° | 0.59 | - |
| Leech/1 | p90 11.5 | 9 / 19 | 11 | 29° | 0.58 | - |
| Big Spider | p90 8.7 | 5 / 7 | 8 | 16° | - | - |
| Spider | p90 8.6 | 4 / 8 | 7 | 27° | - | 12% |
| Drip | p90 7.9, p99 15 | 3 / 9 | 7 | 65° | - | - |

The v1.11 sim only had axis chargers: wander, then charge when lined up within ~30 units of an axis, to a wall, at 5-14.
- *Aimed dashers* (`en_aimed`; half of the non-ambushing chargers): after a 12-30 update rest, a dash at the player in any direction (20° std aim error) at 6-20 units/update for 8-40 updates or to a wall. Axis charges now reach 18 (Charger 2). Chargers are 18% of enemies (from 12%; chasers 28% → 22%).
- *Ambushers* (`en_ambush`; 30% of non-boss chargers, all aimed): start underground (`en_under`: intangible and harmless, like a burrowed worm), walk the path field toward the player, and surface once 10-40 updates have passed and the player is within 40-110 units (or after 80 more updates anywhere). Up, they stand still for a 6-16 update windup, dash, and dive again after 30-70 updates. Armed ones don't fire underground.
- Triage now counts dashes as modeled.
- In the sim: on 1024 default v1.12 rooms `ppo-v20-200m` drops to 78.1% / 1.47 hits / 9.9% deaths (79.6% / 1.31 / 9.0% on v1.11); charger-only rooms (1-3, no bosses) 92.9% / 1.01 / 2.5%. `ppo-v21-200m` (200M steps from `ppo-v20-200m/best.npz`, lr 1e-4): 78.9% / 1.36 / 8.1% on default rooms, 94.0% / 0.84 / 1.6% on charger-only rooms.
- **Real game, rooms-wide (3 runs, r040 dropped): `ppo-v21-200m` 142/177, normal rooms 129/144, bosses 13/33, 1.68 hits per room** (v20 147 / 130 / 17 / 1.68; Fisher p = 0.58, hits p = 1.0: no clear difference). Dash hits fell 49 → 37 (Needle, Mole, Oob, Charger 2 and Drip 5 each, ten of them in demo-coverage), but boss-pattern hits rose 72 → 95 (Gurdy 16, Bumbino 10, Daddy Long Legs 9, Clog 9) and boss wins 17 → 13 (p ≈ 0.4: maybe noise). The sim's gain (1.47 → 1.36 hits) didn't carry over; `ppo-v20-200m` stays the best policy.

**Sim v1.13 (2026-12-21): procedural volleys** (no schema change). Splitting v20's and v21's boss-room hits by cause (r040 dropped): boss rooms are 33 of 177 challenges but take 112 of v20's 299 hits (v21: 129 of 298), ~3.5 per room against ~1.3 elsewhere. By cause (v20 / v21): boss projectiles 31 / 48 (Gurdy, The Fallen, Isaac, Hush, The Lamb, Satan; v21's rise is almost all Gurdy, 6 → 16), boss contact 32 / 33 (Bumbino, The Fallen, Clog, Brownie, Mom), lasers 25 / 24 (Eye, The Fallen, The Lamb, Satan), minion contact 12 / 17, minion shots 8 / 3, explosions 4 / 4. No cause dominates; projectiles are the largest and the sim's simplest part (one aimed shot, a spread or a ring at one speed). Modeling bosses one by one would chase a long tail, so the sim randomizes volleys generically instead:
- `en_proc` enemies (70% of bosses that shoot, 15% of other shooters and armed enemies) draw every volley afresh: a shape (fan 30%, ring 20%, random spray 30%, stream 20%: one direction, speeds staggered down to 40-80%), 3-12 shots, a 0.4-2.6 rad arc, the whole volley rotated off the aim (0.35 rad std), each shot's speed x U(0.65, 1.35), starting anywhere within 0.6 x the enemy's radius. Each volley of a boss burst is drawn separately; a slam's landing ring is unchanged.
- v20 on v1.13 vs the same rooms with the procedural volleys off: one armed boss per room 67.8% cleared / 2.24 hits / 19.8% deaths vs 70.9% / 1.90 / 15.7%; default rooms 78.1% / 1.55 (v1.12: 1.47). The procedural volleys are harder, as intended.
- `ppo-v22-200m` (PPO from v20's best, lr 1e-4, 200M steps on v1.13; `eval/sim_evals/20261221-165050.json`, `-165254.json`, 1024 rooms, greedy):

| policy | default rooms: clear / hits per room / deaths | one armed boss: clear / hits / deaths |
|---|---|---|
| v20 | 78.1% / 1.55 / 9.8% | 67.8% / 2.24 / 19.6% |
| v21 | 77.6% / 1.52 / 9.9% | – |
| v22 | 77.7% / 1.46 / 9.1% | 68.4% / 2.16 / 17.2% |

  v22 takes ~6% fewer hits on default rooms and ~4% fewer on boss rooms; clear rates don't move. That gain is small, like v21's on v1.12.
- **v22 in the real game** (rooms-wide, 3 runs, r040 dropped; `eval/baselines/rooms-wide-ppo-v22/`): 147/177 cleared (normal 130/144, bosses 17/33), 1.56 hits per room. v20: 147 (130 / 17), 1.68; v21: 142 (129 / 13), 1.68. Fisher p = 1.00 vs v20, hits permutation p = 0.59. Fewer hits in boss rooms (105 vs v20's 112) and in normal rooms (172 vs 186). Boss-room hits by cause, v20 → v22: boss projectiles 31 → 43 (Gurdy 11, Hush 9), boss contact 32 → 35, lasers 25 → 14, minion contact 12 → 6. **The procedural volleys did not reduce boss-projectile hits in the game**, though they did in the sim. Adopted as the best fighter: v20's clears and boss wins with the fewest hits so far.
- **Decision (2026-12-21): the fine-tuning cycle is plateauing.** Across sim v1.11 → v1.13, clears were 147 → 142 → 147 and bosses 17 → 13 → 17. Hits per room crept down (v19 1.72, v20 1.68, v21 1.68, v22 1.56), with no single step a clear difference. The mechanic aimed at the largest boss cause didn't move it. Each sim version has bought ~5% fewer sim hits that mostly don't carry over. Every policy since v13 is a 200M-step fine-tune of the previous one at lr 1e-4, rooted in v12, which was trained on sim v1.2. Next: `ppo-s13-500m`, PPO from scratch on v1.13 (500M steps, default lr 3e-4, same architecture). It tests whether that lineage limits what the current sim can teach. If it matches or beats v22 in the game, retrain from scratch after each sim change; if it falls short, the sim, not the lineage, is the ceiling.
- **`ppo-s13-500m` in the sim** (from scratch, 500M steps on v1.13, lr 3e-4; `eval/sim_evals/20261221-214735.json`, `-214937.json`, 1024 rooms): default rooms 62.6% / 2.20 hits per room / 16.1% deaths (v22 77.7% / 1.46 / 9.1%); one armed boss 55.1% / 3.00 / 27.1% (v22 68.4% / 2.15 / 17.2%). Its training eval rose from 11% clears at 13M steps to 51% at 200M and 61% at 500M, still climbing ~1 point per 25M. v22's lineage has ~2.3B steps over sim versions v1.2 → v1.13, and the fine-tuning chain isn't what limits it: 500M steps from scratch is far behind. The ceiling is the sim (what it teaches about the real game), not the lineage.
- **`ppo-s13-500m` in the real game:** stopped after 1 of 3 rooms-wide runs (`eval/results/20261221-215107-ppo-s13-500m`): 46/59 without r040 (normal 43/48, bosses 3/11), 2.39 hits per room; v22's first run 49/59 (43/48, 6/11), 1.44. Training curve (greedy sim eval): 41% clears at 100M steps, 51% at 200M, 61% at 500M, about +9 points per doubling of steps: reaching v22's ~78% would take roughly 2B steps, about v22's whole lineage. The gap looks like steps (with the lineage's easy-to-hard ordering of sim versions as a possible extra), not the training method: same PPO, network and reward.
- **Held-out check, v22 vs v20** on `rooms-wide-train` (120 challenges, every rooms-wide room held out; no bot had played it and it was never triaged, so it never steered the sim; 1 run each, 118 scored; `eval/results/20261221-194715-ppo-v22-200m`, `-205420-ppo-v20-200m`): v22 106/118 cleared (bosses 15/24), 1.62 hits per room; v20 101/118 (12/24), 1.82. Fisher p = 0.43, hits permutation p = 0.46. The same direction as on rooms-wide, so v22's edge isn't an artifact of triaging rooms-wide, though neither difference is clear.
- **Dodge shield prototype** (`agent/shield.py`, not wired into the agent): before each action, a lookahead over the observed projectiles (straight lines) and lasers vetoes a move after which no follow-up move escapes a predicted hit, and substitutes a safe one. On v20/v22's logged real-game rooms-wide sessions (offline, 617 hits): it would have flagged 55% of projectile hits in time with a safe move available, 11% of laser hits, while overriding the policy on 0.2% of ordinary steps. Closed loop in the sim it is neutral: v22 on 256 one-armed-boss rooms 2.15 hits per room / 18.4% deaths without, 2.14 / 16.4% with (nearest-direction substitute), 2.19 / 18.4% (substitute = the policy's favourite safe move); default rooms 1.41 / 10.2% vs 1.38 / 9.0%. Variants that also predict enemies' bodies linearly, or that call a move unsafe if holding it for the whole horizon collides, add hits (1.61-1.89). The sim's raw `tl_x`/`tl_y` sit 40 units outside the game's (only `g0` agrees); the shield uses `g0`.
  - **In the real game** (`--shield`, held-out `rooms-wide-train`, 1 run; `eval/results/20261221-224003-ppo-v22-200m-shield`): 101/118 cleared, 1.55 hits per room, vs v22 without it on the same suite 106/118, 1.62 (Fisher p = 0.43, hits p = 0.82). Normal rooms 90/94 with 96 hits (v22 91/94, 113: 15% fewer hits); boss rooms 11/24 with 87 hits (v22 15/24, 78). It overrides rarely (about 1 step per room); projectile hits are a small share of all hits on this suite, contact the largest. Its sidesteps likely cost position and kill time against bosses, whose bodies it doesn't model. Not adopted; the rooms-wide runs were cancelled since a few hits per run can't show in 3 runs.
- **`ppo-v23-200m`: doubled hit penalty** (`sim.reward_hit=-2.0`, from v22's `best.npz`, 200M steps, lr 1e-4, sim v1.13 unchanged). Its training eval never beat its starting point: the best checkpoint is update 25 (3M steps). Sim evals, 1024 rooms (`eval/sim_evals/20261222-010030.json`, `-010322.json`):

  | policy | default rooms: clear / hits per room / deaths | one armed boss: clear / hits / deaths |
  |---|---|---|
  | v22 `best.npz` | 77.7% / 1.46 / 9.1% | 68.4% / 2.15 / 17.2% |
  | v23 final | 71.3% / 1.36 / 9.4% | 59.8% / 2.07 / 18.1% |
  | v23 `best.npz` | 73.8% / 1.44 / 10.0% | 62.8% / 2.15 / 18.6% |

  It bought about 5% fewer hits with 6-9 points of clears and slower rooms (371 vs 317 steps), and deaths didn't fall: hits become more frequent per step as a room drags on, so caution doesn't pay. The hit-penalty lever doesn't help; the reward balance stays at -1.
- **End to end: v22 on full runs** (`eval/suites/deep.toml`: the 10 basement seeds, Isaac, play until stage 10, death or stuck; `eval/results/20261221-234526-ppo-v22-200m`, session `data/eval/20261221-234526`). 0/10 reached stage 10: 8 deaths, 2 stuck. Furthest stage 3 (5 runs), 4 (2), 5 (1), 6 (1). 0.22 hits per room over 27-102 rooms per run, and 134 hits in total. Hits by cause: contact 67, projectiles 35, lasers 12, hazards 10, explosions 10. By room: normal 95, boss 38. By stage: 23, 22, 41, 25, 22. Stage 3 (Caves/Catacombs) costs the most.
  - **Deaths are attrition, not one bad room.** 6 of 8 ended in a normal room with 1-3 hits in that room. Health at each floor start shows the slide: max health rarely grows past 3 hearts, and runs often enter stage 3 with 0.5-2 hearts (AGCL 77HQ started stage 3 on half a heart).
  - **Both stuck runs** were stage 3 rooms whose last enemy was a wall-clinging creep (Wall Creep 240, Blind Creep 242) on the top wall. The bot never killed it in 4 minutes. The sim has no wall-clingers.
  - What this says for the next step: per-room hit rate is low, so end-to-end success needs fewer hits on stages 3+ and better health economy (heart pickups, max-health items, shops), not only dodging. `eval/suites/endless.toml` plays fresh random seeds with no stop stage (`random_seeds`, mod 0.3.5).
  - **Random seeds** (`eval/suites/endless.toml`, 100 fresh seeds, 2026-12-22 01:42-12:32; `eval/results/20261222-014228-ppo-v22-200m`, session `data/eval/20261222-014228`; the code was `5378f66`, though the summary records the HEAD at writing time, `0a550d1`). 0/100 past stage 6: 88 deaths, 12 stuck. Deaths by stage: 19, 19, 36, 8, 4, 2 (stages 1-6); median stage reached 3, against 3-6 on the basement seeds. 0.30 hits per room pooled (33 rooms per run). Hits by cause: contact 522, projectiles 225, explosions 130, hazards 63, lasers 24. By stage: 325, 227, 281, 85, 30, 16. Stage 1 costs the most, mostly contact. Deaths in boss rooms: 32 of 88 (more than on the basement seeds, 2 of 8). Stuck: 7 on stage 1, 2 on 2, 2 on 3, 1 on 4. Of the first 8 stuck, 4 sat idle in a cleared stage-1 boss room under Curse of the Labyrinth (an XL floor: only the second boss room gets a trapdoor), a strategy bug fixed in `0a8b258` after the eval had started; 1 was a Wall Creep.
- **`ppo-v24-1200m`: v22, trained 6x longer** (from v22's `best.npz`, 1.2B steps, lr 1e-4, sim v1.13 and v22's config unchanged; 8 hours). Unlike v20-v23, its training eval kept rising slowly: 78.7% clears in the first 300M steps, 81.9% by 1B; best 84.6% at update 7325 (960M). Sim evals, 1024 rooms (`eval/sim_evals/20261222-092021.json`, `-092315.json`):

  | policy | default rooms: clear / hits per room / deaths | one armed boss: clear / hits / deaths |
  |---|---|---|
  | v22 `best.npz` | 77.7% / 1.46 / 9.1% | 68.4% / 2.15 / 17.3% |
  | v24 final | 80.3% / 1.22 / 8.9% | 71.7% / 1.82 / 14.3% |
  | v24 `best.npz` | 81.0% / 1.27 / 8.1% | 72.4% / 1.92 / 14.6% |

  The largest sim step since v13: about 16% fewer hits on both room sets, +3-4 points of clears, faster rooms (295 vs 317 steps). Fine-tunes had been stopped at 200M because their curves looked flat early; this one says the gains were still there, just slow.

  **In the real game v24 = v22** (rooms-wide, 3 runs, no r040; `eval/baselines/rooms-wide-ppo-v24/`): 148/177 vs. 147/177 clears, bosses 17/33 both, 1.54 vs. 1.56 hits per room (p = 1.00 / 0.94). A sixth fewer hits in the sim bought nothing measurable, so more steps on an unchanged sim is not the way forward: what limits the policy is what the sim leaves out. v22 stays the best fighter.

- **Sim v1.14 and v25** (2026-12-22; measurements in `docs/spikes.md` "Sim v1.14"). Four mechanics, each measured in the logs first:
  - Pit lakes (12% of rooms that aren't an L or a corridor maze): a band of pits across the room or along a wall, with some shooters stranded on the far side.
  - Wall-clingers (12% of the same rooms): trackers and crawlers on one wall, firing straight inward, usually behind a strip of pits.
  - Triggered emitters (12% of non-boss shooters, chasers and wanderers): lining up starts a charge, then 1, 2 or 4 beams (or shots) along the axis fixed at the start.
  - Walkers that explode when they die (8% of non-boss walkers). `EXPLODING_ENEMIES` is now (type, variant) pairs. Same layout, so no schema bump.

  With the four probabilities at 0 the sim reproduces v1.13 exactly (fingerprint of 256 rooms x 150 random steps). v24 `best.npz` on 512 rooms: v1.13 82.4% clears / 1.37 hits, v1.14 77.0% / 1.56.

  v25 = v24's best + 1.2B steps on v1.14, everything else as in v24, so a difference is the mechanics'.
  **Sim, 1,024 rooms (clears / hits; v25, v24, v22):** v1.14 79.3% / 1.24, 76.7% / 1.41, 73.7% / 1.55; v1.13 81.8% / 1.15, 81.0% / 1.27, 77.7% / 1.46; one boss 74.0% / 1.73, 72.5% / 1.87, 67.3% / 2.09.
  **Real game, rooms-wide (3 runs, all 60 rooms; `eval/baselines/rooms-wide-ppo-v25/`): not clearly better.** v25 151/180, bosses 20/36, 1.53 hits per room; v24 148 / 17 / 1.57; v22 147 / 17 / 1.59. Paired against v22: clears p = 0.54, hits p = 0.59; hits per boss room 3.17 → 2.83 (p = 0.044, one of six measures). The added mechanics' own hits barely moved: lasers 60 → 54, explosions 16 → 15. v25 is the default from 2026-12-23 (user's decision: at least level everywhere, best numbers); v22 stays the fixed reference for comparisons.
  **Real game, random-seed floors: not clearly further** (2026-12-24, task T1; `eval/baselines/endless-ppo-v25/`). v25's 75 runs against v22's 53, same code (`4239959`), different seeds, no strategy layer: mean stage 3.48 vs 3.13 (p = 0.26, difference -0.2 to +0.9), stage 4 reached in 34 of 75 vs 19 of 53 (p = 0.36), stage 6 in 11 vs 5 (p = 0.43), stuck 3 vs 2. Half hearts lost per normal fight 0.35 vs 0.44 (p = 0.012, one of nine lines, so a hint), per boss fight 1.59 vs 1.55. No sign of being worse either: v25 stays the default.
  **v24 on random-seed floors** (28 of 100 seeds, stopped to free the game): mean stage 3.29, 12 of 28 reached stage 4, none stuck; v22's 100 runs 2.50, 15 of 100, 12 stuck (p = 0.004). The controller code changed in between, so this isn't the fighter alone.
  **What the controller fixes did for v22** (C1-C5 and C9; 2026-12-23, task C6; `eval/baselines/endless-ppo-v22/`). 53 random seeds after them against the 100 before: mean stage 3.13 vs 2.50 (p = 0.007), stage 4 reached in 36% vs 15% (p = 0.004), stuck 4% vs 12%. The controller's share of the damage fell from 23% to 13%; fighting itself didn't change (0.45 vs 0.46 half hearts per normal fight, 1.55 vs 1.49 per boss fight). The earlier runs also lacked the Labyrinth boss-room fix, the later blocklist additions and the exploder table.
  **Held for its own test: training on a sequence of rooms with HP carried over.** It changes the episode length, the discount and what a hit costs all at once, so in v25 nobody could tell it from the mechanics; v23 showed that raising the price of hits alone costs clears. It should be judged on floors (`endless.toml`), not on single rooms.
- **Sim v1.15: room sequences** (2026-12-23, tasks T2 and T6; first trained as `ppo-seq1-600m`, result below).
  - `seq_rooms = [3, 8]` in `[sim]`: on a clear the next room starts with the same health, stats and active item (one charge more). Death or the time limit ends the run. Between rooms he finds 1-4 half hearts with probability 0.14, as logged (`docs/spikes.md` "Health between fights"). The default (1, 1) is one room per episode, as before.
  - `train/configs/ppo-seq.toml`: `max_steps` 1800 (120 s a room, the game evals' limit; was 60 s), `gamma` 0.997 (looks about 22 s ahead, not 7), `value_warmup` 20 (only the value head learns for 20 updates, since v25's values assume the old horizon). `best.npz` is picked by rooms cleared on fixed runs of 8 rooms from 3 hearts, also as `train.sim_eval --sequence 8`.
  - **Before training, 1,024 runs of 8 rooms (rooms cleared / all 8 / died / hits per room):** v25 3.08 / 14% / 36% / 1.16; v24 2.79 / 10% / 46% / 1.32; v22 2.33 / 6% / 47% / 1.54. The rest, about half of the runs, ended at a room's time limit. *(These were scored at 60 s a room by mistake, not 120; see v1.16.)*
  - With T6's features: retracting spikes in 5% of rooms (together or in a wave), explosive tears in 3% of episodes, and the pending beams of the triggered emitters.
  - With `spike_cycle_prob` and `explosive_prob` at 0 and one room per episode it reproduces v1.14 exactly (256 rooms x 150 random steps).
  - **`ppo-seq1-600m` (v25's best + 600M steps on sequences): not better than v25 in the sim, so it stops at rung 0 (§14.4) and gets no game time.** Scored on v1.16 at the right limit (120 s a room), seq1 against v25. 1,024 runs of 8 rooms: 3.46 / 3.60 rooms cleared, 1.14 / 1.16 hits per room, 43% / 53% died, 38% / 30% out of time. 1,024 single rooms: 80.0% / 84.7% cleared (p < 0.001), 11.2% / 9.6% died, 8.8% / 5.8% out of time. Fewer runs end in death only because more end on the clock first; on single rooms it dies at least as often. The 3.47 rooms in its training log (v25: 3.27 on the same 256 runs) was the best of 46 checkpoints on few runs. (First scored at 60 s a room on v1.15: 2.98 / 3.08 rooms, same verdict.)
- **Sim v1.16: why sim rooms ran out of time** (2026-12-23, task T13; no new mechanics, no schema change). v25 left 13.8% of single rooms unfinished in 60 s, 10.1% in 120 s and still 8.1% in 240 s, so those rooms were stuck, not slow. Four causes:
  - *The scorer:* `train.sim_eval --sequence` used `ppo.toml`'s 60 s a room, not the 120 s of `ppo-seq.toml` and the game evals. Fixed; the limit is now saved with the results. `sequences/` files before `20261223-210535` can't be compared with later ones.
  - *Enemies inside walls* (about 17 of v25's 103 unfinished rooms): a body spawned in a corner overlapped the side wall, `_sweep_axis` read that wall as a tile ahead and pushed the body into it for good, out of reach of any tear. Now a side it already overlaps doesn't block it, and a stop never moves it backward. Bodies that overlap nothing move exactly as before.
  - *Shooters across water with no line of fire* (about 10 rooms): they now stand within 3 tiles in a straight open line of floor he can walk to, and are never Host-guarded.
  - *Standoffs* (the rest): everything can be hit, but he stays a few tiles off and hurts nothing for a minute or more. 40% of corridor rooms with Hosts, 9% of other rooms with Hosts, 2% of the rest; v22 and seq1 do the same, at full health too. Waiting costs almost nothing in training: `reward_time` is -0.001 a step, so waiting forever is worth about -0.1 at gamma 0.99 (-0.33 at 0.997), against -1 for a hit, and the time limit bootstraps.
  - With the first three fixed, v25 leaves 5.8% unfinished at 120 s and clears 84.7% (was 80.6%).
  - **The game has the same standoffs, hidden by the controller:** after 4-15 s without progress `approach` mode walks him to a firing spot. In v22's 53 endless runs that was 62 of 1,059 normal fights (6%) and 29 of 660 hits; only 2 fights lasted over 120 s. The sim has no such rescue, so its time-outs overstate what a standoff costs in the game.
  - Next training (T14): make standoffs cost something, and judge by `approach` use in the game as well.
- **Sim v1.17: standoffs cost something** (2026-12-23, task T14; reward only, no new mechanics, no schema change). `reward_standoff` = -0.01 per step once nothing has been hurt for `standoff_after` = 75 steps (5 s), so keeping away for good is worth about -1 at gamma 0.99, one hit, instead of -0.1. Dying still costs more than waiting.
  - The clock (`dry` in the state, not in the observation) resets on any damage and stops while nothing could be hurt whatever he did (`env.engageable`): all behind timed guards, underground, in the air, or a Host in the pause after closing. A closed Host that would open if he walked up keeps it running, since those are the standoffs meant.
  - `reward_progress` stays as it is: it pays nothing within 3 tiles and measures the way to the enemy, not to a line of fire, so it neither causes nor prevents standoffs.
  - Before training: v25 spends 97 charged steps per room, v22 138 (1,024 rooms, 120 s; `eval/sim_evals/standoffs/20261223-225913.json`; `standoff_steps_per_room` is now part of every sim eval).
  - **`ppo-v26-600m`** trains with it from v25 (`ppo.toml`, lr 1e-4, 600M steps; single rooms, not `ppo-seq1`). It is also the first single-room run with v1.15's retracting spikes and explosive tears and v1.16's fixes. Judged in the sim by rooms unfinished at 120 s (v25 5.8%) with no more hits per room (v25 1.33), then in the game by `approach` use.
  - **In the sim (12-24):** standoffs went down and nothing else clearly changed in single rooms: unfinished at 120 s 3.5% (v25 5.7%, v22 8.0%), standoff steps per room 67 (97, 138), hits per room 1.36 (1.33, 1.70), deaths 9.9% (9.6%, 12.7%). The hits are just over the limit set above; the gap to v25 is small enough to be noise. On 8-room sequences it clears 4.14 rooms (3.60, 2.82) with 1.08 hits per room (1.16, 1.46), dying in 56% of the runs (53%, 61%). `eval/sim_evals/20261224-035228.json`, `sequences/20261224-035841.json`. Good enough for the game: queued as a candidate on commit `4492aad`.
  - **In the game (12-24), short evals:** no clear difference from v25 anywhere. Room check (60 rooms) 1.47 hits per room against 1.53 (p = 0.65), v22 1.59 (p = 0.43). Gauntlet (36 counted) 6.69 of 8 rooms against 6.81 (p = 0.71), v22 6.58; all 8 rooms 44% against 44%, v22 36%. `approach` stepped in in 5.0% of the gauntlet's fights against 5.7%, v22 10.8%: the fewer standoffs of the sim don't show. Endless runs (75, v25's seeds) decide; v25 stays the default until then.
- **Sim v1.18: fights closer to the logged ones** (2026-12-24, tasks T7, T15, T17; user's decision; no schema change). The defaults of `SimConfig` now follow 2,150 logged fights: tougher bosses (`boss_hp_mult` 6-24), a weaker player (`damage` 2.5-7), a third of the lasers, warnings of 6-18 updates, faster dashes and shots, more minions and creep, and 120 s a room instead of 60 (`max_steps` 1800, the game evals' limit). Table and trial: `docs/spikes.md`, "The sim's ranges against real fights". The two mechanics below are on. Sim evals from before don't compare with later ones.
  - **Default from 12-27: `ppo-v28-600m`** (user's decision; trained 600M steps from v27b's best). Endless with the strategy layer, 75 seeds: stage 6.93 against v25's 6.27 (p = 0.085), so likely better but not shown.
  - **`ppo-v27-600m`** trains on it from v25 (lr 1e-4, 600M steps, like v26). If it stalls on the bosses, `boss_hp_mult` goes to 5-16. Judged against v25 and v22 on v1.18's fixed rooms, then in the game against v25 replayed on the same code (the controller changed on 12-24, so the older baselines don't compare).
- **The two mechanics of v1.18** (2026-12-24, tasks T17 and T15; no schema change), built off by default first. Switched off, the sim plays exactly as v1.17: 256 rooms, 200 steps, random and v25 play, three configs, every field bit-identical before and after. Measurements: `docs/spikes.md`, "Hosts under fire and exploding shots".
  - `guard_tear_hold` (suggested 12): a tear at a closed NEAR guard keeps it shut that many updates more. The standoff clock runs on meanwhile, so shooting at a closed Host doesn't hide a standoff.
  - `lob_prob`, `boss_lob_prob` (suggested 0.1 and 0.15): that share of shooters and armed enemies, and of bosses that shoot, throw single lobbed shots. They pass over him and explode where they land or at a wall, 75 units, half a heart, and show as `explodes` in the observation. At those values 2.6% of the shots in normal rooms and 1.7% in boss rooms explode (logged 1.7% and 0.7%), and explosions cause 4-5 points more of v25's sim hits (17% and 11%, from 12% and 7%), about the 5% the logs have; hits per room 1.38 from 1.32. Not modeled: the blast doesn't hurt enemies or break rocks, and a lob stops at a rock instead of flying over it.
  - Speed: 85-101 thousand decisions per second in a greedy eval of 512 rooms with either switch, 92-101 thousand without: no cost beyond the noise.
- **Sim v1.19: boss rooms and spawns** (2026-12-24, task T16; no schema change, no per-boss patterns). Three generic changes, fitted to 7,246 logged fights of endless runs (and checked against the train suite's 354; the held-out `rooms-wide` not used). Numbers: `docs/spikes.md`, "Boss rooms and spawns".
  - **A boss room holds 1-2 bosses and few others** (`boss_count_probs`, `boss_companion_probs`; never more in all than `n_enemies` allows). Before, it was any room that had rolled a boss, with everything else in it: 6 enemies, against 2 logged. Which rooms are boss rooms is unchanged, as are all other rooms. A boss room's bosses can always be hurt.
  - **Bosses have a shot speed range of their own** (`boss_proj_speed` 4.5-12); `proj_speed` for the rest narrows to 5.5-10.
  - **Enemies split on death and spawn others** (`split_room_prob`, `split_prob`, `split_children_probs`, `split_hp`; `spawner_prob`, `spawn_total`, `spawn_batch`, `spawn_period`). Children are flies or chasers that do neither, placed by the boss summon's code. With all 16 slots full they are skipped, and a room is cleared only when everything is dead. A splitter's children count in the reward's HP scale from the start; spawned ones don't, like a boss's minions.
  - **The v1.18 rooms:** `boss_count_probs=[]`, `boss_companion_probs=[]`, `boss_proj_speed=[]`, `proj_speed=[4.5,11.5]`, `split_room_prob=0`, `spawner_prob=0` (bit-identical: 128 rooms, 100 random steps, three configs, every field). Sim evals from before don't compare with later ones.
  - **On the new fixed rooms** (1,024, seed 2026; `eval/sim_evals/20261224-212615.json`), clear / hits per room / deaths: v25 79.1% / 1.87 / 13.3%, v26 80.7% / 1.85 / 12.1%, v22 74.9% / 2.12 / 14.6% (on v1.18's: 75.0 / 1.97 / 14.7, 78.3 / 1.93 / 14.3, 69.8 / 2.30 / 17.7). Same order, somewhat easier.
  - Speed: no measurable cost (median 24.8-25.4k steps/s against 25.2-25.3k, 1024 rooms with auto-reset, beside a training run on the GPU).
- **Sim v1.20: aimed beams can be dodged** (2026-12-30, task T22; schema v9). Measurements: `docs/spikes.md`, "It Lives' beams".
  - **A laser's line is fixed when its charge starts** (`laser_lock`), for bosses too. Up to v1.19 an aimed one was pointed at him at the moment of firing and always hit. Whoever charges stands still; armed hoppers, which fire on landing without a charge, get no laser.
  - Of the enemies with lasers, `laser_shown_prob` (0.75) are of a kind whose line the observation shows. Bosses never are.
  - Half of the aimed beams are flashes of 2-4 updates (`laser_flash_prob`), and half of all lasers are aimed (`laser_cardinal_prob` 0.5, from 0.7).
  - **The v1.19 rooms:** `laser_lock=false`, `laser_shown_prob=0`, `laser_flash_prob=0`, `laser_cardinal_prob=0.7`, and the v1.20 settings below (bit-identical: 128 rooms, 100 random steps, two configs, every field).
- **Sim v1.21: beams that turn, and bosses that patrol a wall** (2026-12-31, tasks T19 and T20; schema v9; generic, no boss's own pattern). Measurements: `docs/spikes.md`, "It Lives' beams" and "Bosses that patrol a wall".
  - **A boss's laser move** is one of three (`boss_beam_probs` 0.4, 0.3, 0.3): a beam that stays; one that turns after him (at most 0.15-0.6 degrees per update for 30-60 updates); a cross of four that stands for 6-14 updates and then spins at 1-3 degrees per update, either way, for 50-180 updates. More bosses know the move (0.25, from 0.15).
  - Some other aimed beams follow him (`beam_follow_prob` 0.15), and some emitters with 2 or 4 beams spin them (`beam_spin_prob` 0.15). Beams reach the wall wherever they point.
  - **A fifth of the bosses patrol** (`boss_patrol_prob`): they fly along one of the four walls, corner to corner, at 3-12 units per update, shooting all the while, and go back after a slam, dash or stomp. They stand still for a laser.
  - **The v1.20 rooms:** `boss_beam_probs=[1,0,0]`, `beam_follow_prob=0`, `beam_spin_prob=0`, `boss_patrol_prob=0`, `boss_move_probs=[0.5,0.65,0.6,0.45,0.15,0.35]` (bit-identical, same check).
  - **On the fixed rooms** (1,024, seed 2026, greedy), clear / hits per room / deaths. Sim evals from before don't compare with later ones.

    | | v1.19 | v1.20 | v1.21 |
    |---|---|---|---|
    | v28 | 81.8% / 1.54 / 8.8% | 81.6% / 1.54 / 9.5% | 77.7% / 1.59 / 12.9% |
    | v25 | 79.0% / 1.87 / 13.3% | 79.0% / 1.87 / 13.8% | 76.1% / 1.96 / 15.9% |
    | v22 | 75.0% / 2.12 / 14.5% | 75.2% / 2.13 / 14.7% | 72.5% / 2.18 / 17.1% |

  - Speed: 172 thousand steps per second against 173-179 on v1.20 (2,048 rooms, random play).
- **Beam reflex, `--beams`** (2026-12-23, task T9; `agent/beams.py`, opt-in). While an emitter charges, it keeps the policy's move as long as he can still get off the line in time, and otherwise plays the closest move that does. Replaying 87 logged charges with v22 and the fitted physics, a beam touches him in 31 without it and 10 with it (39 in the log itself); it changes 2-5% of the moves during most charges, and other contacts don't rise. Not for homing beams (Vis Versa). Not yet confirmed in the game. A policy trained on v8 sees the line itself, so the reflex should become unnecessary.
- **Large rooms with passive enemies (r029, task T10): solved by sim v1.4.** v12 needed 55-120 s, v13 83-109 s, v14 22-33 s and v15 26-31 s with no hits (scripted 39-45 s). Later policies never played that suite, but clear the big rooms of rooms-wide in 26-33 s on average (v22 81%, v24 86%, v25 81% cleared).

Open: whether fine-tuning PPO policies with BC on corrections helps at all, or corrections should only steer which sim mechanics to add; anchor and correction weights; takeover in full-floor play (it would make mid-level hits human too).

### M6 — Charge weapons and active items
- Charge weapons in the sim and in real-game eval scenarios; unmask `use_active` with an allowlist.
- Item mechanic families in the sim and friendly entities in the observation (§10.1.5).
- Consider: teach the bot to use exploding tears (Ipecac 149, Fire Mind 257; blocklisted 2026-12-22). They are strong, but the blast hurts the player too, and the policy can't see that it has them. It would need an `explosive_tears` player feature (a schema bump), tears that explode on impact with self-damage in the sim, and Ipecac's arc and slow fire rate. Suites generated before the blocklisting still grant them (rooms-wide r013 and r028).

### M7 — High-level planner
Builds §10. It doesn't depend on M6 and can start before it. Status and evidence per task are in `docs/TASKS.md` section 2 and, once finished, `docs/tasks-done.md` (its IDs in brackets; the report's own S0–S6 are different numbers).

| Step | What | Done when |
|---|---|---|
| 1 | Decision log and the option/planner interface [S10], floor memory [S7], with v0's behavior as the first chooser | Same choices as v0 in replayed logs: **yes** (2026-12-22, all 523,885 steps of the 100-run endless eval) |
| 2 | Mod command to press the bomb, active and card buttons [S1] | Works in the fake-game tests (yes, 2026-12-22) and once in the real game (yes, 2026-12-24: all three buttons) |
| 3 | Written item table (§10.1.3); take, skip or reroll with the D6; no junk swaps [S11, part of S2] | 100 runs: D6 kept unless the swap is better, and average quality of items taken goes up |
| 4 | Hearts: go back for them, buy them, heal before the boss [S5, S6] | Health at floor start goes up |
| 5 | Bombs on tinted rocks, blocked routes and secret rooms; cards and pills; special rooms [S3, S4, S9, rest of S2] | Each judged on its own number |
| 6 | Run simulator [S12]: a small NumPy model of whole runs, with rooms as random draws of health lost, drops and time fitted to the logs. Tunes the planner's weights | Tuned weights beat hand-set ones in the real game |
| 7 | Gate: a local LLM or a trained strategy model? | See below |

- Judge steps 3–5 on their own numbers first, then confirm the group on one 100-run endless eval. An eval that size detects about +0.5 stage, not +0.25 (that needs about 363 runs per version).
- **Gate for a local LLM (after step 5).** Claude Code reviews about 100 logged decisions offline without seeing the planner's choice. Under about 10% clearly wrong [DEFAULT]: stop, no LLM. Wrong in ways a table entry or weight fixes: fix those and repeat. Wrong because of combinations no table covers: give the same decisions to a local model, and put it in the game (as another `Chooser`, called only in cleared rooms) only if it beats the planner on them.
- **Trained strategy model:** only once the run simulator exists and tuning the planner stops helping. Learning in the real game is too slow.

---

## 17. Risks

| Risk | Mitigation |
|---|---|
| REPENTOGON incompatible with `--luadebug` | Vanilla is the baseline (§4.4) |
| Sim-to-real gap | Domain randomization, calibration, real-game eval as the source of truth, DAgger |
| BC distribution shift | DAgger / takeover, sim PPO |
| Game update breaks the mod or REPENTOGON | Pin and record versions; adapters |
| `--luadebug` security exposure | Only project mods enabled; remove the flag when idle |
| Entity slot overflow in dense rooms | Log overflow; revisit K and M; threat-based sorting |
| Charge level unavailable in vanilla | REPENTOGON adapter, or estimate from hold duration |
| Injected bomb, active and card presses don't work | Test them first (M7 step 2); otherwise strategy shrinks to routes, pickups and shops |
| Written item values are wrong for this bot | User review, the blocklist, corrections by family (§10.1.3) |
| Planner weights tuned to the run simulator's flaws | Confirm every tuned set in the real game |
| Long real-game sessions (focus, crashes, softlocks) | Watchdog in the bridge: detect a stalled frame counter, restart the run, log the incident |

---

## 18. Open questions
- Eval suite composition: which rooms, how many seeds, which floor range.
- Demo data volume target before the first BC run (decide once M1 logging exists).
- How often progress requires bombs (decides `NEEDS_BOMB` priority).
- High level (§10): how often the planner is clearly wrong in ways a table can't fix. That decides whether a local LLM is tried at all (M7 gate).
- Whether to distinguish heart types in the reward.
- Items (§10.1): a source for known bad combinations; how many runs the family-level corrections need before they can be trusted, given 30 fps real-game eval.
