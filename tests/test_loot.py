"""Chests, and bombs and keys spent on pickups he can't walk to (TASKS S16)."""

from __future__ import annotations

import math

import pytest

from agent.controller import AgentController
from agent.loot import Loot
from agent.room_controller import ItemPolicy
from agent.shopping import Shopping, reserved_keys
from agent.world import LASTING_FIRES, RoomMemory, World
from tests.fixtures import G0, npc, tile_center
from tests.test_abilities import (
    PIT,
    ROCK,
    Sim,
    agent_act,
    door,
    obs,
    pickup,
    play,
    plus_shape,
)

LOCK, METAL, POOP = (11, 0, 4), (3, 1, 3), (14, 0, 3)
COIN, KEY, BOMB, HEART, ITEM = 20, 30, 40, 10, 100
BROWN, STONE, SPIKED, ETERNAL, MIMIC, OLD, WOODEN, MEGA, GOLDEN, RED = (
    50, 51, 52, 53, 54, 55, 56, 57, 60, 360)
SPIKED_ROCK = (25, 1, 3)
POCKET = {(1, 2): ROCK, (2, 2): ROCK, (2, 1): ROCK}          # shuts off the corner tile (1, 1)


class LootSim(Sim):
    """Chests that take a key, key blocks, stone chests, and pickups that can be taken."""

    def __init__(self, msg, cells, player_tile, opens=True):
        super().__init__(msg, cells, player_tile)
        self.opens, self.opened, self.taken, self.touched, self.shut = opens, [], [], 0, 0

    def solid(self, x, y):
        t = round((x - G0[0]) / 40), round((y - G0[1]) / 40)
        if self.cells.get(t, (0, 0, 0))[0] == 11:
            if self._pay_key():
                del self.cells[t]
            return True
        return super().solid(x, y)

    def _pay_key(self):
        p = self.msg["player"]
        if p.get("golden_key"):
            return True
        if p["keys"] <= 0:
            return False
        p["keys"] -= 1
        return True

    def blow(self, x, y):
        super().blow(x, y)
        for pk in self.msg["pickups"]:
            if pk["var"] == STONE and pk["sub"] and math.dist((pk["x"], pk["y"]), (x, y)) < 80:
                pk["sub"] = 0
                self.opened.append(STONE)

    def step(self, move, shoot, presses):
        p = self.msg["player"]
        p["bombs"] += bool(p.get("golden_bomb"))             # free: this one is taken off again
        super().step(move, shoot, presses)
        p["bombs"] = 0 if p.get("golden_bomb") else p["bombs"]
        for pk in list(self.msg["pickups"]):
            if math.dist((pk["x"], pk["y"]), (self.x, self.y)) > 22 or not pk["sub"]:
                continue
            var = pk["var"]
            if var in (BROWN, WOODEN, RED, GOLDEN, OLD, ETERNAL, MEGA, SPIKED, MIMIC):
                self.touched += 1
                if var in (GOLDEN, OLD, ETERNAL, MEGA):
                    if not self.opens or self.frame < self.shut or not self._pay_key():
                        continue
                pk["sub"] = 1 if var == ETERNAL else 0       # that one shuts again ...
                if self.opened.count(ETERNAL) == 2:          # ... until it is gone
                    self.msg["pickups"].remove(pk)
                self.opened.append(var)
                self.shut = self.frame + 30
            elif var != STONE:
                self.msg["pickups"].remove(pk)
                self.taken.append(var)
                for kind, name in ((KEY, "keys"), (BOMB, "bombs"), (COIN, "coins")):
                    p[name] += var == kind


def _visit(player, pickups, cells=None, start=(7, 5), steps=700, opens=True, **kw):
    """One cleared room, with a way out at the right that he takes when he is done."""
    msg = obs(player={"hearts": 6, "max_hearts": 6, **player}, pickups=pickups,
              doors=kw.pop("doors", [door(2, 2)]), **kw)
    sim, agent = LootSim(msg, cells or {}, start, opens), AgentController("play")
    left = play(sim, agent_act(agent), steps, lambda: sim.x > G0[0] + 13.2 * 40)
    return sim, agent, left < steps


