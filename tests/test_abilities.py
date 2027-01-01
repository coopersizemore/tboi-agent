"""Bombs, item use, saved hearts, errands and secret rooms (TASKS S1-S5, S7, S9)."""

from __future__ import annotations

import math
from dataclasses import replace

import pytest

from agent import bombing
from agent.astar import room_cost
from agent.controller import AgentController
from agent.physics import FRICTION, MAX_VEL_PER_SPEED, VEL_TO_DISP, move_dir
from agent.room_controller import Goal, ItemPolicy, RoomController, _BombJob
from agent.secrets import candidates, supers
from agent.use_items import ItemUser
from agent.world import World
from bridge import schema as S
from bridge.server import Bridge, Controller
from tests.fixtures import G0, grid_1x1, npc, raw_obs, tile_center

ROCK, TINTED, TNT, PIT = (2, 1, 3), (4, 1, 3), (12, 0, 2), (7, 0, 1)
SHOOT = {n: i for i, n in enumerate(S.SHOOT)}
POLICY = ItemPolicy.load()


def door(slot, target, type_=1, open_=True, locked=False, cell=-1):
    idx = {0: 60, 1: 7, 2: 74, 3: 127}[slot]
    return {"slot": slot, "idx": idx, "open": open_, "locked": locked, "target_type": type_,
            "target_idx": cell, "target_list": target, "target_clear": False,
            "target_visited": 0}


def obs(player=None, cells=None, doors=(), room=1, clear=True, stage=2, cell=84, **over):
    doors = list(doors)
    p = {"can_red": True, "can_soul": True, "bombs": 0, "keys": 0, "coins": 0, "card": 0,
         "pill": 0, "trinket0": 0, "trinket1": 0, "max_trinkets": 1, "holding": False,
         "vx": 0.0, "vy": 0.0, "soul": 0, **(player or {})}
    r = {"clear": clear, "stage": stage, "list_idx": room, "idx": cell, "grid_idx": cell,
         "doors": doors, "grid": grid_1x1(cells, doors), "curses": 0, **over.pop("room_", {})}
    return raw_obs(player=p, room=r, **over)


def pickup(col, row, var, sub, **over):
    x, y = tile_center(col, row)
    return {"x": x, "y": y, "var": var, "sub": sub, "price": 0, "wait": 0, **over}


class Sim:
    """A one-room game: walking (stopped by solid tiles), the player's bombs, TNT."""

    FUSE = 45

    def __init__(self, msg, cells, player_tile):
        self.msg, self.cells, self.frame = msg, dict(cells), 100
        self.x, self.y = tile_center(*player_tile)
        self.vx = self.vy = 0.0
        self.bomb = None
        self.blast_dist: list[float] = []
        self.shots = 0

    def solid(self, x, y):
        c, r = round((x - G0[0]) / 40), round((y - G0[1]) / 40)
        kind = self.cells.get((c, r), (0, 0, 0))
        return not (0 < c < 14 and 0 < r < 8) or kind[2] in (1, 2, 3)

    def blow(self, x, y):
        self.blast_dist.append(math.dist((x, y), (self.x, self.y)))
        at = round((x - G0[0]) / 40), round((y - G0[1]) / 40)
        for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):    # a rock fills the gap behind it
            rock, pit = (at[0] + dc, at[1] + dr), (at[0] + 2 * dc, at[1] + 2 * dr)
            if (self.cells.get(rock, (0,))[0] in bombing.BREAKABLE
                    and self.cells.get(pit, (0,))[0] == 7):
                self.cells[pit] = (7, 2, 0)
        for t in list(self.cells):
            # A barrel sets off another up to 90 away (logged).
            reach = 90 if self.cells.get(t, (0,))[0] == 12 else 75
            if t in self.cells and math.dist(tile_center(*t), (x, y)) <= reach:
                kind = self.cells[t][0]
                if kind in bombing.BREAKABLE or kind == 12:
                    del self.cells[t]
                    if kind == 12:
                        self.blow(*tile_center(*t))

    def obs(self):
        m, d = self.msg, self.msg["room"]["doors"]
        m["frame"] = self.frame
        m["player"].update(x=self.x, y=self.y, vx=self.vx, vy=self.vy)
        m["room"]["grid"] = grid_1x1(self.cells, d)
        m["bombs"] = [] if self.bomb is None else [
            {"x": self.bomb[0], "y": self.bomb[1], "vx": 0, "vy": 0, "size": 13, "var": 0,
             "spawner": 1, "age": self.frame - self.bomb[2], "radius_mult": 1.0}]
        return m

    def at(self):
        return round((self.x - G0[0]) / 40), round((self.y - G0[1]) / 40)

    def step(self, move, shoot, presses):
        if "bomb" in presses and self.bomb is None and self.msg["player"]["bombs"] > 0:
            self.bomb = (self.x, self.y, self.frame)
            self.msg["player"]["bombs"] -= 1
        if shoot:
            dx, dy = {1: (0, -1), 2: (1, 0), 3: (0, 1), 4: (-1, 0)}[shoot]
            for n in range(1, 7):
                t = (round((self.x - G0[0]) / 40) + n * dx, round((self.y - G0[1]) / 40) + n * dy)
                kind = self.cells.get(t, (0, 0, 0))
                if kind[0] == 12:
                    self.shots += 1
                    if self.shots >= 8:
                        del self.cells[t]
                        self.blow(*tile_center(*t))
                if kind[2] in (2, 3):
                    break
        ax, ay = move_dir(move)
        for _ in range(2):
            a = MAX_VEL_PER_SPEED * (1 - FRICTION)
            self.vx, self.vy = self.vx * FRICTION + ax * a, self.vy * FRICTION + ay * a
            nx, ny = self.x + self.vx * VEL_TO_DISP, self.y + self.vy * VEL_TO_DISP
            if self.solid(nx + math.copysign(8, self.vx), self.y):
                nx, self.vx = self.x, 0.0
            if self.solid(nx, ny + math.copysign(8, self.vy)):
                ny, self.vy = self.y, 0.0
            self.x, self.y = nx, ny
            self.frame += 1
            if self.bomb and self.frame - self.bomb[2] >= self.FUSE:
                x, y, _ = self.bomb
                self.bomb = None
                self.blow(x, y)


def play(sim, act, steps, until=lambda: False):
    for step in range(1, steps):
        if until():
            return step
        sim.step(*act(sim.obs(), step))
    return steps


def agent_act(agent):
    def act(msg, step):
        move, shoot = agent.act(msg, step)
        return move, shoot, agent.presses()
    return act


# ------------------------------------------------------------------ S1: the press

