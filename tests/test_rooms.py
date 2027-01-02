"""Special rooms, machines and beggars (TASKS S14)."""

from __future__ import annotations

import math

import pytest

from agent.controller import AgentController
from agent.machines import Machines
from agent.room_controller import ItemPolicy
from agent.rooms import Rooms, walls_to
from agent.shopping import Shopping
from agent.strategy.options import Decision, Option
from agent.strategy.rules import ValueChooser
from agent.strategy.scripted import TRAPDOOR_WAIT, ScriptedStrategy
from agent.world import World
from tests.fixtures import G0, npc, tile_center
from tests.test_abilities import Sim, agent_act, door, obs, pickup, play

HEARTS = {"hearts": 6, "max_hearts": 6}
POLICY = ItemPolicy.load()
SPIKES = {(7, 4): (8, 0, 0)}
CURSE, CHALLENGE, LIBRARY, SACRIFICE, SECRET, VAULT = 10, 11, 12, 13, 7, 20
CELL = 84                       # map cell of the room he is in; +1 is the one to the right


def slot(col, row, var, **over):
    x, y = tile_center(col, row)
    return {"x": x, "y": y, "vx": 0, "vy": 0, "size": 13, "var": var, "sub": 0, "coll": 4, **over}


def ask(player=None, steps=1, strategy=None, **kw):
    """The goal in one room of a floor whose boss room is at slot 0 and is all he knows."""
    s = strategy or ScriptedStrategy(POLICY.allowed_rooms, POLICY)
    w = World()
    w.update(obs(player={**HEARTS, **(player or {})}, **kw))
    for r in (51, 52):                                       # treasure room and shop: been there
        if r in w.floor.rooms:
            w.floor.rooms[r].visited = True
    return s.goal(w, steps), s, w


def with_boss(*doors):
    return [door(0, 50, 5, cell=CELL - 1), *doors]


def known_floor(*doors):
    """Boss, treasure and shop known: phase "boss"."""
    return with_boss(door(1, 51, 4, cell=CELL - 13), *doors)


# ------------------------------------------------------------------ what he can know

def test_a_miniboss_door_looks_like_any_other():
    w = World()
    w.update(obs(doors=[door(2, 7, 6)]))
    assert w.doors[0].target_type == 1 and w.floor.rooms[7].type == 1
    w.update(obs(doors=[door(2, 7, 6) | {"target_visited": 1}]))
    assert w.doors[0].target_type == 6


def test_the_miniboss_room_is_explored_like_a_normal_one():
    goal, *_ = ask(doors=[door(2, 7, 6)])
    assert (goal.kind, goal.slot) == ("door", 2)


def test_from_a_secret_room_the_walls_are_just_walls():
    w = World()
    shut = door(2, 7, LIBRARY, open_=False, locked=False)
    w.update(obs(room_={"type": SECRET}, doors=[door(0, 5), shut]))
    assert set(w.floor.rooms) == {1, 5}
    w.update(obs(room_={"type": SECRET}, doors=[door(0, 5), shut | {"open": True}]))
    assert w.floor.rooms[7].type == LIBRARY


def test_a_challenge_room_is_not_clear_while_waves_come():
    w = World()
    w.update(obs(room_={"type": CHALLENGE, "ambush": True}))
    assert not w.room_clear


# ------------------------------------------------------------------ going in

def _visit(kind, player=None, around=0, spare=0, stage=3, locked=False, **kw):
    w = World()
    w.update(obs(player={**HEARTS, **(player or {})}, stage=stage,
                 doors=[door(2, 7, kind, open_=not locked, locked=locked)]))
    return Rooms().visit(w, 7, spare, around, **kw)


@pytest.mark.parametrize("hearts, around, fly, wanted", [
    (6, 0, False, False),       # his third heart is worth more than a visit
    (6, 2, False, True),        # ... but not if a heart lies around to get it back
    (8, 0, False, True),
    (4, 9, False, True),        # what lies around makes it cheap
    (2, 9, False, False),       # never his last heart
    (7, 0, True, True),         # flying in costs half
])
def test_curse_room(hearts, around, fly, wanted):
    v = _visit(CURSE, {"hearts": hearts, "max_hearts": hearts, "can_fly": fly}, around, stage=2)
    assert v.wanted is wanted and v.cost == {"health": 1 if fly else 2}


def test_curse_room_through_a_wall_is_free():
    assert _visit(CURSE, {"hearts": 2}, by_wall=True).wanted


@pytest.mark.parametrize("fly", (False, True))
def test_no_curse_rooms_from_stage_7_on(fly):
    rich = {"hearts": 12, "max_hearts": 12, "can_fly": fly}
    assert _visit(CURSE, rich, stage=1).wanted and not _visit(CURSE, rich, stage=7).wanted
    assert _visit(CURSE, rich, stage=7, by_wall=True).wanted