def _world(player=None, **kw):
    w = World()
    w.update(obs(player={"hearts": 6, "max_hearts": 6, **(player or {})}, **kw))
    return w


def _find(world, phase="boss", bombs=0, spare=0):
    return Loot(Shopping(ItemPolicy.load())).find(world, world, phase, bombs, spare)


SPIKED_ROCK = (25, 1, 3)


# ------------------------------------------------------------------ chests in the open

@pytest.mark.parametrize("var,keys,left", [
    (GOLDEN, 1, 0), (GOLDEN, 3, 2), (OLD, 1, 0), (ETERNAL, 3, 2), (RED, 0, 0), (WOODEN, 0, 0)])
def test_opens_a_chest(var, keys, left):
    sim, agent, out = _visit({"keys": keys}, [pickup(4, 3, var, 1)], stage=1)
    assert sim.opened == [var] and sim.msg["player"]["keys"] == left and out
    if var != WOODEN:                                # that one is taken like any pickup
        assert agent.room.counts["open_done"] == 1


@pytest.mark.parametrize("var,player", [
    (GOLDEN, {}), (ETERNAL, {"keys": 1}), (MEGA, {"keys": 3}), (RED, {"hearts": 2}),
    (SPIKED, {"keys": 5}), (MIMIC, {"keys": 5}), (58, {"keys": 5}), (STONE, {"keys": 5})])
def test_leaves_a_chest_and_walks_around_it(var, player):
    # On the straight way out.
    sim, _, out = _visit(player, [pickup(9, 4, var, 1)], start=(4, 4), stage=1)
    assert not sim.opened and not sim.touched and out


def test_a_chest_that_will_not_open_is_given_up():
    sim, agent, out = _visit({"keys": 2}, [pickup(4, 3, GOLDEN, 1)], stage=1, opens=False)
    assert out and agent.room.counts["open_failed"] == 1 and sim.touched


class FireSim(LootSim):
    """Fireplaces: solid until shot 4 times."""

    def solid(self, x, y):
        t = round((x - G0[0]) / 40), round((y - G0[1]) / 40)
        return (any(f["hp"] > 1 and tile_center(*t) == (f["x"], f["y"]) for f in self.msg["npcs"])
                or super().solid(x, y))

    def step(self, move, shoot, presses):
        dx, dy = {0: (0, 0), 1: (0, -1), 2: (1, 0), 3: (0, 1), 4: (-1, 0)}[shoot]
        for f in self.msg["npcs"]:
            fx, fy = (f["x"] - self.x), (f["y"] - self.y)
            if (shoot and f["var"] not in LASTING_FIRES and f["hp"] > 1
                    and fx * dx + fy * dy > 0 and abs(fx * dy - fy * dx) < 18):
                f["hp"] -= 1
                f["coll"] = 4 if f["hp"] > 1 else 0
                break
        super().step(move, shoot, presses)


@pytest.mark.parametrize("var", (0, 2))
def test_opens_a_red_chest_between_four_fires(var):
    """He paid a curse room's door and went out again without opening it (12-24, stage 10).
    Between blue ones (var 2) he can't get at it: no tear puts those out."""
    fires = [npc(c, r, type=33, var=var, hp=5.0, max_hp=5.0)
             for c, r in ((7, 3), (6, 4), (8, 4), (7, 5))]
    msg = obs(player={"hearts": 10, "max_hearts": 12}, pickups=[pickup(7, 4, RED, 1)],
              doors=[door(2, 2)], npcs=fires)
    sim, agent = FireSim(msg, {}, (1, 4)), AgentController("play")
    shot = []
    act = agent_act(agent)

    def watched(*a):
        out = act(*a)
        shot.append(agent.room.state.fire_job)
        return out

    left = play(sim, watched, 700, lambda: sim.x > G0[0] + 13.2 * 40)
    assert sim.opened == ([RED] if var == 0 else [])
    assert var == 0 or left < 200 and not any(shot)


