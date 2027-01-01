"""What he buys, what he pays for it, and which shops and deals he goes to (TASKS S6)."""

from __future__ import annotations

import pytest

from agent.controller import AgentController
from agent.damage import classify
from agent.loot import Loot
from agent.room_controller import ItemPolicy
from agent.shopping import HEALTH_PRICES, SPIKE_PRICES, Shopping, best_buys, load_config
from tests.fixtures import G0, tile_center
from tests.test_abilities import Sim, agent_act, door, obs, pickup, play

CONF = load_config()
HEART, ITEM = 10, 100
RED, SOUL = 1, 3
GOOD, BEST, POOR, D6, BRIMSTONE = 7, 4, 9, 105, 118     # worth 6, 9, 2, 7, 0


def _purse(**kw):
    s = {"stage": 2, "phase": "boss", "coins": 0, "bombs": 1, "keys": 1, "hearts": 6,
         "max_hearts": 6, "soul": 0, "bone": 0, "held": 0, "held_value": None,
         "want_key": False, "want_bomb": False, **kw}
    s["health"] = s["hearts"] + s["soul"] + s["bone"]
    s["missing"] = s["max_hearts"] - s["hearts"]
    s["room"] = 24 - s["max_hearts"] - s["soul"]
    return s


def _item(value, price, group=0, active=False, once=False):
    return {"what": "item", "id": 1, "price": price, "group": group, "value": value,
            "active": active, "once": once}


def _heart(price, red=0, soul=0):
    return {"what": "heart", "id": 1, "price": price, "group": 0, "red": red, "soul": soul}


def _thing(what, price=5):
    return {"what": what, "id": 1, "price": price, "group": 0}


R3, S5, K5, B5 = _heart(3, red=2), _heart(5, soul=2), _thing("key"), _thing("bomb")


@pytest.mark.parametrize("purse,offers,buys", [
    # The examples in docs/tasks-done.md (S6), in order.
    ({"coins": 5, "hearts": 2}, [R3, S5, B5], [1]),
    ({"coins": 6, "keys": 0, "want_key": True}, [R3, K5], [1]),
    ({"coins": 15, "hearts": 1}, [_item(6, 15), R3, R3], [1, 2]),
    ({}, [_item(9, -2)], [0]),
    ({}, [_item(8, -2)], [0]),                          # leaves one heart: cheap on stage 2
    ({}, [_item(5, -2)], []),
    ({"hearts": 8, "max_hearts": 8}, [_item(9, -1)], [0]),
    # The user's rule: a good item before hearts, unless health is low.
    ({"coins": 15, "hearts": 5, "max_hearts": 10}, [_item(6, 15), R3, S5, S5], [0]),
    ({"coins": 15, "hearts": 4, "max_hearts": 10}, [_item(6, 15), R3, S5, S5], None),
    # Nothing for nothing: a red heart at full health, a bad item, no money.
    ({"coins": 9}, [R3, _item(1, 7)], []),
    ({"coins": 2, "hearts": 1}, [R3], []),
    # Deeper down the same hearts are dearer.
    ({"stage": 5, "hearts": 8, "max_hearts": 8}, [_item(9, -2)], [0]),
    ({"stage": 7, "hearts": 8, "max_hearts": 8}, [_item(9, -2)], []),
    ({"stage": 5, "hearts": 8, "max_hearts": 8}, [_item(9, -1)], [0]),
    # A red heart stays, unless there are plenty of soul hearts and the item is very good.
    ({"hearts": 2, "max_hearts": 2, "soul": 6}, [_item(8, -1)], [0]),
    ({"hearts": 2, "max_hearts": 2, "soul": 6}, [_item(7, -1)], []),
    ({"hearts": 2, "max_hearts": 2, "soul": 5}, [_item(9, -1)], []),
    ({"hearts": 1, "max_hearts": 2, "soul": 10}, [_item(6, -3)], [0]),   # takes no red
    # Two deals that pass one by one, but not together; and one of a group.
    ({"hearts": 8, "max_hearts": 8}, [_item(7, -1), _item(8, -2)], [1, 0]),   # one heart left
    ({"hearts": 6, "max_hearts": 6}, [_item(7, -1), _item(8, -2)], [1]),       # not both
    ({"hearts": 12, "max_hearts": 12}, [_item(7, -1, 1), _item(8, -1, 1)], [1]),
    # The best item, not the best value for his health.
    ({}, [_item(6, -1), _item(9, -2)], [1]),
    ({"coins": 20}, [_item(7, 7), _item(8, 15)], [1]),
    # Empty containers are the cheapest thing to pay with.
    ({"hearts": 4, "max_hearts": 6}, [_item(6, -1)], [0]),
    # Soul hearts he doesn't have; health for an average item.
    ({"soul": 4}, [_item(8, -3)], []),
    ({"soul": 6}, [_item(8, -3)], [0]),
    ({"hearts": 12, "max_hearts": 12}, [_item(4, -1)], [0]),     # hearts to spare on stage 2
    ({"stage": 6, "hearts": 12, "max_hearts": 12}, [_item(3, -1)], []),
    # A good buy doesn't carry a bad deal in with it.
    ({"stage": 7, "coins": 5, "hearts": 4, "max_hearts": 4}, [_item(6, -1), S5], [1]),
    # An active counts for what it is better than the one he drops.
    ({"coins": 15, "held": 1, "held_value": 6}, [_item(7, 15, active=True)], []),
    ({"coins": 15, "held": 1, "held_value": 6}, [_item(8, 15, active=True, once=True)], [0]),
    # Saving: 3 coins short of a good item while exploring, not once the boss is next.
    ({"coins": 12, "phase": "save"}, [_item(7, 15), B5], []),
    ({"coins": 12}, [_item(7, 15), B5], [1]),
])
def test_what_he_buys(purse, offers, buys):
    got = best_buys(_purse(**purse), offers, CONF)[0]
    if buys is None:                                 # hearts first: not the item
        assert 0 not in got and got
    else:
        assert got == buys


