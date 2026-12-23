-- Input override (control mode) and human input capture (record mode). SPEC §5.2.

local M = {}

-- Action head order: same as bridge/schema.py MOVE and SHOOT.
-- ButtonAction: LEFT 0, RIGHT 1, UP 2, DOWN 3, SHOOTLEFT 4, SHOOTRIGHT 5, SHOOTUP 6, SHOOTDOWN 7.
local MOVE_DIRS = {
  [0] = {}, {2}, {2, 1}, {1}, {3, 1}, {3}, {3, 0}, {0}, {2, 0},
}  -- none, N, NE, E, SE, S, SW, W, NW
local SHOOT_DIRS = {
  [0] = {}, {6}, {5}, {7}, {4},
}  -- none, N, E, S, W

-- In control mode the agent owns these, so the human can't fire them by accident.
local BLOCKED_IN_CONTROL = {
  [ButtonAction.ACTION_BOMB] = true,
  [ButtonAction.ACTION_ITEM] = true,
  [ButtonAction.ACTION_PILLCARD] = true,
  [ButtonAction.ACTION_DROP] = true,
}

-- One-shot buttons the bridge may press (`press` in an act): name -> ButtonAction. Anything
-- it doesn't press stays blocked.
local PRESSABLE = {
  bomb = ButtonAction.ACTION_BOMB,
  item = ButtonAction.ACTION_ITEM,
  pillcard = ButtonAction.ACTION_PILLCARD,
}

local pressed, newly = {}, {}
-- Buttons held for this act, and those whose press is still new. "Triggered" is answered
-- only until the next game update, or one act (2 updates) could drop two bombs.
local held_buttons, new_buttons = {}, {}
M.override = false     -- set by main.lua: true while the agent is in control
-- Takeover (0.3.6): `armed` = a key press overrides the agent, `owned` = the bridge says
-- the human has control now. While either a key is down or `owned`, movement and shooting
-- queries get no answer, so the game reads the keyboard itself: replaying the keys
-- through the bridge cost up to 3 updates (0.1 s) and lost quick taps.
M.armed, M.owned = false, false
local held, tapped = 0, 0     -- human keys down now / seen since the last observation
local reading_human = false   -- true inside human_bits: let the real input through

function M.clear()
  for a = 0, 7 do pressed[a] = false; newly[a] = false end
  held_buttons, new_buttons = {}, {}
  M.armed, M.owned = false, false
  held, tapped = 0, 0
end
M.clear()

-- `press`: list of button names (PRESSABLE) to press once, or nil.
function M.set_action(move, shoot, press)
  local prev = {}
  for a = 0, 7 do prev[a] = pressed[a]; pressed[a] = false end
  for _, a in ipairs(MOVE_DIRS[move] or {}) do pressed[a] = true end
  for _, a in ipairs(SHOOT_DIRS[shoot] or {}) do pressed[a] = true end
  for a = 0, 7 do newly[a] = pressed[a] and not prev[a] end
  held_buttons, new_buttons = {}, {}
  if type(press) == "table" then
    for _, name in ipairs(press) do
      local a = PRESSABLE[name]
      if a then held_buttons[a] = true; new_buttons[a] = true end
    end
  end
end

-- Once per game update, before any new action is set.
function M.tick()
  if next(new_buttons) then new_buttons = {} end
end

-- Bitmask of movement/shoot actions the human is pressing (bit i = ButtonAction i).
-- Spike 2: player.ControllerIndex works for keyboard.
function M.human_bits(player)
  local idx = player.ControllerIndex
  local bits = 0
  reading_human = true
  for a = 0, 7 do
    if Input.IsActionPressed(a, idx) then bits = bits | (1 << a) end
  end
  reading_human = false
  return bits
end

-- Read the human's keys between observations (every render while takeover is armed).
function M.poll(player)
  if not (M.override and M.armed and player) then return end
  held = M.human_bits(player)
  tapped = tapped | held
end

-- The `human` field of an observation: the keys down now, plus, in a takeover, taps since
-- the last observation (the game has already acted on those).
function M.take_human(player)
  local bits = M.human_bits(player)
  held = bits
  if M.override and M.armed then bits = bits | tapped end
  tapped = 0
  return bits
end

function M.human_live()
  return M.armed and (M.owned or held ~= 0)
end

function M.shooting()
  return pressed[4] or pressed[5] or pressed[6] or pressed[7]
end

-- Camo Undies drops its camouflage (NullItemID.ID_CAMO_BOOST: the +0.5 speed and
-- enemies ignoring Isaac) on a fire press, but the game doesn't read that press
-- through MC_INPUT_ACTION: in eval logs the speed stayed 1.5 for whole rooms of
-- shooting even with the entity-less queries answered. So drop it ourselves
-- when the agent shoots. Returns true if it was removed.
function M.drop_camo(player)
  if not (player and NullItemID and NullItemID.ID_CAMO_BOOST) then return false end
  local fx = player:GetEffects()
  local id = NullItemID.ID_CAMO_BOOST
  if not (fx and fx:HasNullEffect(id)) then return false end
  for _ = 1, 8 do   -- the docs give RemoveNullEffect(id) no count; it may stack
    fx:RemoveNullEffect(id)
    if not fx:HasNullEffect(id) then break end
  end
  return true
end

-- MC_INPUT_ACTION handler.
-- Queries with no entity are answered too, for movement and shooting: the game
-- may read some inputs that way (it does not for Camo Undies: see drop_camo).
function M.on_input_action(entity, hook, action)
  if not M.override or reading_human then return nil end
  if entity == nil then
    if action > 7 then return nil end
  elseif entity:ToPlayer() == nil then
    return nil
  end
  if BLOCKED_IN_CONTROL[action] then
    local on = held_buttons[action] == true
    if hook == InputHook.GET_ACTION_VALUE then return on and 1.0 or 0.0 end
    if hook == InputHook.IS_ACTION_TRIGGERED then return new_buttons[action] == true end
    return on
  end
  if action > 7 or M.human_live() then return nil end
  if hook == InputHook.GET_ACTION_VALUE then
    return pressed[action] and 1.0 or 0.0
  elseif hook == InputHook.IS_ACTION_PRESSED then
    return pressed[action]
  elseif hook == InputHook.IS_ACTION_TRIGGERED then
    return newly[action]
  end
  return nil
end

return M
