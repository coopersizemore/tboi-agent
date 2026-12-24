"""Dodging while walking (agent/dodge.py): situations from the 100-run endless eval."""

from __future__ import annotations

import math

import pytest

from agent import dodge
from agent.physics import VEL_TO_DISP, predict
from agent.room_controller import DODGE_LIMIT, Goal, ItemPolicy, RoomController
from agent.world import Pickup, World
from bridge import schema as S
from tests.fixtures import (
    COLL_NONE,
    COLL_SOLID,
    GRID_ROCK,
    GRID_SPIKES,
    grid_1x1,
    npc,
    projectile,
    raw_obs,
    tile_center,
)

EAST_DOOR = {"slot": 2, "idx": 4 * 15 + 14, "open": True, "locked": False, "target_type": 1,
             "target_idx": 60, "target_list": 60}
EAST = S.MOVE.index("E")


def bomb(col, row, age=0, **over):
    x, y = tile_center(0, 0)
    return {"x": x + 40 * col, "y": y + 40 * row, "vx": 0.0, "vy": 0.0, "size": 13, "var": 3,
            "age": age, "radius_mult": 1.0, **over}


class Walk:
    """RoomController walking in a cleared room, moved by the fitted physics."""

    def __init__(self, col, row, cells=None, goal=None, **raw):
        self.x, self.y = tile_center(0, 0)
        self.x, self.y = self.x + 40 * col, self.y + 40 * row
        self.vx = self.vy = 0.0
        self.room = {"clear": True, "list_idx": 5, "doors": [EAST_DOOR],
                     "grid": grid_1x1(cells, [EAST_DOOR])}
        # An open door can be walked into (GridCollisionClass 0 as logged).
        colls = self.room["grid"]["colls"].split(",")
        colls[EAST_DOOR["idx"]] = str(COLL_NONE)
        self.room["grid"]["colls"] = ",".join(colls)
        self.raw, self.goal = raw, goal or Goal("door", slot=2)
        self.world, self.rc, self.t = World(), RoomController(ItemPolicy.load()), 0
        self.outs = []

    def step(self, **raw):
        obs = raw_obs(frame=100 + 2 * self.t, room=self.room,
                      player={"x": self.x, "y": self.y, "vx": self.vx, "vy": self.vy},
                      **{**self.raw, **raw})
        self.world.update(obs)
        out = self.rc.act(self.world, self.goal, self.t)
        for _ in range(2):
            x, y = predict(self.x, self.y, self.vx, self.vy, out.move, 1.0, 1)[0]
            k = 6
            jammed = any(math.dist((x, y), (b["x"], b["y"])) < min(23, self.dist(b))
                         for b in obs["bombs"])
            if jammed or not all(self.world.grid.walkable(*self.world.grid.tile_of(x + i, y + j))
                       for i in (-k, k) for j in (-k, k)):
                x, y = self.x, self.y
            self.vx, self.vy = (x - self.x) / VEL_TO_DISP, (y - self.y) / VEL_TO_DISP
            self.x, self.y = x, y
        self.t += 1
        self.outs.append(out)
        return out

    def left(self):
        return self.world.grid.tile_of(self.x, self.y) == (14, 4)

    def dist(self, thing):
        return math.hypot(thing["x"] - self.x, thing["y"] - self.y)


def test_waits_for_or_dodges_a_shot_crossing_the_way():
    """Stone shooters fire across the walk to the door (9 hits, 4 of them in one room)."""
    w = Walk(5, 4)
    shots = []
    for t in range(60):
        if t % 8 == 0:
            shots.append(projectile(8, 1, 0.0, 7.49, size=5))
        w.step(projectiles=shots)
        for q in shots:
            q["y"] += 2 * q["vy"]
            assert w.dist(q) > 15, f"hit at step {t}"
        if w.left():
            break
    assert w.left()


def test_bomb_in_the_doorway_is_waited_out():
    """He pushed at a troll bomb jammed in the doorway until it went off (runs 28, 100, 194)."""
    w = Walk(9, 4)
    b = bomb(13, 4, age=10)
    boom = None
    for t in range(120):
        w.step(bombs=[b] if boom is None else [])
        b["age"] += 2
        if boom is None and b["age"] >= 58:
            boom = t
            assert w.dist(b) > S.BOMB_BLAST_RADIUS + 10
        if w.left():
            break
    assert w.left()
    assert not any(o.event == "door_failed" for o in w.outs)


def test_runs_out_of_a_blast():
    """With no safe move left he stood still: every direction is safe in the end."""
    w = Walk(7, 4, goal=Goal())
    b = bomb(6.4, 5.8, age=60)
    d0 = w.dist(b)
    for _ in range(8):
        w.step(bombs=[b])
        b["age"] += 2
    assert w.dist(b) > max(d0, S.BOMB_BLAST_RADIUS + 10)


def test_fresh_bomb_may_be_walked_past():
    """A bomb takes at least 49 updates to go off: enough to get by."""
    w = Walk(9, 4)
    b = bomb(10, 6, age=0)
    for _ in range(17):
        w.step(bombs=[b])
        b["age"] += 2
        if w.left():
            break
    assert w.left()


