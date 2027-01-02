"""Scripted agent: pathfinding, navigation, combat, room controller, strategy, damage."""

from __future__ import annotations

import math

import pytest

from agent.astar import INF, astar, cost_map
from agent.baseline_combat import BaselineCombat
from agent.controller import AgentController
from agent.damage import (
    DAMAGE_CHEST,
    DAMAGE_CURSED_DOOR,
    DAMAGE_FAKE,
    DAMAGE_NO_PENALTIES,
    DAMAGE_SPIKES,
    DamageLog,
    classify,
)
from agent.navigation import Navigator, direction_to_move, direction_to_shoot
from agent.physics import MAX_VEL_PER_SPEED, predict
from agent.room_controller import (
    Goal,
    ItemPolicy,
    RoomController,
    fight_mode,
    new_room_state,
)
from agent.strategy.scripted import RETRY_WAIT, TRAPDOOR_WAIT, ScriptedStrategy
from agent.use_items import ItemUser
from agent.world import ROOM_BOSS, ROOM_TREASURE, Pickup, World
from bridge import schema as S
from bridge.server import Bridge
from tests.fixtures import (
    COLL_NONE,
    COLL_SOLID,
    GRID_POOP,
    GRID_ROCK,
    GRID_SPIKES,
    W,
    grid_1x1,
    npc,
    projectile,
    raw_obs,
    tile_center,
)

MOVE = {name: i for i, name in enumerate(S.MOVE)}
SHOOT = {name: i for i, name in enumerate(S.SHOOT)}


def world_of(**over) -> World:
    w = World()
    w.update(raw_obs(**over))
    return w


def at(col: float, row: float, **player) -> dict:
    x, y = tile_center(0, 0)
    return {"x": x + 40 * col, "y": y + 40 * row, "vx": 0.0, "vy": 0.0, **player}


# --------------------------------------------------------------------------- A*

def test_astar_goes_around_rocks_without_cutting_corners():
    rocks = {(5, r): (GRID_ROCK, 0, COLL_SOLID) for r in range(1, 7)}   # wall with a gap at row 7
    w = world_of(room={"grid": grid_1x1(rocks)})
    cost = cost_map(w.grid)
    path = astar(cost, (3, 3), (8, 3))
    assert path[0] == (3, 3) and path[-1] == (8, 3)
    assert all(cost[r, c] < INF for c, r in path)
    assert (5, 7) in path                                  # through the gap
    for (c0, r0), (c1, r1) in zip(path, path[1:], strict=False):
        assert max(abs(c1 - c0), abs(r1 - r0)) == 1
        if c0 != c1 and r0 != r1:                          # diagonal: both sides open
            assert cost[r0, c1] < INF and cost[r1, c0] < INF


def test_astar_none_when_sealed_off():
    ring = {(c, r): (GRID_ROCK, 0, COLL_SOLID) for c in range(2, 5) for r in range(2, 5)
            if (c, r) != (3, 3)}
    w = world_of(room={"grid": grid_1x1(ring)})
    assert astar(cost_map(w.grid), (3, 3), (10, 5)) is None


# --------------------------------------------------------------------------- directions, physics

@pytest.mark.parametrize("vec,name", [((1, 0), "E"), ((0, -1), "N"), ((-1, 1), "SW"),
                                      ((1, -1), "NE"), ((0, 0), "none")])
def test_direction_to_move(vec, name):
    assert direction_to_move(*vec) == MOVE[name]


def test_direction_to_shoot_dominant_axis():
    assert direction_to_shoot(5, 2) == SHOOT["E"]
    assert direction_to_shoot(-1, -9) == SHOOT["N"]


def test_predict_reaches_terminal_speed():
    traj = predict(0, 0, 0, 0, MOVE["E"], 1.0, 60)
    step = traj[-1][0] - traj[-2][0]
    assert step == pytest.approx(MAX_VEL_PER_SPEED * S.PLAYER_VELOCITY_PER_UPDATE, rel=0.01)
    assert all(abs(y) < 1e-9 for _, y in traj)


# --------------------------------------------------------------------------- combat

def test_combat_shoots_along_aligned_axis():
    w = world_of(player=at(4, 4), npcs=[npc(10, 4.2)])
    _, shoot = BaselineCombat().act(w)
    assert shoot == SHOOT["E"]


def test_combat_dodges_incoming_projectile():
    # A fast shot coming down the column the player stands in.
    w = world_of(player=at(7, 4), npcs=[npc(12, 1)],
                 projectiles=[projectile(7, 2.6, 0.0, 4.0)])
    move, _ = BaselineCombat().act(w)
    dx, _ = S.MOVE_VEC[move]
    assert dx != 0                                          # sidesteps out of the column


def test_combat_never_walks_into_a_wall():
    w = world_of(player=at(1, 4))
    for _ in range(5):
        move, _ = BaselineCombat().act(w)
        assert S.MOVE_VEC[move][0] >= 0


def test_combat_does_not_shoot_into_a_rock():
    # Enemy lined up to the east, but a rock column sits between us.
    rocks = {(7, r): (GRID_ROCK, 0, COLL_SOLID) for r in range(2, 7)}
    w = world_of(player=at(4, 4), npcs=[npc(10, 4)], room={"grid": grid_1x1(rocks)})
    bot = BaselineCombat()
    _, shoot = bot.act(w)
    assert shoot == 0
    gx, gy = bot.debug.goal                       # firing spot: above/below the rock column
    gc, gr = w.grid.tile_of(gx, gy)
    assert gr in (1, 7) or gc > 7


def test_combat_walks_around_rocks_to_a_firing_spot():
    rocks = {(7, r): (GRID_ROCK, 0, COLL_SOLID) for r in range(1, 7)}   # gap only at row 7
    w = world_of(player=at(4, 2), npcs=[npc(10, 2)], room={"grid": grid_1x1(rocks)})
    bot = BaselineCombat()
    move, _ = bot.act(w)
    assert S.MOVE_VEC[move][1] > 0                # heads down toward the gap, not into the rock


