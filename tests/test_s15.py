"""Spindown Dice and Glowing Hourglass (TASKS S15)."""

from __future__ import annotations

import pytest

from agent.controller import AgentController
from agent.item_values import ItemValues
from agent.room_controller import ItemPolicy
from agent.spindown import result
from tests.fixtures import npc
from tests.test_abilities import door, obs, pickup

VALUES, POLICY = ItemValues.load(), ItemPolicy.load()
DICE = {"active": 723, "active_charge": 6, "active_max": 6}
GLASS = {"active": 422, "active_charge": 2, "active_max": 2}
ONION, VIRUS, MUSH, LEO, CANCER, KEY_PIECE, BRIMSTONE, BLIND = 1, 13, 12, 302, 301, 238, 118, 64


@pytest.mark.parametrize("item,steps,becomes", [
    (VIRUS, 1, MUSH), (LEO, 1, CANCER),
    (44, 1, 42),                 # there is no item 43
    (60, 1, 58),                 # 59 is hidden
    (669, 1, 668), (668, 1, 668), (669, 2, 668),       # Dad's Note stays
    (1, 1, 0), (VIRUS, 2, 11),
])
def test_what_an_item_spins_down_to(item, steps, becomes):
    assert result(item, POLICY.spindown_ids, steps) == becomes


def test_locked_items_are_skipped():
    assert result(VIRUS, POLICY.spindown_ids - {MUSH}) == 11


def _agent(items, player=DICE, **kw):
    agent = AgentController("play")
    pickups = [p if isinstance(p, dict) else pickup(4 + 2 * n, 4, 100, p)
               for n, p in enumerate(items)]
    msg = obs(player=player, pickups=pickups, doors=[door(0, 2, 1)], **kw)
    agent.act(msg, 1)
    return agent, msg


def test_spins_when_the_room_gains_enough():
    agent, _ = _agent([VIRUS])                                  # 3 -> Magic Mushroom, 10
    assert agent.presses() == ["item"]
    d = next(d for d in agent.decisions() if d["kind"] == "pedestal")
    chosen = d["options"][d["choice"]]
    assert chosen["skill"] == "spin" and chosen["args"]["becomes"] == MUSH
    assert d["state"]["spin_total"] == VALUES.base(MUSH) - VALUES.base(VIRUS)


def test_the_gains_of_all_pedestals_add_up():
    one = next(i for i in range(2, 700) if _gain(i) == 2)
    assert not _agent([one])[0].presses()
    assert _agent([one, one])[0].presses() == ["item"]


def _gain(item):
    to = result(item, POLICY.spindown_ids)
    if {item, to} & (POLICY.blocklist | POLICY.actives | POLICY.quest) or to not in VALUES.items:
        return None
    if VALUES.items[item][1] & {"flight", "health"} or VALUES.items[to][1] & {"flight", "health"}:
        return None
    return VALUES.base(to) - VALUES.base(item)


def test_what_would_get_worse_is_taken_first():
    agent, msg = _agent([MUSH, VIRUS])                  # both: take the Mushroom, then spin
    assert not agent.presses() and agent.room.state.pickup[1:] == (4, 4)
    msg["pickups"] = msg["pickups"][1:]
    agent.act(msg, 2)
    assert agent.presses() == ["item"]


def test_a_blocklisted_result_is_worth_nothing():
    assert result(BRIMSTONE + 1, POLICY.spindown_ids) == BRIMSTONE
    assert not _agent([BRIMSTONE + 1])[0].presses()


@pytest.mark.parametrize("kw", [
    {"items": [VIRUS, KEY_PIECE]},                              # quest item: never
    {"items": [VIRUS], "room_": {"curses": BLIND}},             # "?": what it becomes too
    {"items": [VIRUS], "player": {**DICE, "active_charge": 5}},
    {"items": [VIRUS], "clear": False},
])
def test_no_spin(kw):
    assert not _agent(**kw)[0].presses()


@pytest.mark.parametrize("got,event", [(MUSH, "spin_as_predicted"), (50, "spin_mismatch")])
def test_what_came_of_it_is_logged(got, event):
    agent, msg = _agent([VIRUS])
    agent.decisions()
    msg["player"]["active_charge"] = 0
    msg["pickups"][0]["sub"] = got
    agent.act(msg, 3)
    line = next(d for d in agent.decisions() if d["t"] == "spin")
    assert (line["event"], line["was"], line["predicted"], line["got"]) == (event, VIRUS, MUSH, got)