def test_press_goes_out_with_the_act_and_not_in_a_takeover():
    class C(Controller):
        def presses(self):
            return ["bomb"]
    br = Bridge(mode="control", controller=C())
    replies, _ = br.handle(obs(mode="control"))
    assert next(r for r in replies if r["t"] == "act")["press"] == ["bomb"]
    br.set_takeover(True)
    replies, _ = br.handle(obs(mode="control", human=1))
    assert "press" not in next(r for r in replies if r["t"] == "act")


def test_wrappers_forward_presses():
    from eval.run_eval import EvalController, Suite
    ev = EvalController(Suite.load("eval/suites/basement.toml"), None)
    ev.agent._press = "item"
    assert ev.presses() == []              # setting up a seed
    ev.state = "running"
    assert ev.presses() == ["item"]


def test_room_eval_agent_uses_no_abilities():
    from eval.run_rooms import RoomEvalController, RoomSuite
    ev = RoomEvalController(RoomSuite.load("eval/suites/rooms.toml"), None)
    assert ev.agent.room.use is None and ev.agent.strategy.policy is None


# ------------------------------------------------------------------ S2: item use

def _user(**kw):
    m = obs(**kw)
    w = World()
    w.update(m)
    return ItemUser(), w


def _press(u, w, fighting=False, step=1):
    """The button the room controller presses, by today's rules."""
    rc = RoomController(use=u)
    return rc._button(w, Goal(), step, fighting, rc.menus.pedestals(w, step, rc.touched_items)[1])


D6 = {"active": 105, "active_charge": 6, "active_max": 6}


def test_d6_rerolls_bad_pedestals_only():
    bad, good = 9, 1                                                       # Skatole, Sad Onion
    u, w = _user(player=D6, pickups=[pickup(5, 4, 100, bad)])
    assert _press(u, w) == "item"
    for kw in ({"pickups": [pickup(5, 4, 100, good)]},
               {"pickups": [pickup(5, 4, 100, 22)]},                       # Lunch: health
               {"pickups": [pickup(5, 4, 100, bad, price=15)]},
               {"pickups": [pickup(5, 4, 100, bad)], "room_": {"curses": 64}},   # Blind
               {"pickups": [pickup(5, 4, 100, bad)], "clear": False}):
        u, w = _user(player=D6, **kw)
        assert _press(u, w) is None, kw
    u, w = _user(player={**D6, "active_charge": 5}, pickups=[pickup(5, 4, 100, bad)])
    assert _press(u, w) is None


def test_reroll_comes_before_picking_the_item_up():
    rc = RoomController(use=ItemUser())
    m = obs(player=D6, pickups=[pickup(5, 4, 100, 36)])                    # The Poop
    w = World()
    w.update(m)
    out = rc.act(w, Goal(), 1)
    assert out.mode == "use" and out.press == "item" and out.move == 0
    m["player"]["active_charge"] = 0                                        # it worked
    m["pickups"][0]["sub"] = 1                                              # Sad Onion
    w.update(m)
    assert rc.act(w, Goal(), 3).mode == "cleanup"


def test_the_d6_is_not_swapped_for_a_worse_active():
    held = {"active": 105, "active_max": 6}
    from agent.world import Pickup
    assert not POLICY.wants(Pickup(0, 0, 100, 36, 0), held)
    assert POLICY.wants(Pickup(0, 0, 100, 105, 0), {"active": 36})
    assert POLICY.wants(Pickup(0, 0, 100, 36, 0), {"active": 0})
    assert POLICY.wants(Pickup(0, 0, 100, 1, 0), held)                      # a passive


def test_a_press_that_does_nothing_is_given_up():
    u, w = _user(player={"card": 6})
    pressed = [s for s in range(200) if _press(u, w, step=s)]
    assert pressed == [0, 10, 20]


@pytest.mark.parametrize("player,fighting,expect", [
    ({"card": 6}, False, True),                              # Hierophant: soul hearts
    ({"card": 46}, False, False),                            # Suicide King: never
    ({"card": 17}, True, False),                             # Tower: never
    ({"card": 14}, True, True),                              # Death, against a boss
    ({"card": 14}, False, False),
    ({"card": 20}, False, False),                            # Sun, at full health
    ({"card": 20, "hearts": 1}, True, True),
    ({"pill": 4}, False, True),                              # unidentified, healthy
    ({"pill": 4, "hearts": 2}, False, False),                # ... hurt: Bad Trip costs a heart
    ({"pill": 4}, True, False),
    ({"pill": 4, "pill_effect": 6}, False, False),           # known Health Down
    ({"pill": 4, "pill_effect": 7}, False, True),            # known Health Up
    ({"active": 35, "active_charge": 4, "active_max": 4}, True, True),      # Necronomicon
    ({"active": 40, "active_charge": 1, "active_max": 0}, True, False),     # Kamikaze: never
])
def test_when_items_are_used(player, fighting, expect):
    npcs = [npc(3, 3, type=20, boss=True, hp=250, max_hp=250)] if fighting else []   # Monstro
    u, w = _user(player=player, npcs=npcs, clear=not fighting)
    assert bool(_press(u, w, fighting)) is expect


def test_old_mods_get_no_presses():
    u, w = _user(player={"card": 6})
    del w.raw["player"]["can_red"]
    assert _press(u, w) is None


# ------------------------------------------------------------------ S5: which hearts

FULL, HALF, DOUBLE = 1, 2, 5


@pytest.mark.parametrize("sub,hearts,max_hearts,soul,phase,take", [
    (FULL, 5, 6, 0, "save", False),       # half a heart down: a full one is wasted
    (DOUBLE, 5, 6, 0, "save", False),
    (HALF, 5, 6, 0, "save", True),
    (FULL, 4, 6, 0, "save", True),
    (DOUBLE, 4, 6, 0, "save", False),     # half of it wasted
    (DOUBLE, 4, 6, 0, "boss", True),      # two hearts left and the boss is next
    (DOUBLE, 3, 6, 0, "save", True),
    (FULL, 5, 6, 0, "boss", False),       # still there after the boss
    (FULL, 5, 6, 0, "leave", True),       # last chance on this floor
    (FULL, 6, 6, 0, "leave", False),
    (DOUBLE, 1, 2, 0, "save", True),
    (FULL, 1, 2, 4, "save", False),       # one container but soul hearts: can wait
    (DOUBLE, 0, 2, 6, "save", True),      # can never use more than one heart of it
    (DOUBLE, 1, 4, 3, "save", True),      # heals 3 of the 4 he could ever use
])
def test_red_hearts_are_not_wasted(sub, hearts, max_hearts, soul, phase, take):
    p = {"hearts": hearts, "max_hearts": max_hearts, "soul": soul}
    assert POLICY.red_heart(sub, p, phase) is take


