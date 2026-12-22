"""Scripted strategy v0 (SPEC §10, M2).

Explore reachable rooms of an allowed type (nearest first, by doors crossed)
until both the treasure room and the boss room have been found; then go to
the treasure room (if reachable), then the boss, then take the trapdoor.
Rooms crossed on the way are still cleared; detours are not taken. A cleared
boss room still without a trapdoor after TRAPDOOR_WAIT steps (Curse of the
Labyrinth: an XL floor has two boss rooms, and only the last opens the way down)
sends the bot to an uncleared boss room, else on exploring. Doors that fail are
blacklisted for the rest of the floor. Locked doors count only while the
player holds a key.
"""

from __future__ import annotations

from collections import deque

from agent.room_controller import Goal
from agent.world import GRID_TRAPDOOR, ROOM_BOSS, ROOM_TREASURE, World

EXPLORE_BUDGET = 9000   # decision steps (10 min) of exploring before heading to the boss
TRAPDOOR_WAIT = 150     # decision steps (10 s) in a cleared boss room before looking elsewhere


class ScriptedStrategy:
    def __init__(self, allowed_rooms: frozenset[int]) -> None:
        self.allowed = allowed_rooms
        self.reset()

    def reset(self) -> None:
        self.stage = -1
        self.floor_start = 0
        self.blacklist: set[tuple[int, int]] = set()   # (room list index, door slot)
        self.no_trapdoor: tuple[int, int] | None = None   # (room, first step) cleared, no trapdoor

    # ------------------------------------------------------------------ interface

    def goal(self, world: World, step: int) -> Goal:
        if world.stage != self.stage:
            self.stage, self.floor_start = world.stage, step
            self.blacklist.clear()
            self.no_trapdoor = None
        first_hop, dist = self._bfs(world)
        rooms = world.floor.rooms
        here = world.room_id

        unvisited = [r for r in first_hop if not rooms[r].visited
                     and rooms[r].type in self.allowed and rooms[r].type != ROOM_BOSS]
        found_boss = any(m.type == ROOM_BOSS for m in rooms.values())
        found_treasure = any(m.type == ROOM_TREASURE for m in rooms.values())
        if found_boss and found_treasure:
            # Everything worth having is known: treasure if we can get there, else boss.
            unvisited = [r for r in unvisited if rooms[r].type == ROOM_TREASURE]
        explore = step - self.floor_start < EXPLORE_BUDGET
        if explore and unvisited:
            target = min(unvisited, key=lambda r: (dist[r], r))
            return Goal("door", slot=first_hop[target], target_room=target)

        uncleared_boss = [r for r in first_hop if rooms[r].type == ROOM_BOSS and not rooms[r].clear]
        if world.room_type == ROOM_BOSS and world.room_clear:
            if world.grid.tiles_of_type(GRID_TRAPDOOR):
                return Goal("trapdoor", target_room=here)
            if self.no_trapdoor is None or self.no_trapdoor[0] != here:
                self.no_trapdoor = (here, step)
            if step - self.no_trapdoor[1] < TRAPDOOR_WAIT:
                return Goal("idle", target_room=here)  # trapdoor not open yet
            # No trapdoor here (a Labyrinth floor's first boss): another boss room, else explore.
            others = uncleared_boss or [r for r in first_hop if not rooms[r].visited
                                        and rooms[r].type in self.allowed]
            if others:
                target = min(others, key=lambda r: (dist[r], r))
                return Goal("door", slot=first_hop[target], target_room=target)
            return Goal("idle", target_room=here)
        boss = uncleared_boss or [r for r in first_hop if rooms[r].type == ROOM_BOSS]
        if boss:
            target = min(boss, key=lambda r: dist[r])
            return Goal("door", slot=first_hop[target], target_room=target)
        if unvisited:                                  # budget ran out, but no boss path
            target = min(unvisited, key=lambda r: (dist[r], r))
            return Goal("door", slot=first_hop[target], target_room=target)
        return Goal("idle", target_room=here)

    def report(self, event: str, world: World, goal: Goal) -> None:
        if event == "door_failed" and goal.kind == "door":
            self.blacklist.add((world.room_id, goal.slot))

    # ------------------------------------------------------------------ search

    def _bfs(self, world: World) -> tuple[dict[int, int], dict[int, int]]:
        """For every reachable room: the door slot to leave by from here, and its distance.

        Rooms are expanded only once visited (their doors are known); unvisited
        rooms are leaves.
        """
        rooms = world.floor.rooms
        keys = int(world.stats.get("keys", 0))
        start = world.room_id
        first_hop: dict[int, int] = {}
        dist = {start: 0}
        queue = deque([start])
        while queue:
            u = queue.popleft()
            mem = rooms.get(u)
            if mem is None or not mem.visited:
                continue
            for slot, (v, vtype) in sorted(mem.doors.items()):
                if v in dist or vtype not in self.allowed:
                    continue
                if (u, slot) in self.blacklist or (slot in mem.locked and keys == 0):
                    continue
                dist[v] = dist[u] + 1
                first_hop[v] = slot if u == start else first_hop[u]
                queue.append(v)
        return first_hop, dist
