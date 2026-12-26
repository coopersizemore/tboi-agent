"""Dodging while walking (agent/dodge.py): situations from the 100-run endless eval."""

from __future__ import annotations

import math
from collections import Counter

import pytest

from agent import dodge
from agent.physics import VEL_TO_DISP, predict
from agent.room_controller import (
    DODGE_LIMIT,
    Goal,
    ItemPolicy,
    RoomController,
    RoomOutput,
)
from agent.use_items import ItemUser
from agent.world import Pickup, World
from bridge import schema as S
from tests.fixtures import (
    COLL_NONE,
    COLL_SOLID,
    GRID_POOP,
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
        self.speed, self.player = 1.0, {}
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
                      player={"x": self.x, "y": self.y, "vx": self.vx, "vy": self.vy,
                              "speed": self.speed, **self.player},
                      **{**self.raw, **raw})
        self.world.update(obs)
        out = self.rc.act(self.world, self.goal, self.t)
        for _ in range(2):
            x, y = predict(self.x, self.y, self.vx, self.vy, out.move, self.speed, 1)[0]
            x, y = self.pushed_out(x, y)
            if any(math.dist((x, y), (b["x"], b["y"])) < min(23, self.dist(b))
                   for b in obs["bombs"]):
                x, y = self.x, self.y
            self.vx, self.vy = (x - self.x) / VEL_TO_DISP, (y - self.y) / VEL_TO_DISP
            self.x, self.y = x, y
        self.t += 1
        self.outs.append(out)
        return out

    def pushed_out(self, x, y, radius=10):
        """The nearest place a circle fits, as in the logs (docs/spikes.md, C27)."""
        g = self.world.grid
        for _ in range(2):
            c, r = g.tile_of(x, y)
            touching = []
            for tile in ((c + i, r + j) for i in (-1, 0, 1) for j in (-1, 0, 1)):
                if not g.walkable(*tile):
                    cx, cy = g.center(*tile)
                    edge = min(max(x, cx - 20), cx + 20), min(max(y, cy - 20), cy + 20)
                    touching.append((math.dist((x, y), edge), edge))
            d, edge = min(touching, default=(radius, None))
            if d >= radius - 1e-6:
                break
            if d == 0:                                       # deep inside: doesn't move
                return self.x, self.y
            x, y = (edge[0] + (x - edge[0]) * radius / d, edge[1] + (y - edge[1]) * radius / d)
        return x, y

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
    """A bomb takes at least 44 updates to go off: enough to get by."""
    w = Walk(9, 4)
    b = bomb(10, 6, age=0)
    for _ in range(17):
        w.step(bombs=[b])
        b["age"] += 2
        if w.left():
            break
    assert w.left()


def test_a_troll_bomb_may_go_off_at_45():
    """Stage 2, 12-24: the one in the doorway went off at age 45 or 46, before he backed off."""
    w = Walk(10, 4)
    b = bomb(13, 4, age=16)
    while b["age"] < 45:
        w.step(bombs=[b])
        b["age"] += 2
    assert w.dist(b) > S.BOMB_BLAST_RADIUS + 10


@pytest.mark.parametrize("fuse", (46, 52, 60))
def test_gets_away_from_a_bomb_that_chases_him(fuse):
    """Super troll bombs came straight at him at 4.5 units per update: 10 of the 14 hits by
    them were in cleared rooms (12-22 to 12-24)."""
    w = Walk(9, 4, goal=Goal("tile", tile=(7, 4)))
    b = bomb(5, 4, var=4)
    while b["age"] < fuse:
        w.step(bombs=[b])
        for _ in range(2):
            d = max(w.dist(b), 4.5)
            b["vx"], b["vy"] = 4.5 * (w.x - b["x"]) / d, 4.5 * (w.y - b["y"]) / d
            b["x"], b["y"] = b["x"] + b["vx"], b["y"] + b["vy"]
        b["age"] += 2
    assert w.dist(b) > S.BOMB_BLAST_RADIUS + 10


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


