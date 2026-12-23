# Special rooms, machines and beggars

From wiki.gg (read 2026-12-23, paraphrased) unless marked **log**: measured in this project's sessions. The bot's rules built on this: `agent/config/rooms.toml`, `agent/rooms.py`, `agent/machines.py`.

## Rooms

| Room (RoomType) | Getting in | Inside |
|---|---|---|
| Error (3) | teleport only | A trapdoor to the next floor, always open |
| Miniboss (6) | an ordinary-looking door | A sin. The mod reports the type early; a player can't see it, so `World.doors` hides it |
| Arcade (9) | 1 coin, even floors | Machines and beggars |
| Curse (10) | half a heart each way (**log**, stages 1-4); flight saves the way in; free through a bombed secret-room wall | Mostly red chests, spiders, sometimes an item or devil beggar |
| Challenge (11) | open while total hearts are at least his containers | First floor of a chapter: chests, 3 waves. Second floor (boss challenge): 1 heart or less, an item, 2 waves. Taking something starts it; teleporting out keeps it |
| Library (12) | 1 key | 1-2 books. Bookworm after 3 different ones: 33, 34, 35, 58, 65, 78, 97, 123, 192, 282, 287, 292, 545, 584, 712 |
| Sacrifice (13) | free | Spikes, a full heart per use (**log**: 2), see below |
| Crawl space (16) | a hatch (`GRID_STAIRS`) | Side view with gravity and ladders. About 56% hold an item; one layout leads to the black market. Leaving by the wrong side gives an error room. Never in our logs |
| Boss rush (17) | after Mom, in time | One of several items, then waves of bosses |
| Bedroom (18), dirty (19) | boarded: 2 bombs | Bed: all red hearts once, or 3 soul hearts without red containers. Under the carpet a hatch: crawl space (clean), next floor (dirty) |
| Vault (20), dice (21) | 2 keys | Chests; a die. 1 rerolls held items, 2 the room's pickups, 3 the floor's pickups, 4 the floor's pedestals, 5 the floor, 6 = 1+3+4 |
| Black market (22) | from a crawl space | Items for health; a door back and an open trapdoor |
| Planetarium (24) | 1 key | One strong item |

**Sacrifice, by use:** 1-2 a coin or nothing; 3 a blessing (67%); 4 a chest (50%); 5 three coins or a blessing; 6 a chest (67%) or the angel room (33%); 7 a soul heart (67%) or an angel item (33%); 8 seven troll bombs; 9 and 11 an angel fight; 10 soul hearts or 30 coins; 12+ may send him to the Dark Room.

**Waves (log):** taking the loot sets `ambush` at once and shuts the door, but `clear` stays true for another 1-3 s, until the first wave stands there. `World.room_clear` counts `ambush` as not clear. After the last wave `ambush` is false and `clear` true.

**Secret rooms (log):** from inside, the mod lists the walled-up doors to every neighbor, with their types. A player sees walls: `Door.hidden`.

**Doors (log):** `locked` is reported for shop, treasure, arcade, library, vault, dice, planetarium, bedrooms and the alt exit; not for curse, sacrifice or challenge.

## Machines and beggars (`ENTITY_SLOT`, by variant)

`sub` is always 0 in the logs, so what a crane holds can't be read. In human play each payment was one bump, 20-40 frames apart (**log**).

| Variant | Takes | Gives |
|---|---|---|
| 1 slot | 1 coin | Nothing 51% |
| 2 blood donation | half a red heart, a full one from the Womb | 1-2 coins; 6.7% breaks and leaves an item |
| 3 fortune | 1 coin | Nothing 65%, trinket 14%, card 11%, soul heart 7% |
| 4 beggar | 1 coin | First payout from about the 6th in hard mode; leaves after an item. Bombed: better deal chance |
| 5 devil beggar | half a red heart | Payout by the 8th at the latest. Bombed: 2 spiders |
| 6 shell game, 15 hell game | coins, health | Win 33% |
| 7 key master | 1 key | A chest 30.6%; for a golden key an item at once |
| 8 donation | coins | see `docs/spikes.md`, bombing in shops |
| 9 bomb bum | 1 bomb | For a golden bomb an item at once. Can't be bombed |
| 10 restock | some coins | Rerolls the items there; a bomb does it once and breaks it. Also in treasure rooms (**log**) |
| 12 dressing table | a bomb | 1-4 pills |
| 13 battery bum | 1-4 coins | Charge |
| 16 crane | 5 coins | Its prize 25% of the time |
| 17 confessional | half a red heart | Pays 30%, about half of it soul hearts |
| 18 rotten beggar | 1 coin | Mostly flies and spiders |
