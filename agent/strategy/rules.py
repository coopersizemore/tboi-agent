"""Today's rules as a `Chooser` (scripted v0, SPEC §10).

Route: explore the nearest room until the treasure room, the boss room and (with abilities)
the shop have been found, then treasure, boss, trapdoor. Errands come before that:
    tinted   a tinted rock here at once, others before the boss
    hearts   right away when nearly dead, else before the boss or leaving the floor
    secret   the most likely secret room wall, before the boss
    shop     before the boss, or right away when nearly dead
    deal     a devil or angel room, as soon as the boss is dead
    keeper   a shopkeeper in this room, with bombs to burn
    machine  the donation machine in this room, for a heart or item it would pay for
    chest, stone, reach, block   chests, and pickups behind rocks or key blocks (agent/loot.py):
             those in this room at once, others before the boss; if worth the bombs or keys
    room, bedroom, wall, play, wreck   special rooms, ways into them, machines and beggars
             (agent/rooms.py, agent/machines.py): before the boss or leaving the floor
Two of them don't wait for that, where waiting brings nothing (`_at_once`, S37): a vault or
library next door with keys to spare, and the wall of the one likely secret room.
Pedestal: take whatever isn't on the blocklist.
Offer: buy nothing.
Use: whatever agent/config/use.toml says is due.

`ValueChooser` (rules-v1, the default with abilities on) chooses pedestals by the item table
and buys the best set of what is on offer (agent/shopping.py).
"""

from __future__ import annotations

from agent.item_values import ItemValues, gain
from agent.shopping import best_buys, load_config
from agent.strategy.options import Decision, Option
from agent.world import (
    ROOM_BOSS,
    ROOM_LIBRARY,
    ROOM_PLANETARIUM,
    ROOM_TREASURE,
    ROOM_VAULT,
    SECRET_TYPES,
    UNLIMITED,
)

URGENT_HEALTH = 3       # half hearts: fetch a known heart before anything else
SECRET_TOUCHING = 3     # known rooms next to a cell worth a bomb: the first guess was right 62%
                        # of the time in 186 logged floors, 25% with fewer (tools/secret_eval.py)
SECRET_TRIES = 2        # wrong walls bombed per floor
SUPER_BOSS = 4          # map cells from the boss room to a cell worth a bomb for the super secret
                        # room: 43% of such first and second guesses were right, 20% further off
SUPER_TRIES = 2
KEEPER_BOMBS = 10       # a shopkeeper gives a few coins: only with plenty (a golden one is)
SECRET_RESERVE = 1      # bombs kept back for blocked ways and tinted rocks
KEYS_LEFT = 2           # keys that must be left over to open a vault or library while exploring:
                        # one for the treasure room, one for the shop
LAST_BOMB = 3.0         # points a pickup must gain him to spend that one on it (a good item)