def test_wall_hugger_is_predicted_around_the_corner():
    cells = {(6, 4): (GRID_ROCK, 1, COLL_SOLID)}
    world = World()
    world.update(raw_obs(room={"clear": True, "grid": grid_1x1(cells)}))
    # Along the top of a lone rock, going east: it turns down its far side.
    x, y = tile_center(6, 3)
    tracks = dodge._crawl(world, x, y, 7.5, 0.0)
    assert len(tracks) == len(dodge.HUGGER_SPEEDS)
    end = tracks[0][20]                                      # 157 units on: 3.9 tiles
    assert world.grid.tile_of(*end) in ((7, 5), (6, 5))


@pytest.mark.parametrize("row", [1, 2, 3, 4, 5, 6])
def test_not_caught_by_a_wall_hugger_on_the_way_out(row):
    """Seen in 17 hits: it comes along the wall while he crosses its track to the door."""
    w = Walk(9, 4)
    y = tile_center(13, 1)[1]
    h = npc(13, row, type=dodge.WALL_HUGGER, size=16, vuln=False, vy=7.5, age=100)
    for _ in range(80):                                      # down the east wall, over the door
        w.step(npcs=[h])
        h["y"] = h["y"] + 15 if h["y"] < tile_center(0, 7)[1] else y
        h["age"] += 2
        assert w.dist(h) > 26
        if w.left():
            break
    assert w.left()


def test_speed_of_an_entity_that_reports_none():
    """Eternal Flies are moved by position: `Velocity` reads 0 at 3.3 units per update."""
    d, world = dodge.Dodger(), World()
    for i in range(2):
        world.update(raw_obs(frame=100 + 2 * i,
                             npcs=[npc(9 - i * 0.165, 4, type=96, vuln=False, age=50 + 2 * i)]))
        v = d._velocities(world)
    assert v[0] == pytest.approx((-3.3, 0.0), abs=0.05)


@pytest.mark.parametrize("over", [
    {"type": 42, "vuln": False},                             # Stone Head: only its shots hurt
    {"type": 202, "vuln": False},                            # Constant Stone Shooter
    {"type": 963, "vuln": False},                            # a frozen enemy
    {"active": False},
    {"coll": 0},                                             # burrowed
    {"eflags": dodge.FRIENDLY},
])
def test_harmless_things_are_ignored(over):
    world = World()
    world.update(raw_obs(room={"clear": True}, npcs=[npc(8, 4, **over)]))
    assert dodge.Dodger().steer(world, EAST) == EAST


@pytest.mark.parametrize("rock", [True, False])
def test_shots_stop_at_rocks(rock):
    cells = {(8, 4): (GRID_ROCK, 1, COLL_SOLID)} if rock else {}
    world = World()
    world.update(raw_obs(room={"clear": True, "grid": grid_1x1(cells)}, player={"vx": 0.0},
                         projectiles=[projectile(8.6, 4, -10.0, 0.0, size=5)]))
    assert (dodge.Dodger().steer(world, 0) == 0) == rock


def test_never_dodges_onto_spikes():
    cells = {(c, r): (GRID_SPIKES, 0, COLL_NONE) for c in range(1, 14) for r in (3,)}
    world = World()
    world.update(raw_obs(room={"clear": True, "grid": grid_1x1(cells)}, player={"vx": 0.0},
                         projectiles=[projectile(8.2, 4, -9.0, 0.0, size=5)]))
    move = dodge.Dodger().steer(world, 0)
    assert S.MOVE[move] in ("S", "SW", "SE")


def on_spikes(w):
    c, r = w.world.grid.tile_of(w.x, w.y)
    return bool(w.world.grid.spikes[r, c])


def spikes(*tiles):
    return {t: (GRID_SPIKES, 0, COLL_NONE) for t in tiles}


def chest(col, row, sub):
    x, y = tile_center(0, 0)
    return {"x": x + 40 * col, "y": y + 40 * row, "var": 50, "sub": sub, "price": 0}


def test_not_pushed_onto_spikes_beside_a_chest():
    """Game 2, 12-24, stage 6: the opened chest left another at the edge of the spikes. Pushed
    a little to the left, he walked straight down at it and over the edge (C13)."""
    w = Walk(7.575, 2.84, spikes((5, 1), (9, 1), (6, 2), (8, 2), (7, 3)))
    w.vx, w.vy = -0.81, 1.54
    for _ in range(120):
        w.step(pickups=[chest(8.5, 2.375, 0), chest(7.525, 3.175, 1)])
        assert not on_spikes(w)
        if w.left():
            break
    assert w.left()                       # and a chest he can't reach doesn't hold him


def test_does_not_slide_round_a_corner_onto_spikes():
    """v25 endless, stage 3: he turned down beside the spikes with too much speed left."""
    w = Walk(10.9, 4.5, spikes((10, 5)), Goal("tile", tile=(9, 7)))
    w.vx, w.vy = -4.18, 0.05
    for _ in range(60):
        w.step()
        assert not on_spikes(w)
    assert w.world.grid.tile_of(w.x, w.y) == (9, 7)


