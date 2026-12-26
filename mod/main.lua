-- Isaac Agent bridge mod (SPEC §5).
--
-- Every DECISION_INTERVAL game updates: extract the raw observation, send it to
-- the Python bridge, and in `control` mode block until the matching action
-- arrives (lockstep), then inject it through MC_INPUT_ACTION.
--
-- Lua: common subset of the game's Lua 5.3 and REPENTOGON's Lua 5.4.
-- Nothing is added to _G.

local mod = RegisterMod("Isaac Agent Bridge", 1)

-- Load sibling files. Repentance provides `include` (mod-relative, no caching,
-- so `luamod` reloads them too); fall back to `require`.
local load_errors = {}
local function load_module(name)
  local ok, m = pcall(function()
    if include then return include(name) end
    return require(name)
  end)
  if ok and type(m) == "table" then return m end
  load_errors[#load_errors + 1] = name .. ": " .. tostring(m)
  return nil
end

local bridge = load_module("bridge_client")
local extract = load_module("extract")
local input = load_module("input")
local catalog = load_module("catalog")
local health = load_module("health")

local MOD_VERSION = "0.4.3"   -- 0.4.3: his own lasers, charging familiars, knives; 0.4.2: what he holds (`held`), the variant of each poop (`grid.poop`), `agent_health`; 0.4.1: the beam of light to the Cathedral, and which photo he holds; 0.4.0: `press` in an act (bomb, active item, card/pill), map cell, heart room, identified pills, golden key and bomb; 0.3.9: the port comes from ISAAC_AGENT_PORT (several games at once); 0.3.8: `agent_speed <n>` (experimental fast-forward); 0.3.7: explosive tears, the points of bent beams; 0.3.6: takeover keys go straight to the game; 0.3.5: `agent_seed <n>` starts a run on seed n (random seeds for evals); 0.3.4: drop Camo Undies' camouflage when the agent shoots; 0.3.3: reconnect on the death screen/paused; 0.3.2: catalog dumps for the room eval; 0.3.1: input hook only in control, timing fields
local SCHEMA_VERSION = 7       -- bridge/schema.py (the bridge also takes MOD_SCHEMA_OK)
local DECISION_INTERVAL = 2    -- game updates per decision step
local ACT_TIMEOUT = 1.0        -- seconds to wait for an action in control mode
local RECONNECT_EVERY = 60     -- game updates between connection attempts
local RENDER_RECONNECT_MS = 2000  -- same, while updates are stopped (death screen, pause)
local UPDATES_STOPPED_MS = 1000   -- no MC_POST_UPDATE for this long: the game is not running
local SLOW_FRAME_MS = 25       -- a render frame longer than this missed vsync (16.7 ms at 60 Hz)

local mode = "record"
local step = 0
local last_connect_try = -RECONNECT_EVERY
local last_update_ms = nil     -- wall time of the last MC_POST_UPDATE
local last_render_connect_ms = nil
local timed_out = false
local last_wait_ms = 0
local stale_acts = 0
local pending_cmds = {}        -- console commands to run outside MC_POST_UPDATE
local MAX_SPEED = 4
local speed = 1                -- game updates per normal one (`agent_speed <n>`); 1 = off
local speed_due = false        -- an update ran since the last render: fast-forward now
local shown_text = ""          -- one status line from the bridge (cmd "show")

-- Timing, reported with each obs (raw fields; the encoder ignores them):
-- the longest render frame and the count of slow ones since the last obs,
-- time spent in our own callbacks, and the last obs's JSON encode + send.
local last_render_t = nil
local render_max_ms, slow_frames, lua_ms, last_send_ms = 0, 0, 0, 0

-- MC_INPUT_ACTION is registered only while the agent drives the player.
-- The engine asks it about every action many times a frame, and the game's
-- main.lua only switches the engine->Lua hook on while some mod has it
-- registered (SetBuiltInCallbackState), so in record mode it is pure overhead.
local input_hooked = false
local function set_override(on)
  if not input then return end
  input.override = on
  if on == input_hooked then return end
  if on then
    mod:AddCallback(ModCallbacks.MC_INPUT_ACTION, mod.OnInputAction)
  else
    mod:RemoveCallback(ModCallbacks.MC_INPUT_ACTION, mod.OnInputAction)
  end
  input_hooked = on
end

local function send(msg)
  return bridge.send(msg, SCHEMA_VERSION)
end

local function frame_now()
  return Game():GetFrameCount()
end

local function event(name, fields)
  if not bridge or not bridge.connected() then return end
  local msg = fields or {}
  msg.t, msg.name, msg.frame = "event", name, frame_now()
  send(msg)
end

local function send_hello()
  local player = Isaac.GetPlayer(0)
  send({
    t = "hello",
    frame = frame_now(),
    mod_version = MOD_VERSION,
    port = bridge.port,
    lua_version = _VERSION,
    repentogon = REPENTOGON ~= nil,
    controller_index = player and player.ControllerIndex or nil,
    decision_interval = DECISION_INTERVAL,
  })
end

local function set_mode(m)
  mode = m
  input.clear()
  set_override(mode == "control")
  event("mode", { mode = mode })
end

local function try_connect()
  if bridge.connect() then
    timed_out = false   -- a timeout from before a disconnect is not a new one
    extract.reset()     -- resend the grid
    send_hello()
  end
end

---------------------------------------------------------------------------- messages

-- Room eval catalog (eval/catalog.py): the current floor's rooms, or the item
-- config table in chunks (one event per 100 ids keeps each line small).
local ITEM_CHUNK = 100
local function send_catalog(what)
  if what == "rooms" then
    local ok, dump = pcall(catalog.level_rooms)
    event("catalog_rooms", ok and dump or { error = tostring(dump) })
  elseif what == "items" then
    local last = catalog.num_collectibles() - 1
    for first = 1, last, ITEM_CHUNK do
      local hi = math.min(first + ITEM_CHUNK - 1, last)
      local ok, items = pcall(catalog.items, first, hi)
      event("catalog_items", { first = first, last = hi, done = hi >= last,
                               items = ok and items or nil, error = (not ok) and tostring(items) or nil })
    end
  end
end

local function handle(msg)
  if msg.t ~= "cmd" then return end
  local args = msg.args or {}
  if msg.name == "mode" and (args.mode == "record" or args.mode == "control") then
    set_mode(args.mode)
  elseif msg.name == "exec" and type(args.command) == "string" then
    pending_cmds[#pending_cmds + 1] = args.command
  elseif msg.name == "show" and type(args.text) == "string" then
    shown_text = args.text
  elseif msg.name == "catalog" and catalog then
    send_catalog(args.what)
  end
end

-- In-game hotkeys: F5-F8 are sent to the bridge, which decides what they do
-- (mode toggle, task switch). Edge-detected here so a held key fires once.
local HOTKEYS = { F5 = Keyboard.KEY_F5, F6 = Keyboard.KEY_F6, F7 = Keyboard.KEY_F7,
                  F8 = Keyboard.KEY_F8 }
local hotkey_down = {}

local function poll_hotkeys()
  for name, key in pairs(HOTKEYS) do
    local down = Input.IsButtonPressed(key, 0)
    if down and not hotkey_down[name] then event("hotkey", { key = name }) end
    hotkey_down[name] = down
  end
end

-- Read everything already waiting, without blocking.
local function drain()
  while bridge.connected() do
    local msg, err = bridge.receive(0)
    if msg then
      if msg.t ~= "act" then handle(msg) end   -- acts only matter in control mode
    elseif err ~= "bad json" then
      return
    end
  end
end

-- Lockstep: block until the act for this frame arrives or ACT_TIMEOUT passes.
-- Acts for older frames (late replies after a timeout) are dropped.
local function wait_for_action(frame)
  local t0 = bridge.now_ms()
  local deadline = t0 + ACT_TIMEOUT * 1000
  while bridge.connected() do
    local remaining = (deadline - bridge.now_ms()) / 1000
    if remaining <= 0 then break end
    local msg, err = bridge.receive(remaining)
    if msg then
      if msg.t == "act" then
        if msg.frame == frame then
          input.set_action(msg.move or 0, msg.shoot or 0, msg.press)
          input.armed = msg.takeover_armed == true
          input.owned = msg.takeover == true
          last_wait_ms = bridge.now_ms() - t0
          timed_out = false
          return
        end
        stale_acts = stale_acts + 1
      else
        handle(msg)
      end
    elseif err == "closed" then
      break
    end
  end
  input.set_action(0, 0)
  last_wait_ms = bridge.now_ms() - t0
  timed_out = true
end

---------------------------------------------------------------------------- callbacks

function mod:OnUpdate()
  if #load_errors > 0 then return end
  last_update_ms = bridge.now_ms()
  input.tick()
  speed_due = true
  local frame = frame_now()
  if not bridge.connected() then
    speed = 1                    -- never leave a person at double speed
    set_override(false)
    if frame - last_connect_try >= RECONNECT_EVERY or frame < last_connect_try then
      last_connect_try = frame
      try_connect()
    end
    if not bridge.connected() then return end
    set_override(mode == "control")
  end
  if frame % DECISION_INTERVAL ~= 0 then return end

  step = step + 1
  local t0 = bridge.now_ms()
  local obs, player = extract.observe()
  obs.t = "obs"
  obs.frame = frame
  obs.step = step
  obs.mode = mode
  obs.timeout = timed_out
  obs.wait_ms = last_wait_ms
  obs.stale_acts = stale_acts
  obs.human = input.take_human(player)
  obs.build_ms = bridge.now_ms() - t0   -- extraction cost (JSON encoding not included)
  obs.send_ms = last_send_ms           -- previous obs: JSON encode + socket send
  obs.render_max_ms = render_max_ms
  obs.slow_frames = slow_frames
  if speed > 1 then obs.speed = speed end
  obs.lua_ms = lua_ms                  -- our callbacks since the last obs (lockstep wait excluded)
  stale_acts = 0
  render_max_ms, slow_frames = 0, 0
  local t_send = bridge.now_ms()
  if not send(obs) then return end
  local t_sent = bridge.now_ms()
  last_send_ms = t_sent - t_send
  lua_ms = t_sent - t0

  if mode == "control" then
    wait_for_action(frame)
    if input.shooting() then
      local ok, dropped = pcall(input.drop_camo, player)
      if ok and dropped then event("camo_dropped") end
    end
  else
    drain()
  end
  lua_ms = lua_ms + (bridge.now_ms() - t_sent) - (mode == "control" and last_wait_ms or 0)
end

function mod:OnInputAction(entity, hook, action)
  if not input then return nil end
  return input.on_input_action(entity, hook, action)
end

function mod:OnTakeDamage(entity, amount, flags, source, countdown)
  event("damage", {
    amount = amount, flags = flags, countdown = countdown,
    source_type = source and source.Type or nil,
    source_variant = source and source.Variant or nil,
    tier = (mode == "control") and "low" or "human",
  })
  return nil  -- never block damage; any non-nil return also skips later callbacks
end

function mod:OnNewRoom()
  local room = Game():GetRoom()
  event("new_room", { idx = Game():GetLevel():GetCurrentRoomIndex(), room_type = room:GetType(),
                      shape = room:GetRoomShape(), clear = room:IsClear() })
end

function mod:OnNewLevel()
  if extract then extract.reset() end   -- the bridge drops its grid on new_level; resend even if unchanged
  local level = Game():GetLevel()
  event("new_level", { stage = level:GetStage(), stage_type = level:GetStageType() })
end

function mod:OnGameStarted(continued)
  if not bridge or not bridge.connected() then return end
  if extract then extract.reset() end   -- same: a restart into an identical start room must resend the grid
  send_hello()
  event("game_started", { continued = continued, seed = Game():GetSeeds():GetStartSeedString() })
end

function mod:OnGameEnd(gameover)
  event("game_end", { gameover = gameover })
end

function mod:OnGameExit(should_save)
  last_update_ms = nil   -- back to the menu: no render-time reconnects until a run updates
end

-- `agent_seed <n>`: the console's `seed` with Seeds.Seed2String(n), so the bridge can
-- pick a random run without knowing the seed string's checksum. `agent_health ...` sets
-- his health (health.lua). Anything else as is.
local function run_command(cmd)
  local s = cmd:match("^agent_speed (%d+)$")
  if s then
    speed = math.max(1, math.min(MAX_SPEED, math.floor(tonumber(s))))
    return "speed " .. string.format("%d", speed)
  end
  local hp = cmd:match("^agent_health(.*)$")
  if health and hp and (hp == "" or hp:find("^%s")) then
    return health.set(Isaac.GetPlayer(0), hp)
  end
  local n = cmd:match("^agent_seed (%d+)$")
  if n then
    cmd = "seed " .. Seeds.Seed2String(tonumber(n))
  end
  return Isaac.ExecuteCommand(cmd)
end

-- Extra game updates right after a normal one, only while the agent plays. Each runs
-- MC_POST_UPDATE like any other, so the lockstep holds: every decision still gets its two
-- updates. EXPERIMENTAL: Game:Update() is documented, but whether the game behaves the
-- same when it's called from a render callback has to be measured (docs/TASKS.md V9).
local function fast_forward()
  if not speed_due then return end
  speed_due = false
  for _ = 2, speed do
    if mode ~= "control" or not bridge.connected() or Game():IsPaused() then return end
    Game():Update()
  end
  speed_due = false              -- set again by the updates just made
end

function mod:OnRender()
  local now = bridge and bridge.now_ms() or 0
  if last_render_t then
    local dt = now - last_render_t
    if dt > render_max_ms then render_max_ms = dt end
    if dt > SLOW_FRAME_MS then slow_frames = slow_frames + 1 end
  end
  last_render_t = now
  if input and input.armed then input.poll(Isaac.GetPlayer(0)) end
  -- Read commands here too: MC_POST_UPDATE doesn't run while the game is paused
  -- or on the death screen, and the eval harness restarts runs from there.
  -- Safe in control mode: acts only arrive while OnUpdate is blocked waiting.
  -- Connect here too while updates are stopped: a bridge started while the game sits on
  -- the death screen or a paused prompt must reach it to send the `restart` (run_rooms).
  -- Only after a run has been seen (not from the title menu, where commands don't apply).
  if bridge and bridge.available and not bridge.connected() and last_update_ms
      and now - last_update_ms >= UPDATES_STOPPED_MS
      and (last_render_connect_ms == nil or now - last_render_connect_ms >= RENDER_RECONNECT_MS
           or now < last_render_connect_ms) then
    last_render_connect_ms = now
    try_connect()
  end
  if bridge and bridge.connected() then
    drain()
    poll_hotkeys()
  end

  -- Console commands run here, outside the update callback.
  while #pending_cmds > 0 do
    local cmd = table.remove(pending_cmds, 1)
    local ok, out = pcall(run_command, cmd)
    event("cmd_result", { command = cmd, ok = ok, output = tostring(out) })
  end

  if speed > 1 then
    local ok, err = pcall(fast_forward)
    if not ok then
      speed = 1
      event("speed_failed", { error = tostring(err) })
    end
  end

  local text
  if #load_errors > 0 then
    text = "Isaac Agent: failed to load " .. table.concat(load_errors, "; ")
  elseif not bridge.available then
    text = "Isaac Agent: socket unavailable (start with --luadebug): " .. tostring(bridge.load_error)
  else
    text = "Isaac Agent: " .. bridge.status .. " | mode " .. mode
    if bridge.custom_port then text = text .. " | port " .. string.format("%d", bridge.port) end
    if timed_out then text = text .. " | TIMEOUT" end
  end
  -- Anchor to the bottom of the screen: fixed coordinates fall off-screen in
  -- fullscreen, where the screen-coordinate height differs.
  local ok, h = pcall(Isaac.GetScreenHeight)
  local y = (ok and type(h) == "number" and h > 100) and (h - 46) or 250
  Isaac.RenderText(text, 40, y, 1, 1, 1, 0.8)
  if shown_text ~= "" and bridge.connected() then
    Isaac.RenderText(shown_text, 40, y + 12, 1, 1, 0.6, 0.8)
  end
  if bridge then lua_ms = lua_ms + (bridge.now_ms() - now) end
end

function mod:OnUnload(unloaded)
  -- Fires for every mod that unloads; only react to our own (e.g. `luamod isaac_agent`).
  if unloaded == mod and bridge then bridge.disconnect("mod unloaded") end
end

mod:AddCallback(ModCallbacks.MC_POST_UPDATE, mod.OnUpdate)
-- MC_INPUT_ACTION: added and removed by set_override (control mode only).
mod:AddCallback(ModCallbacks.MC_ENTITY_TAKE_DMG, mod.OnTakeDamage, EntityType.ENTITY_PLAYER)
mod:AddCallback(ModCallbacks.MC_POST_NEW_ROOM, mod.OnNewRoom)
mod:AddCallback(ModCallbacks.MC_POST_NEW_LEVEL, mod.OnNewLevel)
mod:AddCallback(ModCallbacks.MC_POST_GAME_STARTED, mod.OnGameStarted)
mod:AddCallback(ModCallbacks.MC_POST_GAME_END, mod.OnGameEnd)
mod:AddCallback(ModCallbacks.MC_PRE_GAME_EXIT, mod.OnGameExit)
mod:AddCallback(ModCallbacks.MC_POST_RENDER, mod.OnRender)
mod:AddCallback(ModCallbacks.MC_PRE_MOD_UNLOAD, mod.OnUnload)