@pytest.mark.parametrize("health", range(1, 13))
@pytest.mark.parametrize("stage", (1, 7))
@pytest.mark.parametrize("price", [*HEALTH_PRICES, *SPIKE_PRICES])
def test_no_deal_takes_his_last_heart(health, stage, price):
    for soul in range(0, health + 1):
        red = health - soul
        s = _purse(stage=stage, hearts=red, max_hearts=red + red % 2, soul=soul)
        for value in (6, 10):
            if price != -1000 and best_buys(s, [_item(value, price)], CONF)[0]:
                if price in SPIKE_PRICES:
                    hurt = CONF["health"].conf["spikes"]["price"]
                    souls_left, red_left = max(0, soul - hurt), red - max(0, hurt - soul)
                else:
                    n, hearts = HEALTH_PRICES[price]
                    souls_left, red_left = soul - 2 * hearts, min(red, s["max_hearts"] - 2 * n)
                assert souls_left + red_left >= 2
                assert red_left >= min(2, red) or souls_left >= 6 and value >= 8


@pytest.mark.parametrize("price", (-1, -3, -10, -5))
def test_the_same_deal_is_taken_on_floor_1_and_refused_on_floor_7(price):
    player = {"hearts": 6, "max_hearts": 6, "soul": 6}
    for stage, buys in ((1, [0]), (7, [])):
        assert best_buys(_purse(stage=stage, **player), [_item(6, price)], CONF)[0] == buys


def test_plenty_of_coins_are_worth_next_to_nothing():
    key = _thing("key", 5)
    assert best_buys(_purse(coins=6, keys=2), [key], CONF)[0] == []
    assert best_buys(_purse(coins=45, keys=2), [key], CONF)[0] == [0]
    model = CONF["health"]
    assert model.coins(0, 5) > 4 * model.coins(40, 45)


# ------------------------------------------------------------------ in the room

