"""Not shooting what explodes while standing beside it (task C46).

Boom Flies, some Leeches, Ticking Spiders, Mullibooms, black champions and a few others blow up
when they die. The fighter sees which ones do and shoots all the same: a median 71 units from
the Boom Flies that hurt him, with a blast that reaches about 85. `Standoff` sits behind any
fighter. When one of them is a shot away from dying and he would be within the blast:

- it lets go of fire, if the shot he wants to fire would be the one;
- it steps out of reach, avoiding what `agent.dodge` predicts;
- the same for one that a shot in the air is about to kill.

It leaves him alone if there is no way out of reach in time (one that is faster than he is), and
after HOLD decisions in a row, so that no fight stands still. `agent.release` comes after it and
may hold a charge through its pause.
"""

from __future__ import annotations

import math

import numpy as np

from agent import dodge as D
from agent.world import World
from bridge import schema as S
from bridge.tracks import shielding

REACH = 88.0                # world units between centers: hit in 6 of 10 deaths within 75, 3 of
                            # 10 at 75 to 90, 1 of 30 from there on (727 logged)
BLACK = 5                   # champion color: explodes too
SHOT_SPEED = 10.0           # world units per update, times his shot speed
SHOT_WIDTH = 8.0            # world units: a shot's size, and a bit
LAST_SHOT = 1.3             # times his damage: what one more shot may take off
SETTLE = 4                  # updates from its death to the blast, and a bit
HOLD = 30                   # decisions (2 s) in a row
_SHOOT = {S.SHOOT.index(d): v for d, v in
          {"N": (0, -1), "E": (1, 0), "S": (0, 1), "W": (-1, 0)}.items()}


def explodes(n: dict) -> bool:
    return (((n["type"], n.get("var", 0)) in S.EXPLODING_ENEMIES or n.get("champion") == BLACK)
            and bool(n.get("active")) and bool(n.get("coll", 1))
            and not int(n.get("eflags", 0)) & D.FRIENDLY)


class Standoff:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.held = 0

    def steer(self, world: World, move: int, shoot: int) -> tuple[int, int]:
        """(move, shoot) to play instead of the fighter's."""
        new = self._steer(world, move, shoot)
        self.held = self.held + 1 if new != (move, shoot) else 0
        return new

    def _steer(self, world: World, move: int, shoot: int) -> tuple[int, int]:
        raw, p = world.raw, world.player
        damage = float(world.stats.get("damage", 0.0))
        near = [n for n in raw.get("npcs", []) if explodes(n)
                and math.dist((n["x"], n["y"]), (p.x, p.y)) < REACH + 120]
        if not near or damage <= 0 or self.held >= HOLD or shielding(raw["npcs"]):
            return move, shoot
        tracks = [np.array([n["x"], n["y"]]) + D._T[:, None] * np.array([n["vx"], n["vy"]])
                  for n in near]
        # (track, from when on he must be out of reach, until when)
        blasts, last = [], []
        for n, track in zip(near, tracks, strict=True):
            left, when = self._in_the_air(raw, n, track, damage)
            if n["hp"] <= 0:
                blasts.append((track, 0, SETTLE))
            elif left <= 0:
                blasts.append((track, when, when + SETTLE))
            elif left <= LAST_SHOT * damage:
                last.append((n, track))
        if not blasts and not last:
            return move, shoot
        paths, _ = D._paths(world, None)                       # (9, 9, H, 2)
        hold = [track for n, track in last
                if shoot and self._would_kill(world, n, track, paths[move, move], shoot)]
        inside = [track for _, track in last
                  if math.dist(track[0], (p.x, p.y)) < REACH] if hold or not shoot else []
        if not blasts and not hold and not inside:
            return move, shoot
        bad = self._other_danger(world, paths)                 # (9, 9, H)
        # The first update from which each path is out of reach of them all.
        gone = np.ones(paths.shape[:3], bool)
        for track in hold or inside:
            gone &= np.sqrt(((paths - track) ** 2).sum(-1)) > REACH
        for track, since, until in blasts:
            there = np.sqrt(((paths - track) ** 2).sum(-1)) > REACH
            gone &= there | (D._T > until)
            hit = ~there & (D._T >= since) & (D._T <= until)
            bad = bad | hit
        safe = ~bad.any(-1)
        out = np.where(gone.any(-1), gone.argmax(-1), D.HORIZON)     # (9, 9)
        out = np.where(safe, out, D.HORIZON)
        soonest = out.min(1)                                   # (9,)
        if soonest.min() >= D.HORIZON:
            return move, shoot                                 # no way out in time
        if soonest[move] > soonest.min():
            move = D._closest(np.flatnonzero(soonest == soonest.min()), move)
        return move, 0 if hold else shoot

    @staticmethod
    def _in_the_air(raw: dict, n: dict, track: np.ndarray, damage: float) -> tuple[float, int]:
        """(its health after the shots that are about to hit it, when the last one does)"""
        left, when = float(n["hp"]), D.HORIZON
        hits = []
        for q in raw.get("tears", []):
            at = np.array([q["x"], q["y"]]) + D._T[:, None] * np.array([q["vx"], q["vy"]])
            on = np.sqrt(((at - track) ** 2).sum(-1)) < n["size"] + q.get("size", 7.0)
            if on.any():
                hits.append(int(on.argmax()) + 1)
        for t in sorted(hits):
            left -= damage
            if left <= 0:
                return left, t
        return left, when

    @staticmethod
    def _would_kill(world: World, n: dict, track: np.ndarray, path: np.ndarray,
                    shoot: int) -> bool:
        """Would a shot fired now hit it while he is within its blast?"""
        p, way = world.player, np.array(_SHOOT[shoot], np.float64)
        speed = SHOT_SPEED * float(world.stats.get("shot_speed", 1.0))
        at = np.array([p.x, p.y]) + D._T[:, None] * (way * speed + 0.3 * np.array([p.vx, p.vy]))
        on = np.sqrt(((at - track) ** 2).sum(-1)) < n["size"] + SHOT_WIDTH + speed / 2
        if not on.any():
            return False
        t = int(on.argmax())
        return math.dist(path[t], track[t]) < REACH

    @staticmethod
    def _other_danger(world: World, paths: np.ndarray) -> np.ndarray:
        """(9, 9, H) whether he is hit by anything else, as far as it can be told."""
        size = world.player.r
        out = np.zeros(paths.shape[:3], bool)
        for dist in D.Dodger._threats(world, D.Dodger._still(world), False):
            out |= dist(paths) < size
        immune = int(world.stats.get("iframes", 0)) / D.IFRAMES_PER_UPDATE
        return (out & (D._T > immune)) | D._on_spikes(world, paths)