# --------------------------------------------------------------------------- room controller

def clear_room(**over) -> dict:
    return {"room": {"clear": True, **over.pop("room", {})}, **over}


def test_room_controller_fights_when_enemies_present():
    w = world_of(npcs=[npc(10, 4)])
    out = RoomController().act(w, Goal(), step=1)
    assert out.mode == "combat" and out.tier == "low" and out.shoot == SHOOT["E"]


def test_room_controller_collects_wanted_pickups():
    cx, cy = tile_center(11, 4)
    w = world_of(**clear_room(pickups=[{"x": cx, "y": cy, "var": 20, "sub": 1, "price": 0}]))
    out = RoomController().act(w, Goal(), step=1)
    assert out.mode == "cleanup" and S.MOVE_VEC[out.move][0] > 0


def test_room_controller_ignores_shop_items_and_full_health_hearts():
    cx, cy = tile_center(11, 4)
    pk = [{"x": cx, "y": cy, "var": 10, "sub": 1, "price": 0},      # red heart, full health
          {"x": cx, "y": cy, "var": 20, "sub": 1, "price": 5}]      # for sale
    w = world_of(**clear_room(pickups=pk))
    assert RoomController().act(w, Goal(), step=1).mode == "idle"


def test_item_policy():
    pol = ItemPolicy.load()
    full = {"hearts": 6, "max_hearts": 6}
    hurt = {"hearts": 3, "max_hearts": 6}
    assert pol.wants(Pickup(0, 0, 100, 1, 0), full)            # Sad Onion
    assert not pol.wants(Pickup(0, 0, 100, 118, 0), full)      # Brimstone: blocklisted
    assert not pol.wants(Pickup(0, 0, 100, 0, 0), full)        # empty pedestal
    assert pol.wants(Pickup(0, 0, 10, 1, 0), hurt)
    assert not pol.wants(Pickup(0, 0, 10, 1, 0), full)
    assert pol.wants(Pickup(0, 0, 10, 3, 0), full)             # soul heart
    assert not pol.wants(Pickup(0, 0, 50, 0, 0), full)         # opened chest
    assert not pol.wants(Pickup(0, 0, 52, 1, 0), full)         # spiked chest


def test_room_controller_walks_to_door_then_pushes_through():
    rc = RoomController()
    w = world_of(**clear_room())                    # door slot 1 (UP) at grid idx 7
    out = rc.act(w, Goal("door", slot=1), step=1)
    assert out.mode == "navigate" and S.MOVE_VEC[out.move][1] < 0
    inside = at(7, 1.1)                             # on the tile below the door
    w.update(raw_obs(**clear_room(player=inside)))
    out = rc.act(w, Goal("door", slot=1), step=2)
    assert out.move == MOVE["N"]
    for step in range(3, 60):                       # never leaves: gives up eventually
        out = rc.act(w, Goal("door", slot=1), step=step)
        if out.event:
            break
    assert out.event == "door_failed"


def test_a_door_he_was_called_away_from_has_not_failed():
    """v25's stuck runs YXCS 8MV4 and 30QQ 6HWF: he reached the doorway, left it for a coin or
    a fight, and the door failed the moment he set out for it again, from across the room."""
    rc = RoomController()
    goal, doorway, away = Goal("door", slot=1), at(7, 1.1), at(11, 6)
    w = world_of(**clear_room(player=doorway))
    assert rc.act(w, goal, step=1).move == MOVE["N"]
    w.update(raw_obs(**clear_room(player=away)))
    out = rc.act(w, goal, step=100)
    assert out.event is None and S.MOVE_VEC[out.move][0] < 0       # back to the doorway
    w.update(raw_obs(**clear_room(player=doorway)))
    pushes = 0
    for step in range(101, 200):                    # a door that never lets him through
        out = rc.act(w, goal, step=step)
        if out.event:
            break
        pushes += out.move == MOVE["N"]
    assert out.event == "door_failed" and 30 < pushes < 45


def test_room_controller_shoots_poop_in_the_way():
    poop = {(c, r): (GRID_POOP, 0, COLL_SOLID) for c in range(1, W - 1) for r in (2,)}
    rc = RoomController()
    w = world_of(**clear_room(player=at(7, 3), room={"clear": True, "grid": grid_1x1(poop)}))
    out = rc.act(w, Goal("door", slot=1), step=1)
    assert out.mode == "blocked" and out.shoot == SHOOT["N"]


def test_room_controller_waits_then_times_out():
    rc = RoomController()
    w = world_of(npcs=[npc(10, 4, active=False)])
    assert rc.act(w, Goal(), step=1).mode == "wait"
    out = rc.act(w, Goal(), step=1000)
    assert out.event == "wait_timeout"


def test_room_controller_fights_enemies_that_cant_be_hurt_yet():
    # A closed Host reports vuln=False (r017, 2026-12-19): the controller used to WAIT
    # (no shooting) for 30 s, then stand still, so Host rarely opened. It's a fight.
    from agent.room_controller import GUARDED_LIMIT, WAIT_LIMIT
    rc = RoomController()
    host = npc(10, 4, type=27, vuln=False)
    w = world_of(player=at(2, 4), npcs=[host])
    assert w.targets == [] and len(w.threats) == 1
    assert rc.act(w, Goal(), step=1).mode == "combat"
    assert rc.act(w, Goal(), step=WAIT_LIMIT + 10).mode != "wait"     # no 30 s give-up
    modes = {rc.act(w, Goal(), step=s).mode for s in range(WAIT_LIMIT + 11, WAIT_LIMIT + 200)}
    assert "approach" in modes or "navigate" in modes    # the stall watchdog walks to it
    out = rc.act(w, Goal(), step=GUARDED_LIMIT + 10)
    assert out.event == "wait_timeout"


# --------------------------------------------------------------------------- strategy

