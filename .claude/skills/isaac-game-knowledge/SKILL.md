---
name: isaac-game-knowledge
description: Measured facts about how The Binding of Isaac plays, as they matter to an AI agent — room/tile geometry, movement physics, tear line of fire, damage sources and how to classify them, enemy behaviors seen in this project's logs, items that break a scripted fighter, floor/room structure, seeds and pickups. Use this whenever reasoning about game behavior for tboi-agent: designing or tuning the combat bot, room controller or strategy; interpreting observations or logs; deciding what the policy or simulator needs to model; or answering "why did Isaac get hit / stuck / not pick X up" — even if the question doesn't say "game mechanics".
---

# Isaac game knowledge for the agent

Facts here come from this project's measurements and logs (M0–M2, December 2026), not from general wiki knowledge. Prefer them over memory. When something new is measured, add it here with how it was measured. `references/enemies-and-damage.md` holds the per-enemy and per-damage-source details.

## Time and control

- Game logic runs at **30 updates/s** (rendering at 60). The agent decides every 2 updates (`DECISION_INTERVAL`), so 15 decisions/s. One hour of play is about 54,000 decisions.
- The game can't be sped up from a vanilla mod. Real-game play is real-time; volume comes from the JAX sim (M4).
- With `PauseOnFocusLost` on, the game freezes when the window loses focus. The user turned it off.

## Geometry

- 1 tile = **40 world units**. A 1×1 room grid is **15×9 including walls** (13×7 floor). Big rooms are 28 wide and/or 16 tall.
- `Room:GetGridPosition(0)` is the **center** of the top-left tile (g0). Tile (col, row) has its center at g0 + 40·(col, row); grid index = row·width + col.
- The player hitbox radius is about 10 units. A player flush against a wall has its center about 10 units from the wall edge.
- Doors sit in the wall ring. The tile just inside a door is `door_tile − direction`, with direction from `slot % 4` (LEFT, UP, RIGHT, DOWN). Walking into an open door tile changes room.

## Movement physics (fitted from about 5,700 steps of keyboard play)

- **The player** moves **2 × Velocity** world units per game update (correlation 0.998). This is why `schema.PLAYER_VELOCITY_PER_UPDATE = 2`. **NPCs, enemy projectiles and tears move 1 × Velocity** (measured 2026-12-19, median ratio 1.00), so since schema v6 the encoder scales them by 1 (`ENTITY_VELOCITY_PER_UPDATE`); see `docs/spikes.md` "M4: sim constants".
- Tears: Velocity = 10 × ShotSpeed along the axis + 0.49 × the player's Velocity along it + 0.96 × across it; they travel about Range world units. Enemy shots: |Velocity| median 8.9 (p10 5.1, p90 10), Size 5.
- Holding a direction, |Velocity| settles near **4.2 × MoveSpeed**. Releasing, it decays by about **0.775 per update**. `agent/physics.py` encodes this; it is approximate (calibrate properly in M4).
- Diagonal input is normalized: same speed as straight.
- The motion model ignores collisions. Anything that rolls it forward must stop the player at the first blocked point and keep scoring danger there (see the debugging skill for the bug this caused).

## Shooting and line of fire

- Tears fly along the 4 axes only (N/E/S/W); diagonal enemies are hit only by moving tears or luck. A good firing spot is lined up with the target on its row or column.
- Rocks, walls, pots (`GRID_ROCK_ALT` 6), statues, key blocks and closed doors **stop tears**. Poop and fires break when shot, so they block only temporarily. Spectral tears (`TEAR_SPECTRAL`) pass through obstacles; the scripted bot doesn't use that yet.
- Shooting at an enemy with a rock in between does nothing. Check the axis path the tear will actually travel, not the diagonal to the enemy.
- Charge weapons (Brimstone, Chocolate Milk, Monstro's Lung, Tech X, Mom's Knife...) fire on **release**. A bot that holds a direction never fires. These are blocklisted until M6.

## Damage: what hurts, and what's intentional