def test_a_key_is_kept_for_a_locked_treasure_room():
    doors = [door(2, 2), door(1, 4, type_=4, locked=True)]
    for keys, opened in ((1, []), (2, [GOLDEN])):
        sim, _, _ = _visit({"keys": keys}, [pickup(4, 3, GOLDEN, 1)], doors=doors, steps=60)
        assert sim.opened == opened


def test_keys_reserved():
    w = _world({"keys": 1})
    assert reserved_keys(w, "save") == 1 and reserved_keys(w, "boss") == 0      # not found yet
    assert reserved_keys(_world({"keys": 1}, stage=1), "save") == 0             # never locked
    assert reserved_keys(_world({"keys": 1}, stage=7), "save") == 0             # there are none
    shop = Shopping(ItemPolicy.load())
    locked = [door(2, 2), door(0, 5, type_=2, locked=True)]
    assert shop.spare_keys(_world({"keys": 2, "coins": 9}, doors=locked), "boss") == 1
    assert shop.spare_keys(_world({"keys": 2, "coins": 0}, doors=locked), "boss") == 2
    assert shop.spare_keys(_world({"keys": 0, "golden_key": True}), "save") > 9


def test_bombs_a_stone_chest_with_a_bomb_to_spare():
    for bombs, opened in ((1, []), (2, [STONE])):
        sim, _, out = _visit({"bombs": bombs}, [pickup(4, 3, STONE, 1)])
        assert sim.opened == opened and out and min(sim.blast_dist, default=99) > 87


def test_goes_back_for_a_chest_before_the_boss():
    agent = AgentController("play")
    a = obs(player={"hearts": 6, "max_hearts": 6, "keys": 1}, room=1, cell=84,
            doors=[door(2, 2, cell=85)], pickups=[pickup(5, 4, GOLDEN, 1)])
    a["player"]["x"], a["player"]["y"] = tile_center(12, 4)
    agent.world.update(a)
    agent.strategy.stage = 2
    b = obs(player={"hearts": 6, "max_hearts": 6, "keys": 1}, room=2, cell=85,
            doors=[door(0, 1, cell=84), door(2, 3, type_=5, cell=86)])
    agent.world.floor.rooms[9] = RoomMemory(9, 4, visited=True, clear=True)
    agent.world.floor.rooms[8] = RoomMemory(8, 2, visited=True, clear=True)
    agent.act(b, 1)
    assert (agent.goal.why, agent.goal.target_room) == ("chest", 1)


# ------------------------------------------------------------------ behind rocks

@pytest.mark.parametrize("inside,bombs,goes", [
    ([(KEY, 1)], 2, True), ([(BROWN, 1)], 2, True), ([(ITEM, 7)], 2, True),
    ([(COIN, 1)], 2, False), ([(BOMB, 1)], 2, False), ([(HEART, 1)], 2, False),
    ([(KEY, 1)], 1, False), ([(ITEM, 7)], 1, True),          # the last one: a good item only
    ([(GOLDEN, 1)], 3, False), ([(SPIKED, 1)], 9, False), ([(KEY, 1)], 0, False)])
def test_what_is_worth_a_bomb(inside, bombs, goes):
    sim, agent, out = _visit({"bombs": bombs}, [pickup(1, 1, v, s) for v, s in inside], POCKET,
                             stage=1)
    assert bool(sim.blast_dist) == goes and out
    assert min(sim.blast_dist, default=99) > 87, "he was in the blast"
    if goes:
        assert sim.taken + sim.opened == [inside[0][0]]
        assert agent.room.counts["reach_done"] == 1