SPIKED = (25, 1, COLL_SOLID)


@pytest.mark.parametrize("kind", (SPIKED, (GRID_POOP, 0, COLL_SOLID)))
def test_does_not_slide_into_a_spiked_rock(kind):
    """v25 with strategy, 12-24: two half hearts in one secret room, walking to where he bombs
    from (C21). They hurt when his hitbox touches them, 30 units from the center;
    so does red poop (6 hits in the same night), which is logged like any other."""
    rocks = ((12, 1), (13, 2), (1, 2), (2, 1))
    for start, v, speed, goal in (((9.69, 3.31), (4.4, -4.4), 1.5, (11, 2)),
                                  ((3.6, 2.6), (-4.0, -2.0), 1.5, (2, 2)),
                                  ((10.54, 1.88), (5.6, -5.6), 1.94, (11, 2))):
        w = Walk(*start, dict.fromkeys(rocks, kind), Goal("tile", tile=goal))
        (w.vx, w.vy), w.speed = v, speed
        for _ in range(40):
            w.step()
            for c, r in rocks:
                x, y = w.world.grid.center(c, r)
                assert max(abs(x - w.x), abs(y - w.y)) > 30
        assert w.world.grid.tile_of(w.x, w.y) == goal


@pytest.mark.parametrize("sent, prickly", [
    (None, True),            # a mod before 0.4.2 (and every older log): any poop may be red
    ("", True),              # the kind of this one couldn't be read
    ("{tile}:1", True),      # red
    ("{tile}:0", False),     # normal
    ("{tile}:3", False),     # golden
])
def test_keeps_off_red_poop_only_when_the_mod_tells_them_apart(sent, prickly):
    cell = (8, 4)
    grid = grid_1x1({cell: (GRID_POOP, 0, COLL_SOLID)})
    if sent is not None:
        grid["poop"] = sent.format(tile=cell[1] * 15 + cell[0])
    w = World()
    w.update(raw_obs(room={"grid": grid}))
    assert bool(w.grid.prickly_tiles()[cell[1], cell[0]]) is prickly
    assert len(dodge._prickly(w, False)) == prickly
    assert w.grid.has(*cell, "shootable")          # still in the way either way


def test_does_not_brush_a_blood_donation_machine():
    """v26, 12-24, stage 1: 4 half hearts in one room, after a key and the coins beside it."""
    x, y = tile_center(0, 0)
    machine = {"x": x + 280, "y": y + 160, "vx": 0, "vy": 0, "size": 13, "var": 2, "coll": 4}
    for start, v, at in (((6.14, 3.18), (1.6, 1.8), (7, 5)),
                         ((5.4, 3.6), (4.0, 1.0), (6.88, 4.07))):
        w, gone = Walk(*start), False
        w.vx, w.vy = v
        coin = {"x": x + 40 * at[0], "y": y + 40 * at[1], "var": 20, "sub": 1, "price": 0}
        for _ in range(150):
            gone |= math.dist((coin["x"], coin["y"]), (w.x, w.y)) < 20
            w.step(slots=[machine], pickups=[] if gone else [coin])
            assert max(abs(w.x - machine["x"]), abs(w.y - machine["y"])) > 30
            if w.left():
                break
        assert w.left()                              # nor does a coin he can't get at hold him


def test_walks_between_spiked_rocks():
    gate = dict.fromkeys([(7, r) for r in range(1, 8) if r != 4], SPIKED)
    w = Walk(3, 6, gate)
    for _ in range(80):
        w.step()
        if w.left():
            break
    assert w.left()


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


FIRES_AT_A_BEND = [(3, 2), (11, 2), (3, 6), (11, 6)]
PIT = (7, 0, 1)