class ShopSim(Sim):
    """Walking onto something he can pay buys it."""

    def __init__(self, msg, player_tile, sells=True):
        super().__init__(msg, {}, player_tile)
        self.bought, self.sells, self.touched = [], sells, 0

    def step(self, move, shoot, presses):
        super().step(move, shoot, presses)
        p = self.msg["player"]
        for pk in list(self.msg["pickups"]):
            if abs(pk["x"] - self.x) > 25 or abs(pk["y"] - self.y) > 25 or not pk["sub"]:
                continue
            self.touched += 1
            if not self.sells or pk["price"] > p["coins"]:
                continue
            if pk["price"] > 0:
                p["coins"] -= pk["price"]
            elif pk["price"] < 0:
                n, soul = HEALTH_PRICES[pk["price"]]
                p["max_hearts"] -= 2 * n
                p["hearts"] = min(p["hearts"], p["max_hearts"])
                p["soul"] -= 2 * soul
            if pk["var"] == HEART and pk["sub"] == RED:
                p["hearts"] = min(p["max_hearts"], p["hearts"] + 2)
            if pk["var"] == HEART and pk["sub"] == SOUL:
                p["soul"] += 2
            if pk["var"] == 20:
                p["coins"] += pk["sub"]
            self.bought.append((pk["var"], pk["sub"]))
            if pk["var"] == ITEM:
                pk["sub"] = 0                        # an empty pedestal, price still on it
            else:
                self.msg["pickups"].remove(pk)


def _visit(player, pickups, type_=2, start=(7, 7), sells=True, steps=600, **kw):
    player = {"hearts": 6, "max_hearts": 6, **player}
    msg = obs(player=player, pickups=pickups, room=9, doors=[door(1, 1)],
              room_={"type": type_}, **kw)
    sim, agent = ShopSim(msg, start, sells), AgentController("play")
    left = play(sim, agent_act(agent), steps, lambda: sim.y < G0[1] + 30)
    return sim, agent, left


def test_buys_by_walking_and_leaves():
    sim, agent, left = _visit(
        {"hearts": 2, "coins": 9, "bombs": 1},
        [pickup(5, 4, HEART, RED, price=3), pickup(7, 4, HEART, SOUL, price=5),
         pickup(9, 4, ITEM, GOOD, price=15), pickup(3, 6, 20, 1)])
    assert sorted(sim.bought) == [(HEART, RED), (HEART, SOUL), (20, 1)]
    assert sim.bought[0] == (20, 1)                  # what is free comes first
    assert agent.room.counts["bought"] == 2 and left < 600


def test_does_not_walk_over_what_he_does_not_want():
    sim, _, left = _visit({"coins": 99}, [pickup(7, 5, ITEM, POOR, price=-1),
                                          pickup(7, 3, ITEM, BRIMSTONE, price=15)], 14)
    assert not sim.bought and not sim.touched and left < 600


def test_never_shut_in_by_a_deal():
    row = [pickup(c, 4, ITEM, POOR, price=-1) for c in range(1, 14)]
    assert _visit({"hearts": 12, "max_hearts": 12}, row, 14)[2] < 600


def test_pays_for_a_deal_once():
    deals = [pickup(5, 4, ITEM, GOOD, price=-1), pickup(9, 4, ITEM, BEST, price=-2)]
    sim, agent, left = _visit({}, deals, 14)
    assert sim.bought == [(ITEM, BEST)] and left < 600     # one heart left: no more deals
    assert agent.room.counts["bought"] == 1


def test_gives_up_when_it_will_not_sell():
    sim, agent, left = _visit({"coins": 20}, [pickup(5, 4, ITEM, GOOD, price=15)], sells=False)
    assert agent.room.counts["buy_failed"] == 1 and left < 600


@pytest.mark.parametrize("item", [dict(price=-6), dict(price=15, sub=BRIMSTONE),
                                  dict(price=15, sub=0)])