def floor_obs(room_id: int, doors: list[dict], **over) -> dict:
    return raw_obs(**clear_room(room={"clear": True, "list_idx": room_id, "doors": doors,
                                      **over.pop("room", {})}, **over))


def door(slot: int, target: int, ttype: int = 1, **kw) -> dict:
    idx = {0: 4 * W, 1: 7, 2: 4 * W + W - 1, 3: 8 * W + 7}[slot]
    return {"slot": slot, "idx": idx, "open": True, "locked": False, "target_type": ttype,
            "target_list": target, "target_clear": False, "target_visited": 0, **kw}


def test_strategy_explores_before_boss():
    strat = ScriptedStrategy(ItemPolicy.load().allowed_rooms)
    w = World()
    w.update(floor_obs(0, [door(0, 1, ROOM_BOSS), door(2, 2), door(1, 3, 7)]))  # 7 = secret
    g = strat.goal(w, step=1)
    assert g.kind == "door" and g.slot == 2 and g.target_room == 2


def test_strategy_goes_to_boss_then_trapdoor():
    strat = ScriptedStrategy(ItemPolicy.load().allowed_rooms)
    w = World()
    w.update(floor_obs(0, [door(0, 1, ROOM_BOSS), door(2, 2)]))
    w.update(floor_obs(2, [door(0, 0)]))                       # explored room 2
    w.update(floor_obs(0, [door(0, 1, ROOM_BOSS), door(2, 2)]))
    g = strat.goal(w, step=3)
    assert g.kind == "door" and g.slot == 0 and g.target_room == 1
    trap = {(7, 6): (17, 1, 0)}
    w.update(floor_obs(1, [door(2, 0)], room={"type": ROOM_BOSS, "grid": grid_1x1(trap)}))
    assert strat.goal(w, step=4).kind == "trapdoor"


def test_strategy_leaves_a_boss_room_without_trapdoor_for_the_other_boss():
    # Curse of the Labyrinth: the first boss room of an XL floor never gets a trapdoor.
    strat = ScriptedStrategy(ItemPolicy.load().allowed_rooms)
    w = World()
    w.update(floor_obs(0, [door(0, 1, ROOM_BOSS), door(2, 2)]))
    w.update(floor_obs(2, [door(0, 0), door(2, 5, ROOM_BOSS)]))   # a second boss room
    w.update(floor_obs(0, [door(0, 1, ROOM_BOSS), door(2, 2)]))
    w.update(floor_obs(1, [door(2, 0)], room={"type": ROOM_BOSS}))
    assert strat.goal(w, step=10).kind == "idle"                  # waits for a trapdoor first
    assert strat.goal(w, step=10 + TRAPDOOR_WAIT - 1).kind == "idle"
    g = strat.goal(w, step=10 + TRAPDOOR_WAIT)
    assert g.kind == "door" and g.target_room == 5 and g.slot == 2
    w.update(floor_obs(0, [door(0, 1, ROOM_BOSS), door(2, 2)]))   # on the way: not back to 1
    assert strat.goal(w, step=400).target_room == 5


def _wait_in_boss_room_1(w: World, strat: ScriptedStrategy, near, doors):
    """His goal there once no trapdoor has come, with no time left to explore."""
    w.update(floor_obs(3, near))
    strat.goal(w, step=1)
    strat.floor_start = -10**6
    w.update(floor_obs(1, doors, room={"type": ROOM_BOSS}))
    assert strat.goal(w, step=10).kind == "idle"
    return strat.goal(w, step=10 + TRAPDOOR_WAIT)


def test_strategy_goes_back_to_the_boss_room_with_the_trapdoor():
    """12-24, a Labyrinth floor: from the second boss room he went back for hearts, then walked
    between the first one (nearer, no trapdoor) and the room next to it until he was stopped."""
    strat = ScriptedStrategy(ItemPolicy.load().allowed_rooms)
    w, near = World(), [door(1, 1, ROOM_BOSS, target_clear=True), door(2, 4)]
    assert _wait_in_boss_room_1(w, strat, near, [door(3, 3), door(1, 2, ROOM_BOSS)]
                                ).target_room == 2
    trap = {(7, 6): (17, 1, 0)}
    w.update(floor_obs(2, [door(3, 1, ROOM_BOSS, target_clear=True)], room={"type": ROOM_BOSS,
                                                        "grid": grid_1x1(trap)}))
    assert strat.goal(w, step=500).kind == "trapdoor"
    first = [door(3, 3), door(1, 2, ROOM_BOSS, target_clear=True)]
    w.update(floor_obs(1, first, room={"type": ROOM_BOSS}))
    assert strat.goal(w, step=510).target_room == 2
    w.update(floor_obs(3, near))
    assert strat.goal(w, step=520).target_room == 2
    w.update(floor_obs(1, first, room={"type": ROOM_BOSS}))
    assert strat.goal(w, step=530).target_room == 2


def test_strategy_explores_when_the_only_boss_room_has_no_trapdoor():
    strat = ScriptedStrategy(ItemPolicy.load().allowed_rooms)
    w, near = World(), [door(1, 1, ROOM_BOSS, target_clear=True), door(2, 4)]
    assert _wait_in_boss_room_1(w, strat, near, [door(3, 3)]).target_room == 4
    w.update(floor_obs(3, near))
    assert strat.goal(w, step=400).target_room == 4  # not back to 1


def test_strategy_skips_locked_door_without_key_and_blacklists_failures():
    strat = ScriptedStrategy(ItemPolicy.load().allowed_rooms)
    w = World()
    obs = floor_obs(0, [door(0, 1, ROOM_TREASURE, locked=True), door(2, 2)])
    obs["player"]["keys"] = 0
    w.update(obs)
    g = strat.goal(w, step=1)
    assert g.slot == 2
    strat.report("door_failed", w, g)
    assert strat.goal(w, step=2).kind == "idle"


