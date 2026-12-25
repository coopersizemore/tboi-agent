"""Retracting spikes: the clock, timed routes, and crossings in a closed loop with the
fitted player physics (he slides about 29 units after letting go of a key)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from agent.physics import VEL_TO_DISP, predict
from agent.room_controller import GUARDED_LIMIT, Goal, RoomController
from agent.spikes import OVERDUE, PERIOD, SpikeClock, timed_path
from agent.world import World
from bridge import schema as S
from tests.fixtures import (
    COLL_NONE,
    COLL_SOLID,
    GRID_PLATE,
    GRID_ROCK,
    grid_1x1,
    npc,
    raw_obs,
    tile_center,
)

ONOFF = 9
UP, DOWN = 0, 1
HURT_REACH = 8.0            # half-width of the player that spikes touch


class SpikeRoom:
    """A room whose on/off spikes cycle 60/60, with the player moved by `physics.predict`.

    `spikes`: {tile: first flip, in updates after entry}; all start `first_state`
    (or (first flip, first state) for one tile). A flip of None never happens.
    The grid is sent like the mod does: when it changes.
    """

    def __init__(self, spikes, rocks=(), plate=None, start=(2, 4), speed=1.0, first_state=UP,
                 clear=True, npcs=(), pickups=(), cells=None, center=None, pace=1.0):
        """`pace`: how fast he really is, relative to what the planner expects."""
        self.spikes, self.first_state, self.speed = spikes, first_state, speed
        self.pace = pace
        self.cells = {t: (GRID_ROCK, 0, COLL_SOLID) for t in rocks} | (cells or {})
        self.plate, self.clear, self.npcs, self.pickups = plate, clear, list(npcs), list(pickups)
        self.center = center or tile_center
        self.x, self.y = self.center(*start)
        self.vx = self.vy = 0.0
        self.frame, self.sent, self.hits, self.modes = 0, None, [], []
        self.world, self.rc = World(), RoomController()

    def state(self, tile, frame=None):
        first, state = self.spikes[tile], self.first_state
        if isinstance(first, tuple):
            first, state = first
        frame = self.frame if frame is None else frame
        flips = 0 if first is None or frame < first else 1 + (frame - first) // PERIOD
        return state if flips % 2 == 0 else 1 - state

    def obs(self):
        cells = {t: (ONOFF, self.state(t), COLL_NONE) for t in self.spikes} | self.cells
        if self.plate:
            cells[self.plate] = (GRID_PLATE, 0, COLL_NONE)
        grid = grid_1x1(cells)
        room = {"clear": self.clear}
        raw = raw_obs(frame=self.frame, npcs=self.npcs, pickups=self.pickups, room=room, player={
            "x": self.x, "y": self.y, "vx": self.vx, "vy": self.vy, "speed": self.speed})
        raw["room"]["grid"] = grid if grid != self.sent else None
        self.sent = grid
        return raw

    def _free(self, x, y):
        g = self.world.grid
        return all(g.walkable(*g.tile_of(x + a, y + b)) for a in (-8, 8) for b in (-8, 8))

    def _move(self, move):
        """Two updates, sliding along walls; records a hit on any spike that is up."""
        for _ in range(2):
            (nx, ny), = predict(self.x, self.y, self.vx, self.vy, move,
                                 self.speed * self.pace, 1)
            self.vx, self.vy = (nx - self.x) / VEL_TO_DISP, (ny - self.y) / VEL_TO_DISP
            if self._free(nx, self.y):
                self.x = nx
            else:
                self.vx = 0.0
            if self._free(self.x, ny):
                self.y = ny
            else:
                self.vy = 0.0
            self.frame += 1
            for t in self.spikes:
                cx, cy = self.center(*t)
                if (max(abs(self.x - cx), abs(self.y - cy)) < 20 + HURT_REACH
                        and self.state(t) == UP):
                    self.hits.append((self.frame, t))

    def run(self, goal, until, steps=600):
        """Steps taken until the player is within 12 units of tile `until`, or None."""
        for step in range(1, steps + 1):
            self.world.update(self.obs())
            out = self.rc.act(self.world, goal, step)
            self.modes.append(out.mode)
            self._move(out.move)
            if math.dist((self.x, self.y), self.center(*until)) < 12:
                return step
        return None


def strip(cols, first=28, wave=0):
    """Full-height columns of spikes; `wave` updates between neighboring columns."""
    return {(c, r): first + wave * i for i, c in enumerate(cols) for r in range(1, 8)}


# ------------------------------------------------------------------ the clock

def _clock(state, frame=0):
    return SpikeClock(np.array([[True]]), np.array([[state]]), frame)


def test_clock_predicts_the_next_down_window():
    c = _clock(UP)
    c.tick(10, False)
    assert not c.down((0, 0), 70, 80)                   # no flip seen: timing unknown
    c.update(np.array([[DOWN]]), 28)
    c.tick(30, False)
    assert c.down((0, 0), 30, 88) and not c.down((0, 0), 30, 90)
    assert not c.down((0, 0), 100, 110)                 # up again
    assert c.down((0, 0), 150, 200)                     # and down again


def test_clock_calls_a_tile_floor_once_it_stops_cycling():
    c = _clock(DOWN)
    c.tick(PERIOD, False)
    assert c.cycling[0, 0] and not c.floor[0, 0]
    c.tick(PERIOD + OVERDUE + 1, False)
    assert c.floor[0, 0]
    c.update(np.array([[UP]]), 200)                     # it did flip after all
    c.tick(200, False)
    assert c.cycling[0, 0] and not c.floor[0, 0]


def test_pressed_plate_makes_retracted_spikes_floor_at_once():
    c = _clock(DOWN)
    c.tick(1, True)
    assert c.floor[0, 0]
    up = _clock(UP)
    up.tick(1, True)
    assert not up.floor[0, 0]


def test_clock_starts_over_in_another_room_and_run():
    room = SpikeRoom(strip([6]))
    w = room.world
    w.update(room.obs())
    room.frame = 28
    w.update(room.obs())
    assert w.spike_clock.known.any()
    for change in ({"room": {"idx": 99}}, {"frame": 5}):
        raw = raw_obs(**{"frame": 40, **change})
        raw["room"]["grid"] = grid_1x1({(6, 4): (ONOFF, UP, COLL_NONE)})
        w.update(raw)
        assert not w.spike_clock.known.any()


# ------------------------------------------------------------------ crossings

def run_87_room():
    """Endless run 87, stage 5: a wave runs around a ring of spikes. The planner
    doubled back on the spikes to pass the time, and was hit."""
    top = {5: (22, DOWN), 6: (34, DOWN), 7: (46, DOWN), 8: (58, DOWN), 9: (10, UP)}
    left = {2: (10, DOWN), 3: (58, UP), 4: (46, UP), 5: (34, UP), 6: (22, UP)}
    spikes = {(c, 1): v for c, v in top.items()} | {(5, r): v for r, v in left.items()}
    spikes |= {(14 - c, 8 - r): v for (c, r), v in spikes.items()}      # the ring is symmetric
    rocks = [(c, r) for c in (6, 8) for r in (2, 6)]
    rocks += [(c, r) for c in (6, 7, 8) for r in (3, 5)]
    return dict(spikes=spikes, rocks=rocks)


LAYOUTS = {
    "ring wave": run_87_room(),
    "one column": dict(spikes=strip([6])),
    "three columns": dict(spikes=strip([5, 6, 7])),
    "starts down": dict(spikes=strip([5, 6, 7]), first_state=DOWN),
    "wave away": dict(spikes=strip([5, 6, 7], wave=12)),
    "wave toward": dict(spikes=strip([7, 6, 5], wave=12)),
    "island": dict(spikes=strip([4, 5]) | strip([7, 8], first=58)),
    "corridor": dict(spikes={(c, 4): 28 for c in (5, 6, 7)},
                     rocks=[(c, r) for c in (4, 5, 6, 7, 8) for r in range(1, 8) if r != 4]),
    # Down one column, along, and up: two corners on the spikes.
    "corners": dict(spikes={(5, 4): 28, (5, 5): 28, (6, 5): 28, (7, 5): 28},
                    rocks=[(c, r) for c in (5, 6, 7) for r in range(1, 8)
                           if (c, r) not in ((5, 4), (5, 5), (6, 5), (7, 5))]),
}


@pytest.mark.parametrize("speed", [0.8, 1.0, 1.4, 2.0])
@pytest.mark.parametrize("name", LAYOUTS)
def test_crosses_retracting_spikes_unhurt(name, speed):
    for start in ((2, 4), (3, 2), (1, 7)):
        room = SpikeRoom(**LAYOUTS[name], start=start, speed=speed)
        took = room.run(Goal("tile", tile=(11, 4)), until=(11, 4))
        assert took is not None, start
        assert room.hits == [], start
        assert "stuck" not in room.modes, start


@pytest.mark.parametrize("pace", [0.9, 1.1])
@pytest.mark.parametrize("name", ["three columns", "wave away", "corners", "corridor"])
def test_crossing_survives_a_wrong_speed_estimate(name, pace):
    room = SpikeRoom(**LAYOUTS[name], pace=pace)
    assert room.run(Goal("tile", tile=(11, 4)), until=(11, 4)) is not None
    assert room.hits == []


# Depths II, 12-24: a wave of 12 updates a tile, slower than he walks, too long to cross in one
# go. {tile: (first flip after he came in, state before it)}
SLOW_WAVE = {(9, 4): (34, UP), (10, 4): (46, UP), (10, 3): (58, UP), (11, 3): (10, DOWN),
             (12, 3): (22, DOWN), (12, 4): (34, DOWN), (12, 5): (46, DOWN), (12, 6): (58, DOWN),
             (11, 6): (10, UP), (10, 6): (22, UP)}
SLOW_ROCKS = [(c, r) for r, cols in enumerate((
    range(8, 13), range(8, 14), (8, 9, 13), (11, 13), (8, 9, 10, 11, 13), (8, 13),
    range(9, 14)), 1) for c in cols]


@pytest.mark.parametrize("speed", [0.8, 1.0, 1.4, 1.8])
@pytest.mark.parametrize("start", [(2, 4), (6, 2), (7, 4)])
def test_waits_on_the_spikes_for_a_wave_slower_than_he_is(start, speed):
    room = SpikeRoom(SLOW_WAVE, rocks=SLOW_ROCKS, plate=(9, 6), clear=False, start=start,
                     speed=speed)
    assert room.run(Goal(), until=(9, 6)) is not None
    assert room.hits == []


def test_a_wait_does_not_lose_the_edge_of_the_grid():
    """12-24: a route ran past the right edge, through an open door, and ended the eval."""
    rng = np.random.default_rng(0)
    for _ in range(300):
        mask = rng.random((4, 5)) < 0.7
        clock = SpikeClock(mask, rng.random(mask.shape) < 0.5, 0)
        clock.known[:] = True
        clock.since[:] = rng.integers(0, PERIOD, mask.shape)
        clock.tick(PERIOD, False)
        route = timed_path(clock, np.ones(mask.shape), np.zeros(mask.shape, bool), (0, 0), (4, 3),
                           1.0)
        assert route is None or route[-1][0] == (4, 3)


def test_crosses_to_a_plate():
    room = SpikeRoom(strip([6, 7]), plate=(10, 4), clear=False)
    assert room.run(Goal(), until=(10, 4)) is not None
    assert room.hits == [] and set(room.modes) == {"puzzle"}


def test_collects_a_pickup_behind_retracting_spikes():
    x, y = tile_center(10, 4)
    coin = {"x": x, "y": y, "var": 20, "sub": 1, "price": 0}
    room = SpikeRoom(strip([6, 7]), pickups=[coin])
    assert room.run(Goal(), until=(10, 4)) is not None
    assert room.hits == [] and set(room.modes) == {"cleanup"}


def test_walks_straight_over_spikes_that_stay_down():
    room = SpikeRoom({t: None for t in strip([6])}, first_state=DOWN)
    took = room.run(Goal("tile", tile=(11, 4)), until=(11, 4), steps=100)
    assert took is not None                              # known to be down for good after ~2.3 s


def test_gets_off_the_spikes_when_control_returns_mid_crossing():
    # A fight can leave him standing on them: he heads for floor, not for the goal.
    room = SpikeRoom(strip([4, 5, 6, 7, 8, 9, 10], first=20), start=(5, 4), first_state=UP)
    room.world.update(room.obs())
    room.frame = 70                                      # down since 20: up again at 80
    room.x, room.y = tile_center(4, 4)
    room.world.update(room.obs())
    room.world.spike_clock.since[room.world.spike_clock.mask] = 20
    for step in range(1, 7):
        room.world.update(room.obs())
        out = room.rc.act(room.world, Goal("tile", tile=(12, 4)), step)
        room._move(out.move)
    assert room.hits == [] and room.x < tile_center(3, 4)[0] + 12


def test_a_strip_too_wide_to_cross_does_not_hold_the_bot_forever():
    room = SpikeRoom(strip(range(3, 13)), start=(1, 4), speed=0.6)
    assert room.run(Goal("tile", tile=(13, 4)), until=(13, 4), steps=900) is not None


# ------------------------------------------------------------------ plate rooms

def _turret(**kw):
    return npc(10, 2, type=202, vuln=False, **kw)        # Constant Stone Shooter


def test_plate_comes_before_enemies_that_cannot_be_hurt():
    room = SpikeRoom({}, plate=(11, 6), clear=False, npcs=[_turret()])
    took = room.run(Goal(), until=(11, 6))
    assert took is not None and took < 100 < GUARDED_LIMIT
    assert set(room.modes) == {"puzzle"}


def test_a_walled_in_plate_waits_for_one_that_can_be_reached():
    # `d.438` (12-25): the nearest plate in a straight line was boxed in, and he stood still.
    box = [(9, 3), (10, 3), (11, 3), (9, 4), (11, 4), (9, 5), (10, 5), (11, 5)]
    room = SpikeRoom(strip([6]), rocks=box, plate=(10, 4), start=(8, 2), clear=False,
                     cells={(4, 4): (GRID_PLATE, 0, COLL_NONE)})
    assert room.run(Goal(), until=(4, 4)) is not None
    assert room.hits == []


def test_enemies_that_can_be_hurt_still_come_before_the_plate():
    room = SpikeRoom({}, plate=(11, 6), clear=False, npcs=[_turret(), npc(10, 5)])
    room.run(Goal(), until=(11, 6), steps=1)
    assert room.modes == ["combat"]


def test_unreachable_plate_goes_back_to_fighting():
    # E.g. a closed Host that only opens when he's near: don't idle at the plate.
    walls = [(c, r) for c in (10, 11, 12) for r in (5, 6, 7) if (c, r) != (11, 6)]
    room = SpikeRoom({}, rocks=walls, plate=(11, 6), clear=False, npcs=[_turret()])
    room.run(Goal(), until=(11, 6), steps=3)
    assert room.modes[-1] == "combat"


def test_moves_are_valid_indices():
    room = SpikeRoom(strip([6]))
    room.world.update(room.obs())
    assert 0 <= room.rc.act(room.world, Goal("tile", tile=(11, 4)), 1).move < S.N_MOVE