- Real data so far (2 human sessions plus about 6 bot runs): **enemy contact causes most hits**, then projectiles, then hazards (spikes, creep, fires, bombs). Contact hits repeat about every 30–50 frames, once invincibility frames end. A bot that can't get away from one chaser loses its whole health bar to it.
- Most hits cost half a heart (amount 1). Bombs, troll bombs, spikes, Famine and other bosses deal a full heart (amount 2).
- Self-inflicted damage always carries `DAMAGE_NO_PENALTIES` together with a flag naming its source: curse door (`CURSED_DOOR`), sacrifice room spikes (`SPIKES`, room type 13), spiked chest (`CHEST`), IV Bag. **Devil-deal payments** look the same: `SPIKES | NO_PENALTIES` in room type 14. Classify all of these as intentional, not dodging failures (`agent/damage.py`).
- Blood donation machines (`ENTITY_SLOT` variant 2) hit with `RED_HEARTS`, no `NO_PENALTIES`. For a human that's a choice; for the bot it's a navigation mistake (counted as "machine").
- `DAMAGE_FAKE` (Dull Razor and similar) isn't a hit. `DAMAGE_ISSAC_HEART` means Isaac's Heart redirected the hit; that item is blocklisted.
- Spikes (`GRID_SPIKES` 8) cost a **full heart**. The bot has walked onto spikes in combat and during pickup cleanup.

## Enemies: what the bot needs to know

Details are in `references/enemies-and-damage.md`. In short:
- **`NpcState` telegraphs attacks.** Shooters are in STOMP/ATTACK..ATTACK5 (7–12) at 83% of projectile spawns, against an 8% base rate. The state usually begins at least 5 decision steps (about 0.3 s) before the shot. Encoded as the enemy feature `attacking` (schema v5).
- **Eyes (60) aim when their charge starts,** 10-12 updates before the beam, along no axis: stepping about 20 units aside during it gets him clear (features `aim_*`, schema v9). The same Eyes made 144 of 184 laser hits against It Lives; its other beam is a cross that stands still for ~10 updates and then spins at 2 degrees per update. The Frail's long beam turns after him at 0.2-0.4 (`docs/spikes.md`, "It Lives' beams").
- **The Haunt patrols the top wall** in its last phase, corner to corner, touching it: stay out of that strip (`docs/spikes.md`, "Bosses that patrol a wall").
- **Enemy projectile `Damage` reads 0.0** and `HomingStrength` is always above 0, so neither field means anything. Use `ProjectileFlags` (SMART = homing, EXPLODE/BURST*, orbit/curve flags). `CANT_HIT_PLAYER` shots are harmless to the player.
- **Hoppers (29) show no jump state.** A Hopper hop is a ~16-update burst of ~70 units toward the player (Trites up to ~160), with ~12 updates of rest; collision class stays 2, NpcState 4, no height (measured 2026-12-19, `docs/spikes.md`). The only warning is the rest timing.
- **Intangible ≠ harmless.** `EntityCollisionClass == 0` while Monstro is mid-jump; it lands where it is. (Trites were thought to do the same, but in 83 logged Trite hops collision stayed 2 or 4: they're tangible all the way.) Treat active intangible enemies as a landing zone to avoid.
- **Invulnerable chasers** (Stoney 302) are active but never targets: dodge only.
- **Can't-be-hurt states** (`vuln=False` while active and solid), from all logged sessions: Host 27 (closed; opens when you're near), Death's Head 212, Stoney 302, Poky 44, Eternal Fly 96, Constant Stone Shooter 202, Stone Head 42, The Haunt 260 (boss phase), Wall Hugger 218, Pitfall 291. When only these remain and the room isn't clear, the room controller still hands the step to the fighter as COMBAT (`world.threats`), with 90 s instead of 30 s before giving up. Before 2026-12-19 it WAITED without shooting, which cost every fighter r017 (Host).
- **Horfs** (12) only fire within about 190 units, aimed straight at him (speed 10, every 28+ updates); his tears reach 260. From 5+ tiles they are harmless (319 logged shots, 2026-12-22).
- **Stationary shooters** (Horf 12) need a lined-up firing spot; standing off-axis and shooting does nothing.
- **How close is too close:** an enemy's death explosion hits him in most cases within 75 units between centers, a third of them at 75-90, hardly ever beyond (727 deaths, 2027-01-02).
- **Death explosions** (Boom Fly 25) and exploding projectiles (`ProjectileFlags` EXPLODE) hurt nearby. Identity and flags are in the raw data (mod 0.2).
- Bosses that spawn **troll bombs** (Little Horn 404: `BOMB_TROLL` 3 / `BOMB_SUPERTROLL` 4) cost a full heart per blast. A bot cornered in a pocket takes them repeatedly.
- **Troll bomb fuse:** explodes at age 49-79 updates (187 bombs), Big Horn's (411) from 45. **Super troll bombs** (4) come after him at 3.2 units/update until age 22, then 5.0. **Wall Huggers** (218) keep their wall on their right-hand side, always, at 7.5 units/update (v -> 0.64 v + 2.7, slower in corners). **Slides** (44, variant 1) dash (State 8, v -> 0.8 v + 2.72) along their row or column when he is about to cross it within about 170 units, never when he moves away from it; **Eternal Flies** (96) move at 3.3 but report velocity 0 (measured 2026-12-22, `docs/spikes.md`).
- **The player's own bombs** go off at age 44-45 updates and break rocks with centers up to 80 units away, none from 100 (48 demo bombs, `docs/spikes.md`).
- **How dangerous a room is** depends on which enemies are in it, hardly on how many: `agent/config/danger.toml` has the average cost of each (Fly 0.01 half hearts, Gaper 0.04, Isaac 7.7).
- **Cleared rooms aren't safe:** shots in the air, stone shooters, Wall Huggers, bombs and fires stay (87 hits in 100 runs; causes since 12-30 in `docs/spikes.md`). Spiked rocks hurt him while flying too.
- **Pitfall** (291) is a big (size 30) enemy hole; the bot gets cornered by it.
- Fireplaces hurt on contact (`DAMAGE_FIRE`), and red fires (variant 1) also shoot. Keep a tile away. Every fireplace variant has 5 HP (about 2 tears); put out, its collision class drops to 0.
- Poop (`GRID_POOP` 14) takes 4 tear hits: grid State 0 → 250 → 500 → 750 → 1000, and at 1000 collision becomes 0 (gone). Spikes (8, and on/off 9) are collision class 0 and hit for 2 half-hearts (measured 2026-12-19). On/off spikes: State 0 up, 1 down, 60 updates each; down for good once the plate is pressed (measured 2026-12-22).