def test_doors_that_failed_are_tried_again_when_nothing_else_is_left():
    strat, w = ScriptedStrategy(ItemPolicy.load().allowed_rooms), World()
    w.update(floor_obs(0, [door(2, 2)]))
    strat.report("door_failed", w, strat.goal(w, step=1))
    assert strat.goal(w, step=2).kind == "idle"
    assert strat.goal(w, step=2 + RETRY_WAIT).target_room == 2
    strat.report("door_failed", w, strat.goal(w, step=3 + RETRY_WAIT))
    assert strat.goal(w, step=4 + RETRY_WAIT).kind == "idle"     # and so on, not at every step


def test_strategy_explores_when_it_knows_the_boss_room_but_no_way_there():
    """A teleport took him from the known part of the floor to a room he hadn't been in."""
    strat, w = ScriptedStrategy(ItemPolicy.load().allowed_rooms), World()
    w.update(floor_obs(0, [door(0, 1, ROOM_BOSS), door(1, 3, ROOM_TREASURE)]))
    w.update(floor_obs(8, [door(2, 9)]))
    assert strat.goal(w, step=1).target_room == 9


def test_strategy_stops_exploring_once_treasure_and_boss_are_known():
    strat = ScriptedStrategy(ItemPolicy.load().allowed_rooms)
    w = World()
    w.update(floor_obs(0, [door(0, 1, ROOM_BOSS), door(2, 2, ROOM_TREASURE), door(3, 4)]))
    g = strat.goal(w, step=1)
    assert g.target_room == 2                                  # treasure, not room 4
    w.update(floor_obs(2, [door(0, 0)], room={"type": ROOM_TREASURE}))
    w.update(floor_obs(0, [door(0, 1, ROOM_BOSS), door(2, 2, ROOM_TREASURE), door(3, 4)]))
    assert strat.goal(w, step=2).target_room == 1              # then straight to the boss


# --------------------------------------------------------------------------- damage

def test_damage_classification():
    assert classify(DAMAGE_CURSED_DOOR | DAMAGE_NO_PENALTIES, 1) == "intentional"
    assert classify(DAMAGE_CHEST | DAMAGE_NO_PENALTIES, 1) == "intentional"
    assert classify(DAMAGE_SPIKES | DAMAGE_NO_PENALTIES, 13) == "intentional"
    assert classify(DAMAGE_SPIKES, 1) == "hit"
    assert classify(DAMAGE_FAKE, 1) == "fake"
    assert classify(0, 1) == "hit"
    log = DamageLog()
    log.record({"flags": 0, "amount": 1}, "low", 1)
    log.record({"flags": DAMAGE_CHEST | DAMAGE_NO_PENALTIES, "amount": 1}, "mid", 1)
    assert log.hits == {"low": 1} and log.intentional == 1


# --------------------------------------------------------------------------- end to end

def test_agent_controller_through_bridge():
    agent = AgentController("fight")
    b = Bridge(mode="control", controller=agent)
    b.handle({"v": S.SCHEMA_VERSION, "t": "hello"})
    replies, _ = b.handle(raw_obs(mode="control", npcs=[npc(10, 4)]))
    act = replies[-1]
    assert act["t"] == "act" and act["shoot"] == SHOOT["E"]
    b.handle({"v": S.SCHEMA_VERSION, "t": "event", "name": "damage", "flags": 0, "amount": 1})
    assert agent.damage.hits == {"low": 1}
    assert "fight/combat" in agent.status()


def test_agent_walk_task_moves():
    agent = AgentController("walk", seed=1)
    moves = {agent.act(raw_obs(room={"clear": True}), step)[0] for step in range(5)}
    assert moves != {0}


def test_agent_waits_for_grid():
    agent = AgentController("play")
    obs = raw_obs()
    del obs["room"]["grid"]
    assert agent.act(obs, 1) == (0, 0)
    assert math.isfinite(agent.world.room_id)


def test_damage_devil_payment_and_machines():
    from agent.damage import DAMAGE_RED_HEARTS
    assert classify(DAMAGE_SPIKES | DAMAGE_NO_PENALTIES, 14) == "intentional"   # devil deal
    assert classify(DAMAGE_RED_HEARTS, 1, source_type=6) == "machine"          # blood donation
    log = DamageLog()
    log.record({"flags": DAMAGE_RED_HEARTS, "amount": 1, "source_type": 6}, "mid", 1)
    assert log.machine == 1 and log.total == 0


def test_machines_are_solid_for_pathing():
    from agent.astar import room_cost
    x, y = tile_center(7, 2)
    w = world_of(**clear_room(slots=[{"x": x, "y": y, "vx": 0, "vy": 0, "size": 13,
                                      "var": 2, "sub": 0, "coll": 4}]))
    assert room_cost(w)[2, 7] == INF



def test_combat_does_not_dither_in_front_of_a_rock():
    # Seen in game: two enemies at the same diagonal distance, a pot straight
    # ahead. The old scorer changed its move every single step (39/39 here)
    # and the player never got past the pot.
    rocks = {(7, 4): (GRID_ROCK, 0, COLL_SOLID)}
    bot, w, moves = BaselineCombat(), World(), []
    x, y = tile_center(7, 5)
    for step in range(40):
        s = 1 if step % 2 else -1          # enemies twitch a few pixels
        w.update(raw_obs(player={"x": x, "y": y, "vx": 0.0, "vy": 0.0},
                         npcs=[npc(4, 1, y=tile_center(4, 1)[1] + 3 * s),
                               npc(10, 1, y=tile_center(10, 1)[1] - 3 * s)],
                         room={"grid": grid_1x1(rocks)}))
        moves.append(bot.act(w)[0])
    changes = sum(a != b for a, b in zip(moves, moves[1:], strict=False))
    assert changes <= 2, moves
    assert moves[-1] != 0


