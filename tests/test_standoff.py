"""agent/standoff.py: no last shot at what explodes while he stands beside it (C46)."""

import argparse
import math

import pytest

from agent.physics import glide
from agent.policy_combat import add_policy_args, combat_from_args
from agent.standoff import HOLD, REACH, Standoff
from agent.world import World
from bridge import schema as S
from tests.fixtures import npc, raw_obs, tile_center
from tests.test_policy_combat import _policy_file

EAST = S.SHOOT.index("E")
BOOM_FLY = {"type": 25, "var": 0, "size": 13}


def world_of(fly, tears=(), **player):
    w = World()
    x, y = tile_center(5, 4)
    w.update(raw_obs(npcs=[fly], tears=list(tears), player={
        "x": x, "y": y, "vx": 0.0, "vy": 0.0, "damage": 3.5, "shot_speed": 1.0, **player}))
    return w


def fly(col, hp, **over):
    return npc(col, 4, **{**BOOM_FLY, "hp": hp, **over})


def test_holds_the_last_shot_and_steps_back():
    move, shoot = Standoff().steer(world_of(fly(6.8, 3.0)), 0, EAST)      # 72 units away
    assert shoot == 0
    assert S.MOVE[move] in ("W", "NW", "SW")


@pytest.mark.parametrize("enemy", [
    fly(6.8, 12.0),                                # takes more than one shot
    fly(9, 3.0),                                   # 160 units away
    fly(6.8, 3.0, type=13),                        # a plain fly
    fly(6.8, 3.0, eflags=1 << 29),                 # his own
])
def test_shoots_on(enemy):
    assert Standoff().steer(world_of(enemy), 0, EAST) == (0, EAST)


def test_black_champions_explode_too():
    assert Standoff().steer(world_of(fly(6.8, 3.0, type=10, champion=5)), 0, EAST)[1] == 0


def test_gets_away_from_one_that_a_shot_in_the_air_will_kill():
    x, y = tile_center(5, 4)
    tear = {"x": x + 10, "y": y, "vx": 5.0, "vy": 0.0, "size": 7.0}
    world = world_of(fly(6.8, 3.0), [tear])
    toward = S.MOVE.index("E")
    assert S.MOVE[Standoff().steer(world, toward, 0)[0]] in ("W", "NW", "SW")


def test_does_not_hold_for_ever():
    guard, world = Standoff(), world_of(fly(6.8, 3.0))
    shots = [guard.steer(world, 0, EAST)[1] for _ in range(HOLD + 1)]
    assert shots == [0] * HOLD + [EAST]


def test_kills_it_from_out_of_reach():
    """A fighter that stands 72 units off and fires: he steps back first, and it still dies."""
    x, y = tile_center(5, 4)
    vx = vy = 0.0
    enemy, guard, w, tears, wait = fly(6.8, 3.0), Standoff(), World(), [], 0
    for i in range(60):
        w.update(raw_obs(frame=100 + 2 * i, npcs=[enemy], tears=tears, player={
            "x": x, "y": y, "vx": vx, "vy": vy, "damage": 3.5, "shot_speed": 1.0}))
        move, shoot = guard.steer(w, 0, EAST)
        for _ in range(2):
            x, y, vx, vy = glide(x, y, vx, vy, move, 1.0)
            wait -= 1
            if shoot and wait <= 0:
                tears.append({"x": x, "y": y, "vx": 10.0, "vy": 0.0, "size": 7.0})
                wait = 10
            for t in tears:
                t["x"] += t["vx"]
                if math.dist((t["x"], t["y"]), (enemy["x"], enemy["y"])) < 20:
                    assert math.dist((x, y), (enemy["x"], enemy["y"])) > REACH - 4
                    return
    raise AssertionError("never killed it")


def test_standoff_is_opt_in_and_named(tmp_path):
    path = _policy_file(tmp_path)
    p = argparse.ArgumentParser()
    add_policy_args(p)
    assert combat_from_args(p.parse_args(["--policy", str(path)])).standoff is None
    one = combat_from_args(p.parse_args(["--policy", str(path), "--standoff"]))
    assert one.standoff is not None and one.name == "t-run-standoff"
    with pytest.raises(SystemExit):
        combat_from_args(p.parse_args(["--standoff"]))


def test_standoff_reaches_an_arm(tmp_path):
    """The options of `--arm` are passed on by name: one left out there did nothing, silently."""
    from eval.run_eval import make_arms
    [arm] = make_arms([f"new={_policy_file(tmp_path)}+standoff"], "x", tmp_path)
    assert arm.agent.room.combat.standoff is not None
