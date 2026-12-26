"""Run the real mod (mod/*.lua) inside a fake game, under Lua 5.3 AND 5.4.

    uv pip install lupa            # once (or: pip install lupa)
    python .claude/skills/isaac-modding-api/scripts/fake_game.py

Run from the repo root. It loads the game's real enums.lua, stubs the Isaac
API objects the mod touches (player, room, level, entities, Input, Keyboard,
socket), wires the mod's socket to the real Python Bridge in-process, drives
~40 frames of MC_POST_UPDATE/MC_POST_RENDER plus damage/input callbacks, and
checks that observations, events and the encoder round-trip.

When you add a new API call to the mod, add it to the fakes below first:
the harness fails with "attempt to call a nil value (method 'X')" otherwise.
That error is the point: it means the call isn't stubbed, not that the real
API lacks it. Whether the REAL game has it is checked against enums.lua and
IsaacDocs, never here. Remember FAKE is a %-format string: write %% for a
literal percent sign in Lua code.

pytest runs this too (tests/test_mod_fake.py: `run_version` per Lua version),
skipped where lupa or the game's scripts are missing.
"""
import importlib
import json
import sys
import tempfile
import traceback
from pathlib import Path

sys.path.insert(0, ".")
from bridge import schema as S  # noqa: E402
from bridge.logger import DemoLogger, load_session  # noqa: E402
from bridge.server import Bridge, PatternController  # noqa: E402