def test_a_shop_item_is_spun_before_it_is_bought():
    player = {**DICE, "coins": 30}
    agent, msg = _agent([pickup(5, 4, 100, VIRUS, price=15)], player, room_={"type": 2})
    assert agent.presses() == ["item"]
    msg["player"]["active_charge"] = 0
    msg["pickups"][0]["sub"] = MUSH
    agent.act(msg, 3)
    assert agent.mode == "cleanup"                              # now he buys it


def test_a_spin_counts_the_hearts_the_new_item_would_cost():
    """Magic Mushroom for two hearts is worth it on floor 1, not on floor 7: no spin there."""
    deal = [pickup(5, 4, 100, VIRUS, price=-2)]
    player = {**DICE, "hearts": 8, "max_hearts": 8, "soul": 0}
    assert _agent(deal, player, room_={"type": 14, "stage": 1})[0].presses() == ["item"]
    assert not _agent(deal, player, room_={"type": 14, "stage": 7})[0].presses()


def test_no_spin_for_what_he_cannot_pay():
    priced = [pickup(5, 4, 100, VIRUS, price=15)]
    assert not _agent(priced, {**DICE, "coins": 3}, room_={"type": 2})[0].presses()


# ------------------------------------------------------------------ Glowing Hourglass

def _fight(player, room=1, stage=2):
    return obs(player=player, npcs=[npc(3, 3)], clear=False, room=room, stage=stage,
               doors=[door(0, 2, 1, open_=False)])


def _hurt_in_a_fight(before, after, room=1):
    agent = AgentController("play")
    agent.act(_fight({**GLASS, **before}, room), 1)
    assert not agent.presses()
    agent.act(_fight({**GLASS, **after}, room), 2)
    return agent


@pytest.mark.parametrize("before,after,pressed", [
    ({"hearts": 5}, {"hearts": 2}, True),
    ({"hearts": 4, "soul": 1}, {"hearts": 2, "soul": 0}, True),
    ({"hearts": 4}, {"hearts": 2}, False),                      # lost 2
    ({"hearts": 6}, {"hearts": 3}, False),                      # 3 left
    ({"hearts": 5, "n_items": 3}, {"hearts": 2, "n_items": 4}, False),     # keep what he got
    ({"hearts": 5}, {"hearts": 2, "active_charge": 0}, False),
])
def test_when_he_takes_a_fight_back(before, after, pressed):
    assert (_hurt_in_a_fight(before, after).presses() == ["item"]) is pressed


def test_three_a_floor_and_not_the_same_room_twice_running():
    agent, step = AgentController("play"), 0

    def visit(room, stage=2):
        nonlocal step
        for player in ({"hearts": 5}, {"hearts": 2}):
            step += 100
            agent.act(_fight({**GLASS, **player}, room, stage), step)
        return bool(agent.presses())

    assert visit(1)
    agent.act(obs(room=9, player=GLASS), step + 1)              # taken back
    assert not visit(1)                                         # not twice running
    assert visit(2) and visit(3)
    assert not visit(4)                                         # three used
    assert visit(5, stage=3)


def test_the_room_taken_back_is_forgotten():
    agent = AgentController("play")
    before = obs(player={**GLASS, "hearts": 5}, room=1, doors=[door(0, 2, 1)])
    agent.act(before, 1)
    fight = obs(player={**GLASS, "hearts": 5}, room=2, clear=False, npcs=[npc(3, 3)],
                doors=[door(2, 1, 1, open_=False), door(0, 3, 1, open_=False)])
    agent.act(fight, 2)
    assert agent.world.floor.rooms[2].visited and 3 in agent.world.floor.rooms
    agent.room.touched_items.add(ONION)
    agent.strategy.rocks[(2, (3, 3))] = 1
    fight["player"]["hearts"] = 2
    agent.act(fight, 3)
    assert agent.presses() == ["item"]
    agent.act(before, 10)
    rooms = agent.world.floor.rooms
    assert not rooms[2].visited and rooms[2].view is None and 3 not in rooms
    assert ONION not in agent.room.touched_items and not agent.strategy.rocks
    assert agent.room.counts["rewound"] == 1
    assert agent.goal.kind == "door" and agent.goal.target_room == 2      # and in again


def test_leaving_after_a_press_that_did_nothing_forgets_nothing():
    agent = _hurt_in_a_fight({"hearts": 5}, {"hearts": 2})
    agent.act(obs(player={**GLASS, "hearts": 2}, doors=[door(0, 2, 1)]), 5)       # fought out
    agent.act(obs(player={**GLASS, "hearts": 2}, room=2, doors=[door(2, 1, 1)]), 6)
    assert agent.world.floor.rooms[1].visited and not agent.room.counts["rewound"]
