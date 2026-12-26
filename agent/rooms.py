"""Special rooms: which are worth going into, and what that takes (SPEC §10.1.4, TASKS S14).

`Rooms.visit` says for one known room whether to go now. Only what a player knows goes in: the
door's kind, his health and pockets, the red hearts lying about on the floor. Numbers and the
user's rules: config/rooms.toml. The machines inside are agent/machines.py; shops and deals are
agent/shopping.py.

Not entered on purpose: dice rooms, the alt path's doors, ultra secret rooms, crawl spaces.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from agent import health_value
from agent.secrets import Wall, wall_of
from agent.shopping import is_locked
from agent.use_items import UseRules, health, red_missing
from agent.world import (
    BEDROOMS,
    DOOR_DIRS,
    ROOM_ARCADE,
    ROOM_BEDROOM,
    ROOM_BOSSRUSH,
    ROOM_CHALLENGE,
    ROOM_CURSE,
    ROOM_DEVIL,
    ROOM_DICE,
    ROOM_DIRTY_BEDROOM,
    ROOM_LIBRARY,
    ROOM_PLANETARIUM,
    ROOM_SACRIFICE,
    ROOM_SHOP,
    ROOM_TREASURE,
    ROOM_VAULT,
    SECRET_TYPES,
    World,
    bombs_held,
    keys_held,
)

CONFIG = Path(__file__).parent / "config" / "rooms.toml"
# Rooms that are errands. All are dead ends: no way leads through one, least of all a curse room.
SPECIAL = frozenset({ROOM_ARCADE, ROOM_CURSE, ROOM_CHALLENGE, ROOM_LIBRARY, ROOM_SACRIFICE,
                     ROOM_BOSSRUSH, ROOM_BEDROOM, ROOM_DIRTY_BEDROOM, ROOM_VAULT})
KEYS = {ROOM_VAULT: 2, ROOM_DICE: 2}       # keys a locked door takes; the others 1


@dataclass(frozen=True)
class Visit:
    wanted: bool
    cost: dict[str, int]
    why: str = ""


class Rooms:
    def __init__(self, conf: dict | None = None, use: UseRules | None = None,
                 model: health_value.HealthValue | None = None) -> None:
        self.conf, self.use = conf or load_config(), use or UseRules.load()
        self.model = model or health_value.default()

    # ------------------------------------------------------------------ going in

    def visit(self, world: World, room: int, spare: int, around: int, used: int = 0,
              by_wall: bool = False) -> Visit:
        """`spare`: keys not needed elsewhere. `around`: half hearts of red health lying on the
        floor. `used`: times he used the spikes there. `by_wall`: the way in is through a
        secret room's wall."""
        mem, s, c = world.floor.rooms[room], world.stats, self.conf
        kind, locked = mem.type, is_locked(world, room)
        keys = KEYS.get(kind, 1) if locked and kind != ROOM_ARCADE else 0
        lock = {"keys": keys} if keys else {}
        if kind == ROOM_SACRIFICE:                   # the only one worth coming back to
            n = self.sacrifices(s, around, used, world.stage)
            return Visit(keys <= spare and n > 0, lock, f"{n} uses")
        if mem.visited:
            return Visit(False, {})
        if kind == ROOM_CURSE:
            fee = 0 if by_wall else self.curse_fee(world)
            return Visit(not fee or self._curse(world, fee, around),
                         {"health": fee} if fee else {})
        if kind == ROOM_CHALLENGE:
            return Visit(keys <= spare and self._challenge(world, by_wall), lock)
        if kind == ROOM_BOSSRUSH:
            return Visit(self.use.can_escape(s), lock, "can get out")
        if kind == ROOM_ARCADE:
            a, coins = c["arcade"], int(s.get("coins", 0))
            enough = a["coins_deep"] if world.stage >= a["deep"] else a["coins"]
            return Visit(coins >= 1 and (coins >= enough or bombs_held(s) >= a["bombs"]),
                         {"coins": 1} if locked else {})
        if kind in BEDROOMS:
            return Visit(not locked and self.tired(s), {})
        return Visit(keys <= spare, lock)            # library, vault

    def door_fee(self, world: World) -> int:
        """Half hearts a curse room's door takes, one way."""
        c = self.conf["curse"]
        return c["door_deep"] if world.stage >= c["deep"] else c["door"]

    def curse_fee(self, world: World) -> int:
        """For a visit: in and out, or with flight only out."""
        door = self.door_fee(world)
        return door if world.stats.get("can_fly") else 2 * door

    # ---- and getting out of a curse room (S33)

    def free_way(self, world: World, room: int, failed=frozenset()) -> bool:
        """Is there an open wall out of this curse room that leads on? Into a secret room he
        hasn't been in, or one with another way on. `failed`: (room, slot) doors to leave out."""
        rooms = world.floor.rooms
        for slot, (to, kind) in rooms[room].doors.items():
            if kind not in SECRET_TYPES or (room, slot) in failed:
                continue
            secret = rooms[to]
            if not secret.visited or any(v != room and t not in SPECIAL
                                         for v, t in secret.doors.values()):
                return True
        return False

    def door_barred(self, world: World, room: int, failed=frozenset()) -> bool:
        """Not to leave this curse room by its door: there is a free way, or it kills him."""
        return (health(world.stats) <= self.door_fee(world)
                or self.free_way(world, room, failed))

    def trapped(self, world: World) -> bool:
        """In a curse room whose door kills him, with no other way out."""
        return (world.room_type == ROOM_CURSE
                and health(world.stats) <= self.door_fee(world)
                and not self.free_way(world, world.room_id))

    def _curse(self, world: World, fee: int, around: int) -> bool:
        """Is a visit worth what the doors take?"""
        s, c = world.stats, self.conf["curse"]
        value = c["value_deep" if world.stage >= c["deep"] else "value"]
        return (self.model.keeps(s, health_value.damage(s, fee))
                and self.model.pays(value, self.model.damage_cost(s, fee, world.stage, around)))

    def _challenge(self, world: World, by_wall: bool) -> bool:
        s, c = world.stats, self.conf["challenge"]
        now, out = health(s), self.use.can_escape(s)
        if boss_challenge(world):
            return out and (by_wall or now <= self.conf["boss_challenge"]["health_most"])
        if now < int(s.get("max_hearts", 0)) and not by_wall:
            return False                             # the door stays shut
        needy = min(keys_held(s), bombs_held(s)) == 0
        return now >= (c["health_needy"] if needy or out else c["health"])

    def tired(self, s: dict) -> bool:
        """Would a bed do him good? Without red containers it gives three soul hearts."""
        return int(s.get("max_hearts", 0)) == 0 or red_missing(s) >= self.conf["bedroom"]["missing"]

    def sacrifices(self, s: dict, around: int, used: int, stage: int) -> int:
        """Uses of the spikes still worth it, hearts picked up in between: as many as gain the
        most, after what they cost; 0 if none do."""
        c, model = self.conf["sacrifice"], self.model
        if not model.keeps(s, health_value.damage(s, c["use"])):
            return 0
        best, most, gain = 0, model.margin, 0.0
        for n, value in enumerate(c["uses"][used:], start=1):
            after = health_value.damage(s, c["use"] * n)
            # More than he has now: made up from the hearts lying about, which are then gone.
            used = max(0, c["use"] * n - health(s))
            if used > around or not model.keeps(health_value.healed(s, around),
                                                health_value.healed(after, around - used)):
                break
            gain += value
            net = gain - model.loss_cost(s, after, stage, around, used)
            if net >= most:
                best, most = n, net
        return best

    # ------------------------------------------------------------------ bombs

    def bedroom_door(self, world: World, bombs: int) -> bool:
        """Bomb the boards off a bedroom's door?"""
        return bombs >= self.conf["bedroom"]["bombs"] and self.tired(world.stats)

    def by_wall(self, world: World, room: int, around: int) -> bool:
        """Worth a bomb from inside a secret room, to get in without paying at the door?"""
        mem = world.floor.rooms[room]
        if mem.visited:
            return False
        if mem.type == ROOM_CURSE:
            return True
        if mem.type == ROOM_CHALLENGE:
            return self._challenge(world, True)
        return (mem.type in (ROOM_TREASURE, ROOM_SHOP, ROOM_LIBRARY, ROOM_VAULT, ROOM_PLANETARIUM)
                and is_locked(world, room) and keys_held(world.stats) < KEYS.get(mem.type, 1))

    def explore_all(self, s: dict) -> bool:
        return health(s) >= self.conf["floor"]["explore_from"]