def test_what_is_never_on_the_menu(item):
    sim, agent, _ = _visit({"coins": 99}, [{**pickup(5, 4, ITEM, GOOD), **item}])
    assert not sim.bought
    assert not [d for d in agent.decisions() if d.get("kind") == "offer"]


def test_a_hidden_item_is_only_bought_as_an_unknown_one():
    agent = AgentController("play")
    msg = obs(player={"coins": 20}, pickups=[pickup(5, 4, ITEM, BEST, price=15, blind=True)],
              room=9, doors=[door(1, 1)], room_={"type": 2})
    agent.act(msg, 1)
    line = next(d for d in agent.decisions() if d.get("kind") == "offer")
    assert line["state"]["offers"][0]["id"] is None and line["state"]["offers"][0]["value"] == 4


def test_rerolls_a_poor_deal_but_not_while_exploring():
    player = {"active": D6, "active_charge": 6, "active_max": 6, "hearts": 12, "max_hearts": 12}
    for doors, pressed in (([door(1, 5, type_=5)], True), ([door(1, 1)], False)):
        agent = AgentController("play")
        agent.act(obs(player=player, pickups=[pickup(5, 4, ITEM, POOR, price=-1)], room=9,
                      doors=doors, room_={"type": 14}), 1)
        assert (agent.presses() == ["item"]) == pressed


def test_a_reroll_must_leave_something_he_can_pay():
    """The new item comes at its own price: a sale is gone, one heart may become two."""
    d6 = {"active": D6, "active_charge": 6, "active_max": 6}
    for player, price, pressed in (({"coins": 8}, 7, False), ({"coins": 15}, 7, True),
                                   ({"hearts": 4, "max_hearts": 4}, -1, False),
                                   ({"hearts": 8, "max_hearts": 8}, -1, True)):
        agent = AgentController("play")
        agent.act(obs(player={**d6, "hearts": 6, "max_hearts": 6, **player}, room=9,
                      pickups=[pickup(5, 4, ITEM, POOR, price=price)],
                      doors=[door(1, 5, type_=5), door(0, 8, type_=2)],
                      room_={"type": 14}), 1)
        offer = [d for d in agent.decisions() if d["kind"] == "offer"]
        assert (agent.presses() == ["item"]) == pressed, (player, offer)


# ------------------------------------------------------------------ bombs in a shop

def _shop_with(player, stock=(), keeper=False, machine=False, type_=2):
    x, y = tile_center(7, 2)
    npc = {"x": x, "y": y, "vx": 0, "vy": 0, "size": 1, "type": 17, "var": 0, "hp": 5,
           "max_hp": 5, "active": False, "vuln": False, "coll": 1}
    x, y = tile_center(3, 1)
    slot = {"x": x, "y": y, "vx": 0, "vy": 0, "size": 12, "var": 8, "coll": 4}
    msg = obs(player={"hearts": 6, "max_hearts": 6, **player}, room=9, doors=[door(1, 1)],
              room_={"type": type_}, pickups=list(stock), npcs=[npc] * keeper,
              slots=[slot] * machine)
    agent = AgentController("play")
    agent.act(msg, 1)
    return agent, msg


@pytest.mark.parametrize("player,kw,why", [
    ({"bombs": 10}, {"keeper": True}, "keeper"),
    ({"bombs": 1, "golden_bomb": True}, {"keeper": True}, "keeper"),
    ({"bombs": 9}, {"keeper": True}, ""),                          # better uses for them
    ({"bombs": 10}, {"keeper": True, "type_": 7}, "keeper"),       # a secret room's
    ({"bombs": 1, "hearts": 2}, {"machine": True, "stock": [pickup(5, 4, HEART, RED, price=3)]},
     "machine"),
    ({"bombs": 1, "hearts": 5}, {"machine": True, "stock": [pickup(5, 4, HEART, RED, price=3)]},
     ""),
    ({"bombs": 1, "coins": 8}, {"machine": True, "stock": [pickup(5, 4, ITEM, BEST, price=15)]},
     "machine"),
    ({"bombs": 1, "coins": 6}, {"machine": True, "stock": [pickup(5, 4, ITEM, BEST, price=15)]},
     ""),                                                          # too far out of reach
    ({"bombs": 1, "coins": 8}, {"machine": True, "stock": [pickup(5, 4, ITEM, GOOD, price=15)]},
     ""),                                                          # good, not very good
    ({"bombs": 3}, {"machine": True}, ""),
])
def test_what_he_bombs_in_a_shop(player, kw, why):
    agent, _ = _shop_with(player, **kw)
    assert agent.goal.why == why and (agent.goal.kind == "bomb") == bool(why)


