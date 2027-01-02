"""What one observation can't show: how long an enemy has been in its state, and the beam it
is charging (schema v8; aimed beams v9), and how fast a beam turns (v9).

A Vis fixes its firing line when the charge starts, about 28 updates before the beam. A player
who sees the charge start knows the line; a policy without memory doesn't. `EnemyTracks`
follows every enemy from one raw observation to the next. The encoder uses it for the v8 enemy
features and `agent/beams.py` for the scripted reflex. `sim/env.py` `track` mirrors it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from bridge import schema as S

MAX_GAP = 30      # updates between observations: beyond this, start over


@dataclass
class Track:
    x: float
    y: float
    code: tuple[bool, bool, bool, bool]     # attacking, jumping, intangible, invulnerable
    since: int                              # frame of the first observation in this code
    beams: int = 0                          # beams being charged (0: none)
    axis: tuple[float, float] = (0.0, 0.0)  # unit direction of the first one
    onset: int = 0                          # frame of the first observation of the charge
    charging: bool = False                  # in the state that charges (fired or not)
    aimed: bool = False                     # `axis` points at where the player stood

    @property
    def beam_dirs(self) -> list[tuple[float, float]]:
        return beam_dirs(self.axis, self.beams)


def beam_dirs(axis: tuple[float, float], beams: int) -> list[tuple[float, float]]:
    x, y = axis
    return [(x, y), (-x, -y), (-y, x), (y, -x)][:beams]


def nearest_axis(dx: float, dy: float) -> tuple[float, float]:
    """The unit axis direction closest to (dx, dy); the horizontal one on a tie."""
    if abs(dx) >= abs(dy):
        return float(dx > 0) - float(dx < 0), 0.0
    return 0.0, float(dy > 0) - float(dy < 0)


def aim_line(dx: float, dy: float) -> tuple[float, float]:
    """The unit direction of (dx, dy); zero for a player right on top of the emitter."""
    d = math.hypot(dx, dy)
    return (dx / d, dy / d) if d > 1e-3 else (0.0, 0.0)


def shielding(npcs: list[dict]) -> bool:
    """Does one of these keep the others from being hurt?"""
    return any(n.get("type") in S.SHIELDING_ENEMIES and n.get("active") and n.get("hp", 0) > 0
               and not int(n.get("eflags", 0)) & (S.ENTITY_FLAG_CHARM | S.ENTITY_FLAG_FRIENDLY)
               for n in npcs)


def invulnerable(n: dict, shield: bool) -> bool:
    """Can't be hurt right now. `shield`: `shielding` of the room's NPCs."""
    return (bool(n.get("invinc")) or not n.get("vuln", True)
            or shield and n.get("type") not in S.SHIELDING_ENEMIES)


def state_code(n: dict, shield: bool = False) -> tuple[bool, bool, bool, bool]:
    """The enemy flags of `encode._enemies` whose change starts a new state."""
    state = n.get("state")
    return (state in S.NPC_STATES_ATTACKING, state == S.NPC_STATE_JUMP, n.get("coll", 1) == 0,
            invulnerable(n, shield))


def beam_rows(dx: float, dy: float, axis, beams: int) -> tuple[float, float, float, float]:
    """(beam_dx, beam_dy, beam_cos, beam_sin): the nearest point to the player (the origin)
    on the beams from an emitter at (dx, dy), taken as endless, and that beam's direction."""
    best = None
    for ux, uy in beam_dirs(axis, beams):
        t = max(-(dx * ux + dy * uy), 0.0)
        qx, qy = dx + ux * t, dy + uy * t
        d = qx * qx + qy * qy
        if best is None or d < best[0]:
            best = (d, qx, qy, ux, uy)
    return best[1:]