def test_no_bomb_for_a_heart_once_another_has_healed_him():
    """12-24, `20261224-003922-p8125` stage 2: he chose to bomb his way to a half heart, took
    another on the way there, and bombed on at full health."""
    halves = [pickup(1, 1, HEART, 2), pickup(6, 5, HEART, 2)]
    for lost, bombed in ((1, False), (2, True)):
        sim = LootSim(obs(player={"hearts": 6 - lost, "max_hearts": 6, "bombs": 9, "soul": 0},
                          pickups=[dict(h) for h in halves], doors=[door(2, 3, type_=5)]),
                      POCKET, (9, 5))
        agent = AgentController("play")
        agent.strategy._secret = lambda *a: []       # nothing else to bomb
        act, seen = agent_act(agent), set()
        for step in range(1, 300):
            sim.step(*act(sim.obs(), step))
            sim.msg["player"]["hearts"] = 6 - lost + sim.taken.count(HEART)
            seen.add(agent.goal.why)
            if sim.x > G0[0] + 13.2 * 40:
                break
        assert "reach" in seen and bool(sim.blast_dist) == bombed


def test_things_together_are_worth_a_bomb_that_none_is_alone():
    pocket = {**{(c, 2): ROCK for c in range(1, 5)}, (4, 1): ROCK}
    coins = [pickup(c, 1, COIN, 2) for c in (1, 2, 3)]       # nickels
    assert not _visit({"bombs": 2}, coins[:1], pocket)[0].blast_dist
    sim, _, out = _visit({"bombs": 2}, coins, pocket)
    assert len(sim.blast_dist) == 1 and sim.taken == [COIN] * 3 and out


def test_a_bomb_makes_a_bridge_to_a_pickup():
    cells = {(3, r): PIT for r in range(1, 8)}
    item = [pickup(1, 4, ITEM, 7)]
    sim, _, out = _visit({"bombs": 2}, item, {**cells, (4, 5): ROCK})
    assert sim.taken == [ITEM] and len(sim.blast_dist) == 1 and out
    sim, _, out = _visit({"bombs": 2}, item, cells)          # no rock to fill it with
    assert not sim.taken and not sim.blast_dist and out


def test_no_bridge_made_of_a_spiked_rock_for_loot():
    """12-24, stage 7: three chests behind gaps cost him a full heart at each bridge."""
    cells = {(3, r): PIT for r in range(1, 8)}
    item = [pickup(1, 4, ITEM, 7)]
    sim, _, out = _visit({"bombs": 2}, item, {**cells, (4, 5): SPIKED_ROCK})
    assert not sim.taken and not sim.blast_dist and out
    sim, _, out = _visit({"bombs": 2}, item, {**cells, (4, 3): SPIKED_ROCK, (4, 7): ROCK})
    assert sim.taken == [ITEM] and len(sim.blast_dist) == 1 and out      # the other rock


@pytest.mark.parametrize("state,crosses", [(2, True), (3, False)])
def test_keeps_off_a_bridge_with_spikes(state, crosses):
    cells = {(3, r): PIT for r in range(1, 8)} | {(3, 4): (7, state, 0)}
    sim, _, out = _visit({}, [pickup(1, 4, KEY, 1)], cells, stage=7)  # a heart is dear here
    assert (sim.taken == [KEY]) == crosses and out


def test_two_bombs_at_most_and_only_if_worth_both():
    layers = {(c, r): ROCK for r in (3, 5, 7) for c in range(1, 14)}
    for rows, n in (((3,), 1), ((3, 5), 2), ((3, 5, 7), None)):
        cells = {t: k for t, k in layers.items() if t[1] in rows}
        w = _world({"bombs": 9}, cells=cells, pickups=[pickup(2, 1, ITEM, 7)])
        w.raw["player"]["x"], w.raw["player"]["y"] = tile_center(7, 8 if n is None else rows[-1]+1)
        if n is None:
            cells[7, 8] = (0, 0, 0)
        found = _find(w, bombs=9)
        assert [f.bombs for f in found if f.kind == "reach"] == ([n] if n else [])


def test_poop_and_pits_are_no_reason_for_a_bomb():
    for kind in (POOP, PIT, METAL):
        w = _world({"bombs": 5}, cells={t: kind for t in POCKET}, pickups=[pickup(1, 1, KEY, 1)])
        assert not _find(w, bombs=5)


# ------------------------------------------------------------------ behind key blocks