def test_takes_the_heart_that_fits_best_first():
    rc = RoomController()
    m = obs(player={"hearts": 4}, pickups=[pickup(6, 4, 10, HALF), pickup(10, 4, 10, FULL)])
    w = World()
    w.update(m)
    assert S.MOVE[rc.act(w, Goal(hearts="save"), 1).move] == "E"     # past the nearer half heart


def two_rooms(hearts, pickups, cells=None, soul=0, boss_clear=False):
    """An agent in room 2 (next to the boss, room 3) that left `pickups` in room 1."""
    agent = AgentController("play")
    a = obs(player={"hearts": hearts, "soul": soul}, room=1, cell=84, cells=cells,
            doors=[door(2, 2, cell=85)], pickups=pickups)
    a["player"]["x"], a["player"]["y"] = tile_center(12, 4)
    agent.world.update(a)
    agent.strategy.stage = 2
    treasure = door(1, 4, type_=4, locked=True, cell=72)
    b = obs(player={"hearts": hearts, "soul": soul}, room=2, cell=85,
            doors=[door(0, 1, cell=84), door(2, 3, type_=5, cell=86), treasure])
    if boss_clear:
        for d in b["room"]["doors"]:
            d["target_clear"] = d["target_list"] == 3
        agent.world.floor.note_room(3, 5, True, [])
    agent.act(b, 1)
    return agent


def test_goes_back_for_hearts_before_the_boss():
    g = two_rooms(3, [pickup(5, 4, 10, FULL)]).goal
    assert (g.why, g.slot, g.target_room, g.hearts) == ("hearts", 0, 1, "boss")


def test_leaves_hearts_that_are_out_of_reach_or_not_needed():
    walled = {(c, r): ROCK for c in (4, 5, 6) for r in (3, 4, 5) if (c, r) != (5, 4)}
    assert two_rooms(3, [pickup(5, 4, 10, FULL)], walled).goal.target_room == 3
    assert two_rooms(6, [pickup(5, 4, 10, FULL)]).goal.target_room == 3
    assert two_rooms(5, [pickup(5, 4, 10, FULL)]).goal.target_room == 3       # saved for after
    assert two_rooms(5, [pickup(5, 4, 10, FULL)], boss_clear=True).goal.why == "hearts"
    assert two_rooms(3, [pickup(5, 4, 10, FULL, price=3)]).goal.target_room == 3


# ------------------------------------------------------------------ S3, S4: bombs

def test_bombs_a_tinted_rock_and_gets_clear():
    cells = {(3, 3): TINTED}
    sim = Sim(obs(player={"bombs": 2}, doors=[door(2, 2, cell=85)]), cells, (9, 5))
    agent = AgentController("play")
    play(sim, agent_act(agent), 300, until=lambda: not sim.cells and sim.bomb is None)
    assert not sim.cells and sim.msg["player"]["bombs"] == 1
    assert sim.blast_dist[0] > 87, "he was in the blast"
    agent.act(sim.obs(), 301)
    for step in range(302, 320):
        agent.act(sim.obs(), step)
    assert agent.goal.kind == "door"


@pytest.mark.parametrize("start", [(9, 5), (3, 6), (6, 2), (1, 1), (4, 7)])
def test_keeps_well_clear_of_his_own_bomb(start):
    """Bigger with Magic Mushroom, his bombs hit him from up to 115 away (6 times in the first
    won run)."""
    sim = Sim(obs(player={"bombs": 2}, doors=[door(2, 2, cell=85)]),
              {(3, 3): TINTED}, start)
    play(sim, agent_act(AgentController("play")), 300,
         until=lambda: not sim.cells and sim.bomb is None)
    assert not sim.cells and sim.blast_dist[0] > 143


@pytest.mark.parametrize("dx, moves", [(-18, True), (0, False), (15, False)])
def test_does_not_stop_at_the_near_edge_of_the_tile(dx, moves):
    """He coasted back towards the bomb and waited 107-115 away, in a tile 120 away."""
    w, rc = World(), RoomController()
    m = obs(player={"bombs": 1})
    x, y = tile_center(6, 4)
    m["player"].update(x=x + dx, y=y)
    w.update(m)
    bx, by = tile_center(3, 4)
    job = _BombJob((3, 4), 0, away=(6, 4), seen={"x": bx, "y": by})
    assert (rc._get_clear(w, rc._cost(w), job, 5).move == 3) == moves


def test_a_shorter_way_out_will_do_where_there_is_no_better():
    # A corridor of three tiles beyond the bomb: 120 away is all there is.
    walls = {(c, r): ROCK for c in range(1, 14) for r in range(1, 8) if r != 4 or c > 5}
    walls[(1, 4)] = TINTED
    w = World()
    m = obs(player={"bombs": 3}, cells=walls)
    m["player"]["x"], m["player"]["y"] = tile_center(4, 4)
    w.update(m)
    cost = RoomController._cost(w)
    assert bombing.retreat(w, cost, (2, 4), w.grid.center(2, 4)) == (5, 4)


def test_not_beside_a_spiked_rock_if_it_can_be_helped():
    """Two half hearts in one secret room, 12-24 (C21)."""
    spiked = (25, 1, 3)
    for more, spot in (({}, (6, 4)), ({(6, 5): spiked}, (6, 3))):
        w = World()
        m = obs(player={"bombs": 3}, cells={(7, 4): TINTED, **more})
        m["player"]["x"], m["player"]["y"] = tile_center(4, 4)
        w.update(m)
        assert bombing.bomb_spot(w, RoomController._cost(w), (7, 4)) == spot


def test_no_bomb_where_he_cannot_get_away():
    pocket = {(c, r): ROCK for c in range(1, 6) for r in range(1, 6)}
    del pocket[(2, 2)], pocket[(2, 3)]
    pocket[(3, 2)] = TINTED
    w = World()
    m = obs(player={"bombs": 3}, cells=pocket)
    m["player"]["x"], m["player"]["y"] = tile_center(2, 3)
    w.update(m)
    assert bombing.bomb_spot(w, RoomController._cost(w), (3, 2)) is None


WALL = {(9, r): ROCK for r in range(1, 8)}


def breach_agent():
    """In front of the last door left, which failed before because of the rocks."""
    agent = AgentController("play")
    agent.strategy.stage = 2
    agent.strategy.blacklist.add((1, 2))
    return agent


def test_bombs_its_way_through_rocks():
    sim = Sim(obs(player={"bombs": 2}, doors=[door(2, 2, cell=85)]), WALL, (4, 4))
    play(sim, agent_act(breach_agent()), 400, until=lambda: sim.x > tile_center(12, 4)[0])
    assert sim.x > tile_center(12, 4)[0], "still behind the rocks"
    assert sim.msg["player"]["bombs"] == 1 and min(sim.blast_dist) > 87