VERSIONS = ("lua53", "lua54")
GAME_SCRIPTS = r"C:/Program Files (x86)/Steam/steamapps/common/The Binding of Isaac Rebirth/resources/scripts"
FAKE = r'''
package.path = [[%s/?.lua;]] .. package.path
CLOCK = 0          -- seconds; the harness moves it on to fake time passing
package.preload["socket"] = function()
  local S = {}
  function S.gettime() CLOCK = CLOCK + 0.0001; return CLOCK end
  function S.tcp()
    local c = {}
    function c:settimeout() end
    function c:setoption() end
    function c:connect(_, p) CONNECT_PORT = p; if CONNECT_FAIL then return nil, "connection refused" end; return 1 end
    function c:close() end
    function c:send(s) return py_send(s:sub(1, -2)) end
    function c:receive()
      if RECV_CLOSED then RECV_CLOSED = false; return nil, "closed", "" end
      local l = py_recv(); if l then return l end; return nil, "timeout", "" end
    return c
  end
  return S
end
-- enums (subset, values from enums.lua)
ModCallbacks = {MC_POST_UPDATE=1,MC_POST_RENDER=2,MC_ENTITY_TAKE_DMG=11,MC_INPUT_ACTION=13,MC_POST_GAME_STARTED=15,MC_POST_GAME_END=16,MC_PRE_GAME_EXIT=17,MC_POST_NEW_LEVEL=18,MC_POST_NEW_ROOM=19,MC_PRE_MOD_UNLOAD=73}
InputHook = {IS_ACTION_PRESSED=0, IS_ACTION_TRIGGERED=1, GET_ACTION_VALUE=2}
EntityType = {ENTITY_PLAYER=1, ENTITY_TEAR=2, ENTITY_FAMILIAR=3, ENTITY_BOMB=4, ENTITY_PICKUP=5, ENTITY_LASER=7, ENTITY_KNIFE=8, ENTITY_PROJECTILE=9, ENTITY_EFFECT=1000, ENTITY_SLOT=6}
FamiliarVariant = {LIL_BRIMSTONE=61, LIL_GURDY=87, LIL_ABADDON=230}
PickupVariant = {PICKUP_PILL=70, PICKUP_COLLECTIBLE=100}
function Vector(x, y) return {X=x, Y=y} end
-- Sprites here have one color: 7 is the question mark.
local function sprite(color)
  return {Load=function() end, ReplaceSpritesheet=function() end, LoadGraphics=function() end, SetFrame=function() end,
    GetAnimation=function() return "Walk" end, GetFrame=function() return 3 end,
    GetTexel=function() return {Red=color, Green=0, Blue=0} end}
end
function Sprite() return sprite(7) end
GridEntityType = {GRID_POOP=14}
TrinketType = {NUM_TRINKETS=190}
ButtonAction = {ACTION_BOMB=8, ACTION_ITEM=9, ACTION_PILLCARD=10, ACTION_DROP=11}
EffectVariant = {CREEP_RED=22, CREEP_GREEN=23, PLAYER_CREEP_RED=46, BOMB_EXPLOSION=1, TARGET=30, SHOCKWAVE=61, HEAVEN_LIGHT_DOOR=39}
local BS = {}
BS.__index = BS
function BitSet128(l, h) return setmetatable({l=l, h=h}, BS) end
BS.__band = function(a, b) return BitSet128(a.l & b.l, a.h & b.h) end
BS.__eq = function(a, b) return a.l == b.l and a.h == b.h end
TearFlags = {TEAR_NORMAL=BitSet128(0,0), TEAR_SPECTRAL=BitSet128(1,0), TEAR_PIERCING=BitSet128(2,0), TEAR_HOMING=BitSet128(4,0)}
REGISTERED = {}
function RegisterMod() return {AddCallback=function(self, id, fn) REGISTERED[id]=function(...) return fn(self, ...) end end,
  RemoveCallback=function(self, id, fn) REGISTERED[id]=nil end} end
function include(name) return dofile("mod/" .. name .. ".lua") end
FRAME = 0
local function V(x,y) return {X=x,Y=y} end
local function ent(t, x, y, extra)
  local e = {Type=t, Variant=0, SubType=0, Position=V(x,y), Velocity=V(1.5,-0.25), Size=13, HitPoints=8, MaxHitPoints=10,
    SpawnerType=0, EntityCollisionClass=4, Visible=true, State=4, StateFrame=2, PositionOffset=V(0,-5), ProjectileCooldown=10, FrameCount=5}
  for k,v in pairs(extra or {}) do e[k]=v end
  function e:GetSprite() return sprite(self.color or 0) end
  function e:GetChampionColorIdx() return -1 end
  function e:GetEntityFlags() return 1 << 29 end
  function e:ToNPC() if self.Type >= 10 and self.Type < 1000 then return self end end
  function e:ToProjectile() return {Height=-23.5, FallingSpeed=0.1, FallingAccel=0.0, ProjectileFlags=(1 << 1) | (1 << 57), HomingStrength=0, CurvingStrength=0.1, Damage=1} end
  function e:ToTear() return {Height=-20, FallingSpeed=0} end
  function e:ToLaser() return {AngleDegrees=90, Timeout=10, Radius=0, IsCircleLaser=function() return false end, GetEndPoint=function() return V(x, y+200) end} end
  function e:ToFamiliar() return {State=1, FireCooldown=12, ShootDirection=2} end
  function e:ToKnife() return {Charge=0.5, Rotation=90, IsFlying=function() return true end, GetKnifeDistance=function() return 42.5 end} end
  function e:ToEffect() return {Scale=1, Timeout=40, State=0, Rotation=0} end
  function e:ToPickup() return {Price=0, Touched=false, OptionsPickupIndex=0, Wait=0, IsShopItem=function() return false end} end
  function e:IsActiveEnemy() return self.Type >= 10 and self.Type ~= 33 end
  function e:IsVulnerableEnemy() return true end
  function e:IsBoss() return false end
  function e:IsFlying() return false end
  function e:IsInvincible() return false end
  return e
end
ENTS = { ent(4, 360, 300, {Variant=3, SpawnerType=404, FrameCount=30, ToBomb=function() return {RadiusMultiplier=1} end}), ent(10, 400, 300), ent(33, 200, 220), ent(9, 500, 300), ent(2, 340, 280, {SpawnerType=1}),
         ent(7, 100, 100), ent(1000, 300, 340, {Variant=22}), ent(1000, 300, 340, {Variant=46}), ent(5, 120, 180, {Variant=20}), ent(5, 140, 180, {Variant=70, SubType=4}), ent(5, 160, 180, {Variant=100, SubType=1}), ent(5, 180, 180, {Variant=100, SubType=2, color=7}), ent(1000, 250, 250, {Variant=61, SpawnerType=10}), ent(1000, 260, 250, {Variant=30, SpawnerType=1}), ent(1000, 360, 280, {Variant=39}), ent(6, 420, 200, {Variant=2}),
         ent(7, 340, 300, {SpawnerType=1, SpawnerVariant=0}), ent(7, 330, 310, {SpawnerType=3, SpawnerVariant=61}),
         ent(3, 330, 310, {Variant=61}), ent(3, 320, 310, {Variant=43}), ent(8, 382.5, 300) }
NO_ENTS = {}
local types, colls = {}, {}
for i = 0, 134 do local r, c = i // 15, i %% 15; local border = r == 0 or r == 8 or c == 0 or c == 14
  types[i] = border and 15 or 0; colls[i] = border and 4 or 0 end
types[22] = 2; colls[22] = 3
types[37] = 14; colls[37] = 3; types[38] = 14; colls[38] = 3    -- two poops, the second red
POOP = {[37]=0, [38]=1}
local room = {
  IsClear=function() return false end, IsAmbushActive=function() return false end, GetAliveEnemiesCount=function() return 1 end, GetAliveBossesCount=function() return 0 end,
  GetGridPosition=function(_, i) return V(60 + 40*(i%%15), 140 + 40*(i//15)) end, GetTopLeftPos=function() return V(80,160) end,
  GetType=function() return 1 end, GetRoomShape=function() return 1 end, GetFrameCount=function() return FRAME end,
  GetGridWidth=function() return 15 end, GetGridHeight=function() return 9 end, GetGridSize=function() return 135 end,
  GetGridEntity=function(_, i) if types[i] ~= 0 then return {State=0, GetType=function() return types[i] end, GetVariant=function() return POOP[i] or 0 end} end end,
  GetGridCollision=function(_, i) return colls[i] end,
  GetDoor=function(_, slot) if slot == 1 then return {TargetRoomType=1, TargetRoomIndex=60, GetGridIndex=function() return 7 end, IsOpen=function() return false end, IsLocked=function() return false end} end end,
}
local level = {GetStage=function() return 1 end, GetStageType=function() return 0 end, GetCurrentRoomIndex=function() return 84 end, GetCurrentRoomDesc=function() return {ListIndex=3, GridIndex=84, Data={Variant=1012, Subtype=0}} end, GetCurses=function() return 2 end, GetRoomByIdx=function(self, i) return {ListIndex=i, Clear=false, VisitedCount=0, Data={}} end,
  GetRooms=function() return {Size=2, Get=function(_, i)
    local spawns = {Size=2, Get=function(_, j) return {PickEntry=function(_, r) return {Type=(j == 0) and 10 or 1000, Variant=0, Subtype=0} end} end}
    return {Data={Type=(i == 0) and 1 or 5, Variant=100 + i, Subtype=0, Shape=1, StageID=1, Difficulty=5, Name="room " .. i, Spawns=spawns}} end} end}
ItemConfig = {TAG_QUEST = 1 << 15}
CollectibleType = {NUM_COLLECTIBLES = 205, COLLECTIBLE_POLAROID = 327, COLLECTIBLE_NEGATIVE = 328}
PLAYER = {Position=V(340,300), Velocity=V(0.5,0), Size=10, ControllerIndex=4294967294, MoveSpeed=1, MaxFireDelay=10, FireDelay=3,
  ShotSpeed=1, TearRange=260, Damage=3.5, CanFly=false, Luck=1, TearFlags=BitSet128(1,0)}
function PLAYER:GetPlayerType() return 0 end
ITEMS, TRINKETS = {[1]=1, [105]=1}, {[12]=true}     -- 12: swallowed, in no slot
function PLAYER:GetCollectibleCount() local n = 0; for _, c in pairs(ITEMS) do n = n + c end; return n end
function PLAYER:GetCollectibleNum(id) return ITEMS[id] or 0 end
function PLAYER:HasTrinket(id) return TRINKETS[id] == true end
function PLAYER:CanShoot() return true end
function PLAYER:IsHoldingItem() return false end
function PLAYER:ToPlayer() return self end
function PLAYER:GetActiveItem() return 0 end
function PLAYER:GetActiveCharge() return 0 end
function PLAYER:GetTrinket(i) return 0 end
function PLAYER:GetMaxTrinkets() return 1 end
function PLAYER:GetCard(slot) return 0 end
function PLAYER:GetPill(slot) return 3 end
function PLAYER:CanPickRedHearts() return false end
function PLAYER:CanPickSoulHearts() return true end
function PLAYER:GetNumKeys() return 1 end
function PLAYER:HasGoldenKey() return true end
function PLAYER:HasCollectible(id) return id == 327 end
function PLAYER:HasGoldenBomb() return false end
function PLAYER:GetNumBombs() return 1 end
function PLAYER:GetNumCoins() return 5 end
function PLAYER:HasWeaponType(w) return w == 1 end
-- Health, with the game's rules as far as `agent_health` leans on them (half hearts; bone and
-- eternal hearts counted whole). Black hearts are soul hearts with a bit set in the mask.
HP = {max=6, red=6, soul=0, black=0, bone=0, eternal=0, golden=0, rotten=0, broken=0}
local function clamp_red() HP.red = math.max(0, math.min(HP.red, HP.max + 2 * HP.bone)) end
function PLAYER:GetHearts() return HP.red end
function PLAYER:GetMaxHearts() return HP.max end
function PLAYER:GetSoulHearts() return HP.soul end
function PLAYER:GetBlackHearts() local m = 0; for i = 0, HP.black - 1, 2 do m = m | (1 << (i // 2)) end; return m end
function PLAYER:GetBoneHearts() return HP.bone end
function PLAYER:GetEternalHearts() return HP.eternal end
function PLAYER:GetGoldenHearts() return HP.golden end
function PLAYER:GetRottenHearts() return HP.rotten end
function PLAYER:GetBrokenHearts() return HP.broken end
function PLAYER:AddMaxHearts(n) HP.max = math.max(0, math.min(24, HP.max + n)); clamp_red() end
function PLAYER:AddHearts(n) HP.red = HP.red + n; clamp_red() end
function PLAYER:AddSoulHearts(n) HP.soul = math.max(0, HP.soul + n); HP.black = math.min(HP.black, HP.soul) end
function PLAYER:AddBlackHearts(n) HP.soul = HP.soul + n; HP.black = HP.black + n end
function PLAYER:AddBoneHearts(n) HP.bone = math.max(0, HP.bone + n); clamp_red() end
function PLAYER:AddEternalHearts(n) HP.eternal = math.max(0, HP.eternal + n) end
function PLAYER:AddGoldenHearts(n) HP.golden = math.max(0, HP.golden + n) end
function PLAYER:AddRottenHearts(n) HP.rotten = math.max(0, HP.rotten + n) end
function PLAYER:AddBrokenHearts(n) HP.broken = math.max(0, HP.broken + n) end
function PLAYER:GetDamageCooldown() return 0 end
NullItemID = {ID_CAMO_BOOST=48}
CAMO = 1   -- Camo Undies' camouflage: the mod must drop it once the agent shoots
local fx = {HasNullEffect=function(_, id) return id == 48 and CAMO > 0 end,
            RemoveNullEffect=function(_, id) if id == 48 and CAMO > 0 then CAMO = CAMO - 1 end end}
function PLAYER:GetEffects() return fx end
PAUSED = false
function Game() return {Difficulty=0, IsPaused=function() return PAUSED end, Update=function() FRAME = FRAME + 1; REGISTERED[1]() end, GetFrameCount=function() return FRAME end, GetRoom=function() return room end, GetLevel=function() return level end,
  GetItemPool=function() return {IsPillIdentified=function(_, c) return c == 3 end, GetPillEffect=function(_, c, p) return 5 end} end,
  GetSeeds=function() return {GetStartSeedString=function() return "GGGG GGGG" end} end} end
Seeds = {Seed2String=function(n) return "S" .. tostring(n) end}
Isaac = {GetPlayer=function() return PLAYER end, GetFrameCount=function() return FRAME*2 end, RenderText=function(t) LAST_TEXT = t end,
  ExecuteCommand=function(c) return "ran " .. c end, GetRoomEntities=function() return ENTS end, GetTime=function() return 0 end,
  GetItemConfig=function() return {GetCollectible=function(_, id)
    if id == 150 then return nil end   -- an unused id
    return {MaxCharges=6, Type=(id %% 7 == 0) and 3 or 1, Hidden=false, Quality=2, Name="#ITEM_" .. tostring(id),
            HasTags=function(_, t) return id == 3 end} end} end}
HUMAN_UP = true
Input = {IsActionPressed=function(a, i) return a == 2 and HUMAN_UP end, IsButtonPressed=function(k, i) return k == 294 and FRAME >= 10 and FRAME < 14 end}
Keyboard = {KEY_F5=294, KEY_F6=295, KEY_F7=296, KEY_F8=297}
dofile("mod/main.lua")
''' % GAME_SCRIPTS


