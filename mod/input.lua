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

-- In control mode the agent owns these too, so the human can't fire them by accident.
local BLOCKED_IN_CONTROL = {
  [ButtonAction.ACTION_BOMB] = true,
  [ButtonAction.ACTION_ITEM] = true,
  [ButtonAction.ACTION_PILLCARD] = true,
  [ButtonAction.ACTION_DROP] = true,
}

local pressed, newly = {}, {}
M.override = false     -- set by main.lua: true while the agent is in control
local reading_human = false   -- true inside human_bits: let the real input through

function M.clear()
  for a = 0, 7 do pressed[a] = false; newly[a] = false end
end
M.clear()

function M.set_action(move, shoot)
  local prev = {}
  for a = 0, 7 do prev[a] = pressed[a]; pressed[a] = false end
  for _, a in ipairs(MOVE_DIRS[move] or {}) do pressed[a] = true end
  for _, a in ipairs(SHOOT_DIRS[shoot] or {}) do pressed[a] = true end
  for a = 0, 7 do newly[a] = pressed[a] and not prev[a] end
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
    if hook == InputHook.GET_ACTION_VALUE then return 0.0 end
    return false
  end
  if action > 7 then return nil end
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
