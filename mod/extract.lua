-- Raw state extraction (SPEC §5.3). Keep it thin: read values, no normalization,
-- no slot assignment. bridge/encode.py turns this into schema arrays.
-- Every API name here is checked against the game's enums.lua / LuaDocs.

local M = {}

-- Caps on list lengths, so one crowded room can't make a huge message.
-- Python logs when a cap is hit (`truncated`).
local MAX = { npcs = 64, projectiles = 96, tears = 32, lasers = 16, creep = 96, pickups = 32, bombs = 16,
              effects = 24, slots = 16, lights = 4,
              own_lasers = 16, familiars = 8, knives = 4 }

local T_PLAYER = EntityType.ENTITY_PLAYER
local T_TEAR = EntityType.ENTITY_TEAR
local T_FAMILIAR = EntityType.ENTITY_FAMILIAR
local T_BOMB = EntityType.ENTITY_BOMB
local T_PICKUP = EntityType.ENTITY_PICKUP
local T_LASER = EntityType.ENTITY_LASER
local T_KNIFE = EntityType.ENTITY_KNIFE     -- Mom's Knife, and what else he swings
local T_PROJECTILE = EntityType.ENTITY_PROJECTILE
local T_EFFECT = EntityType.ENTITY_EFFECT
local T_SLOT = EntityType.ENTITY_SLOT   -- machines and beggars: solid, some cost health

-- Enemy creep variants (the PLAYER_CREEP_* ones are left out on purpose).
local CREEP = {}
for _, name in ipairs({ "CREEP_RED", "CREEP_GREEN", "CREEP_YELLOW", "CREEP_WHITE", "CREEP_BLACK",
                        "CREEP_BROWN", "CREEP_SLIPPERY_BROWN", "CREEP_SLIPPERY_BROWN_GROWING",
                        "CREEP_STATIC", "CREEP_LIQUID_POOP" }) do
  local v = EffectVariant[name]
  if v then CREEP[v] = true end
end

-- Round to 2 decimals and turn NaN/inf into 0: the game's json.lua writes
-- numbers with tostring(), which would produce invalid JSON for those.
-- Non-creep effects that hurt or telegraph something that will (shockwaves,
-- stomp shadows, landing targets, fire jets, ...). Explosions hurt the player
-- whoever made them; the rest are skipped when the player spawned them.
local HAZARD_FX = {}
for _, name in ipairs({ "BOMB_EXPLOSION", "CRACK_THE_SKY", "MOM_FOOT_STOMP", "TARGET", "SPIKE",
                        "SHOCKWAVE", "SHOCKWAVE_DIRECTIONAL", "SHOCKWAVE_RANDOM", "CRACKWAVE",
                        "BIG_CRACKWAVE", "BRIMSTONE_SWIRL", "ENEMY_BRIMSTONE_SWIRL", "MOMS_HAND",
                        "BIG_HORN_HAND", "HUSH_LASER", "HUSH_LASER_UP", "FIRE_JET", "FIRE_WAVE",
                        "MOTHER_SHOCKWAVE", "ROCKET", "SMALL_ROCKET" }) do
  local v = EffectVariant[name]
  if v then HAZARD_FX[v] = true end
end
local FX_BOMB_EXPLOSION = EffectVariant.BOMB_EXPLOSION
local FX_LIGHT = EffectVariant.HEAVEN_LIGHT_DOOR   -- up to the Cathedral, after It Lives and Hush
local POLAROID, NEGATIVE = CollectibleType.COLLECTIBLE_POLAROID, CollectibleType.COLLECTIBLE_NEGATIVE
local GRID_POOP = GridEntityType.GRID_POOP

-- Familiars that charge while he shoots and go off when he stops (mod 0.4.3, tasks C11 and T11).
-- Only these are sent: with flies and spiders the list would get long.
local CHARGING = {}
for _, name in ipairs({ "LIL_BRIMSTONE", "LIL_GURDY", "LIL_ABADDON" }) do
  local v = FamiliarVariant[name]
  if v then CHARGING[v] = true end