def test_combat_scores_danger_after_being_blocked():
    # Flush against the west wall with an enemy on top of us: pushing west goes
    # nowhere, so it must cost at least as much as standing still. (Cutting a
    # blocked trajectory short used to drop its remaining danger, so pushing
    # into walls looked safest: seen pinning the bot in a corner during a boss.)
    from agent.baseline_combat import _Threats
    from agent.physics import predict
    x0 = tile_center(0, 0)[0] + 20 + 10.5                         # wall edge + radius
    w = world_of(player={"x": x0, "y": tile_center(1, 4)[1], "vx": 0.0, "vy": 0.0},
                 npcs=[npc(1.4, 4)])
    th, p = _Threats(w, False), w.player
    cost = {m: th.cost(predict(p.x, p.y, 0, 0, m, 1.0, 10), p.r)[0] for m in range(S.N_MOVE)}
    assert cost[MOVE["W"]] > 0.8 * cost[MOVE["none"]]    # old code: ~0.1x


def test_combat_moves_out_of_bomb_blast():
    x, y = tile_center(7, 4)
    w = world_of(player=at(7, 4), bombs=[{"x": x + 15, "y": y, "vx": 0, "vy": 0, "size": 10,
                                          "var": 3, "age": 30, "radius_mult": 1.0}])
    move, _ = BaselineCombat().act(w)
    assert S.MOVE_VEC[move][0] < 0                                  # away from the bomb (west)


def test_combat_avoids_jumping_boss_landing_zone():
    x, y = tile_center(7, 4)
    w = world_of(player=at(7, 4), npcs=[npc(7.6, 4, coll=0, boss=True, size=30)])
    move, _ = BaselineCombat().act(w)
    assert S.MOVE_VEC[move][0] < 0                                  # moves away, west


def test_paths_keep_away_from_fires():
    from agent.astar import COST_NEAR_FIRE, room_cost
    x, y = tile_center(7, 4)
    w = world_of(npcs=[npc(7, 4, type=33, var=1, coll=4)])
    cost = room_cost(w)
    assert cost[4, 8] == 1.0 + COST_NEAR_FIRE and cost[4, 10] == 1.0


def test_act_messages_carry_agent_debug():
    agent = AgentController("fight")
    b = Bridge(mode="control", controller=agent)
    b.handle({"v": S.SCHEMA_VERSION, "t": "hello"})
    replies, _ = b.handle(raw_obs(mode="control", npcs=[npc(10, 4)]))
    dbg = replies[-1]["dbg"]
    assert dbg["mode"] == "combat" and dbg["tier"] == "low" and dbg["target"][0] == 10


def test_waits_on_fresh_pedestal_instead_of_writing_it_off():
    # Boss items spawn with Wait=20: touching one then does nothing. The bot used
    # to mark it "touched" on arrival and never come back for it.
    rc = RoomController()
    p = at(7, 4)
    item = {"x": p["x"] + 4, "y": p["y"], "var": 100, "sub": 1, "price": 0, "wait": 15}
    w = world_of(**clear_room(player=p, pickups=[item]))
    out = rc.act(w, Goal("trapdoor"), step=1)
    assert out.mode == "cleanup" and 1 not in rc.touched_items
    w.update(raw_obs(**clear_room(player=p, pickups=[{**item, "wait": 0}])))
    rc.act(w, Goal("trapdoor"), step=2)
    assert 1 in rc.touched_items                    # now it counts as taken


# ------------------------------------------------------------- fixes from the 2026-12-16 floor eval

def _cells(rocks=(), poop=(), spikes=()) -> dict:
    cells = {t: (GRID_ROCK, 0, COLL_SOLID) for t in rocks}
    cells.update({t: (GRID_POOP, 0, COLL_SOLID) for t in poop})
    cells.update({t: (GRID_SPIKES, 0, COLL_NONE) for t in spikes})
    return cells


def _pocket_room() -> dict:
    # From a real run: two gapers in the bottom-right pocket, sealed off by a
    # rock row with a poop as the only way in. The bot stood at (12, 4) for 800
    # steps firing off-axis into a rock instead of shooting the poop.
    rocks = [(c, 5) for c in range(9, 13)] + [(8, 6), (8, 7), (7, 4)]
    return grid_1x1(_cells(rocks=rocks, poop=[(13, 5)]))


def test_combat_shoots_the_poop_sealing_off_the_enemies():
    w = world_of(player=at(12, 4), npcs=[npc(9, 6), npc(10, 6)], room={"grid": _pocket_room()})
    bot = BaselineCombat()
    move, _ = bot.act(w)
    assert bot.debug.blocker == (13, 5)
    assert S.MOVE_VEC[move][0] > 0                  # steps over to line up with the poop
    w = world_of(player=at(13, 4), npcs=[npc(9, 6), npc(10, 6)], room={"grid": _pocket_room()})
    _, shoot = BaselineCombat().act(w)
    assert shoot == SHOOT["S"]


def test_combat_no_hopeful_shot_that_ends_in_a_rock():
    # Target diagonally below-left; a tear fired west passes over it into a rock.
    w = world_of(player=at(3, 1), npcs=[npc(2, 2)], room={"grid": grid_1x1(_cells(rocks=[(1, 1)]))})
    _, shoot = BaselineCombat().act(w)
    assert shoot != SHOOT["W"]


def test_combat_does_not_cross_spikes_to_a_firing_spot():
    # Spike/rock column at col 11 walls off the enemy; a firing spot exists only beyond it.
    col = {(11, r) for r in range(1, 8)}
    rocks = [(11, 3), (11, 5)]
    grid = grid_1x1(_cells(rocks=rocks, spikes=[t for t in col if t not in rocks]))
    w = world_of(player=at(10, 4), npcs=[npc(13, 3)], room={"grid": grid})
    bot = BaselineCombat()
    for _ in range(3):
        move, _ = bot.act(w)
        traj = predict(w.player.x, w.player.y, 0, 0, move, 1.0, 10)
        assert not any(w.grid.has(*w.grid.tile_of(x, y), "spikes") for x, y in traj[:6])
    assert w.grid.tile_of(*bot.debug.goal)[0] < 11


def _spike_ring(center):
    c, r = center
    return [(c + dc, r + dr) for dc in (-1, 0, 1) for dr in (-1, 0, 1) if dc or dr]