PINCHED = {(13, 3): ROCK, (12, 4): ROCK, (13, 5): ROCK}      # the door's tile: corners only


def test_bombs_rocks_that_touch_only_at_a_corner():
    sim = Sim(obs(player={"bombs": 2}, doors=[door(2, 2, cell=85)]), PINCHED, (4, 4))
    play(sim, agent_act(breach_agent()), 500, until=lambda: sim.x > tile_center(13, 4)[0])
    assert sim.x > tile_center(13, 4)[0], "still behind the rocks"
    assert sim.msg["player"]["bombs"] == 1 and min(sim.blast_dist) > 87


@pytest.mark.parametrize("cells,goal", [
    ({(2, 1): ROCK, (1, 2): ROCK}, (1, 1)),
    (PINCHED, (13, 4)),
    ({(c, 8 - c): ROCK for c in range(1, 8)}, (1, 1)),        # a diagonal wall
    ({(2, 1): TINTED, (1, 2): PIT}, (1, 1)),
])
def test_a_plan_for_every_corner_the_rocks_shut_off(cells, goal):
    world = World()
    world.update(obs(cells=cells))
    plan = bombing.plan_breach(world, room_cost(world), goal, 1)
    assert plan is not None and plan.kind == "bomb" and plan.target in cells


def test_his_last_bomb_opens_the_way():
    sim = Sim(obs(player={"bombs": 1}, doors=[door(2, 2, cell=85)]), WALL, (4, 4))
    play(sim, agent_act(breach_agent()), 400, until=lambda: sim.x > tile_center(12, 4)[0])
    assert sim.x > tile_center(12, 4)[0] and min(sim.blast_dist) > 87


def test_shoots_a_barrel_instead_of_spending_a_bomb():
    cells = {**WALL, (8, 4): TNT}
    for bombs in (0, 2):
        sim = Sim(obs(player={"bombs": bombs}, doors=[door(2, 2, cell=85)]), cells, (7, 6))
        play(sim, agent_act(breach_agent()), 500, until=lambda s=sim: s.x > tile_center(12, 4)[0])
        assert sim.x > tile_center(12, 4)[0], "still behind the rocks"
        assert sim.msg["player"]["bombs"] == bombs and min(sim.blast_dist) > 87


# v25 endless, stage 1 (three runs): a plate with barrels around it that set each other off.
PLATE_AND_TNT = {(7, 1): (20, 0, 0),
                 **{t: TNT for t in ((3, 1), (11, 1), (5, 2), (9, 2), (2, 3), (7, 3), (12, 3),
                                     (8, 4), (4, 5), (10, 5))},
                 **{t: ROCK for t in ((4, 1), (5, 1), (9, 1), (10, 1), (6, 2), (8, 2), (7, 5),
                                      *((c, 7) for c in (1, 2, 3, 4, 5, 9, 10, 11, 12, 13)))}}


def _clear_a_way(cells, start, goal, room, steps=400):
    """The room controller alone; (steps, the modes seen, the sim)."""
    sim = Sim(obs(cells=cells, **room), cells, start)
    world, rc, modes = World(), RoomController(), []

    def act(msg, step):
        world.update(msg)
        out = rc.act(world, goal, step)
        modes.append(out.mode)
        return out.move, out.shoot, []

    end = play(sim, act, steps, lambda: sim.at() == (7, 1) if goal.kind == "idle"
               else sim.at() == goal.tile)
    return end, modes, sim


def test_shoots_barrels_from_out_of_reach_of_all_they_set_off():
    steps, _, sim = _clear_a_way(PLATE_AND_TNT, (1, 4), Goal(), {"clear": False})
    assert steps < 400 and sim.blast_dist
    assert min(sim.blast_dist) >= 90


def test_not_wedged_between_poops_that_touch_at_a_corner():
    """A route slipped diagonally between two barrels, and he pushed there until "stuck"."""
    poop = (14, 0, 2)
    cells = {(8, r): ROCK for r in range(1, 8) if r not in (3, 4)}
    cells |= {(9, r): ROCK for r in range(1, 8) if r not in (3, 4)} | {(9, 3): poop, (8, 4): poop}
    _, modes, _ = _clear_a_way(cells, (5, 3), Goal("tile", tile=(11, 4)), {}, steps=40)
    assert "blocked" in modes and "stuck" not in modes


# v25's stuck run FBSZ V8MY, stage 3 (TASKS C12): a wall of rocks and TNT from top to bottom.
FBSZ = {**{t: ROCK for t in ((6, 1), (6, 2), (5, 3), (7, 3), (6, 4), (8, 4), (7, 5), (9, 5),
                             (8, 6), (7, 7), (8, 7))},
        **{t: TNT for t in ((5, 2), (6, 3), (7, 4), (8, 5), (9, 6))},
        **{t: PIT for t in ((1, 1), (13, 1), (1, 7), (13, 7))}, (7, 1): (5, 1, 3)}


@pytest.mark.parametrize("bombs", [0, 1, 3])
def test_gets_through_the_wall_that_stopped_v25(bombs):
    sim = Sim(obs(player={"bombs": bombs}, doors=[door(2, 2, cell=85)]), FBSZ, (1, 4))
    play(sim, agent_act(breach_agent()), 900, until=lambda: sim.x > tile_center(13, 4)[0])
    assert sim.x > tile_center(13, 4)[0], "still behind the wall"
    assert sim.blast_dist and min(sim.blast_dist) > 87


def test_a_rock_fills_the_gap_behind_it():
    """The user, 12-24: a bomb next to a rock next to a gap one tile wide makes a bridge."""
    gap = {(9, r): PIT for r in range(1, 8)}
    sim = Sim(obs(player={"bombs": 1}, doors=[door(2, 2, cell=85)]), {**gap, (8, 2): ROCK},
              (3, 4))
    play(sim, agent_act(breach_agent()), 500, until=lambda: sim.x > tile_center(12, 4)[0])
    assert sim.x > tile_center(12, 4)[0] and min(sim.blast_dist) > 87
    wide = {**gap, **{(10, r): PIT for r in range(1, 8)}, (8, 2): ROCK}
    sim = Sim(obs(player={"bombs": 1}, doors=[door(2, 2, cell=85)]), wide, (3, 4))
    play(sim, agent_act(breach_agent()), 100)
    assert not sim.blast_dist                               # two wide: no use


