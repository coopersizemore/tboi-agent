"""APPROACH: when the fighter stalls, shoot the enemy from a distance."""

import math

import pytest

from agent.baseline_combat import _blocks_tears
from agent.physics import VEL_TO_DISP, predict
from agent.room_controller import APPROACH_TRIES, Goal, ItemPolicy, RoomController
from agent.world import World
from bridge import schema as S
from tests.fixtures import (
    COLL_PIT,
    COLL_SOLID,
    GRID_PIT,
    GRID_ROCK,
    grid_1x1,
    npc,
    projectile,
    raw_obs,
    tile_center,
)

HORF, WALL_CREEP, STONE_SHOOTER, POKY, HOST = 12, 240, 202, 44, 27
HORF_RANGE = 190           # world units (logged: 95% of its shots from under 192)
AXIS = {"N": (0, -1), "S": (0, 1), "E": (1, 0), "W": (-1, 0)}


class Fighter:
    """A low level that never goes for the enemy; `drift`: walks up and down instead."""

    debug = None

    def __init__(self, drift=False):
        self.drift, self.t = drift, 0

    def reset(self):
        pass

    def observe(self, obs):
        pass

    def act(self, world):
        self.t += 1
        return (S.MOVE.index("E" if self.t // 15 % 2 else "W") if self.drift else 0), 0


class Fight:
    """The controller in a room with stationary enemies: his tears hurt them, Horfs shoot back."""

    def __init__(self, col, row, enemies, cells=None, drift=False, hurtable=True):
        self.x, self.y = tile_center(col, row)
        self.vx = self.vy = 0.0
        self.enemies, self.grid, self.hurtable = enemies, grid_1x1(cells), hurtable
        self.world = World()
        self.rc = RoomController(ItemPolicy.load(), combat=Fighter(drift))
        self.tears, self.shots, self.modes = [], [], []
        self.cool = self.reload = self.hits = self.t = 0
        self.nearest = math.inf

    def step(self):
        w = self.world
        w.update(raw_obs(frame=100 + 2 * self.t, room={"clear": False, "grid": self.grid},
                         player={"x": self.x, "y": self.y, "vx": self.vx, "vy": self.vy},
                         npcs=self.enemies, projectiles=self.shots))
        out = self.rc.act(w, Goal(), self.t)
        self.t += 1
        self.modes.append(out.mode)
        for _ in range(2):
            self._move(out.move)
            self._shoot(out.shoot)
            self._horfs()
            for e in self.enemies:
                self.nearest = min(self.nearest, self.dist(e))
        return out

    def dist(self, e):
        return math.hypot(e["x"] - self.x, e["y"] - self.y)

    def _move(self, move):
        g, k = self.world.grid, 6

        def free(x, y):
            return all(g.walkable(*g.tile_of(x + i, y + j)) for i in (-k, k) for j in (-k, k))

        x, y = predict(self.x, self.y, self.vx, self.vy, move, 1.0, 1)[0]
        x = x if free(x, self.y) else self.x
        y = y if free(x, y) else self.y
        self.vx, self.vy = (x - self.x) / VEL_TO_DISP, (y - self.y) / VEL_TO_DISP
        self.x, self.y = x, y

    def _fly(self, things):
        for q in things:
            q["x"] += q["vx"]
            q["y"] += q["vy"]
        g = self.world.grid
        return [q for q in things if not _blocks_tears(g, *g.tile_of(q["x"], q["y"]))]

    def _shoot(self, shoot):
        self.cool = max(0, self.cool - 1)
        if shoot and not self.cool:
            ux, uy = AXIS[S.SHOOT[shoot]]
            self.tears.append({"x": self.x, "y": self.y, "vx": 10 * ux, "vy": 10 * uy, "age": 0})
            self.cool = 11
        self.tears = self._fly(self.tears)
        for q in self.tears:
            q["age"] += 1
            for e in self.enemies:
                if math.hypot(e["x"] - q["x"], e["y"] - q["y"]) < e["size"] + 7:
                    q["age"] = 99
                    e["hp"] -= 3.5 * self.hurtable
        self.tears = [q for q in self.tears if q["age"] < 26]            # the range stat
        self.enemies = [e for e in self.enemies if e["hp"] > 0]

    def _horfs(self):
        self.reload -= 1
        for e in self.enemies:
            if e["type"] == HORF and self.dist(e) < HORF_RANGE and self.reload <= 0:
                d = self.dist(e)
                self.shots.append(projectile(0, 0, 10 * (self.x - e["x"]) / d,
                                             10 * (self.y - e["y"]) / d,
                                             size=5, x=e["x"], y=e["y"]))
                self.reload = 28
        self.shots = self._fly(self.shots)
        hit = [q for q in self.shots if math.hypot(q["x"] - self.x, q["y"] - self.y) < 15]
        self.hits += len(hit)
        self.shots = [q for q in self.shots if q not in hit]

    def run(self, steps):
        while self.enemies and self.t < steps:
            self.step()
        return not self.enemies


@pytest.mark.parametrize("start", [(2, 4), (11, 6), (4, 7)])
def test_shoots_a_horf_from_a_distance(start):
    """It walked up to 1 tile: 17 of 38 approach hits were Horf shots."""
    f = Fight(*start, [npc(7, 2, type=HORF)])
    assert f.run(400)
    assert f.hits == 0
    assert f.nearest > 100


def test_shoots_a_wall_creep_it_cannot_walk_to():
    """Behind a band of pits there was no path, so only random walks."""
    pits = {(c, r): (GRID_PIT, 0, COLL_PIT) for c in range(1, 14) for r in (2, 3)}
    creep = npc(9, 0.9, type=WALL_CREEP, flying=True)
    f = Fight(3, 6, [creep], pits)
    assert f.run(400)
    assert "stuck" not in f.modes


def test_does_not_shoot_through_rocks():
    rocks = {(c, 3): (GRID_ROCK, 0, COLL_SOLID) for c in range(3, 12)}
    f = Fight(7, 6, [npc(7, 1, type=HORF)], rocks)
    assert f.run(600)
    assert f.hits <= 1


def test_goes_for_the_enemy_when_the_fighter_only_drifts():
    """A policy drifted about for 100 s and never fired; the watchdog wanted him on one tile."""
    f = Fight(4, 6, [npc(11, 2, type=HORF)], drift=True)
    assert f.run(600)


@pytest.mark.parametrize("kind", [STONE_SHOOTER, POKY])
def test_never_approaches_what_cannot_be_hurt(kind):
    """40 hits in 42 such approaches (128 runs), and nothing to gain."""
    f = Fight(3, 4, [npc(10, 4, type=kind, vuln=False)], hurtable=False)
    for _ in range(400):
        f.step()
    assert "approach" not in f.modes


class HostFight(Fight):
    """Hosts open only when he is near and no tear has hit them for a while (12-24 logs)."""

    def _shoot(self, shoot):
        shut = [e for e in self.enemies if not e["vuln"]]
        hp = [e["hp"] for e in shut]
        super()._shoot(shoot)
        for e, was in zip(shut, hp, strict=True):
            if e["hp"] < was:
                e["hp"], e["calm"] = was, 0
        for e in self.enemies:
            e["calm"] = e.get("calm", 0) + 1
            if e["vuln"] and e["calm"] > 30 or not e["vuln"] and e["calm"] > 60:
                if e["vuln"] or self.dist(e) < 220:
                    e["vuln"], e["calm"] = not e["vuln"], 0


class Shooter(Fighter):
    """Fires at the enemy all the time, open or not."""

    def act(self, world):
        return 0, S.SHOOT.index("E")


def test_lets_a_host_open_up():
    """v26, 12-24, stage 3: 100 s of tears at a closed Host kept it closed (C23)."""
    f = HostFight(8, 4, [npc(11, 4, type=HOST, vuln=False, hp=10.5)])
    f.rc.combat = Shooter()
    assert f.run(600)


def test_pushed_off_the_firing_spot_he_walks_back():
    """Famine, 12-24, stage 1: after a while on the spot, one step off it counted as stuck."""
    f = Fight(2, 4, [npc(11, 4, type=HORF, hp=1e6)])
    while f.t < 400:
        f.step()
        if f.t % 45 == 0 and f.modes[-1] == "approach":
            f.y += 26                                # as dodging does
    assert "approach" in f.modes and "stuck" not in f.modes


def test_a_second_approach_to_the_same_spot_is_a_new_walk():
    """Hosts, 12-24, stage 3: "stuck" on the first step, as the last walk there was long ago."""
    f = Fight(2, 4, [npc(11, 4, type=HORF)], drift=True, hurtable=False)
    while f.t < 1000:
        f.step()
    starts = sum(a != b == "approach" for a, b in zip(f.modes, f.modes[1:], strict=False))
    assert starts >= 2 and "stuck" not in f.modes


def test_walks_right_up_in_the_end_if_shooting_from_afar_gets_nowhere():
    """Never stuck: e.g. a Host that only opens up close."""
    f = Fight(2, 4, [npc(11, 4, type=HOST, vuln=False)], hurtable=False)
    for _ in range(APPROACH_TRIES * 230):
        f.step()
    assert f.nearest > 60
    for _ in range(300):
        f.step()
    assert f.nearest < 60