@pytest.mark.parametrize("var", (0, 2))
def test_a_fire_at_a_bend_is_shot_from_elsewhere_or_walked_around(var):
    """Stage 6, 12-24: no tile in line with the fire was far enough away on his side, so he
    swung back and forth for 990 steps over 4 crossings. No tear puts out a blue one (var 2):
    he never shoots at it."""
    cells = {(c, r): PIT for c in range(4, 11) for r in (2, 6)}
    cells |= {(c, r): PIT for c in (6, 7, 8) for r in (3, 5)}
    cells |= {(c, 4): PIT for c in (1, 2, 3, 4, 10, 11, 12, 13)}
    cells |= {(c, r): (GRID_ROCK, 1, COLL_SOLID) for c in (1, 13) for r in (1, 3, 5, 7)}
    fires = [npc(c, r, type=33, var=var, hp=5, coll=4) for c, r in FIRES_AT_A_BEND]
    w = Walk(7, 1, cells, Goal("tile", tile=(7, 7)), npcs=fires)
    hits = Counter()
    while w.t == 0 or w.world.grid.tile_of(w.x, w.y) != (7, 7):
        out = w.step()
        assert w.t < 200 and out.mode != "stuck"
        assert var == 0 or not out.shoot
        dx, dy = {0: (0, 0), 1: (0, -1), 2: (1, 0), 3: (0, 1), 4: (-1, 0)}[out.shoot]
        for f in list(fires):
            along = (f["x"] - w.x) * dx + (f["y"] - w.y) * dy
            assert w.dist(f) > 23
            if along > 0 and w.dist(f) < 260 and math.sqrt(w.dist(f) ** 2 - along ** 2) < 12:
                hits[f["x"], f["y"]] += 1
                if hits[f["x"], f["y"]] > 25:                 # five tears, one every 5 steps
                    fires.remove(f)


def test_foresees_the_next_shots_of_a_stone_shooter():
    """Four stone shooters in a row fire across the room every 28 updates: 5 half hearts in 5
    crossings of a cleared room (stage 3, 12-24). The shots are 20 units from him when they show."""
    cells = {(5, r): (GRID_ROCK, 1, COLL_SOLID) for r in (2, 3, 5, 6)}
    cells |= {(c, r): PIT for c in (7, 8) for r in range(2, 7)}
    for wait in range(60, 88, 4):                             # two volleys seen from the side
        w, shots = Walk(9, 1, cells, Goal("tile", tile=(9, 1))), []
        stones = [npc(5, r, type=202, sub=2, vuln=False, invinc=True, vx=0.0, vy=0.0,
                      anim="ShootRight") for r in (2, 3, 5, 6)]
        for t in range(0, 500, 2):
            if t == wait:
                w.goal = Goal("tile", tile=(6, 7))
            for s in stones:
                s["anim_frame"] = t % 28
            if t % 28 == 14:
                shots += [projectile(5.5, r, 7.5, 0.0, size=5) for r in (2, 3, 5, 6)]
            w.step(npcs=stones, projectiles=shots)
            for q in shots:
                q["x"] += 2 * q["vx"]
                assert w.dist(q) > 15, f"hit at {t}, {wait}"
            shots = [q for q in shots if q["x"] < 600]
            if w.world.grid.tile_of(w.x, w.y) == (6, 7):
                break
        assert t < 400


def _heads(t, rows, period=90):
    """Brimstone Heads on column 5 firing right, as logged: the beam at frame 28 of the
    animation, for 26 updates; its timeout runs from 13 to 0, then by 2 down to -18."""
    x0, y0 = tile_center(0, 0)
    at = t % period
    anim = {"anim": "ShootRight", "anim_frame": at} if at < 34 else {"anim": "Idle",
                                                                     "anim_frame": 0}
    heads = [npc(5, r, type=203, sub=2, vuln=False, invinc=True, vx=0.0, vy=0.0, **anim)
             for r in rows]
    age = at - 28
    beams = [{"x": x0 + 200, "y": y0 + 40 * r, "ex": x0 + 560, "ey": y0 + 40 * r, "size": 16.0,
              "angle": 0.0, "timeout": 13 - age if age <= 13 else -2 * (age - 13),
              "circle": False, "radius": 80.0, "var": 1} for r in rows] if 0 <= age < 26 else []
    return heads, beams