def test_opens_a_key_block_for_what_is_behind_it():
    cells = {(1, 2): LOCK, (2, 2): METAL, (2, 1): METAL}
    sim, agent, out = _visit({"keys": 2}, [pickup(1, 1, ITEM, 7)], cells, stage=1)
    assert sim.taken == [ITEM] and sim.msg["player"]["keys"] == 1 and out
    assert agent.room.counts["unlock_done"] == 1
    assert not _visit({"keys": 2}, [pickup(1, 1, COIN, 1)], cells, stage=1)[0].taken
    assert not _visit({"keys": 0}, [pickup(1, 1, ITEM, 7)], cells, stage=1)[0].taken


def test_a_row_of_key_blocks():
    cells = {(3, r): METAL for r in range(1, 8)} | {(3, 4): LOCK, (4, 4): LOCK} \
        | {(4, r): METAL for r in (1, 2, 3, 5, 6, 7)}
    sim, _, out = _visit({"keys": 3}, [pickup(1, 4, ITEM, 4)], cells, stage=1)
    assert sim.taken == [ITEM] and sim.msg["player"]["keys"] == 1 and out


# ------------------------------------------------------------------ golden keys and bombs

@pytest.mark.parametrize("var,times", [(GOLDEN, 1), (OLD, 1), (MEGA, 1), (ETERNAL, 3)])
def test_a_golden_key_opens_everything(var, times):
    sim, _, out = _visit({"golden_key": True}, [pickup(4, 3, var, 1)],
                         doors=[door(2, 2), door(1, 4, type_=4)])
    assert sim.opened == [var] * times and out


def test_with_a_golden_key_or_bomb_any_gain_will_do():
    block = {(1, 2): LOCK, (2, 2): METAL, (2, 1): METAL}

    def penny():
        return [pickup(1, 1, COIN, 1)]
    assert _visit({"golden_key": True}, penny(), block)[0].taken == [COIN]
    sim, _, out = _visit({"golden_bomb": True, "bombs": 0}, penny(), POCKET)
    assert sim.taken == [COIN] and out and min(sim.blast_dist) > 87
    assert not _visit({"golden_bomb": True, "hearts": 6}, [pickup(1, 1, HEART, 1)], POCKET)[0].taken


def test_a_golden_bomb_goes_on_everything_in_a_shop():
    shop, stats = Shopping(ItemPolicy.load()), {"golden_bomb": True, "coins": 0}
    doors = [door(2, 2), door(0, 5, type_=2)]
    assert shop.worth_the_machine(stats, []) and not shop.worth_the_machine({"coins": 0}, [])
    assert shop.worth_a_trip(_world(stats, doors=doors), 5, False, "boss")
    assert not shop.worth_a_trip(_world({"coins": 0}, doors=doors), 5, False, "boss")


def test_a_golden_bomb_tries_more_than_one_wall():
    agent, m = plus_shape(bombs=0)
    m["player"]["golden_bomb"] = True
    sim = LootSim(m, {}, (7, 4))
    play(sim, agent_act(agent), 900, lambda: len(agent.strategy.walls) > 1)
    assert len(agent.strategy.walls) > 1 and min(sim.blast_dist) > 87


def test_a_golden_bomb_is_done_once_both_secret_rooms_are_found():
    """12-24, stage 7: he bombed 10 more walls, 80 seconds, with nothing left to find."""
    for known in ((7,), (7, 8)):
        agent, m = plus_shape(bombs=0)
        m["player"]["golden_bomb"] = True
        for n, kind in enumerate(known):
            agent.world.floor.rooms[50 + n] = RoomMemory(50 + n, kind, entries={(1, 1 + n)})
        agent.act(m, 1)
        assert (agent.goal.why == "secret") == (len(known) == 1)


def test_a_troll_bomb_is_not_a_pickup():
    policy = ItemPolicy.load()
    w = _world(pickups=[pickup(4, 4, BOMB, s) for s in (1, 2, 3, 5, 6)])
    assert [pk.sub for pk in w.pickups if policy.wants(pk, w.stats)] == [1, 2]