def check_port(ver: str) -> None:
    """ISAAC_AGENT_PORT (mod 0.3.9) picks the port; a bad one connects nowhere."""
    lupa = importlib.import_module("lupa." + ver)
    for env, want in ((None, 8123), ("", 8123), ("8123", 8123), ("8125", 8125),
                      ("81x4", None), ("80", None), ("99999", None)):
        L = lupa.LuaRuntime()
        G = L.globals()
        G.py_send, G.py_recv, G.ENV_PORT = (lambda s: len(s)), (lambda: None), env
        L.execute('os.getenv = function(k) if k == "ISAAC_AGENT_PORT" then return ENV_PORT end end')
        L.execute(FAKE)
        G.REGISTERED[15](False)
        for f in range(4):
            G.FRAME = f
            G.REGISTERED[1]()
            G.REGISTERED[2]()
        assert G.CONNECT_PORT == want, f"ISAAC_AGENT_PORT={env!r}: connected to {G.CONNECT_PORT}"
        assert ("port 8125" in G.LAST_TEXT) == (want == 8125), G.LAST_TEXT
        assert ("bad ISAAC_AGENT_PORT" in G.LAST_TEXT) == (want is None), G.LAST_TEXT


def run_version(ver: str, tmp: str | None = None) -> list[str]:
    """Run the mod under `lupa.<ver>`; raises on the first failed check.
    Returns the summary lines. ImportError: lupa (or that Lua) isn't installed."""
    lupa = importlib.import_module("lupa." + ver)
    tmp = tmp or tempfile.mkdtemp()
    L = lupa.LuaRuntime()
    log = DemoLogger(tmp, session="s")
    br = Bridge(mode="control", controller=PatternController("square"), logger=log)
    inbox, sent = [], []

    def py_send(line):
        msg = json.loads(line)
        sent.append(msg)
        replies, _ = br.handle(msg)
        inbox.extend(json.dumps(r) for r in replies)
        return len(line)

    L.globals().py_send = py_send
    L.globals().py_recv = lambda: inbox.pop(0) if inbox else None
    L.execute(FAKE)
    G = L.globals()
    reg = G.REGISTERED
    assert reg[13] is None, "MC_INPUT_ACTION registered before control mode"
    reg[15](False)                                    # MC_POST_GAME_STARTED
    for f in range(0, 40):
        G.FRAME = f
        reg[1]()                                       # POST_UPDATE
        reg[2]()                                       # POST_RENDER
        if f == 5:   # control mode: the input hook is registered and answers
            assert reg[13] is not None, "MC_INPUT_ACTION not registered in control mode"
            reg[13](G.PLAYER, 0, 2)                    # INPUT_ACTION
            reg[13](G.PLAYER, 0, 9)
    reg[11](G.PLAYER, 1, 1 << 16, None, 30)            # ENTITY_TAKE_DMG
    # Room eval catalog dumps (eval/catalog.py): commands read in POST_RENDER.
    for what in ("rooms", "items"):
        inbox.append(json.dumps({"v": S.SCHEMA_VERSION, "t": "cmd", "name": "catalog",
                                 "args": {"what": what}}))
    reg[2]()
    rooms = [m for m in sent if m.get("name") == "catalog_rooms"]
    assert rooms and "error" not in rooms[-1], f"room dump failed: {rooms}"
    assert [(r["type"], r["variant"], list(r["ents"])) for r in rooms[-1]["rooms"]] == [(1, 100, [10, 1000]), (5, 101, [10, 1000])], rooms[-1]
    chunks = [m for m in sent if m.get("name") == "catalog_items"]
    assert [(c["first"], c["last"], c["done"]) for c in chunks] == [(1, 100, False), (101, 200, False), (201, 204, True)], chunks
    items = [it for c in chunks for it in c["items"]]
    assert len(items) == 203 and all(it["id"] != 150 for it in items)
    assert next(it for it in items if it["id"] == 3)["quest"] is True
    assert next(it for it in items if it["id"] == 7)["type"] == 3
    # F5 (frames 10-13) toggled the bridge to record mode: the hook must be gone.
    assert br.mode == "record" and reg[13] is None, "MC_INPUT_ACTION still registered in record mode"
    # The bridge goes away while the game sits on the death screen (no POST_UPDATE runs):
    # a new bridge must get connected from POST_RENDER alone and its `restart` must run.
    G.RECV_CLOSED, G.CONNECT_FAIL = True, True
    reg[2]()                                           # notices the closed socket
    n = len(sent)
    G.CLOCK = G.CLOCK + 1.5
    reg[2]()                                           # updates stopped: tries, refused
    G.CONNECT_FAIL = False
    reg[2]()                                           # too soon to try again
    assert len(sent) == n, f"sent while disconnected: {sent[n:]}"
    G.CLOCK = G.CLOCK + 2.5
    inbox.append(json.dumps({"v": S.SCHEMA_VERSION, "t": "cmd", "name": "exec",
                             "args": {"command": "restart 0"}}))
    reg[2]()
    first = [m["t"] for m in sent[n:]][:1]
    assert first == ["hello"], f"no reconnect from render: {sent[n:]}"
    assert any(m.get("name") == "cmd_result" and m.get("command") == "restart 0"
               for m in sent[n:]), f"restart not run on the death screen: {sent[n:]}"
    # `agent_seed <n>` becomes the console's `seed` with Seeds.Seed2String(n).
    inbox.append(json.dumps({"v": S.SCHEMA_VERSION, "t": "cmd", "name": "exec",
                             "args": {"command": "agent_seed 3000000000"}}))
    reg[2]()
    res = [m for m in sent if m.get("name") == "cmd_result" and "agent_seed" in m.get("command", "")]
    assert res and res[-1]["output"] == "ran seed S3000000000", f"agent_seed: {res}"
    _check_press(G, reg, br, inbox)
    _check_takeover(G, reg, br, inbox, sent)
    _check_speed(G, reg, br, inbox, sent)
    _check_held(G, reg, br, inbox, sent)
    _check_no_charge_items(G, reg, br, inbox, sent)
    _check_health(G, reg, inbox, sent)
    log.close()
    obs = [m for m in sent if m["t"] == "obs"]
    d = load_session(f"{tmp}/s")
    assert obs, "no observations sent"
    assert sum(m["timeout"] for m in obs) == 0, "lockstep timeouts"
    assert G.CAMO == 0 and any(m.get("name") == "camo_dropped" for m in sent), "camouflage kept while shooting"
    assert any("grid" in m["room"] for m in obs), "grid never sent"
    assert len(d["meta/frame"]) == len(obs), "logged steps != observations"
    last = obs[-1]
    assert last["player"]["pill_effect"] == 5 and last["player"]["can_red"] is False
    assert last["player"]["golden_key"] is True and last["player"]["golden_bomb"] is False
    assert last["player"]["polaroid"] is True and last["player"]["negative"] is False
    assert last["lights"] == [{"x": 360, "y": 280}], "the beam to the Cathedral wasn't sent"
    assert last["room"]["grid_idx"] == 84
    # Mod 0.4.3: his own beams stay out of `lasers`, which the encoder takes for danger.
    assert [(z["x"], z["y"]) for z in last["lasers"]] == [(100, 100)], last["lasers"]
    assert [(z["spawner"], z["spawner_var"]) for z in last["own_lasers"]] == [(1, 0), (3, 61)]
    assert [(f["var"], f["state"], f["cooldown"]) for f in last["familiars"]] == [(61, 1, 12)], \
        "only the familiars that charge are sent"
    assert [(k["charge"], k["flying"], k["dist"]) for k in last["knives"]] == [(0.5, True, 42.5)]
    pills = [p for p in last["pickups"] if p["var"] == 70]
    assert pills and "pill_effect" not in pills[0], "an unidentified pill's effect was sent"
    assert [(p["sub"], p["blind"], p["touched"]) for p in last["pickups"] if p["var"] == 100] == [
        (1, False, False), (2, True, False)], "question marks not recognised"
    assert all("lua_ms" in m and "render_max_ms" in m for m in obs[1:]), "timing fields missing"
    return [f"{ver}: OK  obs {len(obs)}  events {[m.get('name') for m in sent if m['t'] == 'event']}",
            f"  lists { {k: len(v) for k, v in obs[-1].items() if isinstance(v, list)} }",
            f"  status text: {G.LAST_TEXT}"]