def test_leaves_the_devil_room_for_the_trapdoor():
    """First real deal (12-24): the way back called the boss room an ordinary one, so nothing
    was left to do on the floor and he stood in the devil room for 6 minutes."""
    agent = AgentController("play")
    boss = obs(room=0, cells={(7, 3): (17, 1, 0)}, doors=[door(0, 507, type_=14)],
               room_={"type": 5})
    agent.act(boss, 1)
    assert agent.world.floor.rooms[0].type == 5
    for step in range(2, 6):
        agent.act(obs(room=507, cell=-1, doors=[door(2, 0, type_=1, cell=84)],
                      room_={"type": 14}), step)
    assert (agent.goal.kind, agent.goal.slot) == ("door", 2)


@pytest.mark.parametrize("abilities", [True, False])
def test_walks_into_the_big_chest(abilities):
    """In evals too: the run ends by the game's ending, or goes on with the photo."""
    chest = pickup(9, 3, 340, 0)                     # sub 0, always: it reads as opened
    sim = Sim(obs(room_={"type": 5}, stage=10, doors=[door(0, 20)], pickups=[chest]), {}, (4, 5))
    act = agent_act(AgentController("play", abilities=abilities))
    steps = play(sim, act, 300, lambda: math.dist((sim.x, sim.y), (chest["x"], chest["y"])) < 20)
    assert steps < 300


@pytest.mark.parametrize("start", [(4, 5), (9, 3)])      # walking up, or under it as it spawns
def test_steps_off_a_big_chest_that_ignored_him_and_walks_in_again(start):
    """After Isaac and ??? a chest touched as it appears does nothing, however long he stands
    on it: only a new touch opens it (C39; 31 of 204 runs, reproduced in the game 12-27)."""
    chest = pickup(9, 3, 340, 0)
    sim = Sim(obs(room_={"type": 5}, stage=11, doors=[door(0, 20)], pickups=[chest]), {}, start)
    act = agent_act(AgentController("play"))
    touches = [False]

    def opened():
        on = math.dist((sim.x, sim.y), (chest["x"], chest["y"])) < 30
        if on != touches[-1]:
            touches.append(on)
        return touches.count(True) == 2

    assert play(sim, act, 300, opened) < 300


def test_takes_the_big_chest_over_the_void_portal():
    """From the Cathedral and Sheol on, a hole beside the chest leads to the Void."""
    agent = AgentController("play")
    agent.act(obs(room_={"type": 5}, cells={(7, 1): (17, 1, 0)}, stage=10, doors=[door(0, 20)],
                  pickups=[pickup(9, 3, 340, 0)]), 1)
    assert agent.goal.kind == "tile"


def test_leaves_the_mega_satan_door_alone_on_the_chest_floor():
    """Its room is a boss room to the game: it must not pass for the floor's boss."""
    agent = AgentController("play")
    mega = door(1, 30, type_=5, cell=-7)
    agent.act(obs(stage=11, doors=[mega, door(2, 7)]), 1)
    assert (agent.goal.kind, agent.goal.slot) == ("door", 2)
    assert 30 not in agent.world.floor.rooms


def test_the_trapdoor_goes_before_the_big_chest():
    agent = AgentController("play")
    agent.act(obs(room_={"type": 5}, cells={(7, 3): (17, 1, 0)}, stage=8, doors=[door(0, 20)],
                  pickups=[pickup(9, 3, 340, 0)]), 1)
    assert agent.goal.kind == "trapdoor"


def test_leaves_the_devil_room_a_red_chest_sent_him_to_through_the_curse_room():
    """Its door leads back into the curse room, a dead end for any other walk (12-24)."""
    agent = AgentController("play")
    agent.act(obs(room=9, cell=72, doors=[door(2, 5, type_=10, cell=73), door(1, 11)]), 1)
    agent.act(obs(room=5, cell=73, doors=[door(0, 9, cell=72)], room_={"type": 10}), 2)
    for step in range(3, 6):
        agent.act(obs(room=507, cell=-1, doors=[door(3, 5, type_=1, cell=73)],
                      room_={"type": 14}), step)
    assert (agent.goal.kind, agent.goal.slot) == ("door", 3)
    agent.act(obs(room=5, cell=73, doors=[door(0, 9, cell=72)], room_={"type": 10}), 6)
    assert (agent.goal.kind, agent.goal.slot) == ("door", 0)


def test_leaves_a_secret_room_that_is_open_only_towards_a_library():
    agent = AgentController("play")
    agent.act(obs(room=5, cell=73, doors=[door(0, 9, cell=72)], room_={"type": 12}), 1)
    agent.act(obs(room=30, cell=74, doors=[door(0, 5, type_=12, cell=73)], room_={"type": 7}), 2)
    assert (agent.goal.kind, agent.goal.slot) == ("door", 0)


def test_opens_the_way_back_to_the_cleared_boss_room():
    agent = breach_agent()
    agent.act(obs(room=20, cell=85, doors=[door(0, 1, cell=84)], room_={"type": 5}), 1)
    here = obs(room=1, cell=84, doors=[door(2, 20, type_=5, cell=85)])
    agent.act(here, 2)
    agent.strategy.blacklist.add((1, 2))
    agent.act(here, 3)
    assert (agent.goal.kind, agent.goal.slot, agent.goal.breach) == ("door", 2, True)


def test_opens_the_way_from_a_boss_room_without_trapdoor_to_the_other():
    agent = breach_agent()
    here = obs(room=20, cell=85, doors=[door(2, 21, type_=5, cell=86)], room_={"type": 5})
    agent.act(here, 1)
    agent.strategy.blacklist.add((20, 2))
    agent.strategy.dry.add(20)
    agent.act(here, 2)
    assert (agent.goal.kind, agent.goal.slot, agent.goal.breach) == ("door", 2, True)


@pytest.mark.parametrize("fails", [False, True])
def test_no_errand_past_a_door_he_could_not_come_back_through(fails):
    """The door from 2 back to 1 has failed: past it the way on was cut off, he turned around,
    and in 1 the same errand called him again."""
    agent = AgentController("play")
    hurt = {"hearts": 1, "max_hearts": 6}
    agent.act(obs(hurt, room=2, cell=83, doors=[door(2, 1, cell=84), door(0, 3, cell=82)]), 1)
    agent.act(obs(hurt, room=3, cell=82, doors=[door(2, 2, cell=83)],
                  pickups=[pickup(7, 4, 10, 1)]), 2)
    if fails:
        agent.strategy.blacklist.add((2, 2))
    agent.act(obs(hurt, room=1, cell=84, doors=[door(0, 2, cell=83), door(2, 6, cell=85)]), 3)
    assert agent.goal.slot == (2 if fails else 0)