@pytest.mark.parametrize("player, stage, wanted", [
    ({"hearts": 8, "max_hearts": 8, "bombs": 1, "keys": 1}, 3, True),
    ({"hearts": 7, "max_hearts": 8, "soul": 0, "bombs": 1, "keys": 1}, 3, False),   # door shut
    ({"bombs": 1, "keys": 1}, 3, False),
    ({"bombs": 0, "keys": 1}, 3, True),                      # needs what may be in the chests
    ({"hearts": 8, "max_hearts": 8}, 4, False),              # a boss one
    ({"hearts": 2, "card": 31}, 4, True),                    # ... but he can teleport out
    ({"hearts": 6, "card": 31}, 4, False),
])
def test_challenge_room(player, stage, wanted):
    assert _visit(CHALLENGE, player, stage=stage).wanted is wanted


def test_locked_rooms_take_spare_keys():
    assert _visit(LIBRARY, spare=1, locked=True).wanted
    assert not _visit(LIBRARY, spare=0, locked=True).wanted
    assert _visit(20, spare=2, locked=True).cost == {"keys": 2}
    assert not _visit(20, spare=1, locked=True).wanted


def test_boss_rush_only_with_a_way_out():
    assert not _visit(17, {"hearts": 6}).wanted
    assert _visit(17, {"active": 44, "active_charge": 2, "active_max": 2}).wanted
    assert not _visit(17, {"active": 44, "active_charge": 1, "active_max": 2}).wanted


def test_sacrifices_go_as_far_as_they_pay():
    s = {"hearts": 16, "max_hearts": 16}
    assert Rooms().sacrifices(s, 0, 0, 1) == 7               # and never an eighth
    assert Rooms().sacrifices(s, 0, 7, 1) == 0
    assert Rooms().sacrifices(s, 0, 0, 7) == 0               # deep down nothing there is worth it
    assert Rooms().sacrifices({"hearts": 6, "max_hearts": 6}, 0, 0, 1) == 0
    assert Rooms().sacrifices({"hearts": 6, "max_hearts": 6}, 0, 5, 1) == 2     # the good ones
    assert Rooms().sacrifices({"hearts": 2, "max_hearts": 6}, 9, 5, 1) == 0     # his last heart


def test_hearts_lying_about_pay_for_a_sacrifice_only_once():
    """7 uses take 14 half hearts: he has 6, so the floor must give the other 8 and some more."""
    s = {"hearts": 4, "max_hearts": 4, "soul": 2}
    assert Rooms().sacrifices(s, 8, 0, 1) < 7
    assert Rooms().sacrifices(s, 14, 0, 1) == 7


def test_soul_hearts_are_dearer_on_the_spikes():
    soul = {"hearts": 6, "max_hearts": 6, "soul": 6}
    assert Rooms().sacrifices(soul, 0, 0, 3) == 0
    assert Rooms().sacrifices(soul, 0, 5, 1) > 0             # one more and he has the reward


def test_the_room_errand_comes_before_the_boss():
    doors = known_floor(door(2, 7, CURSE, cell=CELL + 1))
    strong = {"hearts": 10, "max_hearts": 10}
    goal, *_ = ask(strong, stage=2, doors=[*doors, door(3, 52, 2)], coins=0)
    assert (goal.kind, goal.slot, goal.why) == ("door", 2, "room")
    goal, *_ = ask({"hearts": 4}, stage=2, doors=[*doors, door(3, 52, 2)])
    assert goal.slot == 0                                    # too weak: the boss


def test_no_way_leads_through_a_curse_room():
    s, w = ScriptedStrategy(POLICY.allowed_rooms, POLICY), World()
    w.update(obs(room=7, room_={"type": CURSE}, cell=CELL + 1, doors=[door(0, 1), door(2, 8)]))
    w.update(obs(room=1, doors=[door(2, 7, CURSE)]))
    first_hop, _ = s._bfs(w)
    assert 7 in first_hop and 8 not in first_hop


def test_without_abilities_no_special_rooms():
    s = ScriptedStrategy(POLICY.allowed_rooms)
    goal, *_ = ask({"hearts": 12, "max_hearts": 12}, strategy=s, doors=[door(2, 7, CURSE)])
    assert goal.kind == "idle"


def test_a_planetarium_is_visited_with_a_key():
    d = door(2, 7, 24, open_=False, locked=True)
    assert ask({"keys": 1}, doors=[d])[0].slot == 2
    assert ask({"keys": 0}, doors=[d])[0].kind == "idle"


def test_the_whole_floor_is_seen_first_when_healthy():
    doors = [*known_floor(door(2, 9)), door(3, 52, 2)]
    assert ask(doors=doors)[0].slot == 2
    assert ask({"hearts": 4}, doors=doors)[0].slot == 0


# ------------------------------------------------------------------ bombs

