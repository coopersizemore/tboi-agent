"""Is one more room worth its health? (agent/exploring.py, TASKS S31)"""

from __future__ import annotations

import pytest

from agent.strategy.scripted import ScriptedStrategy
from agent.world import World
from tests.test_abilities import door, obs, pickup
from tests.test_rooms import POLICY, ask, known_floor

SOME = {"keys": 2, "bombs": 2, "coins": 10}
RED = 10                        # PickupVariant: hearts


def strategy():
    return ScriptedStrategy(POLICY.allowed_rooms, POLICY, weigh_explore=True)


def weigh(hearts=6, stage=3, around=0, **player):
    w = World()
    w.update(obs(player={"hearts": hearts, "max_hearts": 6, "soul": 0, **SOME, **player},
                 stage=stage))
    return strategy().exploring.weigh(w, around)


def doors():
    """Boss, treasure room and shop known, and an ordinary room behind slot 2."""
    return [*known_floor(door(2, 9)), door(3, 52, 2)]


def slot(hearts, stage, weighed=True, **kw):
    s = strategy() if weighed else None
    return ask({"hearts": hearts, **SOME}, strategy=s, doors=doors(), stage=stage, **kw)[0].slot


def test_a_room_costs_more_the_fewer_hearts_and_the_deeper():
    by_health = [weigh(hearts=n)[1] for n in range(1, 7)]
    by_stage = [weigh(stage=n)[1] for n in range(1, 7)]
    assert by_health == sorted(by_health, reverse=True) and by_health[0] > 3 * by_health[-1]
    assert by_stage == sorted(by_stage) and by_stage[-1] > 2 * by_stage[0]


def test_what_he_lacks_makes_a_room_worth_more():
    assert weigh(keys=0)[0] > weigh(keys=2)[0]
    assert weigh(bombs=0)[0] > weigh(bombs=2)[0]
    assert weigh(hearts=2)[0] > weigh(hearts=6)[0]            # hearts in there are of use


def test_hearts_he_can_go_back_for_make_a_hit_cheaper_but_not_death():
    assert weigh(hearts=4, around=4)[1] < weigh(hearts=4)[1]
    assert weigh(hearts=1, around=4)[1] == weigh(hearts=1)[1]  # any hit is the last
    # They also fill him up: one more in there is worth less.
    assert weigh(hearts=4, around=4)[0] < weigh(hearts=4)[0]


@pytest.mark.parametrize("hearts, stage, on", [
    (6, 1, True), (4, 1, True), (4, 3, True),       # the fixed rule stopped below 6
    (2, 3, False), (3, 6, False), (1, 1, False),    # nearly dead, or deep and hurt
])
def test_he_goes_on_only_while_a_room_is_worth_its_health(hearts, stage, on):
    assert slot(hearts, stage) == (2 if on else 0)


def test_the_fixed_rule_stays_the_default():
    assert [slot(n, 1, weighed=False) for n in (4, 6)] == [0, 2]


def test_from_the_womb_on_he_goes_straight_for_the_boss():
    assert slot(6, 7) == 0


def test_he_asks_again_when_his_health_changed_but_not_in_a_fight():
    s, w = strategy(), World()
    states = []
    s.decider.ask = lambda d, *a, **kw: (states.append(d.state) or d.options[-1], "")

    def see(hearts, clear=True):
        w.update(obs(player={"hearts": hearts, "max_hearts": 6, **SOME}, doors=doors(),
                     clear=clear))
        for r in (51, 52):
            w.floor.rooms[r].visited = True
        s.goal(w, 1)
        return states[-1]["explore_all"]
    assert see(6)
    assert see(1, clear=False)                      # the fight is on: nothing is decided now
    assert not see(1)
    assert see(6)
    assert states[-1]["room_gain"] > states[-1]["room_cost"]      # logged with the choice


def test_a_heart_on_the_floor_is_counted():
    lying = ask({"hearts": 4, **SOME}, strategy=(s := strategy()), doors=doors(),
                pickups=[pickup(3, 3, RED, 5)])
    assert lying[0] and s._around(lying[2], [lying[2].room_id]) == 4