def test_gives_up_when_nothing_can_open_the_way():
    metal = {(9, r): (3, 1, 3) for r in range(1, 8)}
    sim = Sim(obs(player={"bombs": 5}, doors=[door(2, 2, cell=85)]), metal, (4, 4))
    agent = breach_agent()
    play(sim, agent_act(agent), 60)
    assert agent.goal.kind == "idle" and sim.msg["player"]["bombs"] == 5


# ------------------------------------------------------------------ S7, S9: the map

def plus_shape(hidden_type=7, cells=None, bombs=2):
    """Rooms 1, 2, 3 around an empty map cell (6, 6): left (5, 6), above (6, 5), and right
    (7, 6), joined through rooms the bot has seen. The secret room is really there."""
    agent = AgentController("play")
    agent.strategy.stage = 2
    secret = lambda s: door(s, 99, type_=hidden_type, open_=False, cell=6 * 13 + 6)  # noqa: E731
    at = lambda x, y: y * 13 + x                                                     # noqa: E731
    seq = [(2, at(6, 5), [door(0, 5, cell=at(5, 5)), door(2, 6, cell=at(7, 5)), secret(3)]),
           (6, at(7, 5), [door(0, 2, cell=at(6, 5)), door(3, 3, cell=at(7, 6))]),
           (3, at(7, 6), [door(1, 6, cell=at(7, 5)), door(2, 8, type_=5, cell=at(8, 6)),
                          door(3, 9, type_=4, locked=True, cell=at(7, 7)), secret(0)]),
           (6, at(7, 5), [door(0, 2, cell=at(6, 5)), door(3, 3, cell=at(7, 6))]),
           (2, at(6, 5), [door(0, 5, cell=at(5, 5)), door(2, 6, cell=at(7, 5)), secret(3)]),
           (5, at(5, 5), [door(2, 2, cell=at(6, 5)), door(3, 1, cell=at(5, 6))]),
           (1, at(5, 6), [door(1, 5, cell=at(5, 5)), secret(2)])]
    for room, cell, doors in seq:
        m = obs(player={"bombs": bombs}, room=room, cell=cell, doors=doors,
                cells=cells if room == 1 else None)
        agent.world.update(m)
    return agent, m


def test_hidden_secret_rooms_never_reach_the_map():
    agent, _ = plus_shape()
    assert 99 not in agent.world.floor.rooms
    a, b = plus_shape(hidden_type=7)[0], plus_shape(hidden_type=8)[0]
    assert candidates(a.world.floor) == candidates(b.world.floor)


def test_guesses_the_cell_touching_most_rooms():
    agent, _ = plus_shape()
    best = candidates(agent.world.floor)[0]
    assert best.cell == (6, 6) and best.touching == 3
    # Something in front of the wall: there can't be a door there.
    agent, _ = plus_shape(cells={(13, 4): ROCK})
    assert (6, 6) not in {c.cell for c in candidates(agent.world.floor)}


def test_super_secret_rooms_touch_one_ordinary_room_near_the_boss():
    agent, _ = plus_shape()
    got = supers(agent.world.floor)
    assert got and all(c.touching == 1 for c in got)
    assert [c.boss for c in got] == sorted(c.boss for c in got)
    assert all(agent.world.floor.rooms[c.walls[0].room].type == 1 for c in got)
    for m in agent.world.floor.rooms.values():
        m.type = 1 if m.type == 5 else m.type
    assert not supers(agent.world.floor)                    # where the boss is isn't known yet


@pytest.mark.parametrize("bombs, tries", [(5, 0), (1, 0), (5, 2)])
def test_a_spare_bomb_goes_on_the_super_secret_room(bombs, tries):
    """12-24: 145 floors, bombs to spare on 110 of them, two walls tried."""
    agent, m = plus_shape(bombs=bombs)
    old = agent.world.floor.rooms[8]
    agent.world.floor.rooms[50] = replace(old, list_idx=50, type=7, origin=(1, 1))
    agent.strategy.super_walls = {(0, i) for i in range(tries)}
    agent.strategy.walls = set(agent.strategy.super_walls)
    agent.act(m, 1)
    assert (agent.goal.why == "secret") == (bombs > 1 and tries < 2)


def test_no_way_back_into_a_curse_room_for_a_guess_at_a_wall():
    """12-24, stage 7: 4 half hearts at its door, for a wall with nothing behind it."""
    agent, _ = plus_shape()
    w, s = agent.world, agent.strategy
    w.update(obs(room=5, cell=5 * 13 + 5, player={"bombs": 2},
                 doors=[door(2, 2, cell=5 * 13 + 6), door(3, 1, type_=10, cell=6 * 13 + 5)]))
    walls = lambda: {o.args["room"] for o in s._secret(w, *s._bfs(w))      # noqa: E731
                     if o.args["cell"] == [6, 6]}
    w.floor.rooms[2].type = w.floor.rooms[1].type = 10
    w.floor.rooms[3].type = 10
    assert not walls()
    w.floor.rooms[2].type = 1
    assert walls() == {2}


def test_bombs_the_secret_wall_and_goes_in():
    agent, m = plus_shape()
    sim = Sim(m, {}, (7, 4))
    step = play(sim, agent_act(agent), 300, until=lambda: bool(sim.blast_dist))
    assert sim.blast_dist and sim.blast_dist[0] > 87 and agent.goal.why == "secret"
    m["room"]["doors"][1]["open"] = True                    # the wall came down
    for s in range(step, step + 20):
        sim.step(*agent_act(agent)(sim.obs(), s))
    assert agent.goal.kind == "door" and agent.goal.target_room == 99


@pytest.mark.parametrize("player", [{"bombs": 5}, {"bombs": 1, "golden_bomb": True}])
def test_no_more_guesses_once_the_secret_room_is_found(player):
    for found in (False, True):
        agent, m = plus_shape()
        m["player"].update(player)
        if found:
            old = agent.world.floor.rooms[8]
            agent.world.floor.rooms[50] = replace(old, list_idx=50, type=7, origin=(1, 1))
        agent.act(m, 1)
        # With a golden bomb he goes on looking for the super secret room: not in a cell like this.
        assert (agent.goal.why == "secret" and agent.goal.aim == (6, 6)) == (not found)


def test_a_wrong_wall_is_not_bombed_twice_and_one_bomb_is_kept():
    agent, m = plus_shape(bombs=5)
    agent.strategy.super_walls = {(0, 0), (0, 1)}          # done with those
    sim = Sim(m, {}, (7, 4))
    play(sim, agent_act(agent), 500)
    assert len(sim.blast_dist) == 1 and (6, 6) in agent.strategy.walls
    agent, m = plus_shape(bombs=1)
    sim = Sim(m, {}, (7, 4))
    play(sim, agent_act(agent), 100)
    assert not sim.blast_dist