def test_a_bedroom_door_takes_two_bombs():
    s = ScriptedStrategy(POLICY.allowed_rooms, POLICY)
    kw = {"strategy": s, "stage": 3,
          "doors": [*known_floor(door(2, 7, 18, open_=False, locked=True)), door(3, 52, 2)]}
    hurt = {"hearts": 2, "max_hearts": 6}
    assert ask({**hurt, "bombs": 2}, **kw)[0].why != "bedroom"
    goal, _, w = ask({**hurt, "bombs": 3}, **kw)
    assert (goal.kind, goal.why, goal.tile) == ("bomb", "bedroom", (13, 4))
    s.report("bombed", w, goal)
    goal, _, w = ask({**hurt, "bombs": 2}, **kw)
    assert goal.why == "bedroom"
    s.report("bombed", w, goal)
    assert ask({**hurt, "bombs": 1}, **kw)[0].why != "bedroom"


def test_a_curse_room_is_bombed_into_from_the_secret_room():
    s, w = ScriptedStrategy(POLICY.allowed_rooms, POLICY), World()
    p = {**HEARTS, "bombs": 3}
    # The curse room (cell 72) was seen from its left neighbor and lies above the secret one.
    w.update(obs(player=p, room=1, cell=71, doors=[door(2, 7, CURSE, cell=72)]))
    w.update(obs(player=p, room=5, cell=85, room_={"type": SECRET}, doors=[
        door(0, 1, cell=84), door(1, 7, CURSE, open_=False, cell=72)]))
    assert [r for r, _ in walls_to(w, 5)] == [7]
    first_hop, dist = s._bfs(w)
    (o,) = s._ways_in(w, [5], first_hop, dist, 3, 0)
    assert (o.plan.kind, o.plan.tile, o.plan.aim) == ("bomb", (7, 1), (7, 0))
    # Once it is open, that is the way in.
    w.update(obs(player=p, room=5, cell=85, room_={"type": SECRET}, doors=[
        door(0, 1, cell=84), door(1, 7, CURSE, cell=72)]))
    assert s._bfs(w)[0][7] == 1
    assert not s._ways_in(w, [5], first_hop, dist, 3, 0)


# ------------------------------------------------------------------ machines and beggars

def _plays(var, player=None, phase="boss", around=0, stage=3, given=None, **kw):
    w = World()
    w.update(obs(player={**HEARTS, **(player or {})}, stage=stage, slots=[slot(7, 2, var)], **kw))
    m = Machines(Shopping(POLICY), Rooms().conf)
    return [(p.what, p.spend) for p in m.plays(w, w, phase, around, given)]


@pytest.mark.parametrize("var, player, kw, plays", [
    (4, {"coins": 20}, {}, []),                              # five to spare: no payout in sight
    (4, {"coins": 21}, {}, [("coins", 6)]),
    (4, {"coins": 16}, {"given": {(7, 2): 6}}, [("coins", 1)]),
    (4, {"coins": 8}, {"stage": 7}, [("coins", 8)]),         # nothing left to save for
    (13, {"coins": 30}, {}, []),                             # no active to charge
    (13, {"coins": 30, "active": 105, "active_max": 6}, {}, [("coins", 10)]),
    (3, {"coins": 20}, {}, []),
    (3, {"coins": 30}, {}, [("coins", 10)]),
    (3, {"coins": 7, "hearts": 2}, {}, [("coins", 7)]),      # desperate for a soul heart
    (2, {}, {}, []),                                         # not just because
    (2, {}, {"around": 2}, [("hearts", 2)]),                 # hearts that would go to waste
    (2, {"hearts": 4}, {"around": 2}, []),
    (2, {}, {"around": 9, "stage": 7}, []),                  # a heart is worth too much down there
    (2, {"coins": 45}, {"around": 6}, []),                   # plenty of coins: none for hearts
    (17, {}, {"around": 6}, [("hearts", 4)]),
    (5, {}, {"around": 9}, []),                              # he can't see it through
    (5, {"hearts": 10, "max_hearts": 10}, {"around": 7}, [("hearts", 7)]),
    (5, {"hearts": 10, "max_hearts": 10}, {"around": 2, "given": {(7, 2): 6}}, [("hearts", 4)]),
    (7, {"keys": 5}, {"phase": "leave"}, []),
    (7, {"golden_key": True}, {"phase": "leave"}, [("keys", 1)]),
    (7, {"golden_key": True}, {}, []),                       # the last thing on a floor
    (9, {"golden_bomb": True}, {"phase": "leave"}, [("bombs", 1)]),
    (1, {"coins": 99}, {}, []), (6, {"coins": 99}, {}, []), (15, {}, {"around": 9}, []),
    (16, {"coins": 99}, {}, []), (8, {"coins": 99}, {}, []),
    (10, {"coins": 30}, {}, []),                             # nothing here to reroll
    (10, {"coins": 30}, {"pickups": [pickup(5, 5, 100, 258)]}, [("coins", 10)]),   # blocklisted
])
def test_what_to_give(var, player, kw, plays):
    assert _plays(var, player, **kw) == plays


def test_blood_for_an_item_he_can_nearly_pay():
    w = World()
    rich = {"hearts": 10, "max_hearts": 10, "coins": 11}
    w.update(obs(player=rich, room=2, room_={"type": 2}, stage=3, pickups=[
        pickup(7, 4, 100, 4, price=15)]))                    # Cricket's Head
    w.update(obs(player=rich, room=1, stage=3, slots=[slot(7, 2, 2)]))
    m = Machines(Shopping(POLICY), Rooms().conf)
    assert [(p.spend, p.why) for p in m.plays(w, w, "boss", 0)] == [(3, "to buy")]


