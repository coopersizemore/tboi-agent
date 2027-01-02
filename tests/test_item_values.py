"""The item table, what it decides about pedestals, and items he can't see (TASKS S11, S13)."""

from __future__ import annotations

import json

import pytest

from agent.controller import AgentController
from agent.item_values import MAX_VALUE, ItemValues
from agent.room_controller import CATALOG, ItemPolicy
from agent.use_items import UseRules
from agent.world import HIDDEN, World
from tests.test_abilities import door, obs, pickup

VALUES, POLICY = ItemValues.load(), ItemPolicy.load()
D6 = {"active": 105, "active_charge": 6, "active_max": 6}
ONION, POOP, BOOK, NOTCHED_AXE, STEVEN, MUSH = 1, 36, 34, 147, 50, 12
MEGA_MUSH = 625
BLIND = {"curses": 64}


def _agent(items, player=None, **kw):
    """The agent after one step in a cleared room with these pedestals."""
    agent = AgentController("play")
    pickups = [p if isinstance(p, dict) else pickup(4 + 2 * n, 4, 100, p)
               for n, p in enumerate(items)]
    agent.act(obs(player=player or {}, pickups=pickups, doors=[door(0, 2, 1)], **kw), 1)
    return agent


def _taking(agent):
    p = agent.room.state.pickup
    return p[1:] if p else None


# ------------------------------------------------------------------ the table

def test_every_item_in_the_game_has_an_entry():
    items = {i["id"]: i for i in json.loads(CATALOG.read_text("utf-8"))["items"] if i["type"] != 2}
    assert set(VALUES.items) == set(items)
    assert all(0 <= v <= MAX_VALUE and why for v, _, why in VALUES.items.values())


def test_items_whose_own_blasts_hurt_him_are_taken_only_for_want_of_better():
    """3 Dollar Bill, Fruit Cake, 7 Seals, Playdough Cookie (S39)."""
    for item in (191, 418, 526, 570):
        assert item not in POLICY.blocklist
        assert VALUES.limits["take_from"] <= VALUES.base(item) < VALUES.limits["reroll_below"]


def test_the_table_agrees_with_the_blocklist_and_the_use_rules():
    assert all(VALUES.base(i) == 0 for i in POLICY.blocklist)
    used = set().union(*UseRules.load().actives.values())
    assert all(VALUES.base(i) >= 2 for i in used)
    # An active he never presses is only worth what holding or picking it up does.
    unused = {i for i in POLICY.actives - used - POLICY.quest if VALUES.base(i) > 1}
    assert unused == {130, 181, 263, 356, 439, 534, 623, 655} & POLICY.actives


@pytest.mark.parametrize("item,player,change", [
    (20, {"can_fly": True}, -4),                              # Transcendence, flying already
    (22, {"max_hearts": 24, "hearts": 24, "soul": 0}, -4),    # Lunch at 12 hearts
    (22, {"max_hearts": 6, "hearts": 2, "soul": 0}, 2),       # ... nearly dead
    (22, {"max_hearts": 6, "hearts": 6, "soul": 0}, 0),
    (ONION, {"max_hearts": 6, "hearts": 2, "can_fly": True}, 0),
])
def test_the_value_depends_on_his_state(item, player, change):
    assert VALUES.worth(item, player) == VALUES.base(item) + change


# ------------------------------------------------------------------ pedestals

def test_an_active_is_swapped_only_for_one_clearly_better():
    assert _agent([BOOK], D6 | {"active_charge": 0}).mode == "navigate"
    assert _agent([MEGA_MUSH], D6 | {"active_charge": 0}).mode == "cleanup"
    assert _agent([BOOK], {"active": POOP}).mode == "cleanup"
    assert _agent([BOOK]).mode == "cleanup"


def test_the_better_of_two_is_taken_when_only_one_can_be():
    near, far = pickup(6, 4, 100, 27), pickup(11, 4, 100, MUSH)
    for p in (near, far):
        p["options"] = 1
    agent = _agent([near, far])
    assert _taking(agent) == (11, 4)
    for p in (near, far):
        p["options"] = 0
    assert _taking(_agent([near, far])) == (6, 4)             # both: the nearest first


def test_good_items_are_taken_and_only_then_the_rest_rerolled():
    agent = _agent([STEVEN, NOTCHED_AXE], D6)
    assert _taking(agent) == (4, 4) and not agent.presses()
    agent = _agent([0, NOTCHED_AXE], D6)
    assert agent.presses() == ["item"]


def test_an_item_out_of_reach_does_not_stop_the_reroll():
    pit = (7, 0, 1)
    walled = {(c, r): pit for c in (3, 4, 5) for r in (3, 4, 5) if (c, r) != (4, 4)}
    agent = AgentController("play")
    m = obs(player=D6, pickups=[pickup(4, 4, 100, STEVEN), pickup(9, 4, 100, NOTCHED_AXE)],
            cells=walled, doors=[door(0, 2, 1)])
    pressed = []
    for step in range(1, 6):
        agent.act(m, step)
        pressed += agent.presses()
    assert pressed == ["item"]


def test_useless_things_are_left_without_a_reroll():
    assert _agent([371]).mode == "navigate"                   # Curse of the Tower
    assert _agent([371], D6).presses() == ["item"]


def test_quest_items_are_never_rerolled():
    agent = _agent([238, NOTCHED_AXE], D6)                    # Key Piece 1
    assert not agent.presses() and _taking(agent) == (4, 4)


MAMA_MEGA, PANDORA, GIFT, VOID, ABYSS, KAMIKAZE = 483, 297, 515, 477, 706, 40