def test_big_rooms_find_their_place_without_the_mods_help():
    """Before mod 0.4 the origin comes from the doors."""
    w = World()
    m = obs(room=1, cell=85)
    del m["room"]["grid_idx"]
    wide = 28
    m["room"].update(shape=6, w=wide, h=9, doors=[
        {**door(0, 2, cell=83), "idx": 4 * wide}, {**door(2, 3, cell=86), "idx": 4 * wide + 27}])
    border = [15 if r in (0, 8) or c in (0, 27) else 0 for r in range(9) for c in range(wide)]
    m["room"]["grid"] = {"types": ",".join(map(str, border)), "states": ",".join("0" * wide * 9),
                         "colls": ",".join("4" if t else "0" for t in border)}
    w.update(m)
    assert w.floor.rooms[1].cells == [(6, 6), (7, 6)]
    assert w.floor.rooms[3].cells == [(8, 6)]



def test_two_buttons_due_at_once_dont_reset_each_others_tries():
    """Each press used to wipe the other's count: presses that did nothing went on forever."""
    use = ItemUser()
    w = World()
    w.update(obs({"active": 97, "active_charge": 4, "active_max": 4, "card": 6}))
    pressed = [_press(use, w, step=step) for step in range(200)]
    assert pressed.count("item") == pressed.count("pillcard") == 3


# ------------------------------------------------------------------ what is worth a card

FLY = 13


def _foes(*kinds, hp=10.0, max_hp=10.0):
    return [npc(3 + i, 3, type=t, var=v, hp=hp, max_hp=max_hp) for i, (t, v) in enumerate(kinds)]


def _due(player, **kw):
    u, w = _user(player=player, **kw)
    return bool(_press(u, w, kw.get("clear") is False))


NECRONOMICON = {"active": 35, "active_charge": 4, "active_max": 4}


def test_a_tough_fight_is_about_who_is_there_not_how_many():
    from agent.danger import Danger
    d = Danger.load()
    hard = next(k for k, x in sorted(d.table.items()) if 0.9 < x < 1.2)
    assert not _due(NECRONOMICON, npcs=_foes(*[(FLY, 0)] * 6), clear=False)
    assert _due(NECRONOMICON, npcs=_foes(hard), clear=False)
    assert not _due(NECRONOMICON, npcs=_foes(hard, hp=1.0), clear=False)         # nearly dead


def test_a_fight_is_tough_sooner_when_he_is_hurt_but_flies_still_are_not():
    from agent.danger import Danger
    d = Danger.load()
    some = next(k for k, x in sorted(d.table.items()) if 0.35 < x < 0.5)
    for hearts, due in ((6, False), (2, True)):
        assert _due({**NECRONOMICON, "hearts": hearts}, npcs=_foes(some), clear=False) is due
    assert not _due({**NECRONOMICON, "hearts": 2}, npcs=_foes(*[(FLY, 0)] * 4), clear=False)


def test_enemies_never_seen_go_by_their_health():
    from agent.danger import Danger
    d = Danger.load()
    assert d.value(9999, 0, 500) > 1 > d.value(9999, 0, 5)


@pytest.mark.parametrize("held", [{"card": 6}, {"card": 61}, {"pill": 4, "pill_effect": 2},
                                  {"pill": 4, "pill_effect": 7}])
def test_health_is_kept_until_it_fits(held):
    full = {"max_hearts": 6, "hearts": 6}
    assert _due({**held, **full, "soul": 4})
    assert not _due({**held, **full, "soul": 18})
    assert not _due({**held, **full, "soul": 4, "can_soul": False})


def test_lovers_waits_for_missing_red_hearts():
    assert not _due({"card": 7, "max_hearts": 6, "hearts": 6})
    assert _due({"card": 7, "max_hearts": 6, "hearts": 2})


def test_dagaz_is_kept_for_a_curse():
    assert not _due({"card": 35})
    assert _due({"card": 35}, room_={"curses": 1})
    assert not _due({"card": 35}, room_={"curses": 2})           # Labyrinth: nothing to undo


def test_dagaz_is_used_rather_than_leave_another_card():
    assert _due({"card": 35}, pickups=[pickup(5, 4, 300, 6)])
    assert not _due({"card": 35}, pickups=[pickup(5, 4, 300, 6, price=5)])
    assert not _due({"card": 35}, pickups=[pickup(5, 4, 70, 3, pill_effect=6)])    # Health Down
    walled = {(c, r): PIT for c, r in ((4, 3), (5, 3), (6, 3), (4, 4), (6, 4), (4, 5), (5, 5),
                                       (6, 5))}
    assert not _due({"card": 35}, pickups=[pickup(5, 4, 300, 6)], cells=walled)
    assert not _due({"card": 20}, pickups=[pickup(5, 4, 300, 6)])                  # the Sun


def test_hagalaz_breaks_tinted_rocks():
    assert not _due({"card": 32}, cells={(5, 4): ROCK})
    assert _due({"card": 32}, cells={(5, 4): TINTED})
    ring = [(c, r) for c in (4, 5, 6) for r in (3, 4, 5) if (c, r) != (5, 4)]
    assert _due({"card": 32}, cells={(5, 4): TINTED, **dict.fromkeys(ring, ROCK)})
    assert not _due({"card": 32}, cells={(5, 4): TINTED, **dict.fromkeys(ring, PIT)})


def _tinted_next_door(player):
    """In room 1, with a tinted rock left in room 2 and the boss next."""
    agent = AgentController("play")
    boss = door(2, 9, 5)
    agent.act(obs(player=player, room=2, cells={(5, 4): TINTED}, doors=[door(2, 1)],
                  cell=83, clear=True) | {"step": 0}, 0)
    agent.act(obs(player=player, room=1, doors=[door(0, 2), boss]), 1)
    return agent


def test_goes_back_for_tinted_rocks_with_hagalaz_but_not_forever():
    agent = _tinted_next_door({"card": 32})
    assert agent.goal.why == "tinted" and agent.goal.target_room == 2
    back = obs(player={"card": 32}, room=2, cells={(5, 4): TINTED}, doors=[door(2, 1)], cell=83)
    agent.act(back, 2)
    assert agent.presses() == ["pillcard"]
    for step in range(3, 60):                                    # the presses do nothing
        agent.act(back, step)
    here = obs(player={"card": 32}, room=1, doors=[door(0, 2), door(2, 9, 5)])
    agent.act(here, 60)
    agent.act(back, 61)
    agent.act(here, 62)
    assert agent.goal.why == "" and agent.goal.target_room == 9
    assert _tinted_next_door({}).goal.why == ""