class SlotSim(Sim):
    """A machine that takes one of `what` per bump, and spikes that hurt."""

    def __init__(self, msg, cells, tile, what="coins", stock=99):
        super().__init__(msg, cells, tile)
        self.what, self.stock, self.next, self.taken, self.hurt = what, stock, 0, 0, 0

    def solid(self, x, y):
        for m in self.msg["slots"]:
            if math.dist((m["x"], m["y"]), (x, y)) < 24:
                p = self.msg["player"]
                if self.frame >= self.next and p[self.what] > 0 and self.stock:
                    p[self.what] -= 1
                    self.next, self.taken, self.stock = self.frame + 30, self.taken + 1, (
                        self.stock - 1)
                    if not self.stock:
                        self.msg["slots"].remove(m)
                return True
        return super().solid(x, y)

    def step(self, *a):
        super().step(*a)
        t = round((self.x - G0[0]) / 40), round((self.y - G0[1]) / 40)
        if self.cells.get(t, (0,))[0] == 8 and self.frame >= self.next:
            self.msg["player"]["hearts"] -= 2
            self.next, self.hurt = self.frame + 60, self.hurt + 1


def _run(sim, steps=900):
    agent = AgentController("play")
    left = play(sim, agent_act(agent), steps, lambda: sim.x > G0[0] + 13.2 * 40)
    return agent, left < steps


BOSS_DOOR = [door(2, 50, 5)]


def test_he_gives_a_beggar_what_he_can_spare_and_goes_on():
    sim = SlotSim(obs(player={**HEARTS, "coins": 23}, doors=BOSS_DOOR, stage=3,
                      slots=[slot(4, 4, 4)]), {}, (7, 5))
    _, out = _run(sim)
    assert out and sim.taken == 8 and sim.msg["player"]["coins"] == 15


def test_a_beggar_that_leaves_is_done():
    sim = SlotSim(obs(player={**HEARTS, "coins": 40}, doors=BOSS_DOOR, stage=3,
                      slots=[slot(4, 4, 4)]), {}, (7, 5), stock=3)
    _, out = _run(sim)
    assert out and sim.taken == 3


def test_a_machine_that_takes_nothing_does_not_hold_him_up():
    sim = SlotSim(obs(player={**HEARTS, "coins": 40}, doors=BOSS_DOOR, stage=3,
                      slots=[slot(4, 4, 4)]), {}, (7, 5), stock=0)
    agent, out = _run(sim)
    assert out and agent.room.counts["play_failed"] <= 1


def test_seven_sacrifices_and_no_more():
    sim = SlotSim(obs(player={"hearts": 20, "max_hearts": 20}, room_={"type": SACRIFICE},
                      doors=BOSS_DOOR, stage=3, slots=[]), SPIKES, (4, 5))
    agent, out = _run(sim, 1500)
    assert out and sim.hurt == 7 and agent.strategy.taps[1] == 7


def test_waiting_on_the_spikes_is_not_being_stuck():
    class Slow(SlotSim):
        """Like the game: keys work a step late, and a hit protects for 2 s."""
        keys = (0, 0, ())

        def step(self, *a):
            n = self.hurt
            super().step(*self.keys)
            self.keys = a
            if self.hurt > n:
                self.next = self.frame + 120
    sim = Slow(obs(player={"hearts": 20, "max_hearts": 20}, room_={"type": SACRIFICE},
                   doors=BOSS_DOOR, stage=3, slots=[]), SPIKES, (4, 5))
    _, out = _run(sim, 1500)
    assert out and sim.hurt == 7


def test_no_sacrifice_without_the_health():
    sim = SlotSim(obs(player=HEARTS, room_={"type": SACRIFICE}, doors=BOSS_DOOR, stage=3,
                      slots=[]), SPIKES, (4, 5))
    _, out = _run(sim)
    assert out and sim.hurt == 0


# ------------------------------------------------------------------ books, beds, ways out

class BookSim(Sim):
    """Pedestals that swap actives."""
    seen: list = None

    def step(self, *a):
        super().step(*a)
        self.seen, p = self.seen or [], self.msg["player"]
        self.lag = getattr(self, "lag", 0) - 1
        p["holding"] = self.lag > 0
        for pk in self.msg["pickups"]:
            if math.dist((pk["x"], pk["y"]), (self.x, self.y)) < 20 and pk["sub"] and self.lag < 0:
                pk["sub"], p["active"] = p["active"], pk["sub"]
                pk["touched"], self.lag = True, 15
                p["active_charge"], p["active_max"] = 0, 6
                self.seen.append(p["active"])


