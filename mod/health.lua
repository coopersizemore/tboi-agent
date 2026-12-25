-- `agent_health` (mod 0.4.2): set the player's health, for late-start evals (TASKS V4).
-- Runs only on that command.

local M = {}

M.USAGE = "usage: agent_health <containers> <red> <soul> [black [bone [eternal]]] "
          .. "(half hearts; bone and eternal as the game counts them)"

-- Take away a kind of heart. pcall: a build without the member must not stop the rest.
local function clear(p, get, add)
  pcall(function()
    local n = p[get](p)
    if n > 0 then p[add](p, -n) end
  end)
end

local function report(p)
  return string.format("health containers=%d red=%d soul=%d black_mask=%d bone=%d eternal=%d",
                       p:GetMaxHearts(), p:GetHearts(), p:GetSoulHearts(), p:GetBlackHearts(),
                       p:GetBoneHearts(), p:GetEternalHearts())
end

-- `text`: what follows the command's name. Returns the line for cmd_result.
function M.set(p, text)
  local v = {}
  for word in text:gmatch("%S+") do
    local n = word:match("^%d+$") and tonumber(word)
    if not n or n > 99 then return M.USAGE end
    v[#v + 1] = math.floor(n)
  end
  if #v < 3 or #v > 6 then return M.USAGE end
  local containers, red, soul = v[1], v[2], v[3]
  local black, bone, eternal = v[4] or 0, v[5] or 0, v[6] or 0
  if containers % 2 ~= 0 then return "containers must be even (half hearts). " .. M.USAGE end
  if red + soul + black + bone == 0 then return "refused: that would leave him no health" end

  clear(p, "GetEternalHearts", "AddEternalHearts")
  clear(p, "GetGoldenHearts", "AddGoldenHearts")
  clear(p, "GetBrokenHearts", "AddBrokenHearts")
  clear(p, "GetRottenHearts", "AddRottenHearts")
  -- Containers before the soul hearts go, so he is not left with nothing in between.
  p:AddMaxHearts(containers - p:GetMaxHearts(), true)
  clear(p, "GetBoneHearts", "AddBoneHearts")
  if bone > 0 then p:AddBoneHearts(bone) end
  p:AddHearts(red - p:GetHearts())
  clear(p, "GetSoulHearts", "AddSoulHearts")    -- black hearts are soul hearts
  if soul > 0 then p:AddSoulHearts(soul) end
  if black > 0 then p:AddBlackHearts(black) end
  if eternal > 0 then p:AddEternalHearts(1) end  -- two would turn into a container
  return report(p)
end

return M
