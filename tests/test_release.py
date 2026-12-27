"""agent/release.py: charging items on purpose, and letting go when it pays."""

from __future__ import annotations

import argparse

import pytest

from agent.controller import AgentController
from agent.policy_combat import add_policy_args, combat_from_args
from agent.release import ChargeRelease, ReleaseConfig
from agent.world import World
from bridge import schema as S
from tests.fixtures import npc, raw_obs, tile_center
from tests.test_policy_combat import _policy_file
from tools.charge_spike import ITEMS, WATCH, ChargeSpike

MAW, MONTEZUMA, LIL_BRIM, GURDY, ABADDON = 399, 680, 275, 384, 679
E, W_, N = (S.SHOOT.index(d) for d in ("E", "W", "N"))
FULL = 39                  # decisions of two updates that fill Maw (78)


class Fight:
    """He stands at tile (7, 4); every step is one decision, two updates."""

    def __init__(self, *items: int, reflex: ChargeRelease | None = None) -> None:
        self.world, self.reflex = World(), reflex or ChargeRelease()
        self.frame, self.held = 100, ",".join(f"{i}:1" for i in items)

    def step(self, shoot: int, npcs, fighting: bool = True, **over) -> int:
        self.frame += 2
        self.world.update(raw_obs(frame=self.frame, npcs=npcs,
                                  held={"items": self.held, "trinkets": ""}, **over))
        return self.reflex.steer(self.world, shoot, fighting)

    def run(self, n: int, shoot: int, npcs, **over) -> list[int]:
        return [self.step(shoot, npcs, **over) for _ in range(n)]


NEAR, FAR = [npc(8, 4, hp=50)], [npc(12, 4, hp=50)]


def test_nothing_changes_without_such_an_item():
    f = Fight(1, 105)
    want = [E, 0, E, E, 0, 0, W_] * 20
    assert [f.step(s, NEAR) for s in want] == want and f.reflex.debug == {}
    f.world.items = None                              # a mod that doesn't say what he holds
    assert f.reflex.steer(f.world, E, True) == E


def test_maw_lets_go_once_full_and_an_enemy_is_near():
    f = Fight(MAW)
    out = f.run(FULL, E, NEAR)
    assert out == [E] * FULL, "let go before it was full"
    assert f.run(2, E, NEAR) == [0, E]                # one decision, then it charges again
    assert f.reflex.debug["charge"] == {"399": 0.0}
    assert f.run(FULL - 1, E, NEAR) == [E] * (FULL - 1)


def test_maw_keeps_its_charge_until_an_enemy_comes_near():
    f = Fight(MAW)
    assert f.run(80, E, FAR) == [E] * 80
    assert f.step(E, NEAR) == 0


def test_a_pause_of_the_policy_does_not_lose_the_charge():
    f = Fight(MAW)
    out = [f.step(0 if i % 10 == 9 else E, FAR) for i in range(FULL)]
    assert out == [E] * FULL
    assert f.step(E, NEAR) == 0
    g = Fight(MAW)
    g.run(20, E, FAR)
    gap = g.reflex.conf.hold_gap
    assert g.run(gap + 2, 0, FAR) == [E] * gap + [0, 0], "held on for ever"
    assert g.run(20, E, NEAR) == [E] * 20, "the charge outlived the pause"


def test_no_fire_is_held_without_anything_to_shoot():
    f = Fight(MAW)
    f.run(20, E, FAR)
    assert f.step(0, []) == 0


def test_only_the_fighter_is_overruled_but_all_fire_charges():
    f = Fight(MAW)
    assert f.run(FULL + 5, E, NEAR, fighting=False) == [E] * (FULL + 5)
    assert f.step(0, NEAR, fighting=False) == 0
    g = Fight(MAW)
    g.run(FULL, E, NEAR, fighting=False)
    assert g.step(E, NEAR) == 0


def test_a_nearly_dead_enemy_is_not_worth_it():
    f = Fight(MAW)
    weak = [npc(8, 4, hp=2)]
    assert 0 not in f.run(60, E, weak)
    assert f.step(E, [npc(8, 4 + d, hp=4) for d in (0, 0.5)]) == 0      # two of them are


def _moving(vx, vy):
    return {"player": {**raw_obs()["player"], "vx": vx, "vy": vy}}


@pytest.mark.parametrize("shoot", [E, W_, N])
def test_montezuma_fires_behind_the_way_he_moved_whatever_he_shoots(shoot):
    f = Fight(MONTEZUMA)
    east, west = [npc(9, 4, hp=50)], [npc(5, 4, hp=50)]
    assert 0 not in f.run(50, shoot, west, **_moving(0.0, 0.0)), "he has yet to move"
    f.step(shoot, [], **_moving(4.0, 0.0))
    still = _moving(0.1, 0.0)                                           # the last way counts
    assert 0 not in f.run(5, shoot, east, **still)
    assert 0 not in f.run(5, shoot, [npc(5, 6, hp=50)], **still)        # behind, off the line
    assert 0 not in f.run(5, shoot, [npc(3, 4, hp=50)], **still)        # out of reach
    assert f.step(shoot, west, **still) == 0


def test_the_aim_is_the_direction_held_not_the_next_one():
    familiars = [dict(zip(("x", "y"), tile_center(5, 4), strict=True), var=61)]
    f = Fight(LIL_BRIM)
    f.run(50, E, [npc(5, 1, hp=50)], familiars=familiars)
    assert f.step(N, FAR, familiars=familiars) == 0


