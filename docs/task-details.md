# Details of open tasks

The long versions of rows in [TASKS.md](TASKS.md). Read a section only when you take on its task. When the task is done, move its section to [tasks-done.md](tasks-done.md).

### S15 in detail: actives that need a skill

The simple ones the user named are built (S11). These need more than a line in `use.toml`. Raise an item's value in `item_values.toml` once its rule works. Item rules are from wiki.gg.

| Active | Idea (user) | What it takes | First rule |
|---|---|---|---|
| Spindown Dice (723) | Keep a list of items worth spinning down | **Built**, not seen in the game (below) | |
| Glowing Hourglass (422) | Undo rooms that cost a lot | **Built**, not seen in the game (below) | |
| Dad's Key (175) | Treat it as a key | Opens every door in the room he is in, secret rooms too; 2 rooms to recharge. The route has to count a locked door as open when it is charged, and press inside the door | Treasure room, planetarium or vault first, then shop. Then secret rooms: no bomb needed, but his guess must be right |
| Mr. Boom (37) | Treat it as a bomb | A big bomb every 2 rooms (185 damage). The bombing plan has to count it as one more bomb that comes back, press the active button, and keep further away [VERIFY fuse and blast size] | Use it before real bombs for tinted rocks, blocked ways and secret walls. Not in fights |
| We Need To Go Deeper! (84) | A sure crawl space | On a floor tile with decoration (grass, paper) it opens a crawl space, once per floor; elsewhere a trapdoor down. The mod must report those tiles [VERIFY whether the API shows them], and he must be able to walk through a crawl space and out (S14) | After S14's crawl space part |
| Red Key (580) | Strong, maybe not worth it now | Needs the door outlines, which cells are free, and routes through rooms that didn't exist before. About 10% of red rooms are special [wiki]. A room off the map's edge leads to the error room | Last. `agent/secrets.py` already scores empty cells |

**Spindown Dice, as built** (`agent/spindown.py`; value 5)
- What a pedestal becomes: the next lower id, skipping ids with no item (43, 61, ...), hidden items and `[spindown] locked` in `use.toml` (empty). Dad's Note stays; two steps with Car Battery. Taken from External Item Descriptions' preview code [VERIFY, H15].
- Gain per pedestal: what he would get from the new item less what he would get now. Nothing below value 1; 0 for blocklisted; an active counts only above the held one (by `swap_margin`); a priced one only if he could pay for it (the price stays [VERIFY]); a "?" gains 0; of a choose-one group the best.
- Pressed when the gains add up to `spin_gain` = 3 (losses not counted: those pedestals he takes or buys first). Never with a quest item on a pedestal in the room. Asked again after every spin.
- Menus: `spin` on the `pedestal` and `offer` menus. What came of it goes to `decisions.jsonl` as `{"t": "spin", "event": "spin_as_predicted" | "spin_mismatch", "was", "predicted", "got"}` and into the room counts.
- Logged pedestals (21 sessions, 863): 196 gain 3 or more. Best: Curse of the Tower to Mr. Dolly, Mom's Bottle of Pills to The Halo, The Virus to Magic Mushroom. To watch: 28 are a D6 lying on a pedestal, spun to The Parasite instead of swapped back; Experimental Treatment to Key Piece 2 (a quest item as a result).

**Glowing Hourglass, as built** (`use.toml` `[rewind]`; value 6)
- In a fight: 3+ half hearts lost in this room and 2 or fewer left, no item, container or golden key or bomb gained in it, fewer than 3 uses this floor, and not the room of the last use.
- When he lands in the room before, the floor map, what he touched and the strategy's per-room counts are put back to how they were on entry. Trips to rooms stay counted.
- [VERIFY, H16]: where he ends up, what comes back, the 3 uses.

### C11 and T11 in detail: items that charge

Today `shoot` is a direction or nothing, which is enough: holding charges, `none` releases (SPEC §7, §8). What's missing is knowing the charge and choosing the moment to let go. Item rules are from wiki.gg; times assume 15 decisions per second.

**What is there already**
- The blocklist in `items.toml`: Brimstone, Mom's Knife, Monstro's Lung, Chocolate Milk, Cursed Eye, Tech X, Spirit Sword, Neptunus, Revelation, C Section.
- `weapon_charge` and `charge_level` in the observation. `charge_level` is always 0, and the sim only ever has normal tears, so no policy has learned either one.
- Familiars aren't in the observation at all. SPEC §10.1.5 plans friendly entities and a charge-and-release family in the sim.