def test_three_books_and_his_own_active_back():
    sim = BookSim(obs(player={**HEARTS, "active": 105, "active_max": 6}, stage=3,
                      room_={"type": LIBRARY}, doors=BOSS_DOOR, pickups=[
                          pickup(4, 2, 100, 65), pickup(7, 2, 100, 33), pickup(10, 2, 100, 287),
                          pickup(10, 6, 100, 282)]), {}, (3, 6))
    _, out = _run(sim)
    assert out and len(set(sim.seen) & {65, 33, 287, 282}) == 3
    assert sim.msg["player"]["active"] == 105


def test_his_own_active_back_from_a_book_worth_almost_as_much():
    # The D6 (7) for Book of Belial (6), the third book.
    sim = BookSim(obs(player={**HEARTS, "active": 105, "active_max": 6}, stage=3,
                      room_={"type": LIBRARY}, doors=BOSS_DOOR, pickups=[
                          pickup(4, 2, 100, 65), pickup(7, 2, 100, 33), pickup(10, 2, 100, 34)]),
                  {}, (3, 6))
    _, out = _run(sim)
    assert out and len(set(sim.seen) & {65, 33, 34}) == 3
    assert sim.msg["player"]["active"] == 105


def test_he_sleeps_once():
    bed = pickup(5, 4, 380, 0)
    sim = Sim(obs(player={"hearts": 1, "max_hearts": 8}, room_={"type": 18}, doors=BOSS_DOOR,
                  stage=3, pickups=[bed]), {}, (9, 5))
    agent, out = _run(sim)
    assert out and agent.room.beds == {(3, 1)}


@pytest.mark.parametrize("kind", [3, 22])
def test_the_trapdoor_is_the_way_out_of_an_error_room(kind):
    goal, *_ = ask(cells={(7, 2): (17, 1, 0)}, room_={"type": kind})
    assert goal.kind == "trapdoor"


def test_out_of_a_crawl_space_the_way_he_came():
    sim = Sim(obs(player=HEARTS, room_={"type": 16}), {}, (2, 1))
    agent = AgentController("play")
    act = agent_act(agent)
    act(sim.obs(), 0)
    sim.x, sim.y = tile_center(9, 7)
    left = play(sim, act, 200, lambda: abs(sim.x - tile_center(2, 1)[0]) < 12
                and sim.y < tile_center(2, 1)[1] + 5)
    assert left < 200


def test_he_keeps_off_a_hatch():
    cells = {(7, r): (18, 1, 0) for r in range(1, 8) if r != 1}
    sim = Sim(obs(player=HEARTS, doors=BOSS_DOOR, stage=3), cells, (4, 5))
    agent, on = AgentController("play"), []
    act = agent_act(agent)

    def out():
        on.append((round((sim.x - G0[0]) / 40), round((sim.y - G0[1]) / 40)) in cells)
        return sim.x > G0[0] + 13.2 * 40
    assert play(sim, act, 500, out) < 500 and not any(on)


def test_a_secret_room_opened_from_one_side_is_no_way_in_from_the_others():
    """12-24, `20261224-022925-p8125` stage 5: on the way to the boss he pushed against the wall
    of a secret room he had been in, from the room on its other side, until the door failed."""
    w, secret = World(), lambda s, open_: door(s, 6, type_=SECRET, open_=open_)
    w.update(obs(room=19, doors=[secret(1, True), door(2, 0, type_=5)]))
    w.update(obs(room=6, room_={"type": SECRET}, doors=[
        door(3, 19), door(0, 12, open_=False)]))
    w.update(obs(room=12, doors=[secret(2, False), door(3, 13)]))
    assert set(w.floor.rooms[12].doors) == {3}
    w.update(obs(room=19, clear=False, doors=[secret(1, False), door(2, 0, type_=5)]))
    assert set(w.floor.rooms[19].doors) == {1, 2}            # shut for a fight, but it is there


def _fell(sim, agent, steps=500, until=lambda: False):
    """Steps until `until`, or None if he came near a trapdoor before that."""
    act, holes = agent_act(agent), [t for t, k in sim.cells.items() if k[0] == 17]
    fell = lambda: any(math.dist((sim.x, sim.y), tile_center(*t)) < 20 for t in holes)  # noqa: E731
    n = play(sim, act, steps, lambda: until() or fell())
    return None if fell() or n == steps else n


def test_he_does_not_fall_down_a_trapdoor_on_the_way_to_a_shopkeeper():
    """12-24, `20261224-013602-p8125` stage 5: he had seen 4 rooms of the floor."""
    keeper = npc(7, 3, type=17, active=False, vuln=False, hp=5, max_hp=5)
    sim = Sim(obs(player={**HEARTS, "bombs": 12}, npcs=[keeper], stage=5,
                  doors=[door(3, 9, cell=CELL + 13)]),
              {(7, 4): (17, 1, 0)}, (7, 7))
    agent = AgentController("play")
    assert _fell(sim, agent, until=lambda: sim.msg["player"]["bombs"] < 12)
    assert agent.goal.why == "keeper"