def test_a_familiar_rests_before_it_charges_again():
    familiars = [dict(zip(("x", "y"), tile_center(5, 4), strict=True), var=61)]
    item = ReleaseConfig.load().items[LIL_BRIM]
    f = Fight(LIL_BRIM)
    out = f.run(100, E, FAR, familiars=familiars)
    first, second = [i for i, s in enumerate(out) if s == 0][:2]
    assert first == item.charge // 2
    assert (second - first) * 2 >= item.rest + item.charge


def test_a_resting_item_does_not_hold_the_others_up():
    f = Fight(MAW, GURDY)
    out = f.run(100, E, NEAR)
    first, second = [i for i, s in enumerate(out) if s == 0][:2]
    assert first == 45 and second - first == FULL + 1, "waited for Gurdy's dash to end"


def test_gurdy_and_abaddon_are_let_go_too():
    x, y = tile_center(5, 4)
    f = Fight(GURDY)
    assert f.run(60, E, FAR, familiars=[{"var": 87, "x": x, "y": y}]).index(0) == 45
    g = Fight(ABADDON)
    familiars = [{"var": 230, "x": x, "y": y}]
    assert 0 not in g.run(30, E, FAR, familiars=familiars)
    assert g.step(E, [npc(5, 5, hp=50)], familiars=familiars) == 0


def test_lil_brimstone_uses_the_familiars_line():
    fx, fy = tile_center(5, 6)
    familiars = [{"var": 61, "x": fx, "y": fy}]
    mine, its = [npc(10, 4, hp=50)], [npc(10, 6, hp=50)]
    f = Fight(LIL_BRIM)
    assert 0 not in f.run(60, E, mine, familiars=familiars)
    assert 0 not in f.run(2, E, its), "no familiar in sight"
    assert f.step(E, its, familiars=familiars) == 0


def test_with_two_items_both_must_be_full():
    conf = ReleaseConfig.load()
    f = Fight(MAW, LIL_BRIM)
    out = f.run(60, E, NEAR)
    assert out.index(0) == conf.items[MAW].charge // 2


def test_a_new_run_starts_empty():
    f = Fight(MAW)
    f.run(FULL, E, FAR)
    f.frame = 0                                       # the game's clock went back
    assert f.step(E, NEAR) == E


def test_it_is_opt_in_named_and_reaches_the_game(tmp_path):
    path = _policy_file(tmp_path)
    p = argparse.ArgumentParser()
    add_policy_args(p)
    plain = combat_from_args(p.parse_args(["--policy", str(path)]))
    combat = combat_from_args(p.parse_args(["--policy", str(path), "--beams", "--release"]))
    assert plain.release is None and combat.name == "t-run-beams-release"
    with pytest.raises(SystemExit):
        combat_from_args(p.parse_args(["--release"]))
    combat.act = lambda world: (0, E)
    agent = AgentController("fight", combat=combat)
    out = []
    for i in range(FULL + 1):
        out.append(agent.act(raw_obs(frame=100 + 2 * i, npcs=NEAR,
                                     held={"items": "399:1", "trinkets": ""}), i)[1])
    assert agent.mode == "combat" and out == [E] * FULL + [0]
    assert agent.debug()["release"] == [E, 0]


def test_the_spike_measures_an_item():
    """A made-up Maw: a ring once he lets go after 71 updates of fire."""
    spike, frame, held, ring, step = ChargeSpike([MAW, 1], None), 0, 0, None, 0
    items, shot = "", 0
    while not spike.done:
        step += 1
        assert step < 5000, f"stuck in {spike.phase}"
        frame += 2
        held = held + 2 if shot else held
        if not shot:
            ring, held = (frame if held >= 71 else ring), 0
        msg = raw_obs(frame=frame, held={"items": items, "trinkets": ""})
        if ring is not None and frame - ring < 60:
            msg["own_lasers"] = [{"x": msg["player"]["x"], "y": msg["player"]["y"], "size": 10,
                                  "angle": 0, "timeout": 5, "circle": True, "radius": 55.0,
                                  "var": 1, "spawner": 1, "spawner_var": 0, "age": frame - ring}]
        move, shot = spike.act(msg, step)
        assert move == 0
        for c in spike.take_commands():
            if c == "restart 0":
                frame, items, ring = 0, "", None
                spike.on_event({"name": "game_started"})
            elif c == "giveitem c399":
                items = "399:1"                       # item 1 never arrives
    rings = {r.trial.what: [z["radius"] for z in r.lasers] for r in spike.seen[MAW]}
    assert rings["hold 60"] == [] and rings["hold 75"] == [55.0] and rings["hold 120"] == [55.0]
    assert rings["hold 60 east, 60 south"] == [55.0]
    assert rings["hold 60, off 2, hold 60"] == [], "the pause lost it in this game"
    row = next(r for r in spike.seen[MAW] if r.trial.what == "hold 90").lasers[0]
    assert 0 <= row["at"] <= 4 and row["last"] - row["at"] >= 56 and WATCH > 60
    assert spike.missing == [1]


def test_config_covers_the_items():
    items = ReleaseConfig.load().items
    assert set(items) <= set(ITEMS)
    assert all(i.on and i.aim in ("shot", "behind") for i in items.values())
    assert all(i.source == "player" or i.familiar for i in items.values())
