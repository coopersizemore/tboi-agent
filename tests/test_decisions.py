"""The option menus, who chooses from them, and the decision log (TASKS S10)."""

from __future__ import annotations

import json

from agent.controller import AgentController
from agent.strategy.options import Decider, Decision, Option
from agent.strategy.rules import RulesChooser
from agent.strategy.scripted import TRAPDOOR_WAIT
from bridge.logger import DemoLogger
from bridge.server import Bridge
from tests.test_abilities import TINTED, door, obs, pickup
from tools.decisions import disagreements, read, review, summary

BOSS, TREASURE = 5, 4


class Picks:
    """Chooses the first option of a skill it likes, else the last on the menu."""

    name = "picks"

    def __init__(self, *skills):
        self.skills, self.asked = skills, []

    def choose(self, d):
        self.asked.append(d)
        return next((i for i, o in enumerate(d.options) if o.skill in self.skills),
                    len(d.options) - 1), "test"


def _menu(*skills, **state):
    return Decision("route", state, [Option(s) for s in skills])


def test_asks_again_only_when_the_menu_or_state_changes():
    chooser = Picks("b")
    d = Decider(chooser)
    for _ in range(3):
        assert d.ask(_menu("a", "b", x=1))[0].skill == "b"
    assert len(chooser.asked) == 1 and len(d.drain()) == 1
    d.ask(_menu("a", "b", x=2))
    d.ask(_menu("a", "c", x=2))
    assert len(chooser.asked) == 3 and [x["choice"] for x in d.drain()] == [1, 1]


def test_quiet_decisions_are_logged_when_the_choice_changes():
    d = Decider(Picks("b"))
    for x, skills in enumerate((("a", "b"), ("a", "b"), ("a", "c"))):
        d.ask(_menu(*skills, x=x), log=False)
    assert [x["state"]["x"] for x in d.drain()] == [0, 2]


def test_an_impossible_choice_falls_back_to_doing_nothing():
    class Broken:
        name = "broken"

        def choose(self, d):
            return 7, "?"

    assert Decider(Broken()).ask(_menu("goto", "wait"))[0].skill == "wait"


def test_the_current_plan_is_used_when_the_choice_is_remembered():
    d = Decider(Picks("a"))
    for plan in ("old", "new"):
        out, _ = d.ask(Decision("route", {}, [Option("a", plan=plan), Option("wait")]))
        assert out.plan == plan


def _two_ways():
    return obs(doors=[door(0, 2, 1), door(2, 3, BOSS)])


def test_another_chooser_steers_the_agent():
    class BossFirst(RulesChooser):
        name = "boss first"

        def _route(self, d):
            return next(i for i, o in enumerate(d.options) if o.args.get("type") == BOSS), "test"

    for chooser, target in ((None, 2), (BossFirst(), 3)):
        agent = AgentController("play", chooser=chooser)
        agent.act(_two_ways(), 1)
        assert agent.goal.target_room == target
    assert agent.goal.to_boss


def test_another_chooser_decides_about_pedestals():
    for skill, mode in (("take", "cleanup"), ("leave", "navigate")):
        class Items(RulesChooser):
            def _pedestal(self, d, skill=skill):
                return next(i for i, o in enumerate(d.options) if o.skill == skill), "test"

        agent = AgentController("play", chooser=Items())
        agent.act({**_two_ways(), "pickups": [pickup(5, 4, 100, 1)]}, 1)
        assert agent.mode == mode


def test_blocklisted_items_are_not_on_the_menu():
    agent = AgentController("play")
    agent.act({**_two_ways(), "pickups": [pickup(5, 4, 100, 118)]}, 1)          # Brimstone
    assert agent.mode == "navigate" and {d["kind"] for d in agent.decisions()} == {"route"}


def test_items_are_taken_before_the_rest_is_rerolled():
    d6 = {"active": 105, "active_charge": 6, "active_max": 6}
    m = obs(player=d6, pickups=[pickup(5, 4, 100, 1), pickup(9, 4, 100, 2)])

    class One(RulesChooser):
        def _pedestal(self, d):
            want = "take" if d.state["item"] == 1 else "reroll"
            return next(i for i, o in enumerate(d.options) if o.skill == want), "test"

    agent = AgentController("play", chooser=One())
    agent.act(m, 1)
    assert agent.mode == "cleanup" and agent.presses() == []
    m["pickups"][0]["sub"] = 0
    agent.act(m, 2)
    assert agent.presses() == ["item"]


def test_the_trapdoor_timer_runs_during_an_errand():
    """In a cleared boss room without a trapdoor it only started once he stood waiting."""
    agent = AgentController("play")
    m = obs(player={"bombs": 3}, cells={(5, 4): TINTED}, room_={"type": BOSS},
            doors=[door(0, 2, BOSS)])
    agent.act(m, 10)
    assert agent.goal.why == "tinted" and agent.strategy.no_trapdoor == (1, 10)
    assert TRAPDOOR_WAIT > 0


def _session(tmp_path):
    logger = DemoLogger(tmp_path, session="s")
    bridge = Bridge(mode="control", controller=AgentController("play"), logger=logger)
    for step, m in enumerate((_two_ways(), {**_two_ways(), "pickups": [pickup(5, 4, 100, 1)]})):
        bridge.handle({**m, "mode": "control", "frame": 2 * step, "step": step})
    logger.close()
    return read(tmp_path / "s")


def test_a_session_keeps_its_decisions_and_they_can_be_judged_again(tmp_path):
    lines = _session(tmp_path)
    assert {d["kind"] for d in lines} == {"route", "pedestal"}
    assert all({"frame", "step", "episode", "chooser", "reason"} <= d.keys() for d in lines)
    assert not disagreements(lines, RulesChooser())
    assert [d["kind"] for d, _, _ in disagreements(lines, Picks("take"))] == ["route"]
    assert "goto: explore" in summary(lines)


def test_a_blind_review_does_not_give_the_choice_away(tmp_path):
    menus, key = review(_session(tmp_path), 10)
    assert "worth having" in key and "option" in key
    assert "explore\n" not in menus and "choice" not in menus


def test_decisions_are_plain_json():
    agent = AgentController("play")
    agent.act(_two_ways(), 1)
    (line,) = agent.decisions()
    again = Decision.from_json(json.loads(json.dumps(line)))
    assert again.options == Decision.from_json(line).options
    assert agent.decisions() == []
