# Enemies and damage sources seen in this project's logs

Source: damage events and observations in `data/demos/*` (human play), `data/agent/*` and `data/eval/*` (scripted bot), December 2026. "Hits" means unintentional damage. Entity type numbers come from `enums.lua` `EntityType`. Rerun `isaac-agent-debugging/scripts/audit_run.py` over new sessions to extend this list.

Behavior notes are what the logs show or are well established; anything uncertain is marked [VERIFY]. Names come from `enums.lua` `EntityType`.

| Type | Name | Behavior relevant to dodging | Seen as |
|---|---|---|---|
| 10 | Gaper (var 0, 2) | Walks straight at the player | contact hits |
| 12 | Horf | Stationary, shoots at the player when lined up | stalled the old bot for about 2 minutes (shooting off-axis) |
| 14 | Pooter | Slow flier, shoots | present in boss rooms |
| 18 | Attack Fly | Fast erratic flier, chases | repeated contact hits (3 in a row) |
| 20 | Monstro (boss) | Jumps: **intangible while airborne**, lands near the player; spits projectile bursts | contact hits on landing, one while the bot was in WAIT mode |
| 24 | Globin | Chaser | contact |
| 25 | Boom Fly (var 2 seen) | **Explodes on death** (`DAMAGE_EXPLOSION`) | explosion hit |
| 29 | Hopper (var 1 = Trite) | Leaps fast toward the player | contact from about 50 units away in one frame gap |
| 33 | Fireplace (var 1 = red) | Contact damage (`DAMAGE_FIRE`); red fires shoot | hit while the bot walked past one to a pressure plate |
| 63 | Famine (boss) | Charges across the room | full-heart hits |
| 80 | Moter | Flier | present |
| 85 | Spider | Fast skittering chaser | contact |
| 94 | Big Spider | Fast skittering chaser | contact |
| 96 | Eternal Fly | Orbits another enemy, invulnerable | hit during pickup cleanup |
| 805 | Bishop | **While one lives, nothing else can be hurt** (other Bishops can); the raw flags do not show it, the encoder and `World` add it | C47 |
| 208 | Fatty | **Slow** chaser, large body (blocks movement) | 3 hits in a row while the old bot was pinned against a pot |
| 214 | Fly L2 | Flier | contact |
| 215 | Spider L2 | Fast skittering chaser [VERIFY whether it leaps] | hit while the bot was in WAIT mode |
| 222 | Ring of Flies | Circling group of flies | contact (human session) |
| 226 | Skinny (var 2) | Chaser | 3 contact hits |
| 237 | Gurgling (var 1) | Charges | contact |
| 281 | Swarm | Group of fast fliers | 3 contact hits |
| 291 | Pitfall | Big hole enemy (size 30); cornered the bot | pinned the bot in a corner pocket |
| 302 | Stoney | **Invulnerable** chaser (`vuln = false`): dodge only | blocked the bot's movement with Fatties |
| 305 | Ministro | Hopping chaser | contact |
| 404 | Little Horn (boss) | Spawns **troll bombs** (`BOMB_TROLL` 3, `BOMB_SUPERTROLL` 4); holes | 2 full-heart bomb hits per fight |
| 868 | Army Fly | Chaser fly | contact |
| 916 | Bumbino | Charging chaser | contact |

## Non-enemy damage sources

| Source (type/variant) | Flags | What it is | Classify as |
|---|---|---|---|
| 9/0 projectile | 0, or EXPLOSION if `ProjectileFlags` EXPLODE | Enemy shot | hit |
| 4/3, 4/4 bomb | EXPLOSION (+ IGNORE_ARMOR) | Troll / supertroll bomb | hit |
| 1000/22 effect (creep red) | ACID | Standing in creep | hit |
| grid/8 (spikes) | SPIKES | Floor spikes, **full heart** | hit (bot walked on them) |
| grid/8 in room 13 | SPIKES + NO_PENALTIES | Sacrifice room | intentional |
| grid/28 in room 14 | SPIKES + NO_PENALTIES | Devil-deal payment | intentional |
| grid/0 | CURSED_DOOR + NO_PENALTIES | Curse room door | intentional |
| 5/52 | CHEST + NO_PENALTIES | Spiked chest | intentional |
| 6/2 | RED_HEARTS | Blood donation machine | machine (bot error) |
| 33/x | FIRE | Fireplace contact | hit |
| any | + ISSAC_HEART (1<<11) | Isaac's Heart redirected the hit | hit (item now blocklisted) |