def _check_press(G, reg, br, inbox) -> None:
    """`press` in an act (mod 0.4): held for the act, "triggered" for one game update only."""
    PRESSED, TRIGGERED, VALUE = 0, 1, 2                # InputHook, as in enums.lua
    BOMB, ITEM, DROP = 8, 9, 11
    ask = lambda hook, a: reg[13](G.PLAYER, hook, a)   # noqa: E731
    br.mode = "control"
    inbox.append(json.dumps({"v": S.SCHEMA_VERSION, "t": "cmd", "name": "mode",
                             "args": {"mode": "control"}}))
    reg[2]()
    br.controller.presses = lambda: ["bomb", "drop", "nonsense"]
    G.FRAME = 60
    reg[1]()
    br.controller.presses = lambda: []
    assert ask(TRIGGERED, BOMB) is True and ask(PRESSED, BOMB) is True and ask(VALUE, BOMB) == 1.0
    assert ask(TRIGGERED, ITEM) is False and ask(PRESSED, DROP) is False, "pressed the wrong button"
    G.FRAME = 61
    reg[1]()
    assert ask(TRIGGERED, BOMB) is False, "one press would drop two bombs"
    assert ask(PRESSED, BOMB) is True
    G.FRAME = 62
    reg[1]()
    assert ask(PRESSED, BOMB) is False, "the button is still held on the next act"