@pytest.mark.parametrize("wait", range(184, 274, 6))
def test_foresees_the_next_beam(wait):
    """Three full hearts in one room of stage 10, 12-24: they fire all at once, a tile or two
    from him. Two volleys are seen before he has to cross their lines."""
    rows = (2, 3, 5, 6)
    cells = {(5, r): (GRID_ROCK, 1, COLL_SOLID) for r in rows}
    w = Walk(9, 1, cells, Goal("tile", tile=(9, 1)))
    y0 = tile_center(0, 0)[1]
    for t in range(0, 700, 2):
        if t == wait:
            w.goal = Goal("tile", tile=(9, 7))
        heads, beams = _heads(t, rows)
        w.step(npcs=heads, lasers=beams)
        if _heads(t + 2, rows)[1]:
            assert min(abs(w.y - y0 - 40 * r) for r in rows) > 18, f"hit at {t}"
        if w.world.grid.tile_of(w.x, w.y) == (9, 7):
            break
    assert t < 650


@pytest.mark.parametrize("row,start", ((5.2, 2), (5.6, 0), (4.6, 6)))
def test_a_beam_outlasts_its_timeout(row, start):
    w = Walk(9, row, goal=Goal("tile", tile=(9, 1)))
    y = tile_center(0, 0)[1] + 120
    for age in range(start, 24, 2):
        w.step(lasers=_heads(28 + age, (3,))[1])
        assert abs(w.y - y) > 18


def test_aimed_shots_are_not_foreseen():
    """A Grimace shoots at him: another way every time."""
    d, world = dodge.Dodger(), World()
    for i, (vx, vy) in enumerate([(9.0, 4.4), (8.0, 6.0), (10.0, 0.1), (6.0, 8.0)]):
        for frame in (8, 10):
            shots = [projectile(5.5, 4, vx, vy, size=5)] if frame == 10 else []
            stone = npc(5, 4, type=42, vuln=False, anim="Shoot", anim_frame=frame, vx=0.0, vy=0.0)
            world.update(raw_obs(frame=100 + 84 * i + frame, room={"clear": True},
                                 npcs=[stone], projectiles=shots))
            d.watch(world)
    stone["anim_frame"] = 2
    world.update(raw_obs(frame=600, room={"clear": True}, npcs=[stone]))
    assert d._shots and not d._coming(world)


def test_nothing_is_bought_by_accident_in_a_fight():
    """A red chest's devil room, 12-24: in the fight he walked onto a deal nobody chose."""
    deal = {"x": tile_center(8, 4)[0], "y": tile_center(8, 4)[1], "var": 100, "sub": 83,
            "price": -1, "wait": 0}
    for price, touched in ((-1, False), (15, False), (0, True)):
        w = Walk(5, 4.2, pickups=[{**deal, "price": price}], npcs=[npc(12, 2, vx=0.0, vy=0.0)])
        w.room["clear"], w.rc = False, RoomController(combat=East(), use=ItemUser())
        nearest = math.inf
        for _ in range(60):
            assert w.step().mode == "combat"
            nearest = min(nearest, w.dist(deal))
        assert (nearest < 26) == touched
        assert w.x > deal["x"]                                # round it, not held up by it


class East:
    """A fighter that knows nothing of what things cost."""
    debug = {}

    def reset(self):
        pass

    def act(self, world):
        return EAST, 0


def machine_at(col, row, var=2):
    x, y = tile_center(0, 0)
    return {"x": x + 40 * col, "y": y + 40 * row, "vx": 0.0, "vy": 0.0, "size": 12.0, "var": var,
            "sub": 0, "coll": 4}


