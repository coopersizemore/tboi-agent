"""Room controller: the mid tier (SPEC §9).

Given the high level's goal for this room (a door, the trapdoor, a tile, or
nothing), it picks a mode each decision step:

    COMBAT   targets present            -> baseline combat bot (tier "low")
    WAIT     room not clear, nothing to shoot yet (spawning, burrowed)
    PUZZLE   room not clear, nothing to shoot, an unpressed pressure plate
    CLEANUP  room clear, wanted pickups on the floor
    NAVIGATE walk to the goal (door: reach the tile inside it, then push through)
    BLOCKED  poop / TNT / fireplace on the path: stand and shoot it
    STUCK    no progress for a while: random moves for a short time

Everything except COMBAT and WAIT is tier "mid" for damage attribution.
"""

from __future__ import annotations

import math
import random
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from agent.astar import room_cost
from agent.baseline_combat import BaselineCombat
from agent.navigation import Navigator, direction_to_move, direction_to_shoot
from agent.world import (
    GRID_PRESSURE_PLATE,
    GRID_TRAPDOOR,
    PICKUP_COLLECTIBLE,
    PICKUP_HEART,
    PLATE_PRESSED,
    Pickup,
    World,
)
from bridge import schema as S

CONFIG = Path(__file__).parent / "config" / "items.toml"

WAIT_LIMIT = 450          # steps (30 s) waiting for something to shoot before moving on
CLEAR_FIGHT_LIMIT = 600   # steps spent fighting leftovers in an already clear room
CLEANUP_LIMIT = 450       # steps spent collecting pickups per room
PUSH_LIMIT = 40           # steps pushing into a door before calling it failed
WANDER_STEPS = 30         # length of a STUCK random walk
PICKUP_REACH = 24.0       # world units: close enough that the pickup was collected
CHEST_OPENED = 0          # ChestSubType
COLLECTIBLE_NULL = 0      # empty pedestal


# --------------------------------------------------------------------------- policy

@dataclass
class ItemPolicy:
    allowed_rooms: frozenset[int]
    take: frozenset[int]
    red_hearts: frozenset[int]
    skip_hearts: frozenset[int]
    blocklist: frozenset[int]

    @classmethod
    def load(cls, path: Path | str = CONFIG) -> ItemPolicy:
        with open(path, "rb") as f:
            c = tomllib.load(f)
        return cls(allowed_rooms=frozenset(c["rooms"]["allowed"]),
                   take=frozenset(c["pickups"]["take"]),
                   red_hearts=frozenset(c["pickups"]["red_hearts"]),
                   skip_hearts=frozenset(c["pickups"]["skip_hearts"]),
                   blocklist=frozenset(c["collectibles"]["blocklist"]))

    def wants(self, pk: Pickup, player: dict) -> bool:
        if pk.price != 0:                       # shop items and devil deals
            return False
        if pk.var == PICKUP_COLLECTIBLE:
            return pk.sub != COLLECTIBLE_NULL and pk.sub not in self.blocklist
        if pk.var == PICKUP_HEART:
            if pk.sub in self.red_hearts:
                return player.get("hearts", 0) < player.get("max_hearts", 0)
            return pk.sub not in self.skip_hearts
        if pk.var == 50 and pk.sub == CHEST_OPENED:
            return False
        return pk.var in self.take


# --------------------------------------------------------------------------- goals

@dataclass
class Goal:
    kind: str = "idle"                    # idle | door | trapdoor | tile
    slot: int = -1                        # door slot, for kind == "door"
    tile: tuple[int, int] | None = None   # for kind == "tile"
    target_room: int = -1                 # where the strategy is heading (for logs)


@dataclass
class RoomOutput:
    move: int
    shoot: int
    mode: str
    tier: str                    # "low" (combat) or "mid"
    event: str | None = None     # arrived | door_failed | no_path | stuck | wait_timeout | ...


@dataclass
class _RoomState:
    room_id: int
    entered: int
    wait_since: int | None = None
    wait_timed_out: bool = False
    clear_fight: int = 0
    cleanup: int = 0
    push_slot: int | None = None
    push_since: int = 0
    wander_until: int = -1
    wander_move: tuple[int, int] = (0, 0)
    ignored: set[tuple[int, int, int]] = field(default_factory=set)   # pickups (var, col, row)