def _check_takeover(G, reg, br, inbox, sent) -> None:
    """Takeover (mod 0.3.6): a key press reaches the game at once, not through the bridge."""
    UP, LEFT, PRESSED = 2, 0, 1                        # ButtonAction, InputHook.IS_ACTION_PRESSED
    ask = lambda a: reg[13](G.PLAYER, PRESSED, a)      # noqa: E731
    G.HUMAN_UP = False
    br.set_takeover(True)
    br.mode = "control"
    inbox.append(json.dumps({"v": S.SCHEMA_VERSION, "t": "cmd", "name": "mode",
                             "args": {"mode": "control"}}))
    reg[2]()
    G.FRAME = 100
    reg[1]()
    assert ask(UP) is not None and ask(LEFT) is not None, "the agent doesn't hold the keys"
    G.HUMAN_UP = True                                  # pressed between observations
    reg[2]()
    assert ask(UP) is None and ask(LEFT) is None, "a key press waits for the bridge"
    assert ask(9) is False, "takeover let another action through"
    G.HUMAN_UP = False                                 # a tap, over before the next one
    reg[2]()
    G.FRAME = 102
    reg[1]()
    assert [m for m in sent if m["t"] == "obs"][-1]["human"] == 1 << UP, "tap not reported"
    assert ask(UP) is None, "control not held after the keys were released"
    for f in range(104, 124, 2):                       # longer than the hold
        G.FRAME = f
        reg[1]()
    assert ask(UP) is not None, "the agent never got control back"