class RulesChooser:
    name = "rules-v0"

    def choose(self, d: Decision) -> tuple[int, str]:
        return getattr(self, "_" + d.kind)(d)

    # ------------------------------------------------------------------ route

    def _route(self, d: Decision) -> tuple[int, str]:
        s = d.state
        errands = [(i, o) for i, o in enumerate(d.options) if o.args.get("errand")]
        if errands:
            pick = self._errand(s, errands)
            if pick is not None:
                return pick, d.options[pick].args["errand"]
        return way_through(s, d.options)

    @staticmethod
    def _errand(s: dict, errands: list[tuple[int, Option]]) -> int | None:
        def first(errand: str, ok=lambda a: True) -> int | None:     # nearest or likeliest first
            return next((i for i, o in errands if o.args["errand"] == errand and ok(o.args)), None)

        hearts = first("hearts", lambda a: a["wanted"])
        shop = first("shop", lambda a: a["wanted"])
        rocks = sum(o.args["errand"] == "tinted" and "bombs" in o.cost for _, o in errands)

        def loot(errand: str, ok=lambda a: True) -> int | None:
            for i, o in errands:
                a, left = o.args, s["bombs"] - o.cost.get("bombs", 0)
                if (a["errand"] == errand and a["wanted"] and ok(a)
                        and ("bombs" not in o.cost or left >= SECRET_RESERVE + rocks
                             or not rocks and a["net"] >= LAST_BOMB)):
                    return i
            return None

        def in_room(a: dict) -> bool:
            return a["room"] == s["room"]

        picks = [first("tinted", in_room),
                 *(loot(e, in_room) for e in ("chest", "stone", "reach", "block")),
                 first("machine", lambda a: a["wanted"]),
                 first("keeper") if s["bombs"] >= KEEPER_BOMBS else None,
                 first("deal", lambda a: a["wanted"])]
        if s["health"] <= URGENT_HEALTH:
            picks += [hearts, shop]
        if s["phase"] != "save":
            # Before the hearts he is to pick up again afterwards.
            picks += [first("room", lambda a: in_room(a) and a["wanted"]), first("play", in_room)]
            picks += [first("tinted"), *(loot(e) for e in ("chest", "stone", "reach", "block"))]
            if s["bombs"] >= UNLIMITED:              # a golden bomb: try every wall
                picks.append(first("secret"))
            elif s["bombs"] > SECRET_RESERVE and s["secret_tries"] < SECRET_TRIES:
                picks.append(first("secret", lambda a: a["touching"] >= SECRET_TOUCHING))
            to_spare = s["bombs"] > SECRET_RESERVE + rocks
            if to_spare and s["bombs"] < UNLIMITED and s.get("super_tries", 0) < SUPER_TRIES:
                picks.append(first("secret", lambda a: 0 <= a.get("boss", -1) <= SUPER_BOSS))
            picks += [hearts, shop,
                      first("wall", lambda a: to_spare or a["type"] in (ROOM_TREASURE,
                                                                        ROOM_PLANETARIUM)),
                      first("room", lambda a: a["wanted"]),
                      first("bedroom"), first("play"),
                      first("wreck") if to_spare else None]
        else:
            picks += RulesChooser._at_once(s, errands, rocks)
        return next((i for i in picks if i is not None), None)

    @staticmethod
    def _at_once(s: dict, errands: list[tuple[int, Option]], rocks: int) -> list[int]:
        """Errands that the rest of the floor can tell him nothing about (S37).

        Vaults with this many keys waited a median 170 s, and 21 of 218 were never reached. A
        secret room's wall is another matter: guesses made while exploring were right 43% of the
        time, at the end 57%. But with the boss room known (the secret room never touches it) and
        a single cell that touches three rooms, 217 of 274 were.
        """
        out = [i for i, o in errands
               if o.args["errand"] == "room" and o.args["wanted"] and o.args["dist"] == 1
               and o.args["type"] in (ROOM_VAULT, ROOM_LIBRARY)
               and s["keys"] - o.cost.get("keys", 0) >= KEYS_LEFT]
        likely = [(i, o) for i, o in errands
                  if o.args["errand"] == "secret" and o.args["touching"] >= SECRET_TOUCHING]
        if (s["found_boss"] and len(likely) == 1 and s["secret_tries"] < SECRET_TRIES
                and s["bombs"] > SECRET_RESERVE + rocks
                and likely[0][1].args["room"] == s["room"]):
            out.append(likely[0][0])
        return out

    # ------------------------------------------------------------------ items

    def _pedestal(self, d: Decision) -> tuple[int, str]:
        by = {o.skill: i for i, o in enumerate(d.options)}
        if "take" in by and d.options[by["take"]].args["wanted"]:
            return by["take"], "wanted"
        return by["leave"], "not wanted"

    def _offer(self, d: Decision) -> tuple[int, str]:
        return len(d.options) - 1, "never buys"

    @staticmethod
    def _use(d: Decision) -> tuple[int, str]:
        for i, o in enumerate(d.options):
            if o.skill == "use" and o.args["due"]:
                return i, o.args["due"]
        return len(d.options) - 1, "nothing due"