def test_bombs_a_shopkeeper_once_without_stepping_on_the_goods():
    row = [pickup(c, 4, ITEM, POOR, price=-1) for c in (4, 6, 8, 10)]
    _, msg = _shop_with({"bombs": 12}, row, keeper=True)
    sim, agent = ShopSim(msg, (7, 7)), AgentController("play")
    left = play(sim, agent_act(agent), 900, lambda: sim.y < G0[1] + 30)
    assert msg["player"]["bombs"] == 11 and not sim.touched and left < 900
    assert min(sim.blast_dist) > 90


def test_without_abilities_nothing_is_bought():
    agent = AgentController("play", abilities=False)
    agent.act(obs(player={"coins": 50}, pickups=[pickup(5, 4, ITEM, BEST, price=15)], room=9,
                  doors=[door(1, 1)], room_={"type": 2}), 1)
    assert agent.room.state.pickup is None
    assert not [d for d in agent.decisions() if d["kind"] == "offer"]


# ------------------------------------------------------------------ getting there

def _hall(player, *doors, clear=True, type_=1, room=2):
    agent = AgentController("play")
    agent.act(obs(player={"hearts": 6, "max_hearts": 6, **player}, room=room, clear=clear,
                  doors=doors, room_={"type": type_}), 1)
    return agent


BOSS, TREASURE = door(2, 3, type_=5), door(1, 4, type_=4, locked=True)
SHOP_DOOR, LOCKED_SHOP = door(3, 8, type_=2), door(3, 8, type_=2, locked=True)


@pytest.mark.parametrize("player,doors,goes", [
    ({"coins": 5}, [BOSS, SHOP_DOOR], True),
    ({"coins": 4}, [BOSS, SHOP_DOOR], False),
    ({"coins": 3, "hearts": 5}, [BOSS, SHOP_DOOR], True),
    ({"coins": 2, "hearts": 2}, [BOSS, SHOP_DOOR], False),
    ({"coins": 5, "keys": 1}, [BOSS, LOCKED_SHOP], True),
    ({"coins": 5, "keys": 0}, [BOSS, LOCKED_SHOP], False),
    ({"coins": 5, "keys": 0}, [BOSS, TREASURE, SHOP_DOOR], True),       # may sell a key
    ({"coins": 5, "keys": 1}, [BOSS, TREASURE, LOCKED_SHOP], False),    # treasure room first
])
def test_which_shops_he_goes_to(player, doors, goes):
    assert (_hall(player, *doors).goal.why == "shop") == goes


def test_looks_for_the_shop_before_the_boss_and_before_leaving():
    treasure, new = door(1, 4, type_=4), door(0, 7)
    weak = {"hearts": 4}         # healthy, he sees the whole floor first (rooms.toml)
    assert _hall(weak, BOSS, treasure, new, SHOP_DOOR).goal.target_room == 4   # shop is known
    both = [BOSS, door(1, 4, type_=4, locked=True), new]
    assert _hall({}, *both).goal.target_room == 7                              # find it first
    assert _hall(weak, *both, SHOP_DOOR).goal.target_room == 3
    assert _hall({}, *both, SHOP_DOOR).goal.target_room == 7
    deep = AgentController("play")
    deep.act(obs(player={"hearts": 4, "max_hearts": 6}, room=2, doors=both, stage=7), 1)
    assert deep.goal.target_room == 3                                          # no shops there
    plain = AgentController("play", abilities=False)
    plain.act(obs(room=2, doors=both), 1)
    assert plain.goal.target_room == 3
    after = AgentController("play")
    after.act(obs(room=3, cells={(7, 4): (17, 1, 0)}, room_={"type": 5},
                  doors=[door(1, 4, type_=4, locked=True), new]), 1)
    assert (after.goal.kind, after.goal.target_room) == ("door", 7)