def _check_speed(G, reg, br, inbox, sent) -> None:
    """`agent_speed <n>` (mod 0.3.8): n updates per normal one, only while the agent plays."""
    def command(text):
        inbox.append(json.dumps({"v": S.SCHEMA_VERSION, "t": "cmd", "name": "exec",
                                 "args": {"command": text}}))
        reg[2]()

    def frames(updates):
        """Two renders per update, as in the game; how far the game got."""
        first = G.FRAME
        for _ in range(updates):
            G.FRAME = G.FRAME + 1
            reg[1]()
            reg[2]()
            reg[2]()
        return G.FRAME - first

    assert frames(10) == 10
    command("agent_speed 2")
    n = len([m for m in sent if m["t"] == "obs"])
    G.FRAME = G.FRAME // 2 * 2                         # start on a decision frame
    assert frames(10) == 20, "not twice as fast"
    new = [m for m in sent if m["t"] == "obs"][n:]
    assert len(new) == 10 and all(m["speed"] == 2 and not m["timeout"] for m in new), new
    assert {b["frame"] - a["frame"] for a, b in zip(new, new[1:], strict=False)} == {2}, \
        "a decision didn't get its two updates"
    G.PAUSED = True
    assert frames(5) == 5, "fast-forwarded while paused"
    G.PAUSED = False
    command("agent_speed 99")
    assert frames(5) == 20, "not capped at 4"
    command("agent_speed 1")
    assert frames(5) == 5