class ValueChooser(RulesChooser):
    """The same, but pedestals go by what each item is worth to this bot
    (config/item_values.toml), not by the game's quality."""

    name = "rules-v1"

    def __init__(self, limits: dict[str, int] | None = None, shop: dict | None = None) -> None:
        self.limits, self.shop = limits or ItemValues.load().limits, shop or load_config()

    def _offer(self, d: Decision) -> tuple[int, str]:
        """The best set of all that is on offer; of that, the first to buy. He is asked again
        after each, since prices and stock can change."""
        offers, last = d.state["offers"], len(d.options) - 1
        buys, _ = best_buys(d.state, offers, self.shop)
        by = {o.args["offer"]: i for i, o in enumerate(d.options) if o.skill == "buy"}
        items = [o["value"] for o in offers if o["what"] == "item"]
        spin = next((i for i, o in enumerate(d.options) if o.skill == "spin"), None)
        if spin is not None and d.state["spin_total"] >= self.limits["spin_gain"]:
            # What a spin makes better is bought after it: the price stays.
            buys = [b for b in buys
                    if offers[b]["what"] != "item" or offers[b].get("gain", 0) <= 0]
            if not buys:
                return spin, "worth more spun down"
        reroll = next((i for i, o in enumerate(d.options) if o.skill == "reroll"), None)
        if reroll is not None and max(items) < self.limits["reroll_below"]:
            # A poor item is rerolled, not bought. Hearts and the like come first.
            buys = [b for b in buys if offers[b]["what"] != "item"]
            if not buys:
                return reroll, "nothing good here"
        pick = next((by[b] for b in buys if b in by), None)
        if pick is not None:
            return pick, "best of the offers" if len(buys) == 1 else f"first of {len(buys)}"
        return last, "nothing worth its price"

    def _pedestal(self, d: Decision) -> tuple[int, str]:
        by = {o.skill: i for i, o in enumerate(d.options)}
        s, limit = d.state, self.limits
        me = s["items"][s["this"]]

        def good(it: dict) -> bool:
            return it["quest"] or gain(it["value"], limit, s["held_value"], it["active"],
                                       it["once"], it.get("old", False)) > 0

        # Of items he may take only one of, the best one (the first of equals).
        rivals = [it for it in s["items"] if it["group"] == me["group"]] if me["group"] else [me]
        best = max(filter(good, rivals), key=lambda it: (it["quest"], it["value"]), default=None)
        if me.get("book") and "take" in by:          # his old active waits on the pedestal
            return by["take"], "a book towards Bookworm"
        if any(it.get("book") for it in s["items"]) and "take" in by and not me["quest"]:
            return by["leave"], "the other books first"
        if ("spin" in by and s["spin_total"] >= limit["spin_gain"]
                and (me["gain"] > 0 or not good(me))):      # what only gets worse is taken first
            return by["spin"], "worth more spun down"
        low = best is None or not best["quest"] and best["value"] < limit["reroll_below"]
        if low and "reroll" in by and not any(it["quest"] for it in s["items"]):
            return by["reroll"], "nothing good here"
        if best is me and "take" in by:
            why = ("to use up here" if me["once"] else "worth more than what he holds"
                   if me["active"] and s["held_value"] is not None else "worth having")
            return by["take"], why
        if best is not None and best is not me:
            return by["leave"], "the other one is better"
        return by["leave"], "not worth it"