class RoomController:
    def __init__(self, policy: ItemPolicy | None = None, seed: int = 0) -> None:
        self.policy = policy or ItemPolicy.load()
        self.combat = BaselineCombat()
        self.nav = Navigator()
        self.rng = random.Random(seed)
        self.counts: Counter = Counter()     # stuck, door_failed, wait_timeout, ...
        self.touched_items: set[int] = set()  # collectibles touched this run (active swaps)
        self.state = _RoomState(-1, 0)

    def reset_run(self) -> None:
        self.counts.clear()
        self.touched_items.clear()
        self.state = _RoomState(-1, 0)
        self.nav.reset()

    # ------------------------------------------------------------------ main

    def act(self, world: World, goal: Goal, step: int) -> RoomOutput:
        st = self.state
        if world.room_id != st.room_id:
            st = self.state = _RoomState(world.room_id, step)
            self.nav.reset()
            self.combat.reset()

        if step < st.wander_until:
            if (st.wander_until - step) % 6 == 0:
                st.wander_move = (self.rng.randrange(1, S.N_MOVE), self.rng.randrange(S.N_SHOOT))
            return RoomOutput(*st.wander_move, "stuck", "mid")

        out = self._fight_or_wait(world, step)
        if out is not None:
            return out
        cost = self._cost(world)
        out = self._puzzle(world, cost, step)
        if out is not None:
            return out
        out = self._cleanup(world, cost, step)
        if out is not None:
            return out
        return self._goal(world, cost, goal, step)

    # ------------------------------------------------------------------ modes

    def _fight_or_wait(self, world: World, step: int) -> RoomOutput | None:
        st = self.state
        if world.targets and (not world.room_clear or st.clear_fight < CLEAR_FIGHT_LIMIT):
            if world.room_clear:
                st.clear_fight += 1
            st.wait_since = None
            move, shoot = self.combat.act(world)
            return RoomOutput(move, shoot, "combat", "low")
        if world.room_clear or st.wait_timed_out:
            return None
        if self._unpressed_plates(world) and not any(e.active for e in world.enemies):
            return None                          # PUZZLE handles it
        if st.wait_since is None:
            st.wait_since = step
        if step - st.wait_since < WAIT_LIMIT:
            move, _ = self.combat.act(world)     # no targets: dodge, drift to the center
            return RoomOutput(move, 0, "wait", "low")
        st.wait_timed_out = True
        self.counts["wait_timeout"] += 1
        return RoomOutput(0, 0, "wait", "mid", "wait_timeout")

    def _puzzle(self, world: World, cost: np.ndarray, step: int) -> RoomOutput | None:
        if world.room_clear:
            return None
        plates = self._unpressed_plates(world)
        if not plates:
            return None
        p = world.player
        tile = min(plates, key=lambda t: math.dist(world.grid.center(*t), (p.x, p.y)))
        return self._navigate(world, cost, tile, step, "puzzle", arrive=8.0)

    def _cleanup(self, world: World, cost: np.ndarray, step: int) -> RoomOutput | None:
        st = self.state
        if not world.room_clear or st.cleanup >= CLEANUP_LIMIT:
            return None
        p, grid = world.player, world.grid
        wanted = []
        for pk in world.pickups:
            col, row = grid.tile_of(pk.x, pk.y)
            if (pk.var, col, row) in st.ignored or not self.policy.wants(pk, world.stats):
                continue
            if pk.var == PICKUP_COLLECTIBLE and pk.sub in self.touched_items:
                continue                         # would swap an active item back and forth
            wanted.append((p.dist(pk.x, pk.y), pk, (col, row)))
        if not wanted:
            return None
        st.cleanup += 1
        dist, pk, tile = min(wanted, key=lambda w: w[0])
        if dist < PICKUP_REACH and pk.var == PICKUP_COLLECTIBLE:
            if pk.wait > 0:
                # Fresh pedestal (boss items): it can't be taken for ~20 frames.
                # Stand on it until it can; don't write it off as touched yet.
                move = 0 if dist < 6 else direction_to_move(pk.x - p.x, pk.y - p.y)
                return RoomOutput(move, 0, "cleanup", "mid")
            self.touched_items.add(pk.sub)
            active = world.stats.get("active")
            if active:
                self.touched_items.add(int(active))
        if grid.tile_of(p.x, p.y) == tile or dist < S.TILE:
            return RoomOutput(direction_to_move(pk.x - p.x, pk.y - p.y), 0, "cleanup", "mid")
        out = self._navigate(world, cost, tile, step, "cleanup")
        if out.event in ("no_path", "stuck"):
            st.ignored.add((pk.var, *tile))
        return out

    def _goal(self, world: World, cost: np.ndarray, goal: Goal, step: int) -> RoomOutput:
        if goal.kind == "door":
            return self._door(world, cost, goal.slot, step)
        if goal.kind == "trapdoor":
            tiles = world.grid.tiles_of_type(GRID_TRAPDOOR)
            if not tiles:
                return RoomOutput(0, 0, "navigate", "mid", "no_trapdoor")
            p = world.player
            tile = min(tiles, key=lambda t: math.dist(world.grid.center(*t), (p.x, p.y)))
            return self._navigate(world, cost, tile, step, "navigate", arrive=6.0)
        if goal.kind == "tile" and goal.tile is not None:
            return self._navigate(world, cost, goal.tile, step, "navigate")
        return RoomOutput(0, 0, "idle", "mid")

    def _door(self, world: World, cost: np.ndarray, slot: int, step: int) -> RoomOutput:
        st = self.state
        door = next((d for d in world.doors if d.slot == slot), None)
        if door is None:
            return RoomOutput(0, 0, "navigate", "mid", "door_failed")
        grid, p = world.grid, world.player
        col, row = door.idx % grid.w, door.idx // grid.w
        dx, dy = door.direction
        door_xy = grid.center(col, row)
        if st.push_slot == slot:
            if step - st.push_since > PUSH_LIMIT:
                st.push_slot = None
                self.counts["door_failed"] += 1
                return RoomOutput(0, 0, "navigate", "mid", "door_failed")
            return RoomOutput(direction_to_move(door_xy[0] - p.x, door_xy[1] - p.y), 0,
                              "navigate", "mid")
        out = self._navigate(world, cost, (col - dx, row - dy), step, "navigate", arrive=14.0)
        if out.event == "arrived":
            st.push_slot, st.push_since = slot, step
            out = RoomOutput(direction_to_move(door_xy[0] - p.x, door_xy[1] - p.y), 0,
                             "navigate", "mid")
        elif out.event == "no_path":
            self.counts["door_failed"] += 1
            out.event = "door_failed"
        return out

    # ------------------------------------------------------------------ helpers

    def _navigate(self, world: World, cost: np.ndarray, tile: tuple[int, int], step: int,
                  mode: str, arrive: float = 12.0) -> RoomOutput:
        res = self.nav.to_tile(world, cost, tile, step, arrive=arrive)
        if res.status == "moving":
            return RoomOutput(res.move, 0, mode, "mid")
        if res.status == "arrived":
            return RoomOutput(0, 0, mode, "mid", "arrived")
        if res.status == "blocked":
            return self._shoot_blocker(world, res.blocker)
        if res.status == "stuck":
            self.counts["stuck"] += 1
            self.state.wander_until = step + WANDER_STEPS
            return RoomOutput(0, 0, "stuck", "mid", "stuck")
        self.counts["no_path"] += 1
        return RoomOutput(0, 0, mode, "mid", "no_path")

    @staticmethod
    def _shoot_blocker(world: World, tile: tuple[int, int]) -> RoomOutput:
        """Stand next to the obstacle, lined up on one axis, and shoot it."""
        p = world.player
        bx, by = world.grid.center(*tile)
        dx, dy = bx - p.x, by - p.y
        shoot = direction_to_shoot(dx, dy)
        if S.SHOOT[shoot] in ("E", "W"):
            move = direction_to_move(0, dy) if abs(dy) > 8 else 0
        else:
            move = direction_to_move(dx, 0) if abs(dx) > 8 else 0
        return RoomOutput(move, shoot, "blocked", "mid")

    @staticmethod
    def _unpressed_plates(world: World) -> list[tuple[int, int]]:
        g = world.grid
        return [(c, r) for c, r in g.tiles_of_type(GRID_PRESSURE_PLATE)
                if g.states[r, c] != PLATE_PRESSED]

    @staticmethod
    def _cost(world: World) -> np.ndarray:
        return room_cost(world)
