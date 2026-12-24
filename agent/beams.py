"""Stepping off a beam's line while it is still being charged (task T9).

A Vis, Monstro II or Rage Creep fixes its firing line when the charge starts, 14 to 30
updates before the beam (docs/spikes.md "Beams known ahead"). Policies up to v25 can't see
that line: in full runs 22 of 32 laser hits came from beams known that long. `BeamReflex`
remembers the line (`bridge.tracks.EnemyTracks`, the same memory as the encoder's v8 beam
features) and steps in as late as it can: the policy's move is kept as long as some
follow-up move still gets him off the line before the beam, and stays off it after.

When it does step in, it picks the move closest in direction to the policy's among those
that clear the beams, avoiding the other threats `agent.dodge` predicts if it can. It does
nothing about any danger but beams. Not covered: homing beams (Vis Versa), which bend
after him, and The Lamb's, most of whose charges never fire.
"""

from __future__ import annotations

import numpy as np

from agent import dodge as D
from agent.world import World
from bridge.tracks import EnemyTracks

# Updates from the first observation of a charge to the beam, about the shortest logged.
CHARGE = {(39, 0): 26, (39, 1): 28, (39, 3): 28, (212, 3): 20, (241, 0): 14, (285, 0): 12,
          (79, 12): 14, (43, 0): 18, (81, 0): 18}
BEAM_HALF = 8.0             # half of the widest logged beam (Size 16)
MARGIN = 8.0                # extra world units: the emitter drifts a little while charging
REACH = 2000.0              # longer than any room: beams stop only at the walls


class BeamReflex:
    def __init__(self) -> None:
        self.tracks = EnemyTracks()

    def reset(self) -> None:
        self.tracks.reset()

    def steer(self, world: World, move: int) -> int:
        """The move to play instead of `move` (the same one if the beams allow it). Call it
        on every observation of a fight: it also follows the charges."""
        raw = world.raw
        beams = self._pending(raw, self.tracks.update(raw))
        live = [z for z in raw.get("lasers", []) if not z.get("circle")]
        if not beams and not live:
            return move
        paths, _ = D._paths(world, None)                          # (9, 9, H, 2)
        size = world.player.r
        immune = int(world.stats.get("iframes", 0)) / D.IFRAMES_PER_UPDATE
        hit = np.zeros(paths.shape[:3], bool)
        for x, y, ux, uy, left in beams:
            hit |= (_ray(paths, x, y, ux, uy) < BEAM_HALF + MARGIN + size) & (D._T >= left)
        if live:
            hit |= D._beams(live)(paths) < size
        hit &= D._T > immune
        if not hit[move].any(-1).all():
            return move
        best = _first(hit).max(1)
        if best.max() <= best[move]:
            return move                                           # nothing does better
        other = D._on_spikes(world, paths)
        for dist in D.Dodger._threats(world, [(n["vx"], n["vy"]) for n in raw.get("npcs", [])],
                                      False):
            other |= (dist(paths) - size < 0) & (D._T > immune)
        clean = ~(hit | other).any(-1)                            # (9, 9)
        for ok in (clean.any(1), ~hit.any(-1).all(1)):
            safe = np.flatnonzero(ok)
            if len(safe):
                want = D._DIRS[move]
                score = (D._DIRS[safe] @ want if want.any()
                         else _first(hit | other).max(1)[safe] / D.HORIZON)
                return int(safe[np.argmax(score)])
        return int(np.argmax(best))                               # too late: hit last

    @staticmethod
    def _pending(raw: dict, tracks) -> list[tuple[float, float, float, float, float]]:
        """(x, y, ux, uy, updates left at least) of every beam being charged."""
        frame, out = int(raw.get("frame", 0)), []
        for n, t in zip(raw.get("npcs", []), tracks, strict=True):
            if t is None or not t.beams or int(n.get("eflags", 0)) & D.FRIENDLY:
                continue
            charge = CHARGE.get((n["type"], n.get("var", 0)))
            if charge is None:
                continue
            left = max(charge - (frame - t.onset), 1)
            if left <= D.HORIZON:
                out += [(n["x"], n["y"], ux, uy, left) for ux, uy in t.beam_dirs]
        return out


def _ray(paths: np.ndarray, x: float, y: float, ux: float, uy: float) -> np.ndarray:
    dx, dy = paths[..., 0] - x, paths[..., 1] - y
    t = np.clip(dx * ux + dy * uy, 0.0, REACH)
    return np.hypot(dx - t * ux, dy - t * uy)


def _first(hit: np.ndarray) -> np.ndarray:
    return np.where(hit.any(-1), hit.argmax(-1), D.HORIZON)

