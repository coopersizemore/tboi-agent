"""A fight that gets nowhere (no new low of the enemies' health for 30 s): one target at a
time (C37). Any damage resets the stall watchdogs, and Boils grow back."""

from agent.room_controller import NO_PROGRESS, ItemPolicy, RoomController, new_room_state
from agent.world import World
from bridge import schema as S
from tests.fixtures import npc, raw_obs, tile_center

BOIL, FLY, BOSS = 30, 18, 62


DIRS = [(0, 0), (0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1)]


class Sweeper:
    """A low level that wanders and spreads its damage: never stalled by the old watchdogs."""

    debug = None
    t = 0

    def reset(self):
        pass

    def observe(self, obs):
        pass

    def act(self, world):
        self.t += 1
        return (S.MOVE.index("E" if self.t // 15 % 2 else "W")), 0


def fight(enemies, steps, change):
    """Run the controller's combat over `enemies`; `change(t, enemies)` edits them each step."""
    world, rc = World(), RoomController(ItemPolicy.load(), combat=Sweeper())
    x, y = tile_center(6, 5)
    modes, move = [], 0
    for t in range(steps):
        change(t, enemies)
        obs = raw_obs(npcs=[dict(e) for e in enemies])
        if modes and modes[-1] != "combat":        # the controller's walk
            dx, dy = DIRS[move]
            x, y = x + 5 * dx, y + 5 * dy
        wiggle = 80 if t // 15 % 2 and modes[-1:] != ["approach"] else 0      # in the usual fight
        obs["player"].update(x=x + wiggle, y=y)
        world.update(obs)
        if rc.state is None:
            rc.state = new_room_state(0, t)
        out = rc._combat(world, t)
        modes.append(out.mode)
        move = out.move
    return rc, modes


def boils():
    return [npc(2, 1, type=BOIL, hp=20, max_hp=20), npc(10, 1, type=BOIL, hp=20, max_hp=20)]


def regrow(t, enemies):
    """Damage to one then the other, both growing back: the total never sets a new low."""
    for i, e in enumerate(enemies):
        e["hp"] = min(20, e["hp"] + 0.1)
        if t % 40 == i * 20:
            e["hp"] = max(5, e["hp"] - 3)


def test_regrowing_boils_are_taken_one_at_a_time():
    rc, modes = fight(boils(), NO_PROGRESS + 100, regrow)
    assert rc.counts["combat_stall"] == 0          # the old watchdogs see damage
    assert rc.counts["no_progress"] == 1
    assert "approach" not in modes[:NO_PROGRESS] and set(modes[-50:]) == {"approach"}


def test_the_target_stays_until_it_dies():
    held = []

    def change(t, es):
        regrow(t, es)
        if t == NO_PROGRESS + 100:                  # the one on the left dies, or the right one
            es.pop(held[0])

    kept, _ = fight(boils(), NO_PROGRESS + 300, regrow)
    first, _ = fight(boils(), NO_PROGRESS + 100, regrow)
    assert kept.state.focus[2] == first.state.focus[2]          # the same one all along
    held.append(0 if first.state.focus[2] < tile_center(6, 0)[0] else 1)
    died, modes = fight(boils(), NO_PROGRESS + 101, change)
    assert died.state.focus is None and modes[-1] == "combat"


def test_a_boss_fight_is_left_to_the_fighter():
    """Regrowing adds and a boss nobody hurts: no new low, and still no focus."""
    enemies = [npc(6, 1, type=BOSS, boss=True, hp=100), *boils()]
    rc, modes = fight(enemies, 4 * NO_PROGRESS, lambda t, es: regrow(t, es[1:]))
    assert rc.counts["no_progress"] == 0 and rc.state.focus is None
    assert "approach" not in modes


def test_a_boss_turning_up_drops_the_focus_and_the_30_s_start_after_it():
    arrives, leaves = NO_PROGRESS + 100, NO_PROGRESS + 200

    def change(t, es):
        regrow(t, es[:2])
        if t == arrives:
            es.append(npc(6, 1, type=BOSS, boss=True, hp=100))
        elif t == leaves:
            es.pop()

    there, modes = fight(boils(), arrives + 1, change)
    assert there.counts["no_progress"] == 1 and there.state.focus is None
    assert modes[-2:] == ["approach", "combat"]
    soon, _ = fight(boils(), leaves + NO_PROGRESS, change)
    assert soon.counts["no_progress"] == 1
    later, _ = fight(boils(), leaves + NO_PROGRESS + 100, change)
    assert later.counts["no_progress"] == 2


def test_a_new_wave_of_another_kind_is_not_a_lack_of_progress():
    def change(t, es):
        if t == 300:
            es[0]["hp"] = 2                        # nearly done
            es.append(npc(2, 1, type=FLY, hp=100))
        elif t > 300 and t % 100 == 0:
            es[-1]["hp"] -= 3

    rc, _ = fight([npc(10, 1, hp=20)], 3 * NO_PROGRESS, change)
    assert rc.counts["no_progress"] == 0


def test_burrowing_is_not_damage():
    """The total counts what has gone under, or diving would set a low none can beat."""
    def change(t, es):
        es[1]["coll"] = 0 if 100 < t < 300 else 4
        if t % 200 == 199:
            es[0]["hp"] -= 1

    rc, _ = fight([npc(10, 1, hp=50), npc(2, 1, hp=50)], 3 * NO_PROGRESS, change)
    assert rc.counts["no_progress"] == 0


def test_health_that_is_not_sent_triggers_nothing():
    rc, _ = fight([npc(10, 1, hp=0, max_hp=0)], 2 * NO_PROGRESS, lambda t, es: None)
    assert rc.counts["no_progress"] == 0