end
local HELD_EVERY = 60     -- game updates between full looks at what he holds

-- TearFlags are BitSet128 objects in Repentance, not numbers: test with & and
-- compare against TEAR_NORMAL. pcall in case a build differs.
local function has_tear_flag(p, flag)
  if not flag then return false end
  local ok, v = pcall(function() return (p.TearFlags & flag) ~= TearFlags.TEAR_NORMAL end)
  return ok and v or false
end

local function r2(x)
  if x ~= x or x == math.huge or x == -math.huge then return 0 end
  return math.floor(x * 100 + 0.5) / 100
end

-- Does this pedestal show "?" instead of its item? True for Curse of the Blind and the unknown
-- choice in some treasure rooms. No vanilla call tells, so compare a strip of pixels with the
-- question mark's picture (the way the External Item Descriptions mod does). nil: can't tell.
local question_mark = nil
local function shows_question_mark(e)
  local ok, same = pcall(function()
    if not question_mark then
      local s = Sprite()
      s:Load("gfx/005.100_collectible.anm2", true)
      s:ReplaceSpritesheet(1, "gfx/items/collectibles/questionmark.png")
      s:LoadGraphics()
      question_mark = s
    end
    local spr, zero = e:GetSprite(), Vector(0, 0)
    question_mark:SetFrame(spr:GetAnimation(), spr:GetFrame())
    for x = -1, 1 do
      for y = -40, 10, 3 do
        local a = question_mark:GetTexel(Vector(x, y), zero, 1, 1)
        local b = spr:GetTexel(Vector(x, y), zero, 1, 1)
        if a.Red ~= b.Red or a.Green ~= b.Green or a.Blue ~= b.Blue then return false end
      end
    end
    return true
  end)
  if ok then return same end
  return nil
end

