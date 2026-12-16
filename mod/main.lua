-- Isaac Agent bridge: M0 spike mod (SPEC §5, §16 spikes 1-4 and 6).
--
-- Connects to the Python bridge on 127.0.0.1:PORT, sends a minimal observation
-- every DECISION_INTERVAL game updates, and in `control` mode blocks until an
-- action arrives (lockstep), then injects it through MC_INPUT_ACTION.
--
-- Lua: common subset of the game's Lua 5.3 and REPENTOGON's Lua 5.4.
-- Everything is local; nothing is added to _G.

local mod = RegisterMod("Isaac Agent Bridge", 1)
local json = require("json")

local MOD_VERSION = "0.0.1"
local SCHEMA_VERSION = 0       -- must match bridge/schema.py
local HOST, PORT = "127.0.0.1", 8123
local DECISION_INTERVAL = 2    -- game updates per decision step
local ACT_TIMEOUT = 1.0        -- seconds to wait for an action in control mode
local RECONNECT_EVERY = 60     -- game updates between connection attempts
-- Override input polls that come with no entity too. Spike 2: not needed
-- (no movement/shoot polls arrived without an entity), so it stays off.
local OVERRIDE_NIL_ENTITY = false

-- Action head order: same as bridge/schema.py MOVE and SHOOT.
-- ButtonAction: LEFT 0, RIGHT 1, UP 2, DOWN 3, SHOOTLEFT 4, SHOOTRIGHT 5, SHOOTUP 6, SHOOTDOWN 7.
local MOVE_DIRS = {
  [0] = {},           -- none
  {2},                -- N
  {2, 1},             -- NE
  {1},                -- E
  {3, 1},             -- SE
  {3},                -- S
  {3, 0},             -- SW
  {0},                -- W
  {2, 0},             -- NW
}
local SHOOT_DIRS = {
  [0] = {},           -- none
  {6},                -- N
  {5},                -- E
  {7},                -- S
  {4},                -- W
}

---------------------------------------------------------------------------- state

local socket_ok, socket = pcall(require, "socket")
local socket_err = (not socket_ok) and tostring(socket) or nil

local client = nil
local partial = ""             -- partial line kept across receive timeouts
local mode = "record"
local step = 0
local last_connect_try = -RECONNECT_EVERY
local timed_out = false
local last_wait_ms = 0
local status = "starting"

local pressed = {}             -- ButtonAction -> bool, from the current action
local newly = {}               -- pressed this step but not the previous one
local pending_cmds = {}        -- console commands to run outside MC_POST_UPDATE
local input_polls, input_polls_nil = 0, 0
local stale_acts = 0

local function clear_action()
  for a = 0, 7 do pressed[a] = false; newly[a] = false end
end
clear_action()

local function set_action(move, shoot)
  local prev = {}
  for a = 0, 7 do prev[a] = pressed[a]; pressed[a] = false end
  for _, a in ipairs(MOVE_DIRS[move] or {}) do pressed[a] = true end
  for _, a in ipairs(SHOOT_DIRS[shoot] or {}) do pressed[a] = true end
  for a = 0, 7 do newly[a] = pressed[a] and not prev[a] end
end

local function now_ms()
  return socket.gettime() * 1000
end

---------------------------------------------------------------------------- wire

local function disconnect(why)
  if client then pcall(function() client:close() end) end
  client = nil
  partial = ""
  clear_action()
  status = "disconnected: " .. tostring(why)
end

local function send(msg)
  if not client then return false end
  msg.v = SCHEMA_VERSION
  client:settimeout(ACT_TIMEOUT)
  local ok, err = client:send(json.encode(msg) .. "\n")
  if not ok then disconnect(err); return false end
  return true
end

-- Receive one line. Returns the decoded table, or nil plus "timeout" / "closed".
local function receive(timeout)
  if not client then return nil, "closed" end
  client:settimeout(timeout)
  local line, err, part = client:receive("*l", partial)
  if line then
    partial = ""
    local ok, msg = pcall(json.decode, line)
    if ok and type(msg) == "table" then return msg end
    return nil, "bad json"
  end
  partial = part or ""
  if err ~= "timeout" then disconnect(err); return nil, "closed" end
  return nil, "timeout"
end