def test_he_collects_what_the_boss_left_before_he_goes_down():
    """He fell in with pickups left on 68 of 621 floors: they lay beyond the trapdoor."""
    sim = Sim(obs(player=HEARTS, room=0, room_={"type": 5}, doors=[],
                  pickups=[pickup(7, 1, 10, 3), pickup(7, 2, 30, 1)]),
              {(7, 2): (17, 1, 0)}, (7, 6))
    agent = AgentController("play")
    heart = tile_center(7, 1)
    assert _fell(sim, agent, until=lambda: math.dist((sim.x, sim.y), heart) < 20)
    sim.msg["pickups"] = [pickup(7, 2, 30, 1)]               # one in the hole doesn't hold him
    act = agent_act(agent)
    assert play(sim, act, 200, lambda: math.dist((sim.x, sim.y), tile_center(7, 2)) < 8) < 200


def test_a_trapdoor_in_the_way_out_does_not_shut_him_in():
    cells = {(7, r): (2, 1, 3) for r in range(1, 8)} | {(7, 4): (17, 1, 0)}
    sim = Sim(obs(player=HEARTS, doors=BOSS_DOOR, stage=3), cells, (4, 5))
    agent = AgentController("play")
    assert play(sim, agent_act(agent), 500, lambda: sim.x > G0[0] + 13.2 * 40) < 500


def test_he_walks_around_a_cursed_penny():
    """`20261224-022925-p8125` stage 2: it lay between the boss's coins, and each coin after it
    sent him to another room. He never got into the deal room."""
    sim = Sim(obs(player=HEARTS, room=0, room_={"type": 5}, doors=[],
                  pickups=[pickup(9, 6, 20, 1), pickup(10, 6, 350, 172)]), {}, (12, 6))
    agent, near = AgentController("play"), []
    act = agent_act(agent)

    def there():
        near.append(math.dist((sim.x, sim.y), tile_center(10, 6)))
        return math.dist((sim.x, sim.y), tile_center(9, 6)) < 20
    assert play(sim, act, 200, there) < 200 and min(near) > 24


@pytest.mark.parametrize("var", (70, 300))
@pytest.mark.parametrize("held", ({"card": 5}, {"pill": 3}, {}))
def test_he_does_not_swap_his_card_by_walking_over_another(var, held):
    sim = Sim(obs(player={**HEARTS, "card": 0, "pill": 0, **held}, room=0, room_={"type": 5},
                  doors=[], pickups=[pickup(9, 6, 20, 1), pickup(10, 6, var, 7)]), {}, (12, 6))
    agent, near = AgentController("play"), []
    agent.room.use = None                            # not even to use his own first
    act = agent_act(agent)

    def there():
        near.append(math.dist((sim.x, sim.y), tile_center(10, 6)))
        return math.dist((sim.x, sim.y), tile_center(9, 6)) < 20 or not held and near[-1] < 24
    assert play(sim, act, 200, there) < 200
    assert (min(near) > 24) == bool(held)


@pytest.mark.parametrize("kind, stage, hearts, press", [
    (CHALLENGE, 4, 6, True), (CHALLENGE, 3, 6, False), (CHALLENGE, 3, 3, True), (17, 6, 6, True)])
def test_he_teleports_out_of_the_waves(kind, stage, hearts, press):
    agent = AgentController("play")
    agent.act(obs(player={**HEARTS, "hearts": hearts, "card": 31}, stage=stage,
                  room_={"type": kind, "ambush": True}, clear=False, npcs=[npc(3, 3)]), 1)
    assert (agent.presses() == ["pillcard"]) is press


@pytest.mark.parametrize("abilities", [True, False])
def test_no_treasure_hunt_where_there_is_no_treasure_room(abilities):
    """Womb, 3 of v25's runs: he had seen the boss door, went on exploring and died there."""
    for stage, slot in ((6, 0), (7, 2)):
        agent = AgentController("play", abilities=abilities)
        agent.act(obs(player={"hearts": 12, "max_hearts": 12}, stage=stage,
                      doors=[door(0, 60, cell=CELL - 13), door(2, 50, 5, cell=CELL + 1)]), 1)
        assert (agent.goal.kind, agent.goal.slot) == ("door", slot)


# ---------------------------------------------------------------- Cathedral or Sheol

HOLE, BEAM = (6, 4), tile_center(8, 4)


def _exits(photo="", stage=8, hole=True, lights=(BEAM,)):
    """A cleared boss room after It Lives, with the way down and the way up."""
    msg = obs(player={**HEARTS, "polaroid": photo == "polaroid", "negative": photo == "negative"},
              room=0, room_={"type": 5}, doors=[], stage=stage,
              cells={HOLE: (17, 1, 0)} if hole else {})
    if lights is not None:                                   # None: a mod before 0.4.1
        msg["lights"] = [{"x": x, "y": y} for x, y in lights]
    return Sim(msg, {HOLE: (17, 1, 0)} if hole else {}, (7, 6))