@pytest.mark.parametrize("use", (ItemUser, None))
@pytest.mark.parametrize("row", (4.0, 4.45, 3.6))
def test_keeps_off_machines_while_fighting(use, row):
    """20261223-044117 (twice) and 20261224-060939: the policy walked him into a blood
    donation machine in a fight."""
    machine = machine_at(8, 4)
    w = Walk(4, row, slots=[machine], npcs=[npc(12, 1, vx=0.0, vy=0.0)])
    w.room["clear"] = False
    w.rc = RoomController(combat=East(), use=use and use())
    for _ in range(60):
        assert w.step().mode == "combat"
        assert w.dist(machine) > 26                           # contact is at 22
    assert w.x > machine["x"] + 40                            # round it, not held up by it


def test_a_touch_is_better_than_a_hit():
    """In a passage with a shot coming from behind, the way on is past the machine."""
    rocks = {(c, r): (GRID_ROCK, 1, COLL_SOLID) for c in range(1, 14) for r in (3, 5)}
    machine, shot = machine_at(6.3, 4), projectile(4.1, 4, 4.0, 0.0, size=8)
    for shots, held in (([], True), ([shot], False)):
        world, rc = World(), RoomController(combat=East())
        world.update(raw_obs(room={"clear": False, "list_idx": 5, "grid": grid_1x1(rocks)},
                             slots=[machine], projectiles=shots, npcs=[npc(12, 1)],
                             player={"x": tile_center(5.5, 4)[0], "y": tile_center(5.5, 4)[1],
                                     "vx": 0.0, "vy": 0.0}))
        assert (rc.act(world, Goal(), 0).move != EAST) == held


TRAPDOOR, SPIKED = (17, 1, 0), (25, 1, COLL_SOLID)
PONY = {"x": 0.0, "y": 0.0, "var": 100, "sub": 130, "price": 0, "wait": 0, "options": 0}


def fighting_past(cells=None, pickups=(), clear=True, active=0, row=4.3, steps=60):
    """The fighter runs right along the row of what lies at (8, 4)."""
    at = tile_center(8, 4)
    w = Walk(4, row, cells or {}, npcs=[npc(12, 1, vx=0.0, vy=0.0)],
             pickups=[{**p, "x": at[0], "y": at[1]} for p in pickups])
    w.room["clear"] = clear
    w.player = {"active": active}
    w.rc = RoomController(combat=East())
    near = []
    for _ in range(steps):
        assert w.step().mode == "combat"
        near.append(math.dist((w.x, w.y), at))
    return min(near)


def test_leftovers_dont_drive_him_down_the_trapdoor():
    """12-24, 30QQ 6HWF: the boss was dead, two fires and a fly were not. The fighter walked
    into the hole, and the item on the pedestal was never looked at."""
    assert fighting_past({(8, 4): TRAPDOOR}) > 26
    assert fighting_past({(8, 4): TRAPDOOR}, clear=False) < 20     # Mother's: it is the way on


def test_no_active_is_swapped_in_a_fight():
    """The same run: his D6 and the book on the pedestal changed places 20 times."""
    assert fighting_past(pickups=[PONY], active=105) > 26
    assert fighting_past(pickups=[PONY]) < 20                      # nothing to lose: take it
    assert fighting_past(pickups=[{**PONY, "options": 1}]) > 26    # one of a choice
    assert fighting_past(pickups=[{**PONY, "sub": 1}], active=105) < 20        # not an active


@pytest.mark.parametrize("row", (4.0, 4.6, 3.4))
def test_keeps_off_spiked_rocks_while_fighting(row):
    """They look like any other rock to the policy."""
    at = tile_center(8, 4)
    w = Walk(4, row, {(8, 4): SPIKED}, npcs=[npc(12, 1, vx=0.0, vy=0.0)])
    w.room["clear"] = False
    w.rc = RoomController(combat=East())
    for _ in range(60):
        w.step()
        assert max(abs(w.x - at[0]), abs(w.y - at[1])) > 30.0