local function send_hello()
  local player = Isaac.GetPlayer(0)
  send({
    t = "hello",
    frame = Game():GetFrameCount(),
    mod_version = MOD_VERSION,
    lua_version = _VERSION,
    repentogon = REPENTOGON ~= nil,
    controller_index = player and player.ControllerIndex or nil,
  })
end

local function try_connect()
  if not socket_ok then return end
  local c = socket.tcp()
  c:settimeout(0.05)
  local ok, err = c:connect(HOST, PORT)
  if not ok then
    c:close()
    status = "no bridge (" .. tostring(err) .. ")"
    return
  end
  c:setoption("tcp-nodelay", true)
  client = c
  partial = ""
  timed_out = false   -- a timeout from before a disconnect is not a new one
  status = "connected"
  send_hello()
end

-- Handle a non-action message from Python.
local function handle(msg)
  if msg.t == "cmd" then
    local args = msg.args or {}
    if msg.name == "mode" and (args.mode == "record" or args.mode == "control") then
      mode = args.mode
      clear_action()
      send({t = "event", name = "mode", frame = Game():GetFrameCount(), mode = mode})
    elseif msg.name == "exec" and type(args.command) == "string" then
      table.insert(pending_cmds, args.command)
    end
  end
end

-- Read everything that is already waiting, without blocking.
local function drain()
  while client do
    local msg, err = receive(0)
    if msg then
      if msg.t ~= "act" then handle(msg) end   -- acts only matter in control mode
    elseif err ~= "bad json" then
      return
    end
  end
end

-- Lockstep: block until the `act` for this observation arrives or ACT_TIMEOUT passes.
-- Acts for older frames (late replies after a timeout) are dropped, so a slow
-- step never shifts every later action by one.
local function wait_for_action(frame)
  local t0 = now_ms()
  local deadline = t0 + ACT_TIMEOUT * 1000
  while client do
    local remaining = (deadline - now_ms()) / 1000
    if remaining <= 0 then break end
    local msg, err = receive(remaining)
    if msg then
      if msg.t == "act" then
        if msg.frame == frame then
          set_action(msg.move or 0, msg.shoot or 0)
          last_wait_ms = now_ms() - t0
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
  set_action(0, 0)
  last_wait_ms = now_ms() - t0
  timed_out = true
end

---------------------------------------------------------------------------- observation

local function human_bits(idx)
  local bits = 0
  for a = 0, 7 do
    if Input.IsActionPressed(a, idx) then bits = bits | (1 << a) end
  end
  return bits
end

local function build_obs()
  local game = Game()
  local room = game:GetRoom()
  local player = Isaac.GetPlayer(0)
  local ci = player.ControllerIndex
  local obs = {
    t = "obs",
    frame = game:GetFrameCount(),
    rframe = Isaac.GetFrameCount(),
    step = step,
    mode = mode,
    timeout = timed_out,
    wait_ms = last_wait_ms,
    lua_ms = now_ms(),
    player = {
      x = player.Position.X, y = player.Position.Y,
      vx = player.Velocity.X, vy = player.Velocity.Y,
    },
    room = {
      clear = room:IsClear(),
      ambush = room:IsAmbushActive(),
      enemies = room:GetAliveEnemiesCount(),
    },
    ci = ci,
    -- Spike 2: which controller index sees the keyboard? (changed in rep+ 1.9.7.19/20)
    human_ci = human_bits(ci),
    human_0 = human_bits(0),
    human_any = human_bits(-1),
    input_polls = input_polls,
    input_polls_nil = input_polls_nil,
    stale_acts = stale_acts,
  }
  input_polls, input_polls_nil, stale_acts = 0, 0, 0
  return obs
end

---------------------------------------------------------------------------- callbacks

function mod:OnUpdate()
  local frame = Game():GetFrameCount()
  if not client then
    if frame - last_connect_try >= RECONNECT_EVERY or frame < last_connect_try then
      last_connect_try = frame
      try_connect()
    end
    if not client then return end
  end
  if frame % DECISION_INTERVAL ~= 0 then return end

  step = step + 1
  if not send(build_obs()) then return end
  if mode == "control" then
    wait_for_action(frame)
  else
    drain()
  end
end

-- In control mode the agent owns these too, so the human can't fire them by
-- accident (spike 2: spacebar still used the active item). Not pause/menus.
local BLOCKED_IN_CONTROL = {
  [ButtonAction.ACTION_BOMB] = true,
  [ButtonAction.ACTION_ITEM] = true,
  [ButtonAction.ACTION_PILLCARD] = true,
  [ButtonAction.ACTION_DROP] = true,
}