def way_through(s: dict, options: list[Option]) -> tuple[int, str]:
    """The next step through the floor, errands aside."""
    def nearest(some, key=lambda o: o.args["dist"]) -> int:
        return min(some, key=lambda io: key(io[1]))[0]

    def by_room(o: Option):
        return o.args["dist"], o.args["room"]

    route = [(i, o) for i, o in enumerate(options) if not o.args.get("errand")]
    goto = [(i, o) for i, o in route if o.skill == "goto"]
    retry = [(i, o) for i, o in goto if o.args.get("breach")]
    goto = [(i, o) for i, o in goto if not o.args.get("breach")]
    climb = next((i for i, o in route if o.skill == "climb"), None)
    if climb is not None:
        return climb, "out of the crawl space"
    trapdoor = next((i for i, o in route if o.skill == "trapdoor"), None)
    beam = next((i for i, o in route if o.skill == "beam"), None)
    wait = next(i for i, o in route if o.skill == "wait")

    rooms = new = [(i, o) for i, o in goto if o.args["type"] != ROOM_BOSS]
    if (s["found_boss"] and s["found_treasure"] and not s.get("want_shop")
            and not s.get("explore_all")):
        # Everything worth having is known: treasure if he can get there, else the boss.
        new = [(i, o) for i, o in rooms if o.args["type"] in (ROOM_TREASURE, ROOM_PLANETARIUM)
               or o.args["type"] in SECRET_TYPES]
    if s["explore"] and new:
        return nearest(new, by_room), "explore"
    bosses = [(i, o) for i, o in goto if o.args["type"] == ROOM_BOSS]
    alive = [(i, o) for i, o in bosses if not o.args["clear"]]
    # Not the ones he has waited in for a trapdoor that never came.
    open_ = [(i, o) for i, o in bosses if not o.args.get("dry")]
    # A failed door gets its retry before an ordinary room, from the boss room as from anywhere
    # else: else he leaves it for one and comes back to try the door (floor_sim seed 2085).
    left = [] if retry else [(i, o) for i, o in rooms if o.args["type"] not in SECRET_TYPES]
    if s["type"] == ROOM_BOSS and s["clear"]:
        # The user's rule (12-24): with the Polaroid always the Cathedral, with the Negative
        # always Sheol. Each opens the floor after it (the Chest, the Dark Room).
        photo = s.get("photo")
        if photo == "polaroid" and beam is not None:
            return beam, "up, with the Polaroid"
        if photo == "polaroid" and s.get("beam_due") and not s["waited"]:
            return wait, "no beam of light yet"
        if beam is not None and trapdoor is None and (photo != "negative" or s["waited"]):
            return beam, "up"
        if trapdoor is not None:
            return trapdoor, "down"
        finish = next((i for i, o in route if o.skill == "finish"), None)
        if finish is not None:
            return finish, "into the big chest"
        if not s["waited"]:
            return wait, "trapdoor not open yet"
        # No trapdoor here (a Labyrinth floor's first boss): another boss room, else explore.
        others = alive or open_ or left
        if others:
            return nearest(others, by_room), "no trapdoor here"
    elif alive or open_:
        return nearest(alive or open_), "boss"
    elif bosses and left:
        return nearest(left, by_room), "no trapdoor in the boss room"
    if new:                                         # out of time, but no way to the boss
        return nearest(new, by_room), "no way to the boss"
    if retry:
        return nearest(retry, by_room), "breach"
    if trapdoor is not None:                        # an error room or black market
        return trapdoor, "the only way out"
    if rooms:                                       # he knows where it is, not how to get there
        return nearest(rooms, by_room), "no way to the boss"
    if bosses and s["type"] != ROOM_BOSS:
        return nearest(bosses, by_room), "boss"
    return wait, "nowhere to go"


def phase_of(o: Option) -> str:
    """How much of the floor is still ahead if `o` is next on the way through: "save"
    (exploring), "boss" (the boss is next), "leave" (only the way down is left). Keys of
    room_controller.HEART_NEED."""
    if o.skill in ("trapdoor", "beam", "finish"):
        return "leave"
    if o.skill == "goto" and o.args["type"] == ROOM_BOSS:
        return "leave" if o.args["clear"] else "boss"
    return "save"
