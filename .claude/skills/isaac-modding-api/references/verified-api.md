# API members verified for this project

Checked against IsaacDocs (rep) and the installed `enums.lua` on 2026-12-16 unless noted. "In game" means it has also been observed working in the real game.

## Classes

| Class | Member | Type / notes |
|---|---|---|
| Entity | `GetSprite()`, `PositionOffset` (Vector; Y < 0 when airborne), `GetEntityFlags()` (int bitmask), `HasEntityFlags(int)`, `FrameCount`, `Parent`, `Child` (Sisters Vis: Child set, Parent not), `SpawnerType`, `SpawnerVariant`, `IsFlying()`, `IsBoss()`, `Mass` (stationary enemies 100), `TargetPosition`, `EntityCollisionClass` (0 = intangible: burrowed, mid-jump) | |
| EntityNPC | `State` (NpcState), `StateFrame`, `ProjectileCooldown`, `ProjectileDelay`, `I1`/`I2` (int), `V1`/`V2` (Vector), `IsChampion()`, `GetChampionColorIdx()` (-1 if not), `ParentNPC`, `ChildNPC`, `CanShutDoors`, `GetPlayerTarget()`, `IsActiveEnemy(false)`, `IsVulnerableEnemy()`, `IsInvincible()` | `TargetPosition` is on Entity, not EntityNPC |
| Sprite | `GetAnimation()` (string), `GetFrame()`, `GetOverlayAnimation()`, `IsPlaying([name])`, `IsEventTriggered(name)` | |
| EntityProjectile | `ProjectileFlags` (plain int, enum up to `1<<57`), `HasProjectileFlags()`, `HomingStrength`, `CurvingStrength`, `Damage`, `ChangeTimeout`, `Height` (negative; default -23), `FallingSpeed`, `FallingAccel` | |
| EntityPlayer | `TearFlags` (**BitSet128**), `Luck`, `GetPlayerType()`, `GetCollectibleCount()`, `CanShoot()`, `IsHoldingItem()`, `IsExtraAnimationFinished()`, `GetDamageCooldown()` (render frames), `GetMovementDirection()`, `GetFireDirection()`, `GetAimDirection()`, `HasWeaponType(WeaponType)`, `GetNumKeys/Bombs/Coins()`, `ControllerIndex` | **No `HasTearFlags`** |
| EntityPickup | `Price`, `IsShopItem()`, `OptionsPickupIndex` (non-zero = choose-one group), `Wait` (collectibles spawn with 20, counts down each frame; can't be taken until 0; in game), `Touched`, `Timeout` (-1 = never despawns) | |
| EntityEffect | `Timeout`, `LifeSpan`, `Scale`, `State`, `Rotation` | |
| EntityLaser | `Timeout`, `IsCircleLaser()`, `GetEndPoint()`, `EndPoint`, `Radius`, `MaxDistance`, `OneHit`, `AngleDegrees` | SubType 0 = linear laser |
| Level | `GetCurses()` (LevelCurse bitmask), `GetCurrentRoomDesc()` (read-only), `GetRoomByIdx(idx)`, `GetStage()`, `GetStageType()`, `GetAbsoluteStage()` (differs only in Greed), `IsAltStage()`, `GetCurrentRoomIndex()` | |
| RoomDescriptor | `Data` (RoomConfigRoom: `Variant`, `Subtype`, `Type`, `Name`, `Difficulty`, `Shape`), `ListIndex` (stable unique room id: use it as the room key), `Clear` (field, not method), `VisitedCount` | |
| Room | `GetAliveBossesCount()`, `GetAliveEnemiesCount()`, `IsClear()`, `IsAmbushActive()`, `GetGridEntity(i)`, `GetGridCollision(i)`, `GetGridPosition(i)`, `GetGridWidth/Height/Size()`, `GetDoor(slot)`, `GetType()`, `GetRoomShape()`, `IsCurrentRoomLastBoss()`, `GetBossID()` | |
| Game | `Difficulty`, `IsGreedMode()`, `TimeCounter`, `GetFrameCount()`, `GetSeeds():GetStartSeedString()` ("XXXX XXXX") | |
| Level (room eval, 2026-12-18) | `GetRooms()` → list with `.Size` and `:Get(i)` (0-based) of RoomDescriptor | IsaacDocs; fake game only, not yet seen in game |
| RoomConfigRoom (2026-12-18) | also `StageID` (stages.xml id: 0 special rooms, 1 basement, 4 caves, 7 depths...), `Spawns` (`.Size`, `:Get(i)` 0-based → RoomConfigSpawn: `X`, `Y`, `EntryCount`, `PickEntry(r)` → RoomConfigEntry `Type`/`Variant`/`Subtype`/`Weight`), `Width`, `Height`, `Weight`, `SpawnCount`, `OriginalVariant`. `Mode` is broken (userdata) | IsaacDocs |
| ItemConfig (2026-12-18) | `Isaac.GetItemConfig():GetCollectible(id)` → ItemConfigItem or nil: `ID`, `Type` (ItemType), `Name` (a `#..._NAME` key in Repentance, not the shown name), `Hidden`, `Quality` 0-4, `Tags`, `HasTags(ItemConfig.TAG_QUEST)` (TAG_QUEST = 1<<15). `GetCollectibles()` is broken (userdata): loop ids up to `CollectibleType.NUM_COLLECTIBLES - 1` (733 in enums.lua) | IsaacDocs |
| Isaac | `GetScreenWidth()`, `GetScreenHeight()` (floats, no unit notes), `RenderText`, `WorldToScreen`, `GetScreenPointScale()` (1 or 2), `ExecuteCommand`, `GetRoomEntities()`, `GetPlayer(0)` | |

## Added for mod 0.4.0 (2026-12-22; docs and fake game only, not yet seen in the game)

- `EntityPlayer:CanPickRedHearts()`, `CanPickSoulHearts()`, `HasGoldenKey()`, `HasGoldenBomb()`.
- `Game():GetItemPool():IsPillIdentified(color)`, `GetPillEffect(color, player)`. Send the effect only when identified (fair knowledge).
- `RoomDescriptor.GridIndex`: for an LTL room, the missing quadrant, i.e. the bounding box's top left.
- `EntityPlayer:GetPocketItem` is documented as broken.
- `EntityPickup.Touched`: the collectible was picked up once before (a swapped-out active).
- `Sprite()`, `Load`, `ReplaceSpritesheet` (then `LoadGraphics`), `SetFrame(animation, frame)`, `GetTexel(samplePos, renderPos, alphaThreshold, layer)` returning a `KColor`. `EntityPickup:IsBlind` is REPENTOGON only.

## Added for mod 0.4.2 (2026-12-24; docs and fake game only, not yet seen in the game)

- `EntityPlayer:GetCollectibleNum(id)` (LuaDocs): how many of an item he has. `HasTrinket(id)` (LuaDocs); that it covers swallowed trinkets is [VERIFY]. `CollectibleType.NUM_COLLECTIBLES` 733 and `TrinketType.NUM_TRINKETS` 190 (enums.lua).
- `GridEntity:GetVariant()` (LuaDocs). For `GRID_POOP`: 0 normal, 1 red (hurts to touch), 2 corn, 3 golden, 4 rainbow, 5 black, 6 white, 7-10 giant, 11 charming. The values are REPENTOGON's `GridPoopVariant` enum (repentogon.com/enums/GridPoopVariant.html; IsaacScript's definitions agree). The vanilla enums.lua has no such enum: use the numbers. That red reads 1 in this game is [VERIFY].
- Health (LuaDocs and IsaacDocs): `AddMaxHearts(half_hearts, ignoreKeeper)`, `AddHearts`, `AddSoulHearts`, `AddBlackHearts` (half hearts; black ones count as soul hearts), `AddBoneHearts`, `AddEternalHearts` (more than one turns into a container), `AddGoldenHearts`, `AddRottenHearts`, `AddBrokenHearts` (the last two IsaacDocs only), each taking negative numbers to remove [VERIFY removal in the game], and their `Get...` counterparts.