def test_no_bomb_goes_where_hagalaz_already_broke_the_rock():
    agent = AgentController("play")
    p = {"card": 32, "bombs": 1}
    doors = [door(2, 9, 5)]
    agent.act(obs(player=p, cells={(5, 4): TINTED}, doors=doors), 1)
    assert agent.presses() == ["pillcard"]
    agent.act(obs(player={"bombs": 1}, doors=doors), 2)
    assert agent.goal.kind == "door" and agent.presses() == []


BOOM_FLY = (25, 0)


@pytest.mark.parametrize("player,hp,distance,due", [
    (NECRONOMICON, 30.0, 2, False),                       # it would blow up next to him
    (NECRONOMICON, 30.0, 5, True),                        # start of the room: far away
    (NECRONOMICON, 60.0, 2, True),                        # survives 40 damage
    ({"card": 14}, 30.0, 2, False),                       # Death
    ({"active": 171, "active_charge": 1, "active_max": 1}, 30.0, 2, True),     # Spider Butt: 10
    ({"active": 58, "active_charge": 1, "active_max": 1}, 30.0, 2, True),      # Book of Shadows
    ({"active": 39, "active_charge": 1, "active_max": 1}, 30.0, 2, True),      # Mom's Bra
])
def test_damage_items_wait_while_an_exploding_enemy_is_near(player, hp, distance, due):
    x, y = tile_center(4, 4)
    boss = npc(12, 1, type=20, boss=True, hp=250, max_hp=250)
    near = npc(4 + distance, 4, type=BOOM_FLY[0], var=BOOM_FLY[1], hp=hp, max_hp=60.0)
    assert _due({**player, "x": x, "y": y}, npcs=[boss, near], clear=False) is due


def test_enemies_that_dont_explode_are_not_waited_for():
    x, y = tile_center(4, 4)
    boss = npc(12, 1, type=20, boss=True, hp=250, max_hp=250)
    assert _due({**NECRONOMICON, "x": x, "y": y}, npcs=[boss, npc(5, 4, type=61)], clear=False)


@pytest.mark.parametrize("player", [{"active": 545, "active_charge": 1, "active_max": 1},
                                    {"card": 69}])
def test_book_of_the_dead_waits_for_kills_in_this_room(player):
    boss = npc(12, 1, type=20, boss=True, hp=250, max_hp=250)
    w, u = World(), ItemUser()

    def due(flies, room=1):
        w.update(obs(player=player, npcs=[boss] + [npc(3, 3, type=FLY)] * flies, clear=False,
                     room=room))
        return bool(_press(u, w, fighting=True))

    assert [due(n) for n in (4, 3, 2, 1)] == [False, False, False, True]
    assert w.kills == 3
    assert not due(1, room=2) and w.kills == 0                 # they died in another room
    assert not due(4, room=2) and not due(3, room=2)           # newcomers don't count


def test_flush_is_for_normal_enemies_and_the_straw_for_any_fight():
    flush = {"active": 291, "active_charge": 4, "active_max": 4}
    straw = {"active": 507, "active_charge": 1, "active_max": 1}
    boss = npc(12, 1, type=20, boss=True, hp=250, max_hp=250)
    assert not _due(flush, npcs=[boss], clear=False)
    assert _due(flush, npcs=[boss, *_foes((9999, 0), hp=300.0, max_hp=300.0)], clear=False)
    assert _due(straw, npcs=_foes((FLY, 0)), clear=False)
    assert not _due(straw, npcs=[])


def test_edens_soul_is_used_once_charged():
    assert not _due({"active": 490, "active_charge": 11, "active_max": 12})
    assert _due({"active": 490, "active_charge": 12, "active_max": 12})


# ------------------------------------------------------------------ S35: teleport out of a fight

HERMIT, EMPEROR, MOON = {"card": 10}, {"card": 5}, {"card": 19}
TELEPORT = {"active": 44, "active_charge": 2, "active_max": 2}
MOTHER = 912


def _fight(held, hearts=2, hp=250.0, kind=20, room_=None, max_hp=250.0, **kw):
    boss = npc(12, 1, type=kind, boss=True, hp=hp, max_hp=max_hp)
    u, w = _user(player={**held, "hearts": hearts, "max_hearts": 6}, npcs=[boss], clear=False,
                 room_=room_ or {}, **kw)
    return _press(u, w, fighting=True)


@pytest.mark.parametrize("held, press", [
    (HERMIT, "pillcard"), ({"card": 18}, "pillcard"), (MOON, "pillcard"),
    ({"card": 31}, "pillcard"), ({"card": 1}, "pillcard"), (TELEPORT, "item"),
    ({"pill": 3, "pill_effect": 19}, "pillcard"), ({"card": 40}, None), ({}, None),
])
def test_teleports_out_of_a_tough_fight_that_would_kill_him(held, press):
    assert _fight(held) == press
    assert _fight(held, room_={"type": 5}) == press           # a boss room too
    assert _fight(held, hearts=3) is None                    # not yet
    assert _fight(held, hp=2.0) is None                      # nearly won


def test_no_teleport_from_the_last_boss_or_to_where_he_is():
    mother = {"type": 5, "idx": -10}
    assert _fight(HERMIT, kind=MOTHER, room_=mother) is None
    assert _fight(TELEPORT, kind=MOTHER, room_=mother) is None
    assert _fight(HERMIT, room_={"type": 2}) is None          # a shop
    assert _fight(MOON, room_={"type": 7}) is None            # a secret room
    assert _fight(HERMIT, room_={"type": 7}) == "pillcard"


def test_the_emperor_only_once_the_floors_boss_is_dead():
    assert _fight(EMPEROR) is None                           # it would put him in that fight
    u, w = _user(player={**EMPEROR, "hearts": 2}, room=2, room_={"type": 5})
    w.update(obs(player={**EMPEROR, "hearts": 2}, room=1, clear=False,
                 npcs=[npc(12, 1, type=20, boss=True, hp=250, max_hp=250)]))
    assert _press(u, w, fighting=True) == "pillcard"


@pytest.mark.parametrize("active", [TELEPORT, {"active": 422, "active_charge": 2,
                                               "active_max": 2}])
def test_one_way_out_at_a_time(active):
    """The card is kept while the active he pressed takes him out, or takes the room back."""
    u, w = _user(player={"hearts": 6, "max_hearts": 6}, clear=False)
    rc = RoomController(use=u)
    u.new_room(w)                                  # came in with 6: enough lost to rewind
    w.update(obs(player={**active, **HERMIT, "hearts": 2, "max_hearts": 6}, clear=False,
                 npcs=[npc(12, 1, type=20, boss=True, hp=250, max_hp=250)]))
    pressed = [rc._button(w, Goal(), step, True) for step in range(1, 10)]
    assert pressed == ["item"] + [None] * 8
