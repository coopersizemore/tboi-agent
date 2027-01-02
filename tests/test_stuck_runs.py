"""What had runs stuck in the release checks of r1 and r2 (TASKS C42, C43)."""

from __future__ import annotations

import pytest

from agent.astar import INF, astar, distance_field, room_cost
from agent.machines import Machines
from agent.room_controller import ItemPolicy
from agent.rooms import Rooms
from agent.shopping import Shopping
from agent.world import VOID, World
from tests.test_abilities import obs
from tests.test_rooms import HEARTS, ask, known_floor, slot

W, H = 28, 16


# ------------------------------------------------------------------ L-shaped rooms (C42)

def l_room(shape: int, **kw) -> World:
    """An L room as logged: the missing corner is open floor behind walls, with an open door in
    each of the two walls that face it."""
    left, top = shape in (9, 11), shape in (9, 10)
    wall_c, wall_r = 13 if left else 14, 7 if top else 8
    doors = {(wall_c, 4 if top else 11), (7 if left else 20, wall_r)}
    types, colls = [], []
    for r in range(H):
        for c in range(W):
            in_cols = c <= wall_c if left else c >= wall_c
            in_rows = r <= wall_r if top else r >= wall_r
            corner = (c < wall_c if left else c > wall_c) and (r < wall_r if top else r > wall_r)
            edge = r in (0, H - 1) or c in (0, W - 1)
            wall = not corner and (edge or in_cols and in_rows)
            types.append(16 if (c, r) in doors else 15 if wall else 0)
            colls.append(4 if wall and (c, r) not in doors else 0)
    grid = {"types": ",".join(map(str, types)), "states": ",".join("0" * W * H),
            "colls": ",".join(map(str, colls))}
    ds = [{"slot": i, "idx": r * W + c, "open": True, "locked": False, "target_type": 1,
           "target_idx": 60 + i, "target_list": 20 + i}
          for i, (c, r) in enumerate(sorted(doors))]
    msg = obs(**kw)
    msg["room"] = {**msg["room"], "shape": shape, "w": W, "h": H, "grid": grid, "doors": ds}
    w = World()
    w.update(msg)
    return w


@pytest.mark.parametrize("fly", (False, True))
@pytest.mark.parametrize("shape", sorted(VOID))
def test_no_way_through_the_corner_an_l_room_lacks(shape, fly):
    w = l_room(shape, player={"can_fly": fly})
    a, b = ((d.idx % W, d.idx // W) for d in w.doors)
    cost = room_cost(w)
    path = astar(cost, a, b)
    assert path is not None and not any(w.grid.void[r, c] for c, r in path)
    assert set(path) & {(d.idx % W, d.idx // W) for d in w.doors} == {a, b}
    field = distance_field(cost, a)
    assert field[b[1], b[0]] < INF and (field[w.grid.void] == INF).all()
    rows, cols = VOID[shape]
    assert not w.grid.walkable(cols.start + 1, rows.start + 1, fly)


# ------------------------------------------------------------------ wrecked machines (C43)

def machines_at(w: World, *slots, **kw) -> World:
    w.update(obs(player={**HEARTS, "coins": 40}, stage=3, slots=list(slots), **kw))
    return w


def moved(s: dict, dx: float, dy: float = 0.0) -> dict:
    return {**s, "x": s["x"] + dx, "y": s["y"] + dy}


def worth(w: World) -> tuple[int, int]:
    m = Machines(Shopping(ItemPolicy.load()), Rooms().conf)
    return len(m.plays(w, w, "boss", 0)), len(m.wrecks(w))


def test_a_machine_a_blast_sent_sliding_is_a_wreck():
    w, m = World(), slot(7, 2, 3)
    assert worth(machines_at(w, m)) == (1, 1)
    for dx in (17.3, 31.0, 44.0, 60.0):              # as logged, step by step
        machines_at(w, moved(m, dx))
        assert worth(w) == (0, 0)
    w.update(obs(room=2, stage=3))                   # still one when he comes back
    assert not w.wrecked
    assert worth(machines_at(w, moved(m, 60.0))) == (0, 0)


def test_a_bumped_machine_still_works():
    w, m = World(), slot(7, 2, 3)
    for dy in (0.0, -5.0, -9.3, -4.0, 0.0):
        assert worth(machines_at(w, moved(m, 0.0, dy))) == (1, 1)


def test_only_the_one_that_was_hit():
    """Two alike, and the mod may list them the other way round."""
    w, a, b = World(), slot(4, 2, 3), slot(7, 2, 3)
    machines_at(w, a, b)
    machines_at(w, b, moved(a, 17.3))
    assert w.wrecked == {1} and w.machines == [b]
    machines_at(w, b, moved(a, 60.0))
    assert w.machines == [b]


def test_he_does_not_bomb_the_wreck_again():
    m = slot(7, 2, 1)
    _, s, w = ask({"coins": 0, "bombs": 9}, slots=[m], doors=known_floor(), stage=3)
    s.walls = {(x, y) for x in range(-1, 14) for y in range(-1, 14)}     # no secret walls left
    s._cache = s.bombing = None
    first = s.goal(w, 2)
    assert (first.kind, first.why, first.aim) == ("bomb", "wreck", (7, 2))
    s.report("bombed", w, first)
    w.update({**w.raw, "slots": [moved(m, 60.0)]})               # on another tile now
    assert s.goal(w, 3).why != "wreck"