@pytest.mark.parametrize("item,room,health,taken", [
    (MAMA_MEGA, 1, 6, True), (PANDORA, 5, 6, True),
    (MAMA_MEGA, 1, 2, False),                                 # a blast could kill him
    (GIFT, 4, 6, True), (GIFT, 7, 6, True), (GIFT, 5, 6, False),
])
def test_one_use_actives_are_worth_a_detour_from_the_d6(item, room, health, taken):
    agent = _agent([item], D6 | {"active_charge": 0, "hearts": health}, room_={"type": room})
    assert (agent.mode == "cleanup") is taken


def test_a_one_use_active_is_used_on_the_spot_and_the_old_one_taken_back():
    agent = AgentController("play")
    m = obs(player=D6, pickups=[pickup(7, 4, 100, PANDORA)], doors=[door(0, 2, 1)])
    agent.act(m, 1)
    assert agent.mode == "cleanup"                            # standing on it
    m["player"] |= {"active": PANDORA, "active_charge": 0, "active_max": 0, "holding": True}
    m["pickups"][0] |= {"sub": 105, "touched": True}
    for step in (2, 3):
        assert agent.act(m, step) == (0, 0) and agent.presses() == []       # lifting it
    m["player"]["holding"] = False
    agent.act(m, 4)
    assert agent.presses() == ["item"]
    m["player"]["active"] = 0
    agent.act(m, 5)
    assert _taking(agent) == (7, 4)
    m["player"] |= D6
    m["pickups"] = []
    agent.act(m, 6)
    assert agent.mode == "navigate"


def test_waiting_to_use_one_up_ends():
    agent = AgentController("play")
    m = obs(player={"active": PANDORA, "holding": True}, doors=[door(0, 2, 1)])
    modes = [agent.act(m, s) and agent.mode for s in range(1, 100)]
    assert modes[0] == "use" and modes[-1] == "navigate"


def test_a_gift_waits_for_a_secret_room_that_stands_open():
    held = {"active": GIFT}
    for kind, left_behind, pressed in ((7, False, []), (7, True, ["item"]), (1, False, ["item"])):
        old = [pickup(4, 4, 100, 105, touched=True)] if left_behind else []
        agent = AgentController("play")
        agent.act(obs(player=held, room_={"type": 4}, doors=[door(0, 2, kind)], pickups=old), 1)
        assert agent.presses() == pressed


@pytest.mark.parametrize("held", [VOID, ABYSS])
def test_void_and_abyss_swallow_poor_items_after_the_good_ones(held):
    full = {"active": held, "active_charge": 4, "active_max": 4}
    assert _agent([NOTCHED_AXE + 1], full).presses() == ["item"]            # Infestation
    assert not _agent([STEVEN], full).presses()
    assert not _agent([STEVEN, NOTCHED_AXE + 1], full).presses()
    # Void would set Kamikaze off with every use. Abyss makes a locust of it.
    assert bool(_agent([KAMIKAZE], full).presses()) is (held == ABYSS)
    assert not _agent([9], full, room_=BLIND).presses()


# ------------------------------------------------------------------ Curse of the Blind

def _seen(**kw):
    w = World()
    w.update(obs(**kw))
    return [p.sub for p in w.pickups]


def test_only_what_the_player_sees_is_known():
    assert _seen(pickups=[pickup(5, 4, 100, 118)]) == [118]
    assert _seen(pickups=[pickup(5, 4, 100, 118)], room_=BLIND) == [HIDDEN]
    assert _seen(pickups=[pickup(5, 4, 100, 118) | {"touched": True}], room_=BLIND) == [118]
    assert _seen(pickups=[pickup(5, 4, 100, 118) | {"blind": True}]) == [HIDDEN]    # "?" choice
    assert _seen(pickups=[pickup(5, 4, 100, 0), pickup(6, 4, 10, 1)], room_=BLIND) == [0, 1]


@pytest.mark.parametrize("player", [{}, D6, {"active": MEGA_MUSH}])
def test_what_he_cannot_see_makes_no_difference(player):
    """The same choice, and the same log, whatever the item really is."""
    runs = []
    for item in (118, MUSH, NOTCHED_AXE, 238, 371, 105):
        agent = _agent([item], player, room_=BLIND)
        runs.append((agent.mode, agent.presses(), _taking(agent), agent.decisions()))
    assert all(r == runs[0] for r in runs)
    assert runs[0][0] == "cleanup" and "118" not in json.dumps(runs[0][3])


def test_a_bad_blind_swap_is_undone_once():
    agent = AgentController("play")
    m = obs(player=D6, pickups=[pickup(7, 4, 100, NOTCHED_AXE)], doors=[door(0, 2, 1)],
            room_=BLIND)
    agent.act(m, 1)                                           # standing on it
    assert agent.mode == "cleanup"
    m["player"] |= {"active": NOTCHED_AXE, "active_charge": 0}
    m["pickups"][0] |= {"sub": 105, "touched": True}
    agent.act(m, 2)
    assert agent.mode == "cleanup"                            # his D6 lies there: take it back
    m["player"] |= {"active": 105}
    m["pickups"][0] |= {"sub": NOTCHED_AXE}
    agent.act(m, 3)
    assert agent.mode == "navigate"


def test_a_question_mark_he_already_touched_is_left_alone():
    agent = AgentController("play")                           # a mod that can't tell `touched`
    m = obs(pickups=[pickup(7, 4, 100, BOOK)], doors=[door(0, 2, 1)], room_=BLIND)
    agent.act(m, 1)
    assert agent.mode == "cleanup"
    m["player"]["active"] = BOOK
    agent.act(m, 2)
    assert agent.mode == "navigate"