## Added for mod 0.4.3 (2026-12-26; docs and fake game only, not yet seen in the game)

- `Entity:ToFamiliar()`; `EntityFamiliar`: `State`, `FireCooldown` (int), `ShootDirection` (Direction). `FamiliarVariant`: LIL_BRIMSTONE 61, LIL_GURDY 87, LIL_ABADDON 230 (enums.lua). What the states mean isn't documented.
- `Entity:ToKnife()` (ENTITY_KNIFE 8); `EntityKnife`: `Charge` (float), `Rotation`, `IsFlying()`, `GetKnifeDistance()`.
- Vanilla has no charge for the main weapon or for Maw of the Void; `EntityPlayer:SpawnMawOfVoid(timeout)` only makes the ring.

## Enum values used in code

- EntityType: PLAYER 1, TEAR 2, FAMILIAR 3, BOMB 4, PICKUP 5, SLOT 6, LASER 7, PROJECTILE 9, FIREPLACE 33, EFFECT 1000.
- GridEntityType: ROCK 2, ROCK_ALT 6 (pots/urns/mushrooms: solid, tears don't break them), PIT 7, SPIKES 8, SPIKES_ONOFF 9 (State 0 up, 1 down; from logs), POOP 14, WALL 15, DOOR 16, TRAPDOOR 17, PRESSURE_PLATE 20 (State 0 unpressed, 3 pressed; seen in game). Type 28 appeared in a devil room and isn't in the enum [VERIFY].
- RoomType: DEFAULT 1, SHOP 2, TREASURE 4, BOSS 5, MINIBOSS 6, SECRET 7, CURSE 10, SACRIFICE 13, DEVIL 14, ANGEL 15, PLANETARIUM 24.
- PickupVariant: HEART 10, COIN 20, KEY 30, BOMB 40, CHEST 50 (sub 0 = opened), SPIKEDCHEST 52, MIMIC 54, LOCKEDCHEST 60, GRAB_BAG 69, PILL 70, LIL_BATTERY 90, COLLECTIBLE 100 (sub 0 = empty pedestal), SHOPITEM 150, TAROTCARD 300, TRINKET 350, REDCHEST 360.
- HeartSubType: FULL 1, HALF 2, SOUL 3, ETERNAL 4, DOUBLEPACK 5, BLACK 6, GOLDEN 7, HALF_SOUL 8, SCARED 9, BLENDED 10, BONE 11, ROTTEN 12.
- BombVariant: NORMAL 0, BIG 1, DECOY 2, TROLL 3, SUPERTROLL 4.
- DamageFlag: FIRE 1<<1, EXPLOSION 1<<2, ACID 1<<4 (creep), RED_HEARTS 1<<5, SPIKES 1<<7, INVINCIBLE 1<<13, ISSAC_HEART 1<<11 (redirected from Isaac's Heart; note the enum's spelling), CURSED_DOOR 1<<16, IV_BAG 1<<18, CHEST 1<<20, FAKE 1<<21, NO_PENALTIES 1<<28, IGNORE_ARMOR 1<<30.
- EntityFlag: FREEZE 1<<5, CHARM 1<<8, CONFUSION 1<<9, FEAR 1<<11, FRIENDLY 1<<29.
- NpcState: INIT 0, APPEAR 1, IDLE 3, MOVE 4, JUMP 6, STOMP 7, ATTACK 8–12, SUMMON 13–15, SPECIAL 16, DEATH 18.
- LevelCurse: DARKNESS 1, LABYRINTH 2, LOST 4, UNKNOWN 8, CURSED 16, MAZE 32, BLIND 64.
- DoorSlot: `slot % 4` gives the direction: 0 LEFT, 1 UP, 2 RIGHT, 3 DOWN (slots 4–7 are the second door on each side of big rooms).
- Keyboard: KEY_F1..F12 = 290..301.
- ItemType: PASSIVE 1, TRINKET 2, ACTIVE 3, FAMILIAR 4.
- GridRooms: ROOM_DEBUG_IDX -3 (where `goto` puts its room), ROOM_ERROR_IDX -2, ROOM_DEVIL_IDX -1.
- Collectibles referenced: MY_REFLECTION 5, DR_FETUS 52, CHOCOLATE_MILK 69, D6 105, MOMS_KNIFE 114, BRIMSTONE 118, EPIC_FETUS 168, ANTI_GRAVITY 222, MONSTROS_LUNG 229, TINY_PLANET 233, ISAACS_HEART 276, CURSED_EYE 316, LUDOVICO_TECHNIQUE 329, THE_WIZ 358, MARKED 394, TECH_X 395, SPIRIT_SWORD 579, NEPTUNUS 597, REVELATION 643, C_SECTION 678.

## Still unverified

- Bomb blast radius (`BOMB_BLAST_RADIUS = 75` in `schema.py` is a default). Log data was too noisy: kicked bombs look like explosions. (The troll bomb fuse is measured: `docs/spikes.md`, "Hits in cleared rooms".)
- Creep `Size` as its radius.