def test_cleanup_skips_pickups_only_reachable_over_spikes():
    cx, cy = tile_center(10, 4)
    grid = grid_1x1(_cells(spikes=_spike_ring((10, 4))))
    coin = {"x": cx, "y": cy, "var": 20, "sub": 1, "price": 0}
    w = world_of(**clear_room(player=at(5, 4), pickups=[coin], room={"clear": True, "grid": grid}))
    assert RoomController().act(w, Goal(), step=1).mode == "idle"
    # A pedestal item is worth a heart with health to spare.
    item = {**coin, "var": 100, "sub": 1}
    w = world_of(**clear_room(player=at(5, 4), pickups=[item], room={"clear": True, "grid": grid}))
    assert RoomController().act(w, Goal(), step=1).mode == "cleanup"


@pytest.mark.parametrize("item, hearts, soul, stage, crosses", [
    (10, 6, 0, 1, True),        # Halo of Flies is worth a third heart on floor 1 ...
    (10, 6, 0, 7, False),       # ... and not on floor 7
    (10, 4, 2, 2, True),        # soul hearts count
    (10, 3, 0, 1, False),       # would leave less than a heart
    (10, 4, 0, 5, False),       # the second heart is dear
    (30, 6, 0, 2, False),       # Mom's Heels are worth little
])
def test_crosses_spikes_only_for_what_is_worth_the_heart(item, hearts, soul, stage, crosses):
    cx, cy = tile_center(10, 4)
    grid = grid_1x1(_cells(spikes=_spike_ring((10, 4))))
    pk = {"x": cx, "y": cy, "var": 100, "sub": item, "price": 0}
    w = world_of(**clear_room(player={**at(5, 4), "hearts": hearts, "soul": soul}, pickups=[pk],
                              room={"clear": True, "grid": grid, "stage": stage}))
    mode = RoomController().act(w, Goal(), step=1).mode
    assert mode == ("cleanup" if crosses else "idle")


@pytest.mark.parametrize("item, price, hearts, stage, crosses", [
    (4, -1, 12, 2, True),       # Cricket's Head is worth a container and the spikes ...
    (4, -1, 4, 6, False),       # ... but not late in the run with two hearts
    (10, -1, 6, 2, True),       # Halo of Flies for one container ...
    (10, -2, 6, 2, False),      # ... not for two
    (10, 0, 6, 2, True),
])
def test_a_deal_behind_spikes_must_be_worth_both(item, price, hearts, stage, crosses):
    """25 hits in cleared rooms were on the way to a deal judged as if it were free (C49)."""
    cx, cy = tile_center(10, 4)
    grid = grid_1x1(_cells(spikes=_spike_ring((10, 4))))
    pk = {"x": cx, "y": cy, "var": 100, "sub": item, "price": price}
    w = world_of(**clear_room(player={**at(5, 4), "hearts": hearts, "max_hearts": hearts},
                              pickups=[pk], room={"clear": True, "grid": grid, "stage": stage}))
    rc = RoomController(use=ItemUser())
    assert rc._worth_spikes(w, w.pickups[0], "leave") is crosses


def test_does_not_turn_back_once_the_spikes_have_hurt_him():
    # The spikes' own damage takes him under the health limit halfway across.
    cx, cy = tile_center(10, 4)
    grid = grid_1x1(_cells(spikes=_spike_ring((10, 4))))
    pk = {"x": cx, "y": cy, "var": 100, "sub": 10, "price": 0}
    rc = RoomController()

    def act(col, hearts, step):
        w = world_of(**clear_room(player={**at(col, 4), "hearts": hearts, "soul": 0},
                                  pickups=[pk], room={"clear": True, "grid": grid}))
        return rc.act(w, Goal(), step=step)

    assert act(8, 6, 1).mode == "cleanup"
    for step, col in enumerate((8.6, 9.0, 9.4), start=2):
        out = act(col, 4, step)
        assert (out.mode, out.move) == ("cleanup", MOVE["E"])
    assert act(8, 3, 9).mode == "idle"      # hurt by something else before reaching them


def test_cleanup_does_not_cut_a_spike_corner_on_the_last_stretch():
    # From a real run: within a tile of a coin, the bot walked straight at it,
    # diagonally across the corner of a spike tile (a full heart).
    cx, cy = tile_center(10, 4)
    grid = grid_1x1(_cells(spikes=[(9, 4)]))
    coin = {"x": cx, "y": cy, "var": 20, "sub": 1, "price": 0}
    w = world_of(**clear_room(player=at(9.3, 3.4), pickups=[coin],
                              room={"clear": True, "grid": grid}))
    out = RoomController().act(w, Goal(), step=1)
    assert out.mode == "cleanup"
    traj = predict(w.player.x, w.player.y, 0, 0, out.move, 1.0, 8)
    assert not any(w.grid.has(*w.grid.tile_of(x, y), "spikes") for x, y in traj)


def test_item_policy_batteries_and_held_items():
    pol = ItemPolicy.load()
    battery = Pickup(0, 0, 90, 1, 0)
    assert not pol.wants(battery, {"active": 105, "active_charge": 6, "active_max": 6})
    assert pol.wants(battery, {"active": 105, "active_charge": 2, "active_max": 6})
    assert not pol.wants(battery, {"active": 0, "active_charge": 0, "active_max": 0})
    trinket, card, pill = Pickup(0, 0, 350, 5, 0), Pickup(0, 0, 300, 1, 0), Pickup(0, 0, 70, 3, 0)
    empty = {"trinket0": 0, "trinket1": 0, "max_trinkets": 1, "card": 0, "pill": 0}
    assert pol.wants(trinket, empty) and pol.wants(card, empty) and pol.wants(pill, empty)
    holding = {**empty, "trinket0": 7, "pill": 2}
    assert not pol.wants(trinket, holding)
    assert not pol.wants(card, holding) and not pol.wants(pill, holding)
    assert pol.wants(trinket, {**holding, "max_trinkets": 2})      # second trinket slot