def test_still_crosses_spikes_that_are_the_only_way():
    w = Walk(3, 4, spikes(*((7, r) for r in range(1, 8))))
    crossed = False
    for _ in range(80):
        w.step()
        crossed |= on_spikes(w)
        if w.left():
            break
    assert w.left() and crossed


def test_never_dodges_out_of_another_door():
    """A curse room's door costs health, and a boss room is no place to flee to."""
    top = {**EAST_DOOR, "slot": 1, "idx": 7}
    g = grid_1x1(doors=[top])
    g["colls"] = ",".join("0" if i == 7 else v for i, v in enumerate(g["colls"].split(",")))
    x, y = tile_center(7, 1)
    world = World()
    world.update(raw_obs(room={"clear": True, "grid": g, "doors": [top]},
                         player={"x": x, "y": y, "vx": 0.0}))
    for door, leaves in ((None, False), (7, True)):
        paths, left = dodge._paths(world, door)
        assert left.any() == leaves
        assert (paths[..., 1].min() < 160) == leaves


def tnt(*tiles):
    return {t: (12, 0, 2) for t in tiles}


def test_a_bomb_sets_off_the_barrels_beside_it():
    """v25 endless, stage 3: well away from a troll bomb, he stood beside a ring of barrels."""
    ring = tnt((6, 3), (8, 3), (5, 4), (9, 4), (6, 5), (8, 5))
    x, y = tile_center(5, 3)
    for cells, moves in ((ring, True), ({}, False)):
        world = World()
        world.update(raw_obs(room={"clear": True, "grid": grid_1x1(cells)}, bombs=[bomb(7, 4, 44)],
                             player={"x": x - 10, "y": y, "vx": 0.0}))
        assert (dodge.Dodger().steer(world, 0) != 0) == moves


def test_no_wild_shots_beside_tnt():
    """v25 endless, stage 1, twice: the random walk out of a tight spot blew up a barrel."""
    for cells, shots in ((tnt((8, 5)), False), ({}, True)):
        world, rc = World(), RoomController(ItemPolicy.load())
        world.update(raw_obs(room={"clear": True, "list_idx": 5, "grid": grid_1x1(cells)},
                             player={"vx": 0.0}))
        rc.act(world, Goal(), 0)
        rc.state.wander_until = 60
        outs = [rc.act(world, Goal(), t) for t in range(1, 60)]
        assert all(o.mode == "stuck" for o in outs)
        assert any(o.shoot for o in outs) == shots


def test_dodges_while_shooting_a_way_to_a_plate():
    """`blocked` in a room that isn't clear: he stood still in front of what was coming."""
    cells = {(c, r): (GRID_ROCK, 1, COLL_SOLID) for c in range(9, 12) for r in (3, 5)}
    cells |= {(11, 4): (20, 0, COLL_NONE), (9, 4): (14, 0, 2)}
    x, y = tile_center(8, 4)
    world, rc = World(), RoomController(ItemPolicy.load())
    world.update(raw_obs(room={"clear": False, "list_idx": 5, "grid": grid_1x1(cells)},
                         projectiles=[projectile(8, 5.2, 0.0, -9.0, size=5)],
                         player={"x": x, "y": y, "vx": 0.0}))
    out = rc.act(world, Goal(), 0)
    assert out.mode == "blocked" and out.wanted is not None


def test_a_standoff_ends():
    """Something parked in a corridor can't hold him for ever: after DODGE_LIMIT he walks on."""
    cells = {(c, r): (GRID_ROCK, 1, COLL_SOLID) for c in range(9, 14) for r in (1, 2, 3, 5, 6, 7)}
    w = Walk(7, 4, cells)
    fly = npc(11, 4, type=96, vuln=False, age=50)
    for _ in range(DODGE_LIMIT + 120):
        w.step(npcs=[fly])
        fly["age"] += 2
        if w.left():
            break
    assert w.left()
    assert not any(o.event == "door_failed" for o in w.outs)


def test_only_where_the_fighter_is_off():
    """In a fight the low level owns the moves; walking to a plate is steered too."""
    shot = projectile(8.2, 4, -9.0, 0.0, size=5)
    plate = {(11, 4): (20, 0, COLL_NONE)}
    for clear, cells, npcs, steered in (
            (True, None, [], True), (False, plate, [], True), (False, None, [npc(10, 2)], False)):
        world, rc = World(), RoomController(ItemPolicy.load())
        world.update(raw_obs(room={"clear": clear, "list_idx": 5, "grid": grid_1x1(cells)},
                             projectiles=[shot], npcs=npcs, player={"vx": 0.0}))
        assert (rc.act(world, Goal(), 0).wanted is not None) == steered


def test_sticky_nickels_are_left():
    policy = ItemPolicy.load()
    assert not policy.wants(Pickup(0, 0, 20, 6, 0), {})
    assert policy.wants(Pickup(0, 0, 20, 2, 0), {})