def _check_held(G, reg, br, inbox, sent) -> None:
    """`held` (mod 0.4.2): sent at the start, on a change, on a new run and after a reconnect."""
    first = next(m for m in sent if m["t"] == "obs")
    assert first["held"] == {"items": "1:1,105:1", "trinkets": "12"}, first.get("held")
    assert first["room"]["grid"]["poop"] == "37:0,38:1", first["room"]["grid"]
    G.FRAME = 1000

    def play(updates):
        """What `held` said over the next `updates`."""
        n = len(sent)
        for _ in range(updates):
            G.FRAME = G.FRAME + 1
            reg[1]()
            reg[2]()
        return [m["held"] for m in sent[n:] if m["t"] == "obs" and "held" in m]

    play(2)
    assert play(200) == [], "held sent again without a change"
    G.ITEMS[105] = 2                                   # one more: the count shows it at once
    assert play(2) == [{"items": "1:1,105:2", "trinkets": "12"}]
    G.ITEMS[1], G.ITEMS[7] = None, 1                   # a reroll: the count stays
    assert play(80) == [{"items": "7:1,105:2", "trinkets": "12"}], "reroll missed"
    G.TRINKETS[12] = None
    assert play(80) == [{"items": "7:1,105:2", "trinkets": ""}]
    now = [{"items": "7:1,105:2", "trinkets": ""}]
    for continued in (False, True):
        reg[15](continued)                             # MC_POST_GAME_STARTED
        assert play(4) == now, "not resent at a run's start"
    G.RECV_CLOSED = True
    reg[2]()                                           # the bridge goes away
    n = len(sent)
    play(80)                                           # reconnects from the update callback
    assert any(m["t"] == "hello" for m in sent[n:]), "no reconnect"
    assert [m["held"] for m in sent[n:] if "held" in m] == now, "not resent after a reconnect"


