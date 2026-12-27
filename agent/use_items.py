"""Pressing the active item and card/pill buttons (TASKS S2). Rules in config/use.toml.

`ItemUser.menu` lists what could be used now and why it is due, if it is; the chooser picks
(agent/strategy/options.py) and `press` keeps count: one that changes nothing after TRIES
presses is left alone for the rest of the room. Rerolls are chosen per pedestal
(`RoomController._pedestals`); `reroller` says what he could do them with.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from agent.astar import room_cost
from agent.bombing import own_bombs, rocks_if_all_broke
from agent.danger import Danger, blast_near
from agent.strategy.options import Option
from agent.world import (
    PICKUP_COLLECTIBLE,
    ROOM_ANGEL,
    ROOM_BOSS,
    ROOM_BOSSRUSH,
    ROOM_CHALLENGE,
    ROOM_DEVIL,
    ROOM_LIBRARY,
    ROOM_SECRET,
    ROOM_SHOP,
    ROOM_TREASURE,
    World,
)

CONFIG = Path(__file__).parent / "config" / "use.toml"
WAIT = 10                 # decision steps for a press to take effect before trying again
TRIES = 3
MAX_HEARTS = 24           # half hearts of all kinds Isaac can hold
CURSE_LABYRINTH = 2       # LevelCurse: the floor is already laid out, removing it does nothing
CARD_EMPEROR = 5          # to the boss room
# Where these cards put him (Emperor, Hermit, Stars, Moon, Joker): pressed there they lead nowhere.
CARD_LANDS_IN = {5: (ROOM_BOSS,), 10: (ROOM_SHOP,), 18: (ROOM_TREASURE,), 19: (ROOM_SECRET,),
                 31: (ROOM_DEVIL, ROOM_ANGEL)}


@dataclass
class UseRules:
    actives: dict[str, frozenset[int]]
    cards: dict[str, frozenset[int]]
    pills: dict[str, frozenset[int]]
    needs_room: dict[str, dict[int, int]]     # cards | pills -> id -> half hearts that must fit
    hurts: dict[str, dict[int, int]]          # actives | cards -> id -> damage to the whole room
    min_kills: dict[str, dict[int, int]]      # actives | cards -> id -> kills in the room first
    once_rooms: dict[int, tuple[int, ...]]    # one-use active -> RoomTypes to use it in, best first
    min_health: dict[int, int]                # active -> half hearts he must have
    library: frozenset[int]                   # actives to use up in a library
    not_bosses: frozenset[int]                # actives that do nothing to bosses
    no_actives: frozenset[int]                # actives that must not swallow another active
    rewind: dict[str, int]                    # lost, left, per_floor: see use.toml [rewind]
    locked: frozenset[int]                    # items Spindown Dice skips
    low_health: int = 4
    teleport_health: int = 2
    blast_range: float = 120.0
    tough_cost: float = 0.75
    tough_share: float = 0.15
    unknown_pill: int = 5

    @classmethod
    def load(cls, path: Path | str = CONFIG) -> UseRules:
        with open(path, "rb") as f:
            c = tomllib.load(f)
        sets = lambda t: {k: frozenset(v) for k, v in c[t].items()}  # noqa: E731
        numbers = lambda t: {k: {int(i): n for i, n in v.items()}  # noqa: E731
                             for k, v in c[t].items()}
        return cls(sets("actives"), sets("cards"), sets("pills"),
                   numbers("needs_room"), numbers("hurts"), numbers("min_kills"),
                   {int(i): tuple(v) for i, v in c["once_rooms"].items()},
                   {int(i): v for i, v in c["min_health"].items()},
                   frozenset(c["library"]["actives"]),
                   frozenset(c["not_bosses"]["actives"]),
                   frozenset(c["pedestals"]["no_actives"]),
                   c["rewind"], frozenset(c["spindown"]["locked"]),
                   **c["limits"])

    def can_escape(self, s: dict) -> bool:
        """Does he hold something that teleports him out of a room?"""
        return (int(s.get("card", 0)) in self.cards["escape"]
                or not s.get("card") and bool(s.get("pill"))
                and s.get("pill_effect") in self.pills["escape"]
                or int(s.get("active", 0)) in self.actives["escape"]
                and int(s.get("active_charge", 0)) >= int(s.get("active_max", 0)))


@dataclass
class _Try:
    held: tuple                     # what was held
    step: int
    count: int = 1


@dataclass
class ItemUser:
    rules: UseRules = field(default_factory=UseRules.load)
    danger: Danger = field(default_factory=Danger.load)
    pending: dict[str, _Try] = field(default_factory=dict)          # button -> last press
    given_up: set[tuple] = field(default_factory=set)
    used: list[tuple[str, int, str]] = field(default_factory=list)   # (button, id, why)
    entry: dict = field(default_factory=dict)          # the player as he came into the room
    rewinds: dict[int, int] = field(default_factory=dict)           # stage -> times rewound
    last_rewound: tuple[int, int] | None = None        # (stage, room) of the last rewind
    rewinding: tuple[int, int, int] | None = None      # (stage, room, step) just rewound from

    def new_room(self, world: World | None = None) -> None:
        self.pending.clear()
        self.given_up.clear()
        self.entry = {} if world is None else dict(world.stats)

    def new_run(self) -> None:
        self.new_room()
        self.used.clear()
        self.rewinds.clear()
        self.last_rewound = self.rewinding = None

    def rewound_from(self, world: World, step: int) -> None:
        """He pressed to take this room back. Counted now, whether or not it works."""
        self.rewinds[world.stage] = self.rewinds.get(world.stage, 0) + 1
        self.last_rewound = world.stage, world.room_id
        self.rewinding = world.stage, world.room_id, step

    def _rewind_due(self, world: World) -> bool:
        rule, now, then = self.rules.rewind, world.stats, self.entry
        return (bool(then)
                and health(now) <= rule["left"] and health(then) - health(now) >= rule["lost"]
                and self.rewinds.get(world.stage, 0) < rule["per_floor"]
                and self.last_rewound != (world.stage, world.room_id)
                and not any(int(now.get(k, 0)) > int(then.get(k, 0))      # worth keeping
                            for k in ("n_items", "max_hearts", "golden_key", "golden_bomb")))

    def spinner(self, world: World, step: int) -> tuple[str, tuple] | None:
        """(button, what is held) if he could press Spindown Dice now."""
        a = self._active(world.stats)
        if (world.can_press and a is not None and a[0] in self.rules.actives["spindown"]
                and not self._spent("item", a, step)):
            return "item", a
        return None

    # ------------------------------------------------------------------ main

    def menu(self, world: World, fighting: bool, step: int, blocked: bool = False,
             to_boss: bool = False, swap: bool = False,
             trapped: bool = False) -> list[Option]:
        """An option per button that would do something the rules know about. `due`: why it
        should be used now, or "". `blocked`: rocks are in the only way out. `to_boss`: he is
        on his way to a boss room. `swap`: a card or pill he wants lies here. `trapped`: the only
        door out of this curse room would kill him."""
        s, out = world.stats, []
        if not self.free(world):
            return out
        for button, held, why in (("item", self._active(s), self._active_why),
                                  ("pillcard", self._pocket(s), self._pocket_why)):
            if held is None or not self.ready(button, held, step):
                continue
            if button == "item":
                what, known = "active", held[0] in self._listed(self.rules.actives)
            elif held[1]:
                what, known = "card", held[0] in self._listed(self.rules.cards)
            else:
                effect = s.get("pill_effect")        # None: nobody has tried it yet
                what, known = "pill", effect is None or effect in self._listed(self.rules.pills)
            if known:
                due = why(world, fighting, blocked, to_boss, swap, trapped) or ""
                if button == "pillcard" and due == "escape" and self._leaving(step):
                    due = ""                         # the active is doing it: keep the card
                args = {"button": button, what: held[0], "due": due}
                if what == "pill":
                    args["effect"] = s.get("pill_effect")
                out.append(Option("use", args, plan=(button, held)))
        return out

    @staticmethod
    def _listed(table: dict[str, frozenset[int]]) -> frozenset[int]:
        chosen_per_pedestal = ("reroll", "spindown")
        return frozenset().union(*(ids for why, ids in table.items()
                                   if why not in chosen_per_pedestal))

    def reroller(self, world: World, step: int) -> tuple[str, tuple] | None:
        """(button, what is held) that would reroll the pedestals here."""
        s = world.stats
        if not world.can_press:
            return None
        a, p = self._active(s), self._pocket(s)
        if (a is not None and a[0] in self.rules.actives["reroll"]
                and not self._spent("item", a, step)):
            return "item", a
        if (p is not None and p[1] and p[0] in self.rules.cards["reroll"]
                and not self._spent("pillcard", p, step)):
            return "pillcard", p
        return None

    def once(self, world: World, item: int) -> bool:
        """Would he use up this active right here, if he had it? Then it doesn't cost him the
        one he holds."""
        rooms = self.rules.once_rooms.get(item)
        return (item in self.rules.actives["once"] and world.can_press and world.room_clear
                and (rooms is None or world.room_type in rooms)
                and health(world.stats) >= self.rules.min_health.get(item, 0))

    def once_due(self, world: World, step: int) -> bool:
        """Is he about to use up what he holds? (Even while he still lifts it over his head.)"""
        a = self._active(world.stats)
        if a is None or self._spent("item", a, step):
            return False
        if self.once(world, a[0]):
            return not self._better_room(world, a[0])
        return (world.can_press and world.room_clear and world.room_type == ROOM_LIBRARY
                and a[0] in self.rules.library | self.rules.actives["clear"])

    def _better_room(self, world: World, item: int) -> bool:
        """Is there a better room to use it in, known and still to be visited?"""
        rooms = self.rules.once_rooms.get(item)
        if rooms is None or any(pk.var == PICKUP_COLLECTIBLE and pk.touched and pk.sub > 0
                                for pk in world.pickups):
            return False                         # his old active lies here: he won't come back
        better = rooms[:rooms.index(world.room_type)]
        return any(m.type in better and not m.visited for m in world.floor.rooms.values())

    @staticmethod
    def free(world: World) -> bool:
        """Can he press a button at all?"""
        return world.can_press and not world.stats.get("holding") and not own_bombs(world)

    def _spent(self, button: str, held: tuple, step: int) -> bool:
        """Has pressing it done nothing TRIES times? Remembered for the room."""
        t = self.pending.get(button)
        if t is not None and t.held == held and t.count >= TRIES and step - t.step >= WAIT:
            self.given_up.add((button, held))
            del self.pending[button]
        return (button, held) in self.given_up

    def ready(self, button: str, held: tuple, step: int) -> bool:
        """Not given up on, and not just pressed."""
        if self._spent(button, held, step):
            return False
        t = self.pending.get(button)
        return t is None or t.held != held or step - t.step >= WAIT

    def _leaving(self, step: int) -> bool:
        """Was an active just pressed that takes him out of this room, or takes it back?"""
        t = self.pending.get("item")
        on = self.rules.actives
        return t is not None and step - t.step < WAIT and t.held[0] in on["escape"] | on["rewind"]

    def press(self, button: str, held: tuple, why: str, step: int) -> str:
        t = self.pending.get(button)
        if t is None or t.held != held:
            self.pending[button] = _Try(held, step)
            self.used.append((button, held[0], why))
        else:
            t.step, t.count = step, t.count + 1
        return button

    # ------------------------------------------------------------------ what is held

    @staticmethod
    def _active(s: dict) -> tuple | None:
        """(id, charge) of a fully charged active item."""
        item, charge = int(s.get("active", 0)), int(s.get("active_charge", 0))
        return (item, charge) if item > 0 and charge >= int(s.get("active_max", 0)) else None

    @staticmethod
    def _pocket(s: dict) -> tuple | None:
        held = int(s.get("card", 0)) or int(s.get("pill", 0))
        return (held, bool(s.get("card", 0))) if held else None

    # ------------------------------------------------------------------ why now

    def _active_why(self, world, fighting, blocked, to_boss, swap, trapped) -> str | None:
        item, on, s = int(world.stats["active"]), self.rules.actives, world.stats
        if fighting:
            if item in on["rewind"]:
                return "rewind" if self._rewind_due(world) else None
            if item in on["escape"] and (self._get_out(world) or self._flee(world)):
                return "escape"
            if (item in on["any_fight"] and world.targets
                    and self._safe(world, self.rules.hurts["actives"].get(item))):
                return "fight"
            if (item in on["fight"] and self._tough(world, item not in self.rules.not_bosses)
                    and world.kills >= self.rules.min_kills["actives"].get(item, 0)
                    and self._safe(world, self.rules.hurts["actives"].get(item))):
                return "fight"
            if (item in on["emergency"] and health(s) <= self.rules.low_health
                    and self._tough(world)):
                return "emergency"
            return None
        if not world.room_clear:
            return None
        if trapped and item in on["escape"]:
            return "escape"
        if self.once(world, item):
            return None if self._better_room(world, item) else "once"
        if item in on["clear"] or world.room_type == ROOM_LIBRARY and item in self.rules.library:
            return "clear"
        if item in on["pocket"] and self._pocket(s) is None:
            return "pocket"
        if item in on["heal"] and red_missing(s) >= 2:
            return "heal"
        if item in on["after_boss"] and any(m.type == ROOM_BOSS and m.clear and m.visited
                                            for m in world.floor.rooms.values()):
            return "after_boss"
        return None

    def _pocket_why(self, world, fighting, blocked, to_boss, swap, trapped) -> str | None:
        s, low = world.stats, self.rules.low_health
        is_card = bool(s.get("card", 0))
        kind = int(s.get("card", 0)) if is_card else s.get("pill_effect")
        on = self.rules.cards if is_card else self.rules.pills
        if kind is None:                             # a pill nobody has tried yet
            ok = not fighting and world.room_clear and health(s) >= self.rules.unknown_pill
            return "try" if ok else None
        if kind in on["heal"] and (red_missing(s) >= 4
                                   or (red_missing(s) >= 2 and health(s) <= low)):
            return "heal"
        if fighting:
            if kind in on["escape"] and (self._get_out(world)
                                         or self._flee(world, kind if is_card else None)):
                return "escape"
            damage = self.rules.hurts["cards"].get(kind) if is_card else None
            kills = self.rules.min_kills["cards"].get(kind, 0) if is_card else 0
            return ("fight" if kind in on["fight"] and self._tough(world)
                    and world.kills >= kills and self._safe(world, damage) else None)
        if not world.room_clear:
            return None
        if trapped and kind in on["escape"]:
            return "escape"
        if kind in on["clear"]:
            need = self.rules.needs_room["cards" if is_card else "pills"].get(kind, 0)
            return "clear" if heart_room(s) >= need else None
        if kind in on.get("curse", ()):
            if int(world.room.get("curses", 0)) & ~CURSE_LABYRINTH:
                return "curse"
            return "swap" if swap else None
        if kind in on.get("rocks", ()):
            if blocked:
                return "rocks"
            return "tinted" if rocks_if_all_broke(world, room_cost(world)) else None
        if to_boss and kind in on.get("boss", ()):
            return "to boss"
        return None

    def _get_out(self, world: World) -> bool:
        """Leave the waves of a challenge room or boss rush? He has what he came for once they
        come. Those of a normal challenge room are fought, unless he is hurt."""
        if not world.ambush or world.room_type not in (ROOM_CHALLENGE, ROOM_BOSSRUSH):
            return False
        hard = world.room_type == ROOM_BOSSRUSH or world.stage % 2 == 0      # boss challenge
        return hard or health(world.stats) <= self.rules.low_health

    def _flee(self, world: World, card: int | None = None) -> bool:
        """Teleport out of a tough fight that is about to kill him? `card`: its id, if a card."""
        if health(world.stats) > self.rules.teleport_health or not self._tough(world):
            return False
        # A boss room off the map is where the route ends (Mother, Mega Satan): no coming back.
        if world.room_type == ROOM_BOSS and int(world.room.get("idx", 0)) < 0:
            return False
        if world.room_type in CARD_LANDS_IN.get(card, ()):
            return False
        if card == CARD_EMPEROR:                     # only if the boss there is dead
            bosses = [m for m in world.floor.rooms.values() if m.type == ROOM_BOSS]
            return bool(bosses) and all(m.visited and m.clear for m in bosses)
        return True

    def _safe(self, world: World, damage: float | None) -> bool:
        """Won't it blow up an enemy next to him? `damage`: None if it does none."""
        return not damage or not blast_near(world, damage, self.rules.blast_range)

    def _tough(self, world: World, bosses: bool = True) -> bool:
        limit = min(self.rules.tough_cost, self.rules.tough_share * health(world.stats))
        return bool(world.targets) and self.danger.ahead(world, bosses) >= limit


def health(s: dict) -> int:
    """Half hearts of every kind (a bone heart takes one hit itself)."""
    return int(s.get("hearts", 0)) + int(s.get("soul", 0)) + int(s.get("bone", 0))


def heart_room(s: dict) -> int:
    """Half hearts of new hearts, soul or container, he has space for."""
    if s.get("can_soul") is False:                   # the game says no (mod 0.4+)
        return 0
    return max(0, MAX_HEARTS - int(s.get("max_hearts", 0)) - int(s.get("soul", 0))
               - 2 * int(s.get("bone", 0)))


def red_room(s: dict) -> int:
    """Half hearts of red health he can hold."""
    return int(s.get("max_hearts", 0)) + 2 * int(s.get("bone", 0))


def red_missing(s: dict) -> int:
    if s.get("can_red") is False:                    # the game says no (mod 0.4+)
        return 0
    return max(0, red_room(s) - int(s.get("hearts", 0)))