def test_nearly_dead_he_goes_to_the_shop_before_exploring_on():
    new = door(0, 7)
    assert _hall({"coins": 5, "hearts": 2}, new, SHOP_DOOR).goal.why == "shop"
    assert _hall({"coins": 5, "hearts": 6}, new, SHOP_DOOR).goal.why == ""
    # The only key may be needed for a treasure room not found yet.
    assert _hall({"coins": 5, "hearts": 2, "keys": 1}, new, LOCKED_SHOP).goal.why == ""


def _after_a_look(type_, stock, player, then):
    """He looked into room 8 with `player`, and is back in room 2 with `then`."""
    agent = AgentController("play")
    here = dict(room=2, doors=[BOSS, door(3, 8, type_=type_)])
    base = {"hearts": 6, "max_hearts": 6}
    agent.act(obs(player={**base, **player}, **here), 1)
    agent.act(obs(player={**base, **player}, room=8, doors=[door(1, 2)], pickups=stock,
                  room_={"type": type_}), 2)
    agent.act(obs(player={**base, **then}, **here), 3)
    return agent.goal.why


def test_comes_back_to_a_shop_when_he_can_pay():
    stock = [pickup(5, 4, ITEM, GOOD, price=15)]
    assert _after_a_look(2, stock, {"coins": 9}, {"coins": 9}) == ""
    assert _after_a_look(2, stock, {"coins": 9}, {"coins": 15}) == "shop"
    assert _after_a_look(14, [pickup(5, 4, ITEM, GOOD, price=-1)], {"hearts": 3},
                         {"hearts": 6}) == "deal"


@pytest.mark.parametrize("type_", (14, 15))
def test_looks_into_a_deal_room_before_the_trapdoor(type_):
    agent = AgentController("play")
    boss = dict(room=3, cells={(7, 4): (17, 1, 0)}, room_={"type": 5})
    agent.act(obs(doors=[door(1, 507, type_=type_)], **boss), 1)
    assert (agent.goal.why, agent.goal.target_room) == ("deal", 507)
    agent.act(obs(room=507, cell=-1, doors=[door(3, 3, type_=5)], room_={"type": type_}), 2)
    assert (agent.goal.kind, agent.goal.slot) == ("door", 3)
    agent.act(obs(doors=[door(1, 507, type_=type_)], **boss), 3)
    assert agent.goal.kind == "trapdoor"


def test_paying_with_health_is_not_a_hit():
    # Spikes as a price, source grid entity 28 (demos/20261216-004745), wherever it is sold.
    assert {classify(268435584, room, 0) for room in (14, 22, 2, 4)} == {"intentional"}
    # Real spikes next to a deal, and an enemy there.
    assert classify(128, 14, 0) == classify(128, 2, 0) == classify(0, 14, 81) == "hit"


# ------------------------------------------------------------------ one rule, one price (S41)

@pytest.mark.parametrize("value,once,buys", [(5, False, []), (6, False, [0]), (5, True, [0])])
def test_the_swap_margin_holds_in_shops_too(value, once, buys):
    """One point better than the active he holds isn't worth a swap, however cheap."""
    s = _purse(coins=20, held=D6, held_value=4)
    assert best_buys(s, [_item(value, 1, active=True, once=once)], CONF)[0] == buys


def test_a_bomb_costs_the_same_everywhere():
    shop = Shopping(ItemPolicy.load())
    table = shop.conf["points"]["bombs"]
    assert [Loot(shop).spent("bombs", have, 1) for have in range(1, len(table) + 1)] == table