## Pickups and items

- Fresh collectibles have `Wait = 20` and **can't be taken until it reaches 0**. Stand on the pedestal; don't write it off (bug: the bot skipped boss items).
- Taking an active item while holding one swaps them: the old one lands on the pedestal. Remember what was taken, or the bot swaps forever.
- `OptionsPickupIndex` ≠ 0: taking one item removes the rest of its group.
- Chests open by walking into them (`SubType` 1 closed, 0 open): golden (60) takes one key, red (360) none, spiked (52) hurts; stone ones (51) need a bomb. Key blocks (grid 11) have the collision class of a wall and cost one key and open about 20 updates after he touches them. Blasts push pickups but don't destroy them (`docs/spikes.md`, 2026-12-23). `agent/loot.py` decides what is worth a key or bomb.
- Shop items and devil deals have `Price ≠ 0` (devil deals negative). Walking onto one buys it at once. With abilities on, `agent/shopping.py` decides (S6); without, the bot never takes them, but can still walk into them. A deal takes containers together with the red health in them. Price -10 (not in the enum) took one soul heart.
- **Curse of the Blind:** the logs still have the real item id. Use `World.pickups`, which hides it, never the raw `sub`.
- The item blocklist lives in `agent/config/items.toml`: charge weapons, reticle/steered weapons (Epic Fetus, Marked, Ludovico), Tiny Planet, The Wiz (diagonal tears), Anti-Gravity, Isaac's Heart. Add an item when its mechanics break "hold a direction to shoot along an axis".
- Sticky nickels (coin subtype 6) can't be picked up: skip them.
- Red hearts only heal when below max; soul and black hearts are always worth taking. Rotten hearts spawn flies.

## Floors and rooms

- Stage numbers: Basement/Cellar/Burning Basement 1 = stage 1, 2 = stage 2, Caves 1 = stage 3. Curse of the Labyrinth (XL) merges two floors. `new_level` fires on each floor, including the first.
- Every floor has a boss room; after the boss dies a trapdoor (`GRID_TRAPDOOR` 17) appears in it. From Basement 2 on, treasure rooms are usually **locked** (key needed).
- Door info gives each neighbor's `ListIndex`, type, clear and visited flags even before entering, so the floor graph builds up from what the bot has seen.
- **Secret rooms:** the mod's door list and `GetRooms()` reveal them, but the bot must find them as a player would (the user's rule; placement rules in `research_notes/Isaac agent combat and strategy roadmap/isaac_high_level_mechanics.md` Q1).
- **Special rooms, machines and beggars:** costs, contents and odds are in `references/special-rooms.md`.
- M2 scope: enter only normal, treasure and boss rooms; stop exploring once both treasure and boss rooms are known (with abilities on: S14). The M2 bar is "leaves Basement 2", and the user wants deeper floors later.
- Pressure plates: State 0 unpressed, 3 pressed. Some rooms don't count as clear until the plate is pressed.

## Seeds and runs

- `restart 0` starts Isaac on a random seed; then `seed XXXX XXXX` restarts on that seed. Harvest valid seeds from `game_started` events rather than inventing strings.
- Seeded runs disable achievements, which is irrelevant here. After a death the game may restart the same seed.