**Main weapons (T11)**

| Item | How it works | When to let go |
|---|---|---|
| Brimstone (118) | Full charge, then a beam through enemies and rocks for about 0.6 s | Charged and an enemy on the row or column. More enemies on the line is better. Rocks don't matter |
| Mom's Knife (114) | Hurts what it touches while held (2x damage); thrown, 6x from about a third of the charge. More charge only adds range | An enemy on the line, with just enough charge to reach it. Never needs a full charge |
| Monstro's Lung (229) | Only fires fully charged: a burst of 14 tears | Charged and an enemy on the line and close, since the burst spreads and has short range |

**Side attacks (C11).** Normal tears keep flying while these charge, so letting go costs a tear or two.

| Item | How it works | Idea |
|---|---|---|
| Maw of the Void (399) | 2.35 s of shooting, then a black ring around him for about 2 s, 30 ticks of his damage | Keep the charge until an enemy is within ring range, then let go for a step or two. Don't walk up to enemies for it at first |
| Montezuma's Revenge (680) | Same 2.35 s, then a short beam **behind** him for about 1.3 s | Let go when an enemy is close behind him on the line. It suits running away: turn to shoot away from the chaser, then let go |
| Lil Brimstone (275) | Charges while he shoots, fires when he lets go: 24 damage in a thin beam | Let go when charged and an enemy is on the familiar's line, not his own: it trails behind him |
| Lil Gurdy (384) | Charges, then dashes the way he shoots and bounces; 5 to 20 damage by charge | [VERIFY] whether it needs a release. If so, let go at full charge, aimed at any enemy |
| Lil Abaddon (679) | 1 s charge, then a ring around the familiar: up to 52 damage | [VERIFY] what sets it off. The ring is where the familiar is, so what counts is an enemy near it |

With several of these, one release sets off all that are charged: let go when their summed worth beats the tears lost.

**State (12-26):** parts 1 to 3 are built on branch `charge-items` and tested offline only. What is left, in this order:
- Pause the queue, load mod 0.4.3 (merge the branch, `luamod isaac_agent` in every game).
- `python -m tools.charge_spike --game <n>`: about 8 minutes for all 8 items, nobody has to watch. It answers H18 too. Report in `data/spikes/`.
- Put the numbers in `agent/config/charge.toml` (every [VERIFY] there), and turn Lil Gurdy and Lil Abaddon on if letting go sets them off.
- Measure `--release` with the item given, against the same fighter without it (V5). An ordinary eval shows nothing: he hardly ever finds these items (docs/spikes.md).
- Then part 4 for the main weapons, with the charge times and the turning test from the same report.

**Parts, in this order**
1. **Spike in the game** (tool built)**:** give each item, hold fire, let go after different times, log what comes out. Settles the [VERIFY]s, the charge times, whether he can turn while charging, and how many steps `none` must last. Vanilla has no charge for the main weapon, so count the steps held against `MaxFireDelay`; `EntityKnife.Charge` covers the Knife, and REPENTOGON has `Weapon:GetCharge()`.
2. **Mod** (built, 0.4.3; the items he holds come since 0.4.2)**:** send which of these items he holds, and position and state of the charging familiars.
3. **C11, a scripted release** (built, `agent/release.py`, `--release`; it also holds fire through the policy's short pauses, or the charge rarely fills) (like `agent/dodge.py`, around any fighter): it counts the charge and only ever turns `shoot` into `none` for a moment. Movement stays the policy's. Start with Maw, the simplest.
4. **T11, scripted trigger:** the policy moves, the script holds fire and picks direction and release. Feed the policy `weapon_normal`, since it never saw `weapon_charge`. Its positions suit steady tears, so this may lose to normal tears.
5. **T11, trained:** charge weapons in the sim, a real `charge_level`, then a fine-tune. Batch schema changes with T6. Only if step 4 isn't enough and he meets these items often.

**Taking them.** An item leaves the blocklist, and gets a real value in `item_values.toml`, once its rule beats normal tears. Lil Brimstone and Lil Abaddon are at 6 there and Montezuma's Revenge at 3, before any release rule: check them after step 3.