@pytest.mark.parametrize("stage", [8, 9])
@pytest.mark.parametrize("photo, up", [("polaroid", True), ("negative", False), ("", False)])
def test_the_photo_decides_between_cathedral_and_sheol(photo, up, stage):
    """The user's rule (12-24). He took the Polaroid and went down to Sheol, 3 runs of 3."""
    sim = _exits(photo, stage)
    want, other = (BEAM, tile_center(*HOLE)) if up else (tile_center(*HOLE), BEAM)
    act, near = agent_act(AgentController("play")), []

    def there():
        near.append(math.dist((sim.x, sim.y), other))
        return math.dist((sim.x, sim.y), want) < 8
    assert play(sim, act, 300, there) < 300
    assert min(near) > 20                                    # not into the other one on the way


def test_with_the_polaroid_he_waits_for_the_beam_but_not_forever():
    agent, sim = AgentController("play"), _exits("polaroid", lights=())
    agent.act(sim.msg, 1)
    assert agent.goal.kind == "idle"
    agent.act(sim.msg, 1 + TRAPDOOR_WAIT)
    assert agent.goal.kind == "trapdoor"
    for curses, goal in ((0, "trapdoor"), (2, "idle")):      # Womb I, and both Wombs in one
        agent, sim = AgentController("play"), _exits("polaroid", stage=7, lights=())
        sim.msg["room"]["curses"] = curses
        agent.act(sim.msg, 1)
        assert agent.goal.kind == goal
    agent, sim = AgentController("play"), _exits("polaroid", lights=None)
    agent.act(sim.msg, 1)
    assert agent.goal.kind == "trapdoor"                     # this mod can't show him a beam


def test_a_beam_is_a_way_on_when_there_is_no_trapdoor():
    agent, sim = AgentController("play"), _exits("negative", hole=False)
    agent.act(sim.msg, 1)
    assert agent.goal.kind == "idle"                         # Sheol: give the trapdoor time
    agent.act(sim.msg, 1 + TRAPDOOR_WAIT)
    assert agent.goal.kind == "beam"


# ------------------------------------------------------------------ getting out of a curse room

def _curse_exit(player, hole=True, leads_on=True, stage=7, failed=False):
    """YVD9 12ZL, stage 7: from room 5 through the secret room (7) and the wall he blew into the
    curse room (9), whose own door (slot 2) goes to room 10. The boss room is beyond room 10."""
    s, w = ScriptedStrategy(POLICY.allowed_rooms, POLICY), World()
    p = {**HEARTS, "max_hearts": 10, **player}
    w.update(obs(player=p, stage=stage, room=10,
                 doors=[door(0, 9, CURSE), door(1, 5), door(2, 50, 5, cell=CELL - 1)]))
    w.update(obs(player=p, stage=stage, room=5, doors=[door(3, 10), door(2, 7, SECRET)]))
    ways = [door(2, 9, CURSE), *([door(0, 5, cell=CELL - 1)] if leads_on else [])]
    if hole:
        w.update(obs(player=p, stage=stage, room=7, room_={"type": SECRET}, doors=ways))
    w.update(obs(player=p, stage=stage, room=9, room_={"type": CURSE},
                 doors=[door(2, 10), *([door(0, 7, SECRET)] if hole else [])]))
    if failed:
        s.blacklist.add((9, 0))
    return s, w


@pytest.mark.parametrize("player", [{"hearts": 1}, {"hearts": 10}, {"hearts": 10, "can_fly": True}])
def test_out_of_a_curse_room_by_the_hole(player):
    s, w = _curse_exit(player)
    first_hop, _ = s._bfs(w)
    assert set(first_hop.values()) == {0} and 50 in first_hop       # still a way to the boss
    goal = s.goal(w, 1)
    assert (goal.kind, goal.slot) == ("door", 0)


@pytest.mark.parametrize("player, stage, leaves", [
    ({"hearts": 1}, 2, False),                  # the door takes 1 up to stage 6 ...
    ({"hearts": 2}, 2, True),
    ({"hearts": 2}, 7, False),                  # ... and 2 from stage 7
    ({"hearts": 3}, 7, True),
    ({"hearts": 1, "soul": 2}, 7, True),        # soul hearts count
    ({"hearts": 2, "can_fly": True}, 7, False),  # flying out costs the same
])
def test_never_a_curse_door_that_kills(player, stage, leaves):
    s, w = _curse_exit(player, hole=False, stage=stage)
    goal = s.goal(w, 1)
    assert (goal.kind, goal.slot) == (("door", 2) if leaves else ("idle", -1))
    assert s.rooms.trapped(w) is not leaves


@pytest.mark.parametrize("kw", [{"leads_on": False}, {"failed": True}])
def test_the_curse_door_when_the_hole_is_no_way_out(kw):
    s, w = _curse_exit({"hearts": 6}, **kw)
    assert s._bfs(w)[0][50] == 2


@pytest.mark.parametrize("held, press", [
    ({"card": 10}, "pillcard"),                              # The Hermit, as in the run
    ({"active": 44, "active_charge": 2, "active_max": 2}, "item"),
    ({"card": 40}, None),                                    # no way out in that one
    ({}, None),
])
def test_he_teleports_out_when_the_curse_door_would_kill(held, press):
    agent = AgentController("play")
    agent.act(obs(player={**HEARTS, "hearts": 2, **held}, stage=7, room_={"type": CURSE},
                  doors=[door(2, 10)]), 1)
    assert agent.presses() == ([press] if press else [])


