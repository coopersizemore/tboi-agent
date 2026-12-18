-- Catalog dumps for the room eval (eval/catalog.py): raw room and item config
-- data, sent as events on request. Python decides what is usable.
--
-- API (IsaacDocs, rep): Level:GetRooms() -> list with .Size and :Get(i) (0-based);
-- RoomDescriptor.Data -> RoomConfigRoom (Type, Variant, Subtype, Shape, StageID,
-- Difficulty, Name, Spawns); RoomConfigSpawns .Size / :Get(i); RoomConfigSpawn
-- :PickEntry(r) -> RoomConfigEntry (Type, Variant, Subtype).
-- ItemConfig:GetCollectible(id) -> ItemConfigItem (Type, Hidden, Quality, Name,
-- HasTags(ItemConfig.TAG_QUEST)); nil for unused ids.

local M = {}

-- Entity type of each spawn point (first entry), or nil if the list can't be read.
local function spawn_types(data)
  local out = {}
  local ok = pcall(function()
    local spawns = data.Spawns
    for j = 0, spawns.Size - 1 do
      local entry = spawns:Get(j):PickEntry(0)
      if entry then out[#out + 1] = entry.Type end
    end
  end)
  if ok then return out end
  return nil
end

-- Every room of the current floor, with its layout data.
function M.level_rooms()
  local level = Game():GetLevel()
  local rooms = {}
  local list = level:GetRooms()
  for i = 0, list.Size - 1 do
    local desc = list:Get(i)
    local d = desc and desc.Data
    if d then
      rooms[#rooms + 1] = {
        type = d.Type, variant = d.Variant, subtype = d.Subtype, shape = d.Shape,
        stage_id = d.StageID, difficulty = d.Difficulty, name = d.Name,
        ents = spawn_types(d),
      }
    end
  end
  return {
    stage = level:GetStage(), stage_type = level:GetStageType(),
    curses = level:GetCurses(), seed = Game():GetSeeds():GetStartSeedString(),
    rooms = rooms,
  }
end

-- Collectibles [first, last], one table per existing id.
function M.items(first, last)
  local cfg = Isaac.GetItemConfig()
  local out = {}
  for id = first, last do
    local ok, it = pcall(function() return cfg:GetCollectible(id) end)
    if ok and it then
      local quest_ok, quest = pcall(function() return it:HasTags(ItemConfig.TAG_QUEST) end)
      out[#out + 1] = {
        id = id, type = it.Type, hidden = it.Hidden, quality = it.Quality, name = it.Name,
        quest = quest_ok and quest or nil,
      }
    end
  end
  return out
end

function M.num_collectibles()
  return (CollectibleType and CollectibleType.NUM_COLLECTIBLES) or 733
end

return M