def _check_no_charge_items(G, reg, br, inbox, sent) -> None:
    """Without them the lists of mod 0.4.3 aren't in the message at all."""
    ents, G.ENTS = G.ENTS, G.NO_ENTS
    G.FRAME = G.FRAME + 2
    reg[1]()
    G.ENTS = ents
    last = [m for m in sent if m["t"] == "obs"][-1]
    assert not {"own_lasers", "familiars", "knives"} & set(last), sorted(last)
    G.FRAME = G.FRAME + 2
    reg[1]()


def _check_health(G, reg, inbox, sent) -> None:
    """`agent_health` (mod 0.4.2): the health asked for, whatever he had."""
    def command(text):
        inbox.append(json.dumps({"v": S.SCHEMA_VERSION, "t": "cmd", "name": "exec",
                                 "args": {"command": text}}))
        reg[2]()
        res = [m for m in sent if m.get("name") == "cmd_result" and m.get("command") == text]
        assert res and res[-1]["ok"], f"{text}: {res}"
        return res[-1]["output"]

    def has():
        hp = G.HP
        return tuple(hp[k] for k in ("max", "red", "soul", "black", "bone", "eternal", "golden",
                                     "rotten", "broken"))

    assert command("agent_health 8 5 3") == \
        "health containers=8 red=5 soul=3 black_mask=0 bone=0 eternal=0"
    assert has() == (8, 5, 3, 0, 0, 0, 0, 0, 0)
    G.HP.golden, G.HP.rotten, G.HP.broken = 1, 1, 1
    assert command("agent_health 4 4 1 4 1 2") == \
        "health containers=4 red=4 soul=5 black_mask=3 bone=1 eternal=1"
    assert has() == (4, 4, 5, 4, 1, 1, 0, 0, 0)
    assert "black_mask=0 bone=0 eternal=0" in command("agent_health 0 0 6")   # bone, black gone
    assert has() == (0, 0, 6, 0, 0, 0, 0, 0, 0)
    command("agent_health 2 9 0")                      # more red than fits: the game clamps
    assert has()[:3] == (2, 2, 0)
    before = has()
    for bad in ("agent_health", "agent_health 6 6", "agent_health 5 4 0", "agent_health 6 x 0",
                "agent_health 0 0 0", "agent_health 2 -1 0", "agent_health 1.5 1 1"):
        out = command(bad)
        assert not out.startswith("health ") and not out.startswith("ran "), (bad, out)
    assert has() == before, "a bad command changed his health"


def main() -> int:
    if not Path(GAME_SCRIPTS, "enums.lua").exists():
        sys.exit(f"the game's scripts aren't at {GAME_SCRIPTS}")
    failures = 0
    for ver in VERSIONS:
        try:
            print("\n".join(run_version(ver)))
            check_port(ver)
        except ImportError:
            sys.exit("lupa is not installed: uv pip install lupa")
        except Exception:
            failures += 1
            print(f"{ver}: FAILED")
            traceback.print_exc()
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