def test_cleanup_does_not_swap_trinkets_back_and_forth_on_old_mods():
    # Without held-item fields: after touching both trinkets, leave them be.
    rc = RoomController()
    p = at(7, 4)
    a = {"x": p["x"] + 4, "y": p["y"], "var": 350, "sub": 5, "price": 0}
    b = {"x": p["x"] + 120, "y": p["y"], "var": 350, "sub": 9, "price": 0}
    w = world_of(**clear_room(player=p, pickups=[a, b]))
    rc.act(w, Goal(), step=1)                          # touches a (picks it up)
    w = world_of(**clear_room(player=at(10, 4), pickups=[{**b, "x": p["x"] + 124}]))
    rc.act(w, Goal(), step=2)                          # touches b: a drops where b was
    w = world_of(**clear_room(player=at(10, 4), pickups=[{**a, "x": p["x"] + 124}]))
    assert rc.act(w, Goal(), step=3).mode == "idle"


# ------------------------------------------------------------- fixes from the 2026-12-17 floor eval

def test_combat_steps_into_a_one_tile_gap():
    # From a real run: a Horf at the bottom of a 1-wide gap between rock columns,
    # the firing spot inside the gap's mouth, the player just up-left of it. Every
    # move overshot the mouth or hit a rock by its end point, so it stood still
    # for 3600 steps.
    rocks = [(c, r) for c in (8, 10) for r in range(2, 7)]
    w = world_of(player=at(8.3, 1.25), npcs=[npc(9, 6, type=12, hp=4.8)],
                 room={"grid": grid_1x1(_cells(rocks=rocks))})
    bot = BaselineCombat()
    move, _ = bot.act(w)
    gc, gr = w.grid.tile_of(*bot.debug.goal)
    assert gc == 9 and 2 <= gr <= 5                 # inside the gap
    assert S.MOVE_VEC[move][0] > 0                  # toward the gap, not standing still


def test_combat_gives_up_on_a_firing_spot_that_goes_nowhere():
    w = world_of(player=at(3, 4), npcs=[npc(10, 4)])
    bot = BaselineCombat()
    bot.act(w)
    first = w.grid.tile_of(*bot.debug.goal)
    for _ in range(100):                            # 6+ s without moving or doing damage
        bot.act(w)
    assert first in bot.banned
    assert w.grid.tile_of(*bot.debug.goal) != first


def test_navigation_detour_is_not_stuck():
    # From a real run: the route to a pressure plate first led away from it.
    # Straight-line distance grew for 3 s, "stuck" fired, and the random walk
    # that follows stepped onto spikes.
    wall = [(8, r) for r in range(1, 7)]
    grid = grid_1x1(_cells(rocks=wall))
    route = [(7, r) for r in range(1, 8)] + [(8, 7)] + [(9, r) for r in range(7, 0, -1)]
    nav, step = Navigator(), 0
    for tile in route[:-1]:
        for _ in range(6):                          # ~7 units per decision step
            w = world_of(**clear_room(player=at(*tile), room={"clear": True, "grid": grid}))
            res = nav.to_tile(w, cost_map(w.grid), (9, 1), step)
            assert res.status != "stuck", (tile, step)
            step += 1


def test_stuck_random_walk_keeps_off_spikes():
    spikes = [t for t in _spike_ring((7, 4)) if t != (8, 4)]     # one way out: east
    grid = grid_1x1(_cells(spikes=spikes))
    w = world_of(**clear_room(player=at(7, 4), room={"clear": True, "grid": grid}))
    rc = RoomController()
    rc.act(w, Goal(), step=1)
    rc.state.wander_until = 40
    for step in range(2, 40):
        out = rc.act(w, Goal(), step=step)
        assert out.mode == "stuck"
        dx, dy = S.MOVE_VEC[out.move]
        assert out.move == 0 or (dx > 0 and dy == 0), S.MOVE[out.move]


def _fire_ring_room(player: dict) -> World:
    # From a real run: a key behind four red fires.
    fires = [npc(c, r, type=33, var=1, hp=5, coll=4) for c, r in ((7, 4), (9, 4), (8, 3), (8, 5))]
    cx, cy = tile_center(8, 4)
    key = {"x": cx, "y": cy, "var": 30, "sub": 1, "price": 0}
    return world_of(**clear_room(player=player, npcs=fires, pickups=[key]))


def test_shoots_a_fire_from_range_instead_of_walking_into_it():
    rc = RoomController()
    out = rc.act(_fire_ring_room(at(5, 4)), Goal(), step=1)
    assert out.mode == "blocked" and out.shoot == SHOOT["E"]
    assert S.MOVE_VEC[out.move][0] <= 0             # stops two tiles short
    out = RoomController().act(_fire_ring_room(at(6, 4)), Goal(), step=1)
    assert out.mode == "blocked" and out.shoot == SHOOT["E"]
    assert S.MOVE_VEC[out.move][0] < 0              # too close: backs off


def test_steps_off_a_closed_trapdoor():
    def room(state):
        cells = {(7, 2): (17, state, COLL_NONE)}
        grid = grid_1x1(cells)
        return world_of(**clear_room(player=at(7, 2.2), room={"clear": True, "grid": grid}))
    out = RoomController().act(room(0), Goal("trapdoor"), step=1)
    assert out.mode == "navigate" and S.MOVE_VEC[out.move][1] > 0   # away (down), it's shut
    out = RoomController().act(room(1), Goal("trapdoor"), step=1)
    assert S.MOVE_VEC[out.move][1] <= 0                              # open: onto it


def test_cursed_penny_is_blocklisted():
    pol = ItemPolicy.load()
    empty = {"trinket0": 0, "trinket1": 0, "max_trinkets": 1, "card": 0, "pill": 0}
    assert not pol.wants(Pickup(0, 0, 350, 172, 0), empty)
    assert not pol.wants(Pickup(0, 0, 350, 172 | 0x8000, 0), empty)   # golden
    assert pol.wants(Pickup(0, 0, 350, 5, 0), empty)