function mod:OnInputAction(entity, hook, action)
  if BLOCKED_IN_CONTROL[action] then
    if mode ~= "control" or not client or entity == nil or entity:ToPlayer() == nil then
      return nil
    end
    if hook == InputHook.GET_ACTION_VALUE then return 0.0 end
    return false
  end
  if action > 7 then return nil end
  input_polls = input_polls + 1
  if entity == nil then input_polls_nil = input_polls_nil + 1 end
  if mode ~= "control" or not client then return nil end
  if entity == nil then
    if not OVERRIDE_NIL_ENTITY then return nil end
  elseif entity:ToPlayer() == nil then
    return nil
  end
  if hook == InputHook.GET_ACTION_VALUE then
    return pressed[action] and 1.0 or 0.0
  elseif hook == InputHook.IS_ACTION_PRESSED then
    return pressed[action]
  elseif hook == InputHook.IS_ACTION_TRIGGERED then
    return newly[action]
  end
  return nil
end

function mod:OnTakeDamage(entity, amount, flags, source, countdown)
  if client then
    send({
      t = "event", name = "damage", frame = Game():GetFrameCount(),
      amount = amount, flags = flags, countdown = countdown,
      source_type = source and source.Type or nil,
      source_variant = source and source.Variant or nil,
      tier = (mode == "control") and "low" or "human",
    })
  end
  return nil  -- never block damage; any non-nil return also skips later callbacks
end

function mod:OnNewRoom()
  if not client then return end
  local room = Game():GetRoom()
  local p0, p1 = room:GetGridPosition(0), room:GetGridPosition(1)
  send({
    t = "event", name = "new_room", frame = Game():GetFrameCount(),
    room_type = room:GetType(), shape = room:GetRoomShape(),
    grid_w = room:GetGridWidth(), grid_h = room:GetGridHeight(),
    tile_px = p1.X - p0.X,   -- spike: expect 40
    clear = room:IsClear(),
  })
end

function mod:OnGameStarted(continued)
  if client then
    send_hello()
    send({t = "event", name = "game_started", frame = Game():GetFrameCount(), continued = continued})
  end
end

function mod:OnGameEnd(gameover)
  if client then
    send({t = "event", name = "game_end", frame = Game():GetFrameCount(), gameover = gameover})
  end
end

function mod:OnRender()
  -- Console commands run here, outside the update callback.
  while #pending_cmds > 0 do
    local cmd = table.remove(pending_cmds, 1)
    local ok, out = pcall(Isaac.ExecuteCommand, cmd)
    send({t = "event", name = "cmd_result", frame = Game():GetFrameCount(),
          command = cmd, ok = ok, output = tostring(out)})
  end

  local text
  if not socket_ok then
    text = "Isaac Agent: socket unavailable (start with --luadebug): " .. tostring(socket_err)
  else
    text = "Isaac Agent: " .. status .. " | mode " .. mode
    if timed_out then text = text .. " | TIMEOUT" end
  end
  Isaac.RenderText(text, 40, 250, 1, 1, 1, 0.8)
end

function mod:OnUnload(unloaded)
  -- Fires for every mod that unloads; only react to our own (e.g. `luamod isaac_agent`).
  if unloaded == mod then disconnect("mod unloaded") end
end

mod:AddCallback(ModCallbacks.MC_POST_UPDATE, mod.OnUpdate)
mod:AddCallback(ModCallbacks.MC_INPUT_ACTION, mod.OnInputAction)
mod:AddCallback(ModCallbacks.MC_ENTITY_TAKE_DMG, mod.OnTakeDamage, EntityType.ENTITY_PLAYER)
mod:AddCallback(ModCallbacks.MC_POST_NEW_ROOM, mod.OnNewRoom)
mod:AddCallback(ModCallbacks.MC_POST_GAME_STARTED, mod.OnGameStarted)
mod:AddCallback(ModCallbacks.MC_POST_GAME_END, mod.OnGameEnd)
mod:AddCallback(ModCallbacks.MC_POST_RENDER, mod.OnRender)
mod:AddCallback(ModCallbacks.MC_PRE_MOD_UNLOAD, mod.OnUnload)