def test_a_machine_being_played_in_a_cleared_room_is_not_kept_off():
    world, rc = World(), RoomController(combat=East())
    at = tile_center(5, 4)
    world.update(raw_obs(room={"clear": True, "list_idx": 5, "grid": grid_1x1()},
                         slots=[machine_at(6, 4)], player={"x": at[0], "y": at[1]}))
    out = RoomOutput(EAST, 0, "approach", "mid")
    rc._keep_off(world, Goal("play", tile=(6, 4)), out)
    assert out.move == EAST
    rc._keep_off(world, Goal("door", slot=2), out)
    assert out.move != EAST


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


def _path(col, row, vx, vy, move, cells, size=10.0):
    """(H, 2) in tiles: where the dodger expects him when he keeps the move."""
    w = Walk(col, row, cells)
    w.world.update(raw_obs(frame=100, room=w.room, player={
        "x": w.x, "y": w.y, "vx": vx, "vy": vy, "speed": 1.0, "size": size}))
    x0, y0 = tile_center(0, 0)
    return (dodge._paths(w.world, None)[0][move, move] - (x0, y0)) / 40


def test_a_corner_turns_him_aside_as_logged():
    # Session 20261224-060939, frames 61146 to 61156: up and left past two solid tiles. From
    # frame 61152 the old model stopped him at their corner, out of the beam that then hit him.
    head = (GRID_ROCK, 1, COLL_SOLID)
    heads = {(12, 6): head, (12, 7): head}
    logged = ((13.207, 5.932), (13.011, 5.642), (12.759, 5.354), (12.479, 5.060), (12.188, 4.805))
    for start, seen in (((13.281, 6.251, -0.05, -3.43), logged),
                        ((12.759, 5.354, -2.73, -2.92), logged[3:])):
        path = _path(*start, 8, heads, size=8.53)
        for i, at in enumerate(seen, 1):
            assert math.dist(path[2 * i - 1], at) < 0.2, (start, i, path[2 * i - 1], at)


def test_a_flat_face_stops_him_a_radius_away():
    rock = (GRID_ROCK, 1, COLL_SOLID)
    rocks = {(8, r): rock for r in range(1, 8)}
    path = _path(7, 4, 0.0, 0.0, 3, rocks)                   # straight at it
    assert path[-1] == pytest.approx((7.25, 4.0), abs=0.01)  # 10 units from its edge
    along = _path(7.25, 4, 0.0, 0.0, 4, rocks)               # against it and down: slides on
    assert along[-1, 0] == pytest.approx(7.25, abs=0.01) and along[-1, 1] > 6


def shooter_with_its_back_to_a_wall(cells=None):
    """A stone shooter in column 1, the wall right behind it, seen firing east twice: the shot
    shows 20 units in front of it at frame 14 of its animation, every 28 updates."""
    d, world, grid = dodge.Dodger(), World(), grid_1x1(cells)
    stone = npc(1, 4, type=202, sub=2, vuln=False, invinc=True, vx=0.0, vy=0.0,
                anim="ShootRight", anim_frame=0)

    def see(frame):
        stone["anim_frame"] = frame % 28
        flown = frame % 28 - 14                               # updates since it was fired
        shots = [projectile(1.5 + 7.5 * flown / 40, 4, 7.5, 0.0, size=5)] if flown >= 0 else []
        world.update(raw_obs(frame=100 + frame, room={"clear": True, "grid": grid},
                             npcs=[stone], projectiles=shots))
        d.watch(world)

    for frame in range(0, 58, 2):
        see(frame)
    see(58)                                                   # the next volley winds up
    (track, _, live), = d._coming(world)
    return track[live, 0]


def test_foresees_a_shot_from_a_shooter_with_a_wall_behind_it():
    """Traced back from the muzzle, the path ran into that wall: nothing was foreseen for the
    first half of each cycle (C38)."""
    xs = shooter_with_its_back_to_a_wall()
    assert xs.size and xs.max() > tile_center(3, 4)[0]


def test_a_wall_in_front_of_a_shooter_stops_the_foreseen_shot():
    xs = shooter_with_its_back_to_a_wall({(4, 4): (GRID_ROCK, 1, COLL_SOLID)})
    assert xs.size and xs.max() < tile_center(4, 4)[0] - 20
