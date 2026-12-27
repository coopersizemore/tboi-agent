"""Cleared rooms with things that can't be killed but hurt (TASKS C34): at low health he leaves
their coins, tinted rocks and secret walls alone.

12-25, seed FCSK 6SLF: at 6 half hearts he bombed for a secret room among nine Wall Huggers and
died there. VWRV H3D4: picking up coins between two Slides.
"""

from __future__ import annotations

import pytest

from agent.bombing import tinted_rocks
from agent.controller import AgentController
from agent.loot import unsafe
from agent.room_controller import Goal, RoomController
from agent.world import World
from tests.fixtures import npc, tile_center
from tests.test_abilities import TINTED, door, obs, pickup, plus_shape, two_rooms

SLIDE, HUGGER = 44, 218
COIN = pickup(10, 4, 20, 1)
ROCKS = {(3, 3): TINTED}


def roamer(kind=SLIDE):
    return [npc(2, 6, type=kind, var=int(kind == SLIDE), vuln=False)]


def goal_in_a_room(health: dict, npcs: list) -> Goal:
    agent = AgentController("play")
    agent.act(obs(player={"bombs": 2, **health}, doors=[door(2, 2, cell=85)], cells=ROCKS,
                  npcs=npcs), 1)
    assert tinted_rocks(agent.world)
    return agent.goal


@pytest.mark.parametrize("health, skipped", [
    ({"hearts": 6}, True), ({"hearts": 3, "soul": 2, "bone": 1}, True),
    ({"hearts": 6, "soul": 1}, False), ({"hearts": 6, "bone": 1, "max_hearts": 6}, False)])
def test_no_tinted_rock_at_low_health_among_slides(health, skipped):
    assert (goal_in_a_room(health, roamer()).why != "tinted") == skipped


@pytest.mark.parametrize("npcs", [[], [npc(2, 6, type=10)],
                                  [npc(2, 6, type=202, vuln=False)]])     # a stone shooter
def test_other_rooms_keep_their_errands(npcs):
    assert goal_in_a_room({"hearts": 2}, npcs).why == "tinted"


def move_to_the_coin(hearts: int, kind: int | None, thing=COIN) -> str:
    w = World()
    w.update(obs(player={"hearts": hearts}, pickups=[thing],
                 npcs=[] if kind is None else roamer(kind)))
    out = RoomController().act(w, Goal(hearts="save"), 1)
    return out.mode


@pytest.mark.parametrize("kind", [SLIDE, HUGGER, 96, 302])
def test_leaves_coins_at_low_health(kind):
    assert move_to_the_coin(6, kind) != "cleanup"
    assert move_to_the_coin(7, kind) == "cleanup"
    assert move_to_the_coin(6, None) == "cleanup"


@pytest.mark.parametrize("thing", [pickup(10, 4, 30, 1), pickup(10, 4, 40, 1),
                                   pickup(10, 4, 10, 1)])                # key, bomb, heart
def test_still_takes_the_rest(thing):
    assert move_to_the_coin(4, SLIDE, thing) == "cleanup"


def test_an_errand_under_way_is_dropped_when_he_gets_low():
    agent = AgentController("play")
    room = dict(doors=[door(2, 2, cell=85)], cells=ROCKS, npcs=roamer())
    agent.act(obs(player={"bombs": 2, "hearts": 6, "soul": 2}, **room), 1)
    assert agent.goal.why == "tinted"
    agent.act(obs(player={"bombs": 2, "hearts": 6, "soul": 0}, **room), 2)
    assert agent.goal.why != "tinted"
    agent.act(obs(player={"bombs": 2, "hearts": 6, "soul": 2}, **room), 3)     # and open again
    assert agent.goal.why == "tinted"


def test_no_errand_to_a_remembered_room_with_them():
    for npcs, room in (([], 1), (roamer(HUGGER), 3)):
        agent = two_rooms(6, [], ROCKS)
        first = agent.world.floor.rooms[1].view
        first.raw = {**first.raw, "npcs": npcs}
        w = obs(player={"hearts": 6, "bombs": 1}, room=2, cell=85,
                doors=[door(0, 1, cell=84), door(2, 3, type_=5, cell=86),
                       door(1, 4, type_=4, locked=True, cell=72)])
        agent.act(w, 2)
        agent.act(w, 3)
        assert agent.goal.target_room == room
        assert unsafe(first, {"hearts": 6}) == bool(npcs)


def test_no_secret_wall_in_a_room_with_them():
    """As FCSK 6SLF: the wall to bomb is in a room of Wall Huggers, and he has 6 half hearts."""
    for npcs, walls in (([], True), (roamer(HUGGER), False)):
        agent, m = plus_shape(bombs=3)
        for room in agent.world.floor.rooms.values():
            if room.view is not None:
                room.view.raw = {**room.view.raw, "npcs": npcs}
        m = {**m, "npcs": npcs, "player": {**m["player"], "hearts": 6, "soul": 0}}
        agent.act(m, 1)
        assert (agent.goal.why == "secret") == walls


def test_coins_behind_rocks_are_worth_nothing_there():
    agent = AgentController("play")
    cells = {(1, 2): (2, 1, 3), (2, 2): (2, 1, 3), (2, 1): (2, 1, 3)}
    x, y = tile_center(1, 1)
    w = World()
    w.update(obs(player={"hearts": 6, "keys": 0, "bombs": 5}, cells=cells, npcs=roamer(),
                 pickups=[{"x": x, "y": y, "var": 20, "sub": 3, "price": 0, "wait": 0}]))
    loot = agent.strategy.loot
    low = loot.find(w, w, "boss", 5, 0)
    assert not low
    w.update(obs(player={"hearts": 8, "keys": 0, "bombs": 5}, cells=cells, npcs=roamer(),
                 pickups=w.raw["pickups"]))
    assert loot.find(w, w, "boss", 5, 0)