def boss_challenge(world: World) -> bool:
    """On the second floor of a chapter the challenge room is a boss one; its door shows it."""
    return world.stage % 2 == 0


def can_pay_door(kind: int, s: dict) -> bool:
    """Can he open a locked door to this kind of room by walking into it?"""
    if kind in BEDROOMS:
        return False                                 # boarded up: two bombs
    if kind == ROOM_ARCADE:
        return int(s.get("coins", 0)) >= 1
    return keys_held(s) >= KEYS.get(kind, 1)


def walls_to(world: World, secret: int) -> list[tuple[int, Wall]]:
    """[(room, Wall)]: the known rooms next to this secret room that he hasn't been in and that
    it has no way to yet, with the wall between."""
    mem = world.floor.rooms[secret]
    if mem.type not in SECRET_TYPES or mem.origin is None or mem.view is None:
        return []
    out, open_to = [], {to for to, _ in mem.doors.values()}
    for r, other in world.floor.rooms.items():
        if other.visited or r in open_to or other.type == ROOM_DEVIL:
            continue
        for cell in mem.cells:
            for i, (dx, dy) in enumerate(DOOR_DIRS):
                if (cell[0] + dx, cell[1] + dy) in other.cells:
                    wall = wall_of(mem, cell, i)
                    if wall is not None:
                        out.append((r, wall))
    return out


def load_config(path: Path | str = CONFIG) -> dict:
    with open(path, "rb") as f:
        return tomllib.load(f)
