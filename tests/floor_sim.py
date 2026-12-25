"""Random floors to walk the route planner through, without the game (TASKS C20).

Only the planner is real: `ScriptedStrategy` with today's rules and the memory of the floor
(`World`), fed with observations like the mod's. The rest is made as simple as it can be:

- One goal is one tick. A goal is carried out at once and takes a typical number of steps.
- Entering a room clears it, at a random cost in health that never kills.
- In a cleared room he first takes what the room controller would (`ItemPolicy.wants`). Some
  things he never gets, and some jobs fail.
- Doors can fail: a few times, or always, unless a bomb opens the way. Red chests can send him
  to the deal room, and cards to anywhere, also to rooms he has never seen the way to.

`python -m tests.floor_sim 0 300` walks 300 seeds, each with and without the strategy layer and
time to explore. `walk` plays one floor to its end and says what went wrong, if anything:

    stuck   he stands still for good with a way down he could take
    loop    he comes into the same room, with the whole floor as it was, too many times
    long    neither, but no way down within MAX_ROOMS rooms
"""

from __future__ import annotations

import random
import sys
from collections import Counter, deque
from dataclasses import dataclass, field

from agent.room_controller import RED_VALUE, Goal, ItemPolicy
from agent.shopping import best_buys
from agent.strategy.options import Decider
from agent.strategy.rules import RulesChooser, ValueChooser
from agent.strategy.scripted import EXPLORE_BUDGET, ScriptedStrategy
from agent.world import (
    DOOR_DIRS,
    LEVEL_W,
    ROOM_ANGEL,
    ROOM_ARCADE,
    ROOM_BEDROOM,
    ROOM_BOSS,
    ROOM_CHALLENGE,
    ROOM_CURSE,
    ROOM_DEFAULT,
    ROOM_DEVIL,
    ROOM_ERROR,
    ROOM_LIBRARY,
    ROOM_MINIBOSS,
    ROOM_SACRIFICE,
    ROOM_SECRET,
    ROOM_SHOP,
    ROOM_SUPERSECRET,
    ROOM_TREASURE,
    ROOM_VAULT,
    World,
)
from tests.fixtures import grid_1x1, raw_obs, tile_center

DOOR_TILE = {0: (0, 4), 1: (7, 0), 2: (14, 4), 3: (7, 8)}
ROCK, TINTED, TRAPDOOR, SPIKES = (2, 1, 3), (4, 1, 3), (17, 1, 0), (8, 0, 0)
WALK, PUSH, JOB, IDLE = 40, 200, 60, 20      # steps a goal takes
REPEATS = 8             # times in the same room with nothing changed on the floor
STILL = 60              # ticks in one room without getting anything done: 1,200 steps or more
MAX_ROOMS = 400
OFF_MAP = 500           # room numbers from here on have no place on the map
LOCKS = {ROOM_VAULT: 2}
SPECIALS = (ROOM_CURSE, ROOM_SACRIFICE, ROOM_CHALLENGE, ROOM_LIBRARY, ROOM_ARCADE, ROOM_VAULT,
            ROOM_BEDROOM, ROOM_MINIBOSS)


@dataclass
class Way:
    """One side of a door."""
    to: int
    keys: int = 0
    shut: bool = False                       # a secret room's wall
    fails: int = 0                           # times he can't get through; -1: always
    boards: int = 0


@dataclass
class Room:
    idx: int
    type: int
    cell: tuple[int, int] | None
    ways: dict[int, Way] = field(default_factory=dict)       # door slot -> what is there
    cells: dict = field(default_factory=dict)
    pickups: list[dict] = field(default_factory=list)
    slots: list[dict] = field(default_factory=list)
    clear: bool = False
    visited: bool = False
    grid: dict | None = None


