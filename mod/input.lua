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

-- MC_INPUT_ACTION handler.
-- Queries with no entity are answered too, for movement and shooting: the game
-- reads some inputs that way, e.g. Camo Undies drops its camouflage when a fire
-- button is pressed, and stayed on forever while only the player's queries
-- were overridden. [VERIFY in game: speed drops back by 0.5 after the first shot]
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