def test_no_teleport_while_the_curse_door_is_safe():
    agent = AgentController("play")
    agent.act(obs(player={**HEARTS, "hearts": 3, "card": 10}, stage=7, room_={"type": CURSE},
                  doors=[door(2, 10)]), 1)
    assert agent.presses() == []


# ------------------------------------------------------------------ after a revive (S34)

RIGHT, LEFT = door(2, 2, cell=CELL + 1), door(0, 6, cell=CELL - 1)


def _revived(left=True):
    """Room 2, on the right, leads on to room 4 and costs him a life. With `left` there is
    also room 6 (been there), which leads on to room 7: as far, and a higher number."""
    s, w = ScriptedStrategy(POLICY.allowed_rooms, POLICY), World()
    ways = [RIGHT, LEFT] if left else [RIGHT]
    killer = (2, CELL + 1, False, [door(0, 1, cell=CELL), door(2, 4, cell=CELL + 2)])
    steps = [(1, CELL, True, ways)]
    if left:
        steps += [(6, CELL - 1, True, [door(2, 1, cell=CELL), door(0, 7, cell=CELL - 2)]),
                  (1, CELL, True, ways)]
    steps = [(*v, 6) for v in steps] + [(*killer, 4), (*killer, 0), (1, CELL, True, ways, 2)]
    for step, (room, cell, clear, doors, health) in enumerate(steps):
        w.update(obs(player={**HEARTS, "hearts": health}, room=room, cell=cell, clear=clear,
                     doors=doors))
        goal = s.goal(w, step)
    return goal, s, w


def test_the_room_that_killed_him_comes_last():
    goal, _, _ = _revived()
    assert (goal.kind, goal.target_room) == ("door", 7)


def test_he_goes_back_when_it_is_the_only_way_on():
    goal, _, _ = _revived(left=False)
    assert (goal.kind, goal.target_room) == ("door", 4)


def test_a_new_floor_forgets_who_killed_him():
    _, s, w = _revived()
    w.update(obs(player={**HEARTS, "hearts": 2}, stage=3, doors=[RIGHT]))
    s.goal(w, 20)
    assert not s.killers


def test_in_the_boss_room_it_does_not_go_back_the_other_way():
    """A dead boss is somewhere to go from the next room, so it is from in there too."""
    _, s, w = _revived()
    w.update(obs(player={**HEARTS, "hearts": 2}, room=8, cell=CELL + 13, type=5,
                 doors=[door(1, 1, cell=CELL)], room_={"type": 5}))
    w.floor.rooms[6].visited = w.floor.rooms[7].visited = True
    assert s.goal(w, 20).target_room != 4


# ------------------------------------------------------------------ errands at once (S37)

def _route(keys=4, bombs=3, boss=True, errands=(), phase="save"):
    """Which errand today's rules pick while a room is left to explore (None: they explore)."""
    state = {"stage": 3, "room": 1, "type": 1, "clear": True, "health": 6, "bombs": bombs,
             "keys": keys, "found_boss": boss, "found_treasure": True, "explore": True,
             "waited": False, "secret_tries": 0, "super_tries": 0, "explore_all": True,
             "phase": phase}
    options = [*errands, Option("goto", {"room": 2, "type": 1, "dist": 1, "slot": 0}),
               Option("wait")]
    i, _ = ValueChooser().choose(Decision("route", state, options))
    return options[i].args.get("errand")


def _room(kind=VAULT, dist=1, wanted=True, keys=2):
    return Option("goto", {"errand": "room", "room": 7, "type": kind, "dist": dist, "slot": 2,
                           "wanted": wanted}, {"keys": keys})


def _wall(room=1, touching=3, cell=(5, 5)):
    return Option("bomb", {"errand": "secret", "room": room, "dist": 0, "cell": list(cell),
                           "touching": touching}, {"bombs": 1})


def test_a_vault_next_door_is_opened_at_once_with_keys_to_spare():
    assert _route(errands=[_room()]) == "room"
    assert _route(keys=3, errands=[_room()]) is None              # treasure room and shop first
    assert _route(keys=3, errands=[_room(LIBRARY, keys=1)]) == "room"
    assert _route(errands=[_room(dist=2)]) is None                # no detour
    assert _route(errands=[_room(wanted=False)]) is None
    assert _route(keys=9, errands=[_room(CURSE, keys=0)]) is None      # may cost less later


def test_the_wall_of_the_one_likely_secret_room_is_bombed_at_once():
    assert _route(errands=[_wall(), _wall(touching=2, cell=(3, 3))]) == "secret"
    assert _route(errands=[_wall(), _wall(cell=(3, 3))]) is None       # which one? see more first
    assert _route(boss=False, errands=[_wall()]) is None               # it may touch the boss room
    assert _route(bombs=1, errands=[_wall()]) is None
    assert _route(errands=[_wall(room=4)]) is None                     # on his way past it
    assert _route(bombs=1, errands=[_wall()], phase="boss") is None