class Floor:
    def __init__(self, seed: int, abilities: bool = True, late: bool = False,
                 health: int | None = None, stage: int | None = None,
                 labyrinth: bool | None = None, teleports: bool = True,
                 weigh: bool = False) -> None:
        """`late`: no time left to explore. `weigh`: with --weigh-explore. The rest is
        drawn from the seed unless given."""
        self.rng = r = random.Random(seed)
        self.name = f"seed {seed}, abilities {abilities}, late {late}, weigh {weigh}"
        self.stage = stage or r.choice((1, 2, 3, 4, 5, 6, 7, 8, 10))
        self.labyrinth = r.random() < 0.35 if labyrinth is None else labyrinth
        self.late = late
        self.teleport = r.choice((0, 0, 0.02, 0.06)) if teleports else 0
        self.rooms: dict[int, Room] = {}
        self._build()
        top = r.choice((4, 6, 8, 12))
        self.p = {"can_red": True, "can_soul": True, "max_hearts": top,
                  "hearts": min(top, health or r.randint(1, top)), "soul": r.choice((0, 0, 2, 5)),
                  "bombs": r.choice((0, 1, 2, 5, 12)), "keys": r.choice((0, 0, 1, 2, 6)),
                  "coins": r.choice((0, 4, 9, 20, 40)), "card": r.choice((0, 0, 0, 38)),
                  "pill": 0, "trinket0": 0, "trinket1": 0, "max_trinkets": 1, "holding": False,
                  "active": 0, "active_charge": 0, "active_max": 0, "can_fly": False,
                  "vx": 0.0, "vy": 0.0}
        self.policy = ItemPolicy.load()
        self.strategy = ScriptedStrategy(
            self.policy.allowed_rooms, self.policy if abilities else None,
            Decider(ValueChooser() if abilities else RulesChooser()), weigh_explore=weigh)
        self.world = World()
        self.step, self.down, self.log = 0, False, []
        self.ticks = 0
        self.stood = 0
        self.seen: Counter = Counter()
        self.entered = 0
        self.last = 0                                    # the room he was in before
        self.here = -1
        self._enter(0, None)

    # ------------------------------------------------------------------ the floor

    def _build(self) -> None:
        r = self.rng
        at: dict[tuple[int, int], int] = {}

        def free(cell):
            return [(i, (cell[0] + dx, cell[1] + dy)) for i, (dx, dy) in enumerate(DOOR_DIRS)
                    if (cell[0] + dx, cell[1] + dy) not in at
                    and 0 <= cell[0] + dx < LEVEL_W and 0 <= cell[1] + dy < LEVEL_W]

        def put(cell, type_) -> Room:
            room = Room(len(self.rooms), type_, cell)
            self.rooms[room.idx] = room
            at[cell] = room.idx
            return room

        def join(a: Room, slot: int, b: Room, keys: int = 0, boards: int = 0) -> None:
            fails = lambda: r.choice((1, 2, -1)) if r.random() < 0.06 else 0       # noqa: E731
            a.ways[slot] = Way(b.idx, keys, fails=fails(), boards=boards)
            b.ways[(slot + 2) % 4] = Way(a.idx, fails=fails())

        put((6, 6), ROOM_DEFAULT)
        for _ in range(r.randint(4, 16)):
            old = r.choice([m for m in self.rooms.values() if free(m.cell)])
            slot, cell = r.choice(free(old.cell))
            new = put(cell, ROOM_DEFAULT)
            join(old, slot, new)
            for i, (dx, dy) in enumerate(DOOR_DIRS):         # some rings
                other = at.get((cell[0] + dx, cell[1] + dy))
                if other not in (None, old.idx) and r.random() < 0.3:
                    join(new, i, self.rooms[other])

        def leaf(type_, keys=0, far=False, boards=0, onto=None) -> Room | None:
            spots = [(m, i, c) for m in ([onto] if onto else list(self.rooms.values()))
                     if (onto or m.type == ROOM_DEFAULT) for i, c in free(m.cell)]
            if not spots:
                return None
            if far:
                dist = self._dist(0)
                most = max(dist[m.idx] for m, _, _ in spots)
                spots = [s for s in spots if dist[s[0].idx] == most]
            m, slot, cell = r.choice(spots)
            new = put(cell, type_)
            join(m, slot, new, keys, boards)
            return new

        boss = leaf(ROOM_BOSS, far=True)
        self.boss = boss.idx                                # the one with the way down
        first = boss
        if self.labyrinth:
            second = leaf(ROOM_BOSS, onto=boss) or leaf(ROOM_BOSS)
            if second is not None:
                self.boss = second.idx
        deep = self.stage > 6
        locked = int(self.stage > 1)
        if not deep:
            for _ in range(1 + self.labyrinth):
                leaf(ROOM_TREASURE, locked)
            if r.random() < 0.8:
                leaf(ROOM_SHOP, locked)
        for kind in SPECIALS:
            if r.random() < 0.3:
                leaf(kind, LOCKS.get(kind, 0), boards=2 * (kind == ROOM_BEDROOM))
        for kind in (ROOM_SECRET, ROOM_SUPERSECRET):
            self._secret(kind, at)
        for kind, chance in ((ROOM_DEVIL, 0.5), (ROOM_ERROR, 1.0)):
            deal = kind == ROOM_DEVIL
            if r.random() < chance:
                room = Room(OFF_MAP + deal, r.choice((ROOM_DEVIL, ROOM_ANGEL)) if deal else kind,
                            None, clear=True)
                self.rooms[room.idx] = room
                spare = [i for i in range(4) if i not in first.ways]
                if not deal:
                    room.cells[7, 4] = TRAPDOOR
                elif spare:
                    first.ways[spare[0]] = Way(room.idx)
                    room.ways[(spare[0] + 2) % 4] = Way(first.idx)
        for room in self.rooms.values():
            if room.idx:
                self._furnish(room)

    def _secret(self, kind: int, at: dict) -> None:
        cells = Counter((c[0] + dx, c[1] + dy) for c, i in at.items()
                        if self.rooms[i].type != ROOM_BOSS for dx, dy in DOOR_DIRS)
        cells = [(c, n) for c, n in sorted(cells.items()) if c not in at
                 and 0 <= c[0] < LEVEL_W and 0 <= c[1] < LEVEL_W
                 and (n >= 2 if kind == ROOM_SECRET else n == 1)]
        if not cells:
            return
        cell = max(cells, key=lambda c: (c[1], self.rng.random()))[0]
        room = Room(len(self.rooms), kind, cell)
        self.rooms[room.idx] = room
        for i, (dx, dy) in enumerate(DOOR_DIRS):
            other = at.get((cell[0] + dx, cell[1] + dy))
            if other is not None and self.rooms[other].type != ROOM_BOSS:
                room.ways[i] = Way(other, shut=True)
                self.rooms[other].ways[(i + 2) % 4] = Way(room.idx, shut=True)
        at[cell] = room.idx

    def _furnish(self, room: Room) -> None:
        r = self.rng

        def drop(var, sub, tile=None, price=0) -> None:
            x, y = tile_center(*(tile or (r.randint(2, 12), r.randint(2, 6))))
            room.pickups.append({"x": x, "y": y, "var": var, "sub": sub, "price": price, "wait": 0,
                                 "never": r.random() < 0.15})

        if room.type in (ROOM_DEVIL, ROOM_ERROR):
            return
        if room.type == ROOM_SHOP:
            for n, (var, sub, price) in enumerate(r.sample(
                    [(10, 1, 3), (10, 3, 5), (30, 1, 5), (40, 1, 5), (100, 1, 15), (100, 4, 15)],
                    3)):
                drop(var, sub, (4 + 3 * n, 4), price)
            return
        if room.type == ROOM_SACRIFICE:
            room.cells[7, 4] = SPIKES
            return
        if r.random() < 0.35:
            drop(10, r.choice((1, 1, 2, 5, 3)))
        if r.random() < 0.3:
            drop(*r.choice(((20, 1), (30, 1), (40, 1), (20, 2), (300, 38))))
        if r.random() < (0.9 if room.type == ROOM_CURSE else 0.12):
            drop(r.choice((360, 60, 360, 51)), 1)
        if r.random() < 0.12:
            room.cells[r.choice((3, 11)), r.choice((2, 6))] = TINTED
        if r.random() < 0.12:                                # a heart or bomb behind rocks
            room.cells |= {(1, 2): ROCK, (2, 2): ROCK, (2, 1): ROCK}
            drop(*r.choice(((10, 1), (10, 5), (40, 1), (100, 1))), tile=(1, 1))
        if room.type == ROOM_ARCADE or r.random() < 0.05:
            x, y = tile_center(10, 4)
            room.slots.append({"x": x, "y": y, "var": r.choice((4, 3, 2, 1)), "coll": 1,
                               "size": 13})

    def _dist(self, start: int, ok=lambda way: not way.shut) -> dict[int, int]:
        dist, queue = {start: 0}, deque([start])
        while queue:
            u = queue.popleft()
            for way in self.rooms[u].ways.values():
                if way.to not in dist and ok(way):
                    dist[way.to] = dist[u] + 1
                    queue.append(way.to)
        return dist

    def way_down(self) -> bool:
        """Could he get to the way down from here, with the keys he has and no bomb?"""
        if self.rooms[self.here].type == ROOM_ERROR:
            return True
        return self.boss in self._dist(self.here, lambda w: (
            not w.shut and not w.boards and w.keys <= self.p["keys"] and w.fails >= 0))

    # ------------------------------------------------------------------ playing it

    def _hurt(self, n: int) -> None:
        soul = min(self.p["soul"], n)
        self.p["soul"] -= soul
        self.p["hearts"] = max(self.p["hearts"] - (n - soul), 1)

    def _enter(self, idx: int, slot: int | None) -> None:
        """`slot`: the door he leaves by; None: not through a door."""
        room, old = self.rooms[idx], self.rooms.get(self.here)
        if ROOM_CURSE in (room.type, old.type if old else 0) and slot is not None:
            self._hurt(1 if self.stage < 7 else 2)
        self.last, self.here = self.here, idx
        x, y = DOOR_TILE[(slot + 2) % 4] if slot is not None else (7, 5)
        if slot is not None:
            dx, dy = DOOR_DIRS[slot]
            x, y = x + dx, y + dy
        self.p["x"], self.p["y"] = tile_center(x, y)
        if not room.clear:
            self._hurt(self.rng.choice((0, 0, 0, 1, 1, 2, 4 if room.type == ROOM_BOSS else 1)))
        room.visited = room.clear = True
        if idx == self.boss:
            room.cells[7, 2] = TRAPDOOR
        room.grid = None
        self.stood = 0
        self.entered += 1
        self.seen[self._state()] += 1

    def _state(self) -> tuple:
        """Everything on the floor that could make him choose differently, and where he is."""
        p = self.p
        return (self.here, *(p[k] for k in ("hearts", "soul", "bombs", "keys", "coins", "card")),
                sum(m.visited for m in self.rooms.values()),
                sum(len(m.pickups) + len(m.cells) + len(m.slots) for m in self.rooms.values()),
                sum(w.shut + w.keys + w.boards + abs(w.fails) for m in self.rooms.values()
                    for w in m.ways.values()))

    def _obs(self) -> dict:
        room, doors = self.rooms[self.here], []
        for slot, w in sorted(room.ways.items()):
            to, (c, r) = self.rooms[w.to], DOOR_TILE[slot]
            # Out of a deal room the game calls the boss room an ordinary one.
            kind = ROOM_DEFAULT if room.type in (ROOM_DEVIL, ROOM_ANGEL) else to.type
            doors.append({"slot": slot, "idx": r * 15 + c, "locked": bool(w.keys or w.boards),
                          "open": not (w.shut or w.keys or w.boards), "target_type": kind,
                          "target_list": to.idx, "target_clear": to.clear,
                          "target_visited": int(to.visited),
                          "target_idx": -1 if to.cell is None else to.cell[1] * LEVEL_W
                          + to.cell[0]})
        cell = -1 if room.cell is None else room.cell[1] * LEVEL_W + room.cell[0]
        r = {"clear": room.clear, "stage": self.stage, "list_idx": room.idx, "idx": cell,
             "grid_idx": cell, "doors": doors, "type": room.type, "curses": 0,
             "grid": None}
        if room.grid is None:
            room.grid = r["grid"] = grid_1x1(room.cells, doors)
        return raw_obs(player=dict(self.p), room=r, frame=2 * self.step,
                       pickups=[dict(p) for p in room.pickups], slots=list(room.slots))

    def _goal(self) -> Goal:
        self.world.update(self._obs())
        if self.late and self.ticks == 1:
            self.strategy.goal(self.world, self.step)
            self.strategy.floor_start = -10 * EXPLORE_BUDGET
        return self.strategy.goal(self.world, self.step)

    def _spend(self, steps: int, errands: int) -> None:
        """Let time pass. `errands`: the planner's errand clock before this goal."""
        self.step += steps
        if self.strategy.errand_steps > errands:
            self.strategy.errand_steps += steps - 1

    def tick(self) -> None:
        self.ticks += 1
        room, before = self.rooms[self.here], self.strategy.errand_steps
        goal = self._goal()
        if self._collect(room, goal):
            return self._spend(WALK, before)
        if self.rng.random() < self.teleport:                # a card, a pill, Cursed Eye
            self._enter(self.rng.choice(sorted(self.rooms)), None)
            self.log.append(f"teleport to {self.here}")
            return self._spend(WALK, before)
        self.log.append(f"{room.idx} ({room.type}): {goal.kind} {goal.why} "
                        + (f"{goal.slot} for {goal.target_room}" if goal.kind == "door"
                           else f"{goal.tile}"))
        steps = getattr(self, "_do_" + goal.kind)(room, goal)
        if goal.kind == "idle" or steps == PUSH:             # (_enter sets it back to 0)
            self.stood += 1
        self._spend(steps, before)

    def _report(self, event: str, goal: Goal) -> None:
        self.strategy.report(event, self.world, goal)

    def _collect(self, room: Room, goal: Goal) -> bool:
        w, p = self.world, self.p
        for raw, pk in zip(room.pickups, w.pickups, strict=True):
            tile = w.grid.tile_of(pk.x, pk.y)
            if raw["never"] or tile == (1, 1) and (2, 2) in room.cells or tile in room.cells:
                continue
            if pk.price:
                if self.strategy.shopping is None or pk not in self._buys(goal):
                    continue
                p["coins"] -= max(pk.price, 0)
            elif not self.policy.wants(pk, p, goal.hearts):
                continue
            room.pickups.remove(raw)
            if pk.var == 10 and pk.sub in RED_VALUE:
                p["hearts"] = min(p["max_hearts"], p["hearts"] + RED_VALUE[pk.sub])
            elif pk.var == 10:
                p["soul"] += 2
            elif pk.var in (20, 30, 40):
                p[{20: "coins", 30: "keys", 40: "bombs"}[pk.var]] += 5 if pk.sub == 2 else 1
            elif pk.var == 300:
                p["card"] = pk.sub
            self.log.append(f"{room.idx} ({room.type}): takes {pk.var}.{pk.sub}")
            return True
        return False

    def _buys(self, goal: Goal) -> list:
        shop = self.strategy.shopping
        found = shop.offers(self.world.pickups, self.p)
        buys, _ = best_buys(shop.purse(self.world, goal.hearts), [f for _, f in found], shop.conf)
        return [found[b][0] for b in buys
                if found[b][0].price <= self.p["coins"]]

    # ---- one per kind of goal: the steps it takes

    def _do_idle(self, room: Room, goal: Goal) -> int:
        return IDLE

    def _do_trapdoor(self, room: Room, goal: Goal) -> int:
        self.down = True
        return WALK

    def _do_door(self, room: Room, goal: Goal) -> int:
        w = room.ways.get(goal.slot)
        if w is not None and goal.breach and w.fails < 0 and self.p["bombs"] > 0:
            self.p["bombs"] -= 1
            w.fails = 0 if self.rng.random() < 0.6 else -1
        if w is None or w.shut or w.boards or w.keys > self.p["keys"] or w.fails:
            if w is not None and w.fails > 0:
                w.fails -= 1
            self._report("door_failed", goal)
            return PUSH
        self.p["keys"] -= w.keys
        w.keys = 0
        self._enter(w.to, goal.slot)
        room = self.rooms[self.here]
        rocks = [t for t, c in room.cells.items() if c == TINTED]
        if rocks and self.p["card"] and self.rng.random() < 0.7:     # Hagalaz
            self.p["card"] = 0
            for t in rocks:
                del room.cells[t]
            room.grid = None
        return WALK

    def _do_bomb(self, room: Room, goal: Goal) -> int:
        if self.p["bombs"] <= 0 or self.rng.random() < 0.1:
            self._report("bomb_failed", goal)
            return PUSH
        self.p["bombs"] -= 1
        if goal.why == "secret":
            for w in room.ways.values():
                if w.shut and self.rooms[w.to].cell == goal.aim:
                    w.shut = False
                    other = self.rooms[w.to]
                    for back in other.ways.values():
                        back.shut &= back.to != room.idx
        elif goal.why in ("wall", "bedroom"):
            for slot, w in room.ways.items():
                if DOOR_TILE[slot] == goal.aim:
                    w.shut, w.boards = False, max(0, w.boards - 1)
        elif goal.why == "wreck":
            room.slots.clear()
        elif goal.why == "stone":
            room.pickups = [p for p in room.pickups if p["var"] != 51]
        else:
            room.cells.pop(goal.aim, None)
        room.grid = None
        self._report("bombed", goal)
        return JOB

    def _do_reach(self, room: Room, goal: Goal) -> int:
        if self.p["bombs"] <= 0 or self.rng.random() < 0.2:
            self._report("reach_failed", goal)
            return PUSH
        self.p["bombs"] -= 1
        room.cells = {t: c for t, c in room.cells.items() if c != ROCK}
        room.grid = None
        self._report("reach_done", goal)
        return JOB

    def _do_open(self, room: Room, goal: Goal) -> int:
        chest = next((p for p in room.pickups if p["var"] == goal.var and p["sub"]
                      and self.world.grid.tile_of(p["x"], p["y"]) == goal.tile), None)
        if chest is None or self.rng.random() < 0.1:
            self._report("open_failed", goal)
            return PUSH
        chest["sub"] = 0
        self.p["keys"] -= goal.var == 60
        self._report("open_done", goal)
        deal = self.rooms.get(OFF_MAP + 1)
        if goal.var == 360 and deal is not None and self.rng.random() < 0.4:
            slot = next(iter(deal.ways), 0)                  # its door leads back to this room
            deal.ways = {slot: Way(room.idx)}
            self._enter(deal.idx, None)
        return JOB

    def _do_play(self, room: Room, goal: Goal) -> int:
        if self.rng.random() < 0.2:
            self._report("play_failed", goal)
            return PUSH
        self.p[goal.pay] -= goal.spend
        self._report("play_done", goal)
        return JOB

    def _do_tap(self, room: Room, goal: Goal) -> int:
        self._hurt(2)
        self._report("tap_done", goal)
        return JOB


def walk(floor: Floor) -> str:
    """Play the floor: "" if he got down or there was no way, else what went wrong."""
    while not floor.down:
        floor.tick()
        if floor.stood >= STILL:
            return "stuck" if floor.way_down() else ""
        if max(floor.seen.values()) >= REPEATS:
            return "loop" if floor.way_down() else ""
        if floor.entered > MAX_ROOMS:
            return "long"
    return ""


def main() -> None:
    first, last = int(sys.argv[1]), int(sys.argv[2])
    ends: Counter = Counter()
    for seed in range(first, last):
        for abilities, late in ((True, False), (True, True), (False, False), (False, True)):
            floor = Floor(seed, abilities, late)
            bad = walk(floor)
            ends[bad or ("down" if floor.down else "no way")] += 1
            if bad:
                print(bad, floor.name, *floor.log[-8:], sep="\n    ")
    print(dict(ends))


if __name__ == "__main__":
    main()