# ------------------------------------------- never stuck in combat (2026-12-17 eval)

def _walk_sim(rc: RoomController, room: dict, player: tuple[float, float],
              npcs: list[dict], steps: int) -> list[tuple[float, float]]:
    """Crude kinematics: 9 units per step along the chosen move, sliding along obstacles."""
    x, y = player
    trail = []
    for step in range(1, steps + 1):
        w = world_of(player={"x": x, "y": y, "vx": 0.0, "vy": 0.0}, npcs=npcs, room=room)
        out = rc.act(w, Goal(), step)
        vx, vy = S.MOVE_VEC[out.move]
        n = math.hypot(vx, vy) or 1.0

        g = w.grid
        for nx, ny in ((x + 9 * vx / n, y + 9 * vy / n), (x + 9 * vx / n, y), (x, y + 9 * vy / n)):
            if all(g.walkable(*g.tile_of(nx + ox, ny + oy)) for ox in (-7, 7) for oy in (-7, 7)):
                x, y = nx, ny
                break
        trail.append((x, y))
    return trail


def test_combat_never_stands_still_in_winding_corridors():
    # From a real run: a room of 1-tile corridors, spiders far away along them.
    # The combat bot's 10-update rollouts hit a wall whichever way, so it stood
    # still for 2300 steps. The watchdog walks the A* path instead.
    rocks = []
    for i, c in enumerate((2, 4, 6, 8, 10, 12)):
        rows = range(2, 8) if i % 2 == 0 else range(1, 7)
        rocks += [(c, r) for r in rows]
    room = {"grid": grid_1x1(_cells(rocks=rocks))}
    enemy = npc(5, 4)
    trail = _walk_sim(RoomController(), room, tile_center(13, 6), [enemy], 500)
    w = world_of(player=at(13, 6), room=room)
    cols = {w.grid.tile_of(x, y)[0] for x, y in trail}
    assert min(cols) <= 5, sorted(cols)              # reached the enemy's corridor


def test_world_keeps_what_he_holds():
    """Mod 0.4.2 sends `held` only when it changes; older mods and logs never do."""
    w = World()
    w.update(raw_obs())
    assert w.items is None and w.trinkets is None          # not reported
    w.update(raw_obs(held={"items": "105:1,245:2", "trinkets": "12,32800"}))
    assert w.items == {105: 1, 245: 2} and w.trinkets == {12, 32800}
    w.update(raw_obs())                                    # no change: kept
    assert w.items == {105: 1, 245: 2} and w.trinkets == {12, 32800}
    w.update(raw_obs(held={"items": "", "trinkets": ""}))  # holds nothing: known, and empty
    assert w.items == {} and w.trinkets == frozenset()
    w.reset()                                              # a new run
    assert w.items is None and w.trinkets is None


def test_friendly_chargers_do_not_keep_him_in_a_cleared_room():
    """My Shadow's chargers (23.0.1, flags as logged 2026-12-25) stay when the fight is over:
    he fought them for up to 40 s in every cleared room."""
    friend = npc(9, 4, type=23, sub=1, eflags=536871168)
    w = world_of(npcs=[friend], room={"clear": True})
    assert not w.targets and not w.threats
    assert fight_mode(w, new_room_state(1, 0), 0) is None
    # Next to a real enemy only that one counts, and a charm that wears off is still an enemy.
    w = world_of(npcs=[friend, npc(4, 4)], room={"clear": False})
    assert [e.type for e in w.targets] == [10]
    assert world_of(npcs=[npc(4, 4, eflags=S.ENTITY_FLAG_CHARM)]).targets


# --------------------------------------------------------------- C35, C36: which pickup, how long

def test_keeps_the_pickup_he_set_out_for():
    """80K2 79VR, stage 2 boss room: a heart and an item at about the same distance, and each
    step towards one made the other nearer: 450 steps left and right."""
    coin = {"var": 20, "sub": 1, "price": 0}
    left, right = at(4, 4), at(10, 4)
    both = [{**coin, "x": left["x"], "y": left["y"]}, {**coin, "x": right["x"], "y": right["y"]}]
    rc = RoomController()

    def act(col, step, pickups=both):
        w = world_of(**clear_room(player=at(col, 4), pickups=pickups))
        return S.MOVE_VEC[rc.act(w, Goal(), step=step).move][0]

    first = act(6.9, 1)
    assert first < 0                                     # the nearer one, on the left
    assert [act(col, i) < 0 for i, col in enumerate((7.1, 6.9, 7.1), 2)] == [True] * 3
    slid = [{**both[0], "x": both[0]["x"] + 8}, both[1]]
    assert act(7.1, 5, slid) < 0                         # the same one, sliding
    rc.state.ignored.add((20, 4, 4))                     # given up
    assert act(6.9, 6) > 0                               # the next one


def test_gives_up_on_a_pickup_he_cannot_get_to():
    """Y796 7W6Q: 450 steps of walking at a coin across a pit, on each of three visits."""
    x, y = tile_center(11, 4)
    coin = {"x": x, "y": y, "var": 20, "sub": 1, "price": 0}
    rc = RoomController()

    def act(step, col=10.1, idx=71, **player):
        w = world_of(**clear_room(player=at(col, 4, **player), pickups=[coin],
                                  room={"clear": True, "idx": idx}))
        return rc.act(w, Goal(), step=step).mode

    # A dodge or an enemy stops him for a while, then he gets on: not the same thing.
    assert {act(i, col=8) for i in range(1, 41)} == {"cleanup"}
    assert {act(i, col=9) for i in range(41, 81)} == {"cleanup"}
    modes = [act(i) for i in range(81, 141)]             # not moving any more
    assert modes[:45] == ["cleanup"] * 45 and modes[-1] == "idle"
    assert act(141, col=3, idx=72) == "cleanup"          # another room's coin
    assert act(142) == "idle"                            # back: still given up
    rc.reset_run()
    assert act(143) == "cleanup"