local function push(list, cap, item, counts, key)
  if #list < cap then
    list[#list + 1] = item
  else
    counts[key] = (counts[key] or 0) + 1
  end
end

-- What a pill does, only if the player knows it: a color not yet identified stays unknown.
local function known_pill(color, p)
  if not color or color == 0 then return nil end
  local ok, effect = pcall(function()
    local pool = Game():GetItemPool()
    if not pool:IsPillIdentified(color) then return nil end
    return pool:GetPillEffect(color, p)
  end)
  return ok and effect or nil
end

local function player_obs(p)
  local active = p:GetActiveItem()
  local active_max = 0
  if active and active > 0 then
    local ok, cfg = pcall(function() return Isaac.GetItemConfig():GetCollectible(active) end)
    if ok and cfg then active_max = cfg.MaxCharges end
  end
  local weapons = 0
  for w = 1, 15 do
    if p:HasWeaponType(w) then weapons = weapons | (1 << w) end
  end
  return {
    x = r2(p.Position.X), y = r2(p.Position.Y),
    vx = r2(p.Velocity.X), vy = r2(p.Velocity.Y),
    size = r2(p.Size),
    hearts = p:GetHearts(), max_hearts = p:GetMaxHearts(),
    soul = p:GetSoulHearts(), black_mask = p:GetBlackHearts(),
    bone = p:GetBoneHearts(), eternal = p:GetEternalHearts(),
    iframes = p:GetDamageCooldown(),
    speed = r2(p.MoveSpeed), max_fire_delay = r2(p.MaxFireDelay), fire_delay = r2(p.FireDelay),
    shot_speed = r2(p.ShotSpeed), range = r2(p.TearRange), damage = r2(p.Damage),
    can_fly = p.CanFly, weapons = weapons,
    active = active, active_charge = p:GetActiveCharge(), active_max = active_max,
    keys = p:GetNumKeys(), bombs = p:GetNumBombs(), coins = p:GetNumCoins(),
    luck = r2(p.Luck), player_type = p:GetPlayerType(), n_items = p:GetCollectibleCount(),
    can_shoot = p:CanShoot(), holding = p:IsHoldingItem(),
    -- Held trinkets and pocket items: walking onto another one swaps it.
    trinket0 = p:GetTrinket(0), trinket1 = p:GetTrinket(1), max_trinkets = p:GetMaxTrinkets(),
    card = p:GetCard(0), pill = p:GetPill(0), pill_effect = known_pill(p:GetPill(0), p),
    golden_key = p:HasGoldenKey(), golden_bomb = p:HasGoldenBomb(),
    polaroid = p:HasCollectible(POLAROID), negative = p:HasCollectible(NEGATIVE),
    can_red = p:CanPickRedHearts(), can_soul = p:CanPickSoulHearts(),
    spectral = has_tear_flag(p, TearFlags.TEAR_SPECTRAL),
    piercing = has_tear_flag(p, TearFlags.TEAR_PIERCING),
    homing = has_tear_flag(p, TearFlags.TEAR_HOMING),
    explosive = has_tear_flag(p, TearFlags.TEAR_EXPLOSIVE),   -- Ipecac: his shots hurt him
  }
end

-- What he holds (mod 0.4.2): every collectible with its count, and every trinket, swallowed
-- ones included. Looking through ~900 ids is too much for every step, so it happens when one of
-- the cheap numbers below changes and otherwise every HELD_EVERY updates (a reroll keeps the
-- count). Sent only when it differs from what was sent last, and after M.reset.
-- [VERIFY in the game: HasTrinket is true for a swallowed trinket.]
local held_key, held_sent, held_at = nil, nil, 0

local function scan_held(p)
  local items, trinkets = {}, {}
  for id = 1, CollectibleType.NUM_COLLECTIBLES - 1 do
    local n = p:GetCollectibleNum(id)
    if n > 0 then items[#items + 1] = string.format("%d:%d", id, n) end
  end
  for id = 1, TrinketType.NUM_TRINKETS - 1 do
    if p:HasTrinket(id) then trinkets[#trinkets + 1] = string.format("%d", id) end
  end
  return table.concat(items, ","), table.concat(trinkets, ",")
end

local function held_obs(p)
  local frame = Game():GetFrameCount()
  local key = table.concat({ p:GetCollectibleCount(), p:GetActiveItem(), p:GetTrinket(0),
                             p:GetTrinket(1), p:GetPlayerType() }, ",")
  if key == held_key and frame >= held_at and frame - held_at < HELD_EVERY then return nil end
  held_key, held_at = key, frame
  local items, trinkets = scan_held(p)
  local both = items .. "|" .. trinkets
  if both == held_sent then return nil end
  held_sent = both
  return { items = items, trinkets = trinkets }
end

local function base(e)
  return {
    x = r2(e.Position.X), y = r2(e.Position.Y),
    vx = r2(e.Velocity.X), vy = r2(e.Velocity.Y),
    size = r2(e.Size),
  }
end

local function laser_end(l)
  local ok, p = pcall(function() return l:GetEndPoint() end)
  if ok and p then return p end
  return l.EndPoint
end

-- A homing beam (Vis Versa) bends, and its Position and end point don't show it: send the
-- points it runs through, at most 12. [VERIFY in the game: GetSamples on such a beam.]
local function laser_samples(l)
  local pts = {}
  pcall(function()
    if not l:IsSampleLaser() then return end
    local list = l:GetSamples()
    local n = list.Size
    local every = math.max(1, math.ceil(n / 12))
    for i = 0, n - 1, every do
      local v = list:Get(i)
      pts[#pts + 1] = r2(v.X)
      pts[#pts + 1] = r2(v.Y)
    end
  end)
  if #pts > 0 then return pts end
end

local function laser_obs(l, e)
  local ep = laser_end(l)
  local o = { x = r2(e.Position.X), y = r2(e.Position.Y), size = r2(e.Size),
              angle = r2(l.AngleDegrees), timeout = l.Timeout,
              circle = l:IsCircleLaser(), radius = r2(l.Radius), var = e.Variant }
  if ep then o.ex, o.ey = r2(ep.X), r2(ep.Y) end
  return o
end

local function entities_obs()
  local out = { npcs = {}, projectiles = {}, tears = {}, lasers = {}, creep = {}, pickups = {}, bombs = {},
                effects = {}, slots = {}, lights = {}, own_lasers = {}, familiars = {}, knives = {} }
  local truncated = {}
  local list = Isaac.GetRoomEntities()
  for i = 1, #list do
    local e = list[i]
    local t = e.Type
    if t == T_PROJECTILE then
      local p = e:ToProjectile()
      local o = base(e)
      o.height, o.fall_speed, o.fall_accel = r2(p.Height), r2(p.FallingSpeed), r2(p.FallingAccel)
      o.var = e.Variant
      o.flags = p.ProjectileFlags                 -- plain int (ProjectileFlags enum, up to 1<<57)
      o.homing, o.curving = r2(p.HomingStrength), r2(p.CurvingStrength)
      o.dmg = r2(p.Damage)
      o.spawner = e.SpawnerType
      push(out.projectiles, MAX.projectiles, o, truncated, "projectiles")
    elseif t == T_TEAR then
      if e.SpawnerType == T_PLAYER then   -- for tear-physics calibration (SPEC §11.7)
        local tr = e:ToTear()
        local o = base(e)
        o.height, o.fall_speed = r2(tr.Height), r2(tr.FallingSpeed)
        push(out.tears, MAX.tears, o, truncated, "tears")
      end
    elseif t == T_LASER then
      if e.SpawnerType ~= T_PLAYER and e.SpawnerType ~= T_FAMILIAR then
        local l = e:ToLaser()
        local o = laser_obs(l, e)
        o.pts = laser_samples(l)
        push(out.lasers, MAX.lasers, o, truncated, "lasers")
      else   -- his own and his familiars', apart: they hurt nobody on his side
        local o = laser_obs(e:ToLaser(), e)
        o.spawner, o.spawner_var, o.age = e.SpawnerType, e.SpawnerVariant, e.FrameCount
        push(out.own_lasers, MAX.own_lasers, o, truncated, "own_lasers")
      end
    elseif t == T_FAMILIAR then
      if CHARGING[e.Variant] then
        local f = e:ToFamiliar()
        local o = base(e)
        local spr = e:GetSprite()
        o.var, o.state, o.cooldown, o.dir = e.Variant, f.State, f.FireCooldown, f.ShootDirection
        o.anim, o.anim_frame = spr:GetAnimation(), spr:GetFrame()
        push(out.familiars, MAX.familiars, o, truncated, "familiars")
      end
    elseif t == T_KNIFE then
      local k = e:ToKnife()
      if k then
        local o = base(e)
        o.var, o.sub = e.Variant, e.SubType
        o.charge, o.flying, o.rot = r2(k.Charge), k:IsFlying(), r2(k.Rotation)
        o.dist = r2(k:GetKnifeDistance())
        push(out.knives, MAX.knives, o, truncated, "knives")
      end
    elseif t == T_EFFECT and e.Variant == FX_LIGHT then
      push(out.lights, MAX.lights, { x = r2(e.Position.X), y = r2(e.Position.Y) }, truncated, "lights")
    elseif t == T_EFFECT then
      if CREEP[e.Variant] then
        local fx = e:ToEffect()
        local o = { x = r2(e.Position.X), y = r2(e.Position.Y), size = r2(e.Size),
                    scale = r2(fx.Scale), timeout = fx.Timeout, var = e.Variant }
        push(out.creep, MAX.creep, o, truncated, "creep")
      elseif HAZARD_FX[e.Variant] and (e.Variant == FX_BOMB_EXPLOSION
          or (e.SpawnerType ~= T_PLAYER and e.SpawnerType ~= T_FAMILIAR)) then
        local fx = e:ToEffect()
        local o = { x = r2(e.Position.X), y = r2(e.Position.Y), vx = r2(e.Velocity.X),
                    vy = r2(e.Velocity.Y), size = r2(e.Size), var = e.Variant,
                    scale = r2(fx.Scale), timeout = fx.Timeout, state = fx.State,
                    age = e.FrameCount, rot = r2(fx.Rotation), spawner = e.SpawnerType }
        push(out.effects, MAX.effects, o, truncated, "effects")
      end
    elseif t == T_PICKUP then
      local pk = e:ToPickup()
      local o = { x = r2(e.Position.X), y = r2(e.Position.Y), var = e.Variant, sub = e.SubType,
                  price = pk.Price, options = pk.OptionsPickupIndex, wait = pk.Wait,
                  shop = pk:IsShopItem() }
      if e.Variant == PickupVariant.PICKUP_PILL then
        o.pill_effect = known_pill(e.SubType, Isaac.GetPlayer(0))
      elseif e.Variant == PickupVariant.PICKUP_COLLECTIBLE and e.SubType ~= 0 then
        o.touched, o.blind = pk.Touched, shows_question_mark(e)
      end
      push(out.pickups, MAX.pickups, o, truncated, "pickups")
    elseif t == T_BOMB then
      -- All bombs: troll bombs and the player's own both hurt the player.
      -- Vanilla has no fuse getter, so send the age (FrameCount) instead.
      local o = base(e)
      o.var, o.spawner = e.Variant, e.SpawnerType
      o.age = e.FrameCount
      o.radius_mult = r2(e:ToBomb().RadiusMultiplier)
      push(out.bombs, MAX.bombs, o, truncated, "bombs")
    elseif t == T_SLOT then
      local o = base(e)
      o.var, o.sub = e.Variant, e.SubType
      o.coll = e.EntityCollisionClass
      push(out.slots, MAX.slots, o, truncated, "slots")
    elseif t ~= T_PLAYER and t ~= T_FAMILIAR then
      local npc = e:ToNPC()
      if npc then
        local o = base(e)
        o.type, o.var, o.sub = t, e.Variant, e.SubType
        o.hp, o.max_hp = r2(e.HitPoints), r2(e.MaxHitPoints)
        o.active = e:IsActiveEnemy(false)
        o.vuln = e:IsVulnerableEnemy()
        o.boss = e:IsBoss()
        o.flying = e:IsFlying()
        o.invinc = e:IsInvincible()
        o.coll = e.EntityCollisionClass   -- 0 = intangible (burrowed, submerged, ...)
        o.visible = e.Visible
        -- Attack telegraphs and enemy-specific behavior (SPEC §5.3): the
        -- generic AI state, the animation the sprite is playing, and height
        -- above the floor (leapers, jumping bosses).
        o.state, o.state_frame = npc.State, npc.StateFrame
        local spr = e:GetSprite()
        o.anim, o.anim_frame = spr:GetAnimation(), spr:GetFrame()
        o.off_y = r2(e.PositionOffset.Y)
        o.champion = npc:GetChampionColorIdx()   -- -1 if not a champion
        o.eflags = e:GetEntityFlags()            -- charm/friendly/fear/freeze/...
        o.proj_cd = npc.ProjectileCooldown
        o.segment = e.Parent ~= nil              -- part of a multi-entity NPC (Larry Jr.)
        o.age = e.FrameCount
        push(out.npcs, MAX.npcs, o, truncated, "npcs")
      end
    end
  end
  -- Rare: left out of the message when there are none.
  for _, key in ipairs({ "own_lasers", "familiars", "knives" }) do
    if #out[key] == 0 then out[key] = nil end
  end
  out.truncated = truncated
  return out
end

-- Grid as comma-joined strings (much cheaper to JSON-encode than arrays).
local function grid_strings(room)
  local n = room:GetGridSize()
  local types, states, colls = {}, {}, {}
  local poops = {}   -- "tile:variant": red poop hurts to touch, the other kinds don't
  for i = 0, n - 1 do
    local g = room:GetGridEntity(i)
    if g then
      types[i + 1] = g:GetType()
      states[i + 1] = g.State
      if types[i + 1] == GRID_POOP then
        local ok, v = pcall(function() return string.format("%d:%d", i, g:GetVariant()) end)
        if ok then poops[#poops + 1] = v end
      end
    else
      types[i + 1] = 0
      states[i + 1] = 0
    end
    colls[i + 1] = room:GetGridCollision(i)
  end
  return table.concat(types, ","), table.concat(states, ","), table.concat(colls, ","),
         table.concat(poops, ",")
end

-- Floor-map info for a door's target room. ListIndex is a stable room id
-- (a large room covers several grid indices but has one ListIndex).
local function target_info(level, idx)
  local ok, desc = pcall(function() return level:GetRoomByIdx(idx) end)
  if ok and desc and desc.Data then
    return desc.ListIndex, desc.Clear, desc.VisitedCount
  end
  return -1, false, 0
end

local function doors_obs(room, level)
  local doors = {}
  for slot = 0, 7 do
    local d = room:GetDoor(slot)
    if d then
      local list_idx, clear, visited = target_info(level, d.TargetRoomIndex)
      doors[#doors + 1] = {
        slot = slot, idx = d:GetGridIndex(), open = d:IsOpen(), locked = d:IsLocked(),
        target_type = d.TargetRoomType, target_idx = d.TargetRoomIndex,
        target_list = list_idx, target_clear = clear, target_visited = visited,
      }
    end
  end
  return doors
end

-- The grid is only sent when it changes (or after M.reset), to keep messages small.
local last_grid_key = nil

function M.reset()
  last_grid_key = nil
  held_key, held_sent = nil, nil
end

function M.room_obs()
  local game = Game()
  local room = game:GetRoom()
  local level = game:GetLevel()
  local tl, g0 = room:GetTopLeftPos(), room:GetGridPosition(0)
  local o = {
    shape = room:GetRoomShape(), type = room:GetType(),
    w = room:GetGridWidth(), h = room:GetGridHeight(),
    tl_x = r2(tl.X), tl_y = r2(tl.Y), g0_x = r2(g0.X), g0_y = r2(g0.Y),
    frame = room:GetFrameCount(),
    clear = room:IsClear(), ambush = room:IsAmbushActive(),
    alive = room:GetAliveEnemiesCount(),
    stage = level:GetStage(), stage_type = level:GetStageType(),
    idx = level:GetCurrentRoomIndex(),
    list_idx = level:GetCurrentRoomDesc().ListIndex,
    curses = level:GetCurses(), bosses_alive = room:GetAliveBossesCount(),
    difficulty = game.Difficulty,
    doors = doors_obs(room, level),
  }
  local desc = level:GetCurrentRoomDesc()
  if desc and desc.Data then
    o.variant, o.subtype = desc.Data.Variant, desc.Data.Subtype   -- layout id, for `goto`
  end
  if desc then o.grid_idx = desc.GridIndex end   -- map cell of the room's top left corner
  local types, states, colls, poops = grid_strings(room)
  local key = o.idx .. "|" .. types .. "|" .. states .. "|" .. colls .. "|" .. poops
  if key ~= last_grid_key then
    last_grid_key = key
    o.grid = { types = types, states = states, colls = colls, poop = poops }
  end
  return o
end

function M.observe()
  local player = Isaac.GetPlayer(0)
  local obs = entities_obs()
  obs.player = player_obs(player)
  obs.room = M.room_obs()
  local ok, held = pcall(held_obs, player)
  if ok then obs.held = held end
  return obs, player
end

return M