class EnemyTracks:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._frame: int | None = None
        self._seen: dict[tuple, list[Track]] = {}

    def update(self, raw: dict) -> list[Track | None]:
        """One Track per entry of raw["npcs"] (None for a log without ages)."""
        frame, p = int(raw.get("frame", 0)), raw["player"]
        dt = frame - self._frame if self._frame is not None else 0
        seen = self._seen if 0 < dt <= MAX_GAP else {}
        self._frame, self._seen = frame, {}
        starts = [(z["x"], z["y"]) for z in raw.get("lasers", []) if not z.get("circle")]
        out: list[Track | None] = []
        shield = shielding(raw.get("npcs", []))
        for n in raw.get("npcs", []):
            if "age" not in n:
                out.append(None)
                continue
            who = (n.get("type"), n.get("var", 0), n.get("sub", 0))
            old = seen.get((*who, n["age"] - dt), [])
            was = min(old, key=lambda t: (t.x - n["x"]) ** 2 + (t.y - n["y"]) ** 2, default=None)
            if was is not None:
                old.remove(was)
            t = self._step(n, was, frame, p, raw.get("room", {}), starts, shield)
            self._seen.setdefault((*who, n["age"]), []).append(t)
            out.append(t)
        return out

    @staticmethod
    def _step(n: dict, was: Track | None, frame: int, p: dict, room: dict, starts,
              shield: bool = False) -> Track:
        code = state_code(n, shield)
        t = Track(n["x"], n["y"], code,
                  was.since if was is not None and was.code == code else frame)
        who = (n.get("type"), n.get("var", 0))
        t.aimed = who in S.AIMED_EMITTERS
        kind = (1, S.AIMED_EMITTERS[who]) if t.aimed else S.BEAM_EMITTERS.get(who)
        if kind is None or not (code[0] if kind[1] is None else n.get("state") in kind[1]):
            return t
        beams, t.charging = kind[0], True
        if was is not None and was.charging:                  # still the same charge
            t.beams, t.axis, t.onset = was.beams, was.axis, was.onset
        else:
            t.beams, t.onset = beams, frame
            to = p["x"] - n["x"], p["y"] - n["y"]
            t.axis = (_off_wall(n, room) if n["type"] in S.BEAM_FROM_WALL
                      else aim_line(*to) if t.aimed else nearest_axis(*to))
        if any(math.hypot(x - n["x"], y - n["y"]) < S.BEAM_START_NEAR for x, y in starts):
            t.beams = 0                                       # it has fired: a hazard row now
        return t


class BeamTracks:
    """How fast each beam's direction turns, from one observation to the next. A raw beam has
    no id: the same one starts in about the same place, points almost the same way and has
    `dt` updates less left. `sim/env.py` `track` mirrors it."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._frame: int | None = None
        self._seen: list[dict] = []

    def update(self, raw: dict) -> list[float]:
        """Degrees per update for each entry of raw["lasers"] (0 for a new or round one)."""
        frame, lasers = int(raw.get("frame", 0)), raw.get("lasers", [])
        dt = frame - self._frame if self._frame is not None else 0
        seen = self._seen if 0 < dt <= MAX_GAP else []
        self._frame, self._seen = frame, lasers
        most = min(S.BEAM_TURN_MAX * dt, 40.0)      # beams of a cross are 90 degrees apart
        pairs = []
        for i, z in enumerate(lasers):
            for j, w in enumerate(seen):
                if z.get("circle") or w.get("circle") or z.get("var") != w.get("var"):
                    continue
                left = w.get("timeout", 0) - z.get("timeout", 0)
                if left < 0:
                    continue                                    # fired anew
                off = math.hypot(z["x"] - w["x"], z["y"] - w["y"])
                turn = (z.get("angle", 0.0) - w.get("angle", 0.0) + 180.0) % 360.0 - 180.0
                if off < S.BEAM_START_NEAR and abs(turn) <= most:
                    pairs.append((abs(left - dt) + abs(turn) + off, i, j, turn / dt))
        out, used = [0.0] * len(lasers), set()
        done = set()
        for _, i, j, rate in sorted(pairs):
            if i not in done and j not in used:
                done.add(i)
                used.add(j)
                out[i] = rate
        return out


def _off_wall(n: dict, room: dict) -> tuple[float, float]:
    """Straight away from the wall nearest to `n`."""
    if "g0_x" not in room:
        return 0.0, 0.0
    x, y = n["x"] - room["g0_x"], n["y"] - room["g0_y"]
    gaps = ((y, (0.0, 1.0)), (S.TILE * (room["h"] - 1) - y, (0.0, -1.0)),
            (x, (1.0, 0.0)), (S.TILE * (room["w"] - 1) - x, (-1.0, 0.0)))
    return min(gaps, key=lambda g: g[0])[1]


class SpikeTimer:
    """When each retracting spike tile last flipped, as far as seen, for the v8 tile channels.
    (`agent/spikes.py` SpikeClock does more, for the navigator.)"""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.room: tuple | None = None

    def update(self, idx: int, mask, down, room_frame: int) -> None:
        """`mask`, `down`: (h, w) bool arrays, retracting spikes and whether they are down."""
        import numpy as np
        if (self.room is None or self.room != (idx, mask.shape) or room_frame < self.now
                or not (mask == self.mask).all()):
            self.room, self.mask, self.down = (idx, mask.shape), mask.copy(), down.copy()
            self.last = np.full(mask.shape, room_frame, np.int64)
            self.known = np.zeros(mask.shape, bool)
        flipped = mask & (down != self.down)
        self.last[flipped] = room_frame
        self.known |= flipped
        self.down, self.now = down.copy(), room_frame

    def flip_in(self):
        """(h, w) `spikes_flip`: updates left / SPIKE_PERIOD where a flip has been seen."""
        import numpy as np
        since = self.now - self.last
        left = np.clip(1.0 - since / S.SPIKE_PERIOD, 0.0, 1.0) * self.known
        return np.where(since > S.SPIKE_PERIOD + S.SPIKE_OVERDUE, 1.0, left) * self.mask
