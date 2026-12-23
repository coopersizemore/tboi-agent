"""agent/beams.py: off the line of a beam that is still being charged."""

import pytest

from agent import physics
from agent.beams import CHARGE, BeamReflex
from agent.world import World
from bridge import schema as S
from tests.fixtures import npc, raw_obs, tile_center

WEST, NORTH, SOUTH = (S.MOVE.index(m) for m in ("W", "N", "S"))
ATTACK, WALK = 8, 4


def play(emitter, want, updates=60, col=9, row=4, fire=None, **kw):
    """Isaac on the emitter's row, always wanting `want`: the moves played and his y."""
    world, reflex = World(), BeamReflex()
    x, y = tile_center(col, row)
    vx = vy = 0.0
    moves, ys = [], []
    for i in range(0, updates, 2):
        n = npc(3, 4, age=50 + i, **emitter)
        beam = []
        if fire is not None and i >= fire:
            beam = [{"x": n["x"], "y": n["y"], "ex": n["x"] + 440, "ey": n["y"], "size": 16.0,
                     "angle": 0.0, "timeout": 30 - (i - fire), "circle": False, "radius": 0.0,
                     "var": 1}]
        raw = raw_obs(frame=100 + i, npcs=[n], lasers=beam,
                      player={"x": x, "y": y, "vx": vx, "vy": vy}, **kw)
        world.update(raw)
        moves.append(reflex.steer(world, want))
        ys.append(y)
        path = physics.predict(x, y, vx, vy, moves[-1], 1.0, 2)
        vx, vy = (path[1][0] - path[0][0]) / 2, (path[1][1] - path[0][1]) / 2
        x, y = path[1]
    return moves, ys


VIS = {"type": 39, "var": 0, "state": ATTACK}


def test_every_charge_time_belongs_to_a_known_emitter():
    assert set(CHARGE) <= set(S.BEAM_EMITTERS)
    assert not any(t == 836 for t, _ in CHARGE)            # homing: leaving the line is no help


@pytest.mark.parametrize("want", [0, WEST])
def test_off_the_line_when_the_beam_comes(want):
    moves, ys = play(VIS, want, fire=28, updates=56)
    line = tile_center(3, 4)[1]
    assert all(abs(y - line) >= 18 for y in ys[14:])        # Size 16 beam, his radius 10
    assert moves[:4] == [want] * 4                          # and no sooner than needed


def test_hands_off_when_nothing_is_charging_or_he_is_off_the_line():
    assert set(play({**VIS, "state": WALK}, WEST)[0]) == {WEST}
    assert set(play(VIS, 0, row=2)[0]) == {0}


def test_a_move_that_leaves_the_line_anyway_is_kept():
    assert set(play(VIS, NORTH, updates=30)[0]) == {NORTH}


def test_does_not_walk_back_into_the_beam():
    moves, ys = play(VIS, SOUTH, row=2, fire=28, updates=56)
    line = tile_center(3, 4)[1]
    assert all(abs(y - line) >= 18 for y in ys[14:28])
