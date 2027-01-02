"""Dodging while the room controller walks (cleared rooms, and on the way to a plate).

The fighter is off then, and the navigator only knows tiles. Over 100 logged runs that
cost 87 hits in cleared rooms (docs/spikes.md "Hits in cleared rooms"): shots still in the
air or from stone shooters, Wall Huggers, troll bombs he walked into, fires, Eternal Flies.

`Dodger.steer` keeps the wanted move if, after one decision step of it, some follow-up
move avoids every predicted hit for HORIZON updates. Otherwise it plays the safe move
closest in direction, and with no safe move the one that is hit last. It only steps in
when it has to, so the walk goes on around the danger.

Predicted, from the raw observation: shots (straight, stopped by rocks and walls), bodies
(at the speed they were seen to move: some, like Eternal Flies, report velocity 0; Wall
Huggers around the corners they follow, Slides along the line they dash), bomb blasts (from the shortest fuse seen on,
with the TNT barrels they set off),
fires, lasers already firing, and the next shots of what can't be killed and keeps firing the
same way (stone shooters), once it has been seen to (`watch`). Spikes and other
rooms' doors are never dodged into. Without any threat it still keeps him from sliding or
cutting a corner onto plain spikes (`keep_off`). Not foreseen: other shots not fired yet,
other enemies' turns.

Two things outlast HORIZON and have a longer plan: super troll bombs that come after him
(`_outrun`: routes in circles) and Wall Huggers (`_refuge`: tile by tile over time).
"""

from __future__ import annotations

import math
from collections import Counter

import numpy as np

from agent import physics
from agent import spikes as SP
from agent.bombing import blasts
from agent.world import GRID_ROCK_SPIKED, PLAYER_TYPE, World
from bridge import schema as S
from bridge.encode import CH, ENTITY_FIREPLACE, GRID_DOOR

HORIZON = 24                # game updates looked ahead: enough to walk out of a blast
COMMIT = 2                  # updates the move is held for before a follow-up (one decision)
FUSE_MIN = 44               # updates: troll bombs hurt him from age 44-47 on (6 logged) to 77
FUSE_MIN_OWN = 42           # the player's own at age 44-45 (46 logged)
SHOT_SIZE = 5.0             # world units: a stone shooter's shot
SHOT_MARGIN = 4.0           # extra world units around each kind of danger
BODY_MARGIN = 5.0
FIRE_MARGIN = 3.0
BLAST_MARGIN = 12.0         # hit from 86 units away; the blast radius is 75
LASER_MARGIN = 5.0
BEAM_TAIL = 10              # updates a beam goes on hurting after its timeout reaches 0
BEAM_LENGTH = 1500.0        # world units: to the far wall of any room
BOMB_FRICTION = 0.85        # rough: a pushed bomb slides to a stop
BOMB_SUPERTROLL = 4         # comes straight after him, at half his speed
# World units per update, slower until it has got going (29 logged hits: 3 to age 22, then 5.0).
CHASE_SPEED, CHASE_START, CHASE_SLOW = 5.0, 22, 3.2
FUSE_MAX = 78               # updates: the last a troll bomb was seen to go off was 77
CIRCLE = 128.0              # world units: on a circle this wide it stays about 105 behind him
LEAD = 0.75                 # radians along the circle that he steers ahead
CHASE_SOLID = 20.0          # world units: closer than this he would be walking through it
CHASE_TOUCH = 25.0          # world units: it stops against him
DOOR_JAM = 60.0             # world units: a bomb this close to a door's center blocks it
IFRAMES_PER_UPDATE = 2      # GetDamageCooldown falls by 2 per game update
SPIKE_NEAR = 80.0           # world units to a spike tile's center: he slides about 29
SPIKE_MARGINS = (4.0, 1.0)  # world units to stay off plain spikes: the first that leaves a way
ROCK_TOUCH = 30.0           # world units from a spiked rock's center: he touches it
ROCK_MARGINS = (31.0, 29.5) # world units from the center of one: touching it is at about 30
FLIP_SLACK = 2              # updates around a flip that an on/off spike may be out
HITBOX = 0.7                # of the player's radius: what counts as standing on spikes
TOUCH = 18.0                # world units beyond his own radius: a deal was taken at 26 or less
# Machines and beggars take their price at a touch: contact is at his radius plus theirs (hits
# logged from 22 to 31 units between centers). The first margin that leaves a way is kept.
MACHINE_MARGINS = (8.0, 2.0)
MUZZLE = 45.0               # world units from a shooter that a new shot is taken for its own
SAME_SHOT = 2               # times a shooter must have fired a shot the same way to foresee it
FRIENDLY = 1 << 29          # EntityFlag.FLAG_FRIENDLY

WALL_HUGGER = 218           # EntityType: rolls along walls and rocks, never leaving them
# v -> v * 0.64 + 2.7 along its way, so 7.5 at most; it turns when this close to a tile's center.
HUGGER_KEEP, HUGGER_GAIN, HUGGER_TURN, HUGGER_CENTER = 0.64, 2.7, 10.0, 0.3
REFUGE_SPARE = (10.0, 5.0, 0.0)   # world units more than he needs: the first that leaves a way
REFUGE_HELD = 60            # steps (4 s) of dodging after which he makes do with the next
REFUGE_SLACK = 12.0         # updates that his own move may take longer to the goal
REFUGE_CENTER = 10.0        # world units: that close to its center he is on a tile for good
REFUGE = 72                 # updates ahead that he looks for somewhere out of their way

# Slides: they wait on a tile, and dash along their row or column when he is about to cross it
# (`slide_lines`), then go back. 800 logged dashes; the speed after an update is exactly this.
SLIDE, SLIDE_DASH = (44, 1), 8     # (EntityType, variant), and their State while they dash
DASH_KEEP, DASH_GAIN = 0.8, 2.72   # v -> v * 0.8 + 2.72
SLIDE_REACH = 5                    # tiles: 90% of the dashes began within 153 units
DASH_LEAD = 6.0                    # updates ahead of him that they aim

# Entities that are "active" but don't hurt to touch (EntityType): the stone turrets (their
# tile is already an obstacle), frozen enemies.
HARMLESS = frozenset({42, 201, 202, 203, 235, 236, 804, 809, 963})
# ... and those that can't be killed but hurt to touch as they move about (Poky and Slide,
# Eternal Fly, Wall Hugger, Stoney): they stay in cleared rooms.
ROAMING = frozenset({44, 96, 218, 302})

_DIRS = np.array([physics.move_dir(m) for m in range(S.N_MOVE)], np.float64)
_T = np.arange(1, HORIZON + 1, dtype=np.float64)
_AXES = ((1, 0), (0, 1), (-1, 0), (0, -1))


class Dodger:
    def __init__(self) -> None:
        self.reset()
        self.forget()

    def forget(self) -> None:
        """A new run: what he has seen of the shooters too."""
        self._volleys: Counter = Counter()          # (type, var, sub, anim) -> volleys seen
        # ... -> {velocity: [times seen, where it would have been at the animation's frame 0]}
        self._shots: dict[tuple, dict[tuple, list]] = {}
        self._beams: dict[tuple, dict[float, list]] = {}  # ... {angle: [..., its width]}

    def reset(self) -> None:
        self._seen: dict[tuple, list[tuple[float, float]]] = {}   # (type, var, age) -> positions
        self._frame = -1
        self._shot_at: list[tuple[float, float]] = []             # shots at the last `watch`
        self._beam_at: list[tuple[float, float, float]] = []      # and beams, with their angle
        self._watched = -1

    # ------------------------------------------------------------------ main

    def watch(self, world: World) -> None:
        """Learn how the shooters that can't be killed fire: every step, fights included.

        They fire at a fixed frame of an animation he can see (stone shooters at 14 to 15, every
        28 updates; 720 logged shots), so the next shots are known once a volley winds up."""
        frame, shots = int(world.raw.get("frame", 0)), world.raw.get("projectiles", [])
        dt, seen = frame - self._watched, self._shot_at
        self._watched, self._shot_at = frame, [(q["x"], q["y"]) for q in shots]
        beams, lit = [z for z in world.raw.get("lasers", []) if not z.get("circle")], self._beam_at
        self._beam_at = [(z["x"], z["y"], z["angle"]) for z in beams]
        if not (shots or beams) or not 0 < dt <= 4:
            return
        shooters = [n for n in world.raw.get("npcs", []) if _shooter(n)]
        volleys = set()
        for q in shots if shooters else ():
            old = q["x"] - q["vx"] * dt, q["y"] - q["vy"] * dt
            if any(math.dist(old, s) < 4 for s in seen):
                continue                                      # not a new one
            i, n = min(enumerate(shooters),
                       key=lambda k: math.dist((k[1]["x"], k[1]["y"]), (q["x"], q["y"])))
            if math.dist((n["x"], n["y"]), (q["x"], q["y"])) > MUZZLE:
                continue
            key, at = _firing(n), n["anim_frame"]
            volleys.add((i, key))
            v = round(q["vx"], 1), round(q["vy"], 1)
            shot = self._shots.setdefault(key, {}).setdefault(v, [0, 0, 0.0, 0.0])
            shot[:] = (shot[0] + 1, at, q["x"] - n["x"], q["y"] - n["y"])
        for z in beams if shooters else ():
            if any(math.dist((z["x"], z["y"]), b[:2]) < 4 and abs(z["angle"] - b[2]) < 4
                   for b in lit):
                continue
            i, n = min(enumerate(shooters),
                       key=lambda k: math.dist((k[1]["x"], k[1]["y"]), (z["x"], z["y"])))
            if math.dist((n["x"], n["y"]), (z["x"], z["y"])) > MUZZLE:
                continue
            key = _firing(n)
            volleys.add((i, key))
            beam = self._beams.setdefault(key, {}).setdefault(round(z["angle"]), [0])
            beam[:] = (beam[0] + 1, n["anim_frame"], z["x"] - n["x"], z["y"] - n["y"],
                       z.get("size", 6.0))
        self._volleys.update(key for _, key in volleys)

    def _coming_beams(self, world: World) -> list[dict]:
        """The beams about to be fired, as lasers with a `wait` until they are there."""
        out = []
        for n in world.raw.get("npcs", []) if self._beams else ():
            key = _firing(n) if _shooter(n) else None
            for angle, (times, at, dx, dy, size) in self._beams.get(key, {}).items():
                wait = at - n["anim_frame"]
                if wait <= 0 or times < SAME_SHOT or 2 * times < self._volleys[key]:
                    continue
                x, y, a = n["x"] + dx, n["y"] + dy, math.radians(angle)
                out.append({"x": x, "y": y, "size": size, "wait": wait - 1,
                            "ex": x + BEAM_LENGTH * math.cos(a),
                            "ey": y + BEAM_LENGTH * math.sin(a)})
        return out

    def _coming(self, world: World) -> list[tuple[np.ndarray, float, np.ndarray]]:
        """The shots about to be fired: (track, radius, when they are there)."""
        out = []
        for n in world.raw.get("npcs", []) if self._shots else ():
            key = _firing(n) if _shooter(n) else None
            for v, (times, at, dx, dy) in self._shots.get(key, {}).items():
                wait = at - n["anim_frame"]                   # updates until it is seen there
                if wait <= 0 or times < SAME_SHOT or 2 * times < self._volleys[key]:
                    continue                                  # fired, or aimed: never the same
                t = (_T - wait)[:, None]
                muzzle, v = np.array([n["x"] + dx, n["y"] + dy]), np.array(v)
                track = muzzle + t * v
                # Walls only stop it from the muzzle on: traced backwards too, the wall behind
                # the shooter did, and nothing was foreseen (C38).
                fly = _flying(world, {"x": n["x"], "y": n["y"]}, muzzle + np.maximum(t, 0) * v)
                out.append((track, SHOT_SIZE + SHOT_MARGIN, fly & (_T >= wait - 1)))
        return out

    def steer(self, world: World, move: int, door_idx: int | None = None,
              only_bombs: bool = False, keep_off: np.ndarray | None = None,
              machines: bool = False, over_spikes: bool = False,
              goal: tuple[int, int] | None = None, held: int = 0) -> int:
        """The move to play instead of `move` (the same one when it is safe).

        `door_idx`: grid index of the door being walked to, the only one he may leave by.
        `only_bombs`: ignore everything else (the way out of a standoff).
        `keep_off`: (h, w) spike tiles he has no business on. On/off ones count only while
        they are up.
        `over_spikes`: spikes are the way he chose, so they are no reason to hold him back. A
        fire nearby did, until the immunity from the way in was used up (C49).
        `machines`: keep off machines and beggars, which take their price at a touch.
        `goal`: the tile he walks to, to time the way there between Wall Huggers.
        `held`: steps he has been dodging in this room: he takes closer shaves by them."""
        move = self._outrun(world, move, door_idx)
        velocity = self._velocities(world)
        threats = self._threats(world, velocity, only_bombs)
        coming = [] if only_bombs else self._coming(world)
        if coming:
            threats.append(_discs(coming))
        beams = [] if only_bombs else self._coming_beams(world)
        if beams:
            threats.append(_beams(beams))
        edges = _edges(world, keep_off)
        cycling = None if only_bombs or over_spikes else _cycling(world)
        rocks = np.empty((0, 2)) if only_bombs else _prickly(world, machines)
        if not threats and not len(edges) and not len(rocks) and cycling is None:
            return move
        paths, left = _paths(world, door_idx)                 # (9, 9, H, 2), (9, 9, H)
        hit = np.zeros(paths.shape[:3], bool)
        if threats:
            refuge = None if only_bombs else _refuge(world, door_idx, goal, held)
            new, hit = self._avoid(world, move, threats, paths, left, over_spikes, refuge)
            if new != move:
                return new
        if len(rocks):                                        # against one already: no closer
            now = _off(np.array([world.player.x, world.player.y]), rocks)
            beside = _off(_paths(world, door_idx, through_prickly=True)[0], rocks)
        tries = [(m, r) for m, r in zip(SPIKE_MARGINS, ROCK_MARGINS, strict=True)]
        if len(edges) and len(rocks):
            tries.append((SPIKE_MARGINS[-1], 0.0))            # the rocks only if there is a way
        for spike, rock in tries if len(edges) or len(rocks) or cycling is not None else ():
            bad = hit.copy()
            if cycling is not None:
                at, up = cycling
                over = np.abs(paths[..., None, :] - at).max(-1) < S.TILE / 2 + spike
                bad |= (over & up).any(-1) & ~left
            if len(edges):
                bad |= _off(paths, edges) < S.TILE / 2 + spike
            if len(rocks):
                bad |= beside < min(rock, now - 0.01)
            safe = ~bad.any(-1).all(1)
            if safe[move]:
                return move
            if safe.any():
                return _closest(np.flatnonzero(safe), move)
        return move

    @staticmethod
    def _outrun(world: World, move: int, door_idx: int | None) -> int:
        """The move to play against super troll bombs: `move`, if one of `_routes` after it still
        keeps him out of the blast until the last of them must have gone off.

        They come straight after him for up to FUSE_MAX updates. He is faster, but running away
        ends at a wall: 27 of 29 logged hits in cleared rooms came after 60 to 100 units of lead,
        in a corner (C22). Round a circle the lead lasts."""
        bombs = [b for b in world.raw.get("bombs", []) if b.get("var") == BOMB_SUPERTROLL]
        if not bombs:
            return move
        ages = np.array([b.get("age", 0) for b in bombs])
        n = int(np.clip(FUSE_MAX - ages.min(), COMMIT + 2, FUSE_MAX))
        paths, left = _routes(world, door_idx, n)             # (9, K, n, 2), (9, K, n)
        unsafe, least = np.zeros(paths.shape[:3], bool), np.full(paths.shape[:3], np.inf)
        for b, age in zip(bombs, ages, strict=True):
            reach = S.BOMB_BLAST_RADIUS * (b.get("radius_mult") or 1.0) + BLAST_MARGIN \
                + world.player.r - 10.0
            at = np.broadcast_to(np.array([b["x"], b["y"]], np.float64),
                                 (*paths.shape[:2], 2)).copy()
            last = np.full(paths.shape[:2], math.dist((b["x"], b["y"]),
                                                      (world.player.x, world.player.y)))
            for t in range(n):
                d = paths[:, :, t] - at
                far = np.maximum(np.sqrt((d * d).sum(-1)), 1e-9)
                # It is solid: no way leads through it.
                unsafe[:, :, t] |= (far < CHASE_SOLID) & (far < last - 0.01)
                last = far
                pace = CHASE_SLOW if age + t < CHASE_START else CHASE_SPEED
                step = np.clip(far - CHASE_TOUCH, 0.0, pace)
                at += d * (step / far)[..., None]
                if FUSE_MIN <= age + t + 1 <= FUSE_MAX:
                    spare = far - step - reach
                    least[:, :, t] = np.minimum(least[:, :, t], spare)
                    unsafe[:, :, t] |= spare < 0
        unsafe &= ~left
        count = unsafe.sum(-1)
        safe = np.flatnonzero((count == 0).any(1))
        if move in safe:
            return move
        if len(safe):
            return _closest(safe, move)
        # Not safe for the whole time: as short as possible, then with the most room.
        room = np.clip(np.where(left, np.inf, least).min(-1), -200.0, 0.0)
        return int(np.argmax((-count + room / 400.0).max(1)))

    def keep_away(self, world: World, move: int, things: list[tuple[float, float]]) -> int:
        """The move to play instead of `move` so that he doesn't walk into `things` (what costs
        something to touch). The same one unless he couldn't avoid touching one after it."""
        p = world.player
        reach = p.r + TOUCH
        near = [t for t in things if reach < math.dist(t, (p.x, p.y)) < SPIKE_NEAR]
        if not near:
            return move
        paths, left = _paths(world, None)
        d = np.sqrt(((paths[..., None, :] - np.array(near)) ** 2).sum(-1)).min(-1)
        off = ~(d < reach).any(-1)                            # (9, 9)
        if off[move].any() or not off.any():
            return move
        # Of the others rather one that isn't hit, as far as it can be told.
        size, clear = p.r, np.full(paths.shape[:3], np.inf)
        for dist in self._threats(world, self._still(world), False):
            clear = np.minimum(clear, dist(paths) - size)
        good = off & ~(clear < 0).any(-1)
        return _closest(np.flatnonzero((good if good.any() else off).any(1)), move)

    def keep_off_machines(self, world: World, move: int,
                          walls: list[tuple[float, float]] = (), slots: bool = True) -> int:
        """The move to play instead of the fighter's `move` so that he doesn't walk into a
        machine or beggar (`slots`) or a spiked rock. Unlike `keep_away`, a hit is worse than
        the touch: if every way round the machine gets him hit and one through it doesn't,
        `move` stays. `walls`: what he must not walk into either (`keep_away`'s things)."""
        p = world.player
        machines = world.slots if slots else []
        rocks = _spiked_rocks(world)
        at = np.vstack([np.array([(m.x, m.y) for m in machines]).reshape(-1, 2), rocks])
        contact = np.array([p.r + m.r for m in machines] + [ROCK_TOUCH] * len(rocks))
        square = np.arange(len(at)) >= len(machines)                # a rock fills its tile

        def off_by(xy: np.ndarray) -> np.ndarray:
            v = xy[..., None, :] - at
            return np.where(square, np.abs(v).max(-1), np.sqrt((v ** 2).sum(-1)))

        dist = off_by(np.array([p.x, p.y]))
        near = dist < SPIKE_NEAR
        if not near.any():
            return move
        at, dist, contact, square = at[near], dist[near], contact[near], square[near]
        paths, _ = _paths(world, None)
        d = off_by(paths)                                           # (9, 9, H, things)
        keep = np.ones(paths.shape[:2], bool)                       # (9, 9) off the walls
        if walls:
            w = np.sqrt(((paths[..., None, :] - np.array(walls)) ** 2).sum(-1)).min(-1)
            keep = ~(w < p.r + TOUCH).any(-1)
        hit = None
        for margin in MACHINE_MARGINS:
            # Inside the margin already: no closer.
            off = keep & ~(d < np.minimum(contact + margin, dist - 0.01)).any((-1, -2))
            if off[move].all():
                return move                                  # no machine in the way
            if hit is None:
                hit = self._hit(world, paths)                # (9, 9)
            safe = off & ~hit
            if safe[move].any():
                return move
            if safe.any():
                return _closest(np.flatnonzero(safe.any(1)), move)
        if not hit.all() or off[move].any() or not off.any():
            return move              # a hit is worse; or he is hit whatever he does
        return _closest(np.flatnonzero(off.any(1)), move)

    def _hit(self, world: World, paths: np.ndarray) -> np.ndarray:
        """(9, 9) whether each path gets him hit, as far as it can be told: by what moves,
        what is about to be fired, and spikes."""
        threats = self._threats(world, self._still(world), False)
        coming, beams = self._coming(world), self._coming_beams(world)
        if coming:
            threats.append(_discs(coming))
        if beams:
            threats.append(_beams(beams))
        clear = np.full(paths.shape[:3], np.inf)
        for dist in threats:
            clear = np.minimum(clear, dist(paths) - world.player.r)
        immune = int(world.stats.get("iframes", 0)) / IFRAMES_PER_UPDATE
        return (((clear < 0) & (_T > immune)) | _on_spikes(world, paths)).any(-1)

    @staticmethod
    def _still(world: World) -> list[tuple[float, float]]:
        """Velocities as reported (`_velocities` keeps track of positions between steps)."""
        return [(n["vx"], n["vy"]) for n in world.raw.get("npcs", [])]

    @staticmethod
    def _avoid(world: World, move: int, threats: list, paths: np.ndarray,
               left: np.ndarray, over_spikes: bool = False,
               refuge: tuple | None = None) -> tuple[int, np.ndarray]:
        """(the move to play, (9, 9, H) when each path is hit)

        `refuge`: see `_refuge`. A path is then only as good as the tiles it gets him to."""
        size = world.player.r
        clear = np.full(paths.shape[:3], np.inf)              # distance to spare
        for dist in threats:
            clear = np.minimum(clear, dist(paths) - size)
        clear[left] = np.inf                                  # out of the door: gone
        immune = int(world.stats.get("iframes", 0)) / IFRAMES_PER_UPDATE
        hit = (clear < 0) & (_T > immune)
        if refuge is not None:
            new = _by_refuge(world, move, clear, paths, left, refuge, over_spikes)
            if new is not None:
                return new, hit
        if over_spikes:
            spikes = np.zeros_like(hit)
            if not hit[move].any(-1).all():
                return move, hit
        elif not hit[move].any(-1).all():
            if not hit.any():
                return move, hit
            # Safe as far as the threats go; look at the spikes only if he isn't crossing some.
            spikes = _on_spikes(world, paths)
            if spikes[move, :, :COMMIT].any() or (~hit[move].any(-1) & ~spikes[move].any(-1)).any():
                return move, hit
        else:
            spikes = _on_spikes(world, paths)
        hit |= spikes
        first = np.where(hit.any(-1), hit.argmax(-1), HORIZON)            # (9, 9)
        best = first.max(1)
        safe = np.flatnonzero(best >= HORIZON)
        if len(safe):
            return _closest(safe, move), hit
        # Hit whatever he does: as late as possible, and for as short as possible (a live
        # bomb: out of the blast by the quickest way), then with the most room at the end.
        end = np.clip(clear[..., -1], -200.0, 50.0)
        return int(np.argmax((first - 2.0 * hit.sum(-1) + end / 100.0).max(1))), hit

    # ------------------------------------------------------------------ threats

    def _velocities(self, world: World) -> list[tuple[float, float]]:
        """Velocity per update of every NPC, from where it was in the last observation."""
        frame, npcs = int(world.raw.get("frame", 0)), world.raw.get("npcs", [])
        dt = frame - self._frame
        out = []
        for n in npcs:
            v = (n["vx"], n["vy"])
            if 0 < dt <= 4 and "age" in n:
                old = self._seen.get((n["type"], n.get("var", 0), n["age"] - dt))
                if old:
                    ox, oy = min(old, key=lambda q: math.dist(q, (n["x"], n["y"])))
                    d = (n["x"] - ox) / dt, (n["y"] - oy) / dt
                    if math.hypot(*d) < 25:                   # not a teleport or another one
                        v = d
            out.append(v)
        self._seen, self._frame = {}, frame
        for n in npcs:
            if "age" in n:
                key = (n["type"], n.get("var", 0), n["age"])
                self._seen.setdefault(key, []).append((n["x"], n["y"]))
        return out

    @staticmethod
    def _threats(world: World, velocity, only_bombs: bool) -> list:
        """Functions from paths (..., H, 2) to the distance to spare (..., H), before his size."""
        raw, p = world.raw, world.player
        reach = physics.MAX_VEL_PER_SPEED * physics.VEL_TO_DISP * HORIZON \
            * max(0.1, float(world.stats.get("speed", 1.0)))
        out = []

        def near(x, y, vx, vy, r) -> bool:
            return math.hypot(x - p.x, y - p.y) < reach + math.hypot(vx, vy) * HORIZON + r + p.r

        booms = []
        for b in raw.get("bombs", []):
            r = S.BOMB_BLAST_RADIUS * (b.get("radius_mult") or 1.0) + BLAST_MARGIN
            fuse = FUSE_MIN_OWN if b.get("spawner") == PLAYER_TYPE else FUSE_MIN
            if b.get("var") == BOMB_SUPERTROLL:
                pass                                          # `_outrun`
            elif near(b["x"], b["y"], b["vx"], b["vy"], r):
                slide = (1 - BOMB_FRICTION ** _T) / (1 - BOMB_FRICTION)
                track = np.stack([b["x"] + b["vx"] * slide, b["y"] + b["vy"] * slide], -1)
                booms.append((track, r, b.get("age", 0) + _T >= fuse))
            # The barrels it sets off, within a few updates of each other.
            for x, y in blasts(world, (b["x"], b["y"]))[1:]:
                r = S.BOMB_BLAST_RADIUS + BLAST_MARGIN
                if near(x, y, 0.0, 0.0, r):
                    booms.append((np.tile([x, y], (HORIZON, 1)), r, b.get("age", 0) + _T >= fuse))
        if booms:
            out.append(_discs(booms))
        if only_bombs:
            return out

        discs = []
        always = np.ones(HORIZON, bool)
        for q in raw.get("projectiles", []):
            if near(q["x"], q["y"], q["vx"], q["vy"], q["size"]):
                track = np.array([q["x"], q["y"]]) + _T[:, None] * np.array([q["vx"], q["vy"]])
                discs.append((track, q["size"] + SHOT_MARGIN, _flying(world, q, track)))
        for n, (vx, vy) in zip(raw.get("npcs", []), velocity, strict=True):
            if n.get("coll", 1) == 0:
                continue                                      # burrowed, put out, in the air
            if n["type"] == ENTITY_FIREPLACE:
                r, (vx, vy) = n["size"] + FIRE_MARGIN, (0.0, 0.0)
            elif (not n.get("active") or n["type"] in HARMLESS
                  or int(n.get("eflags", 0)) & FRIENDLY):
                continue
            else:
                r = n["size"] + BODY_MARGIN
            dashing = n.get("state") == SLIDE_DASH and (n["type"], n.get("var", 0)) == SLIDE
            if dashing or near(n["x"], n["y"], vx, vy, r):
                track = np.array([n["x"], n["y"]]) + _T[:, None] * np.array([vx, vy])
                if dashing:
                    discs.append((_dash(world, n), r, always))
                elif n["type"] == WALL_HUGGER and math.hypot(vx, vy) > 1:
                    discs.append((_crawl(world, n["x"], n["y"], n["vx"], n["vy"]), r, always))
                else:
                    discs.append((track, r, always))
        if discs:
            out.append(_discs(discs))
        beams = [z for z in raw.get("lasers", []) if not z.get("circle")]
        if beams:
            out.append(_beams(beams))
        return out


def _shooter(n: dict) -> bool:
    """Something that can't be killed and stays where it is, but may shoot."""
    return bool((n["type"] in HARMLESS or n.get("invinc")) and n.get("active") and "anim" in n
                and "anim_frame" in n and math.hypot(n["vx"], n["vy"]) < 0.1)


def _firing(n: dict) -> tuple:
    return n["type"], n.get("var", 0), n.get("sub", 0), n["anim"]


def _closest(safe: np.ndarray, move: int) -> int:
    """The safe move closest in direction to `move`."""
    want = _DIRS[move]
    score = _DIRS[safe] @ want if want.any() else -np.hypot(*_DIRS[safe].T)
    return int(safe[np.argmax(score)])


def _discs(discs: list):
    track = np.stack([d[0] for d in discs], 1)                 # (H, N, 2)
    radius = np.array([d[1] for d in discs])
    live = np.stack([d[2] for d in discs], 1)                  # (H, N)

    def spare(paths: np.ndarray) -> np.ndarray:
        d = paths[..., None, :] - track
        d = np.sqrt((d * d).sum(-1)) - radius
        return np.where(live, d, np.inf).min(-1)
    return spare


def _beams(beams: list[dict]):
    a = np.array([[z["x"], z["y"]] for z in beams], np.float64)
    b = np.array([[z.get("ex", z["x"]), z.get("ey", z["y"])] for z in beams], np.float64)
    half = np.array([z.get("size", 6.0) for z in beams]) / 2 + LASER_MARGIN
    left = np.array([z["timeout"] + BEAM_TAIL if z.get("timeout", -1) >= 0 else HORIZON
                     for z in beams])
    live = (_T[:, None] <= left) & (_T[:, None] >= [z.get("wait", 0) for z in beams])
    ab = b - a

    def spare(paths: np.ndarray) -> np.ndarray:
        ap = paths[..., None, :] - a
        t = np.clip((ap * ab).sum(-1) / np.maximum((ab * ab).sum(-1), 1e-9), 0.0, 1.0)
        d = ap - t[..., None] * ab
        return np.where(live, np.sqrt((d * d).sum(-1)) - half, np.inf).min(-1)
    return spare


# --------------------------------------------------------------------------- the room

def _tiles(world: World, xy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(rows, cols) of world points (..., 2), clamped to the grid."""
    g = world.grid
    c = np.floor((xy[..., 0] - g.g0_x) / S.TILE + 0.5).astype(int)
    r = np.floor((xy[..., 1] - g.g0_y) / S.TILE + 0.5).astype(int)
    return np.clip(r, 0, g.h - 1), np.clip(c, 0, g.w - 1)


def _flying(world: World, shot: dict, track: np.ndarray) -> np.ndarray:
    """(H,) until when a shot flies: it stops at the first wall or rock it enters. (Stone
    shooters fire from inside an obstacle.)"""
    c = world.grid.classes
    stops = (c[..., CH["wall"]] > 0) | (c[..., CH["rock"]] > 0) | (c[..., CH["door_closed"]] > 0)
    solid = stops[_tiles(world, np.vstack([[shot["x"], shot["y"]], track]))]
    return ~np.logical_or.accumulate(solid & ~np.logical_and.accumulate(solid))[1:]


def _solid(world: World) -> np.ndarray:
    """(h, w) tiles that stop somebody on foot; doors too."""
    c = world.grid.classes
    return ((c[..., CH["wall"]] > 0) | (c[..., CH["rock"]] > 0) | (c[..., CH["shootable"]] > 0)
            | (c[..., CH["pit"]] > 0) | (world.grid.types == GRID_DOOR))


def _crawl(world: World, x: float, y: float, vx: float, vy: float,
           updates: int = HORIZON) -> np.ndarray:
    """(updates, 2) track of a Wall Hugger: along the obstacle on its right-hand side, around the
    corners, which slow it. They all keep to that side (1,700 logged turns)."""
    g, solid = world.grid, _solid(world)

    def shut(c: int, r: int) -> bool:
        return not g.inside(c, r) or bool(solid[r, c])

    def turn(c: int, r: int, d: int) -> int | None:
        return next((k for k in (d + 1, d, d + 3, d + 2)
                     if not shut(c + _AXES[k % 4][0], r + _AXES[k % 4][1])), None)

    c, r = g.tile_of(x, y)
    d, other = sorted(range(4), key=lambda i: -_AXES[i][0] * vx - _AXES[i][1] * vy)[:2]
    at, v = [x, y], [vx, vy]
    cx, cy = g.center(c, r)
    turned = (x - cx) * _AXES[d][0] + (y - cy) * _AXES[d][1] > 0    # past this tile's center
    if min(abs(vx), abs(vy)) > 1:                             # in the middle of a turn
        way = turn(c, r, d)
        if way is not None and way % 4 == other:
            d, turned = other, True
        else:
            way = turn(c, r, other)
            turned |= way is not None and way % 4 == d
    out = np.empty((updates, 2))
    for t in range(updates):
        ux, uy = _AXES[d]
        cx, cy = g.center(c, r)
        push = True
        if not turned and (at[0] - cx) * ux + (at[1] - cy) * uy >= -HUGGER_TURN:
            way = turn(c, r, d)
            if way is None:
                out[t:] = at                                  # walled in
                break
            push, turned = way == d, True
            d = way % 4
            ux, uy = _AXES[d]
        v = [HUGGER_KEEP * v[0] + HUGGER_GAIN * ux * push,
             HUGGER_KEEP * v[1] + HUGGER_GAIN * uy * push]
        at = [at[0] + v[0], at[1] + v[1]]
        side = int(ux != 0)                                   # back to the middle of its lane
        at[side] += ((cx, cy)[side] - at[side]) * HUGGER_CENTER
        if (at[0] - cx) * ux + (at[1] - cy) * uy > S.TILE / 2:
            c, r, turned = c + ux, r + uy, False
        out[t] = at
    return out


def _off_center(world: World, xy: np.ndarray) -> np.ndarray:
    """(...) how far points (..., 2) are from the center of their tile, along the worse axis."""
    g = world.grid
    off = (xy - (g.g0_x, g.g0_y)) / S.TILE
    return np.abs(off - np.round(off)).max(-1) * S.TILE


def _refuge(world: World, door_idx: int | None,
            goal: tuple[int, int] | None, held: int = 0) -> tuple[list[int], list, tuple] | None:
    """Where he can keep out of the Wall Huggers' way: (updates from now, for some of REFUGE_SPARE
    (K, h, w) how many updates it takes from that tile then to `goal`, tile by tile without
    meeting one; inf where there is no way to keep clear of them until REFUGE; those spares).

    A move and a straight line after it don't get round the corners of a one-tile lane, and a
    hugger that comes in at its other end is further off than HORIZON (C34)."""
    g, p = world.grid, world.player
    huggers = [n for n in world.raw.get("npcs", []) if n["type"] == WALL_HUGGER
               and n.get("coll", 1) and math.hypot(n["vx"], n["vy"]) > 1]
    if not huggers:
        return None
    pace = physics.MAX_VEL_PER_SPEED * physics.VEL_TO_DISP \
        * max(0.1, float(world.stats.get("speed", 1.0)))
    each = S.TILE / pace                                      # updates per tile
    times = [t for k in range(int(REFUGE / each) + 1) if (t := round(k * each)) < REFUGE]
    free = ~_solid(world)
    if world.stats.get("can_fly"):
        free |= g.classes[..., CH["pit"]] > 0
    else:
        free &= ~g.spikes
    for f in world.fires + world.lasting_fires:
        c, r = g.tile_of(f.x, f.y)
        if g.inside(c, r):
            free[r, c] = False
    at = np.stack(np.meshgrid(g.g0_x + np.arange(g.w) * S.TILE,
                              g.g0_y + np.arange(g.h) * S.TILE), -1).astype(np.float64)
    gap = np.full((REFUGE, g.h, g.w), np.inf)
    for n in huggers:
        track = _crawl(world, n["x"], n["y"], n["vx"], n["vy"], REFUGE)
        d = at - track[:, None, None, :]
        gap = np.minimum(gap, np.sqrt((d * d).sum(-1)) - n["size"] - p.r - BODY_MARGIN)
    gap[:int(world.stats.get("iframes", 0)) // IFRAMES_PER_UPDATE] = np.inf
    end = _tiles_to(free, goal) * each
    spares = REFUGE_SPARE[min(held // REFUGE_HELD, len(REFUGE_SPARE) - 1):]
    return times, [_timed(free, gap, times, each, spare, end, goal, door_idx)
                   for spare in spares], spares


def _beside(a: np.ndarray) -> np.ndarray:
    """(h, w) the least of `a` on each tile and the four beside it."""
    out = a.copy()
    out[1:] = np.minimum(out[1:], a[:-1])
    out[:-1] = np.minimum(out[:-1], a[1:])
    out[:, 1:] = np.minimum(out[:, 1:], a[:, :-1])
    out[:, :-1] = np.minimum(out[:, :-1], a[:, 1:])
    return out


def _tiles_to(free: np.ndarray, goal: tuple[int, int] | None) -> np.ndarray:
    """(h, w) tiles from each free tile to `goal`, as if nothing moved; as far as the room is big
    where there is no way, 0 everywhere without a goal, inf where he can't be."""
    if goal is None:
        return np.where(free, 0.0, np.inf)
    far = np.full(free.shape, float(free.size))
    far[goal[1], goal[0]] = 0.0
    while True:
        new = np.where(free, np.minimum(far, _beside(far) + 1), far)
        if (new == far).all():
            break
        far = new
    return np.where(free, far, np.inf)


def _timed(free: np.ndarray, gap: np.ndarray, times: list[int], each: float, spare: float,
           end: np.ndarray, goal: tuple[int, int] | None, door_idx: int | None) -> np.ndarray:
    """`_refuge` for one width of `spare`, from the last of `times` back to now."""
    out, after = np.empty((len(times), *free.shape)), end
    for k in range(len(times) - 1, -1, -1):
        until = times[k + 1] if k + 1 < len(times) else REFUGE
        clear = free & (gap[times[k]:until].min(0) >= spare)
        after = np.where(clear, _beside(after) + each * (goal is not None), np.inf)
        if goal is not None and clear[goal[1], goal[0]]:
            after[goal[1], goal[0]] = 0.0
        if door_idx is not None:
            after.flat[door_idx] = 0.0                        # out of the room
        out[k] = after
    return out


def _by_refuge(world: World, move: int, clear: np.ndarray, paths: np.ndarray, left: np.ndarray,
               refuge: tuple, over_spikes: bool) -> int | None:
    """The move to play by `_refuge`: `move` while it leaves a way to stay clear of them, or the
    one that gets him to his goal the soonest; None if none does."""
    times, grids, spares = refuge
    immune = int(world.stats.get("iframes", 0)) / IFRAMES_PER_UPDATE
    spikes = False if over_spikes else _on_spikes(world, paths)
    checks = [k for k, t in enumerate(times) if 0 < t <= HORIZON]
    at = [paths[..., times[k] - 1, :] for k in checks]
    tiles = [_tiles(world, q) for q in at]
    centered = [_off_center(world, q) < REFUGE_CENTER for q in at]
    tries = [(spare, left_in, True) for spare, left_in in zip(spares, grids, strict=True)]
    for spare, left_in, whole in (*tries, (spares[-1], grids[-1], False)):
        bad = (clear < spare) & (_T > immune) | spikes
        fine = ~np.logical_or.accumulate(bad, -1)             # (9, 9, H)
        score = np.where((fine & left).any(-1), 0.0, np.inf)  # (9, 9) updates to his goal
        for i, k in enumerate(checks):
            if whole and i < len(checks) - 1:
                continue
            on = fine[..., -1] if whole else fine[..., times[k] - 1] & centered[i]
            score = np.minimum(score, np.where(on, times[k] + left_in[k][tiles[i]], np.inf))
        score = score.min(1)
        best = score.min()
        if best < np.inf:
            if score[move] <= best + REFUGE_SLACK:
                return move
            return _closest(np.flatnonzero(score <= best + 1.0), move)
    return None


def _dash(world: World, n: dict) -> np.ndarray:
    """(H, 2) where a Slide that has begun to dash will be: along its row or column, faster and
    faster, until something solid stops it."""
    p, at, v = world.player, np.array([n["x"], n["y"]], np.float64), (n["vx"], n["vy"])
    axis = int(abs(v[1]) > abs(v[0]))
    if abs(v[axis]) > DASH_GAIN:
        way, speed = math.copysign(1.0, v[axis]), abs(v[axis])
    else:                                                     # not moving yet: it will at him
        ahead = [d + DASH_LEAD * physics.VEL_TO_DISP * w
                 for d, w in ((p.x - at[0], p.vx), (p.y - at[1], p.vy))]
        axis, speed = int(abs(ahead[0]) < abs(ahead[1])), 0.0
        way = math.copysign(1.0, (p.x, p.y)[axis] - at[axis])
    out, solid = np.empty((HORIZON, 2)), _solid(world)
    for t in range(HORIZON):
        speed = speed * DASH_KEEP + DASH_GAIN
        new = at.copy()
        new[axis] += way * speed
        edge = new.copy()
        edge[axis] += way * n["size"]
        if solid[_tiles(world, edge)]:
            out[t:] = at
            break
        out[t] = at = new
    return out


def slide_lines(world: World, homes) -> np.ndarray:
    """(h, w) how many Slides waiting at `homes` (tiles) could dash over each tile."""
    g, solid = world.grid, _solid(world)
    out = np.zeros(solid.shape, int)
    for c0, r0 in homes:
        for dc, dr in _AXES:
            for n in range(1, SLIDE_REACH + 1):
                c, r = c0 + n * dc, r0 + n * dr
                if not g.inside(c, r) or solid[r, c]:
                    break
                out[r, c] += 1
    return out


def _edges(world: World, keep_off: np.ndarray | None) -> np.ndarray:
    """(N, 2) centers of the `keep_off` tiles close enough to matter; none if he flies or
    stands on one already. They hurt once his center is on the tile (29 logged hits)."""
    none = np.empty((0, 2))
    if keep_off is None or world.stats.get("can_fly") or not keep_off.any():
        return none
    g, p = world.grid, world.player
    r, c = np.nonzero(keep_off)
    at = np.stack([g.g0_x + c * S.TILE, g.g0_y + r * S.TILE], -1).astype(np.float64)
    off = np.abs(at - (p.x, p.y)).max(-1)
    return none if off.min() < S.TILE / 2 else at[off < SPIKE_NEAR]


def _cycling(world: World) -> tuple[np.ndarray, np.ndarray] | None:
    """On/off spikes close enough to matter: their centers (N, 2), and (H, N) when they are up and
    would hurt him. A tile whose timing isn't known yet stays as it is."""
    clock, g, p = world.spike_clock, world.grid, world.player
    if clock is None or world.stats.get("can_fly"):
        return None
    r, c = np.nonzero(clock.cycling)
    at = np.stack([g.g0_x + c * S.TILE, g.g0_y + r * S.TILE], -1).astype(np.float64)
    near = np.abs(at - (p.x, p.y)).max(-1) < SPIKE_NEAR
    if not near.any():
        return None
    r, c, at = r[near], c[near], at[near]
    since = _T[:, None] + (clock.now - clock.since[r, c])            # (H, N) since its last flip
    flips = np.floor(since / SP.PERIOD) * clock.known[r, c]
    # It may be out a little before and after: the flip is seen up to an update late.
    early = (since + FLIP_SLACK) // SP.PERIOD * clock.known[r, c]
    late = np.maximum(since - FLIP_SLACK, 0) // SP.PERIOD * clock.known[r, c]
    up = np.zeros_like(flips, bool)
    for n in (flips, early, late):
        up |= clock.up[r, c] ^ (n % 2 == 1)
    return at, up & (_T[:, None] > int(world.stats.get("iframes", 0)) / IFRAMES_PER_UPDATE)


def _prickly(world: World, machines: bool) -> np.ndarray:
    """(N, 2) centers of the standing tiles that hurt to touch (`Grid.prickly_tiles`: spiked
    rocks, red poop) and of the machines close enough to matter. Spiked rocks hurt him in the
    air too (16 logged hits, C45)."""
    g, p = world.grid, world.player
    if world.stats.get("can_fly"):
        at = _spiked_rocks(world)
        return at[np.abs(at - (p.x, p.y)).max(-1) < SPIKE_NEAR]
    stands = (g.classes[..., CH["rock"]] > 0) | (g.classes[..., CH["shootable"]] > 0)
    r, c = np.nonzero(g.prickly_tiles() & stands)
    at = np.stack([g.g0_x + c * S.TILE, g.g0_y + r * S.TILE], -1).astype(np.float64)
    if machines and world.slots:
        at = np.vstack([at, [(m.x, m.y) for m in world.slots]])
    return at[np.abs(at - (p.x, p.y)).max(-1) < SPIKE_NEAR]


def _spiked_rocks(world: World) -> np.ndarray:
    """(N, 2) centers of the spiked rocks still standing."""
    g = world.grid
    r, c = np.nonzero((g.types == GRID_ROCK_SPIKED) & (g.classes[..., CH["rock"]] > 0))
    return np.stack([g.g0_x + c * S.TILE, g.g0_y + r * S.TILE], -1).astype(np.float64)


def _off(at: np.ndarray, tiles: np.ndarray) -> np.ndarray:
    """Distance along the worse axis from points (..., 2) to the nearest of `tiles`."""
    return np.abs(at[..., None, :] - tiles).max(-1).min(-1)


def _on_spikes(world: World, paths: np.ndarray) -> np.ndarray:
    """(..., H) whether his hitbox is on spikes: on/off ones while they are up, or at any time
    while their timing isn't known."""
    spikes, clock = world.grid.spikes, world.spike_clock
    out = np.zeros(paths.shape[:-1], bool)
    if world.stats.get("can_fly") or not spikes.any():
        return out
    k = HITBOX * world.player.r
    if (cycling := _cycling(world)) is not None:
        at, up = cycling
        out |= ((np.abs(paths[..., None, :] - at).max(-1) < S.TILE / 2 + k) & up).any(-1)
    if clock is not None:
        spikes = spikes & ~(clock.cycling & clock.known)
    for off in ((-k, -k), (k, -k), (-k, k), (k, k)):
        out |= spikes[_tiles(world, paths + np.array(off))]
    return out


def _slide(world: World, solid: np.ndarray, q: np.ndarray, new: np.ndarray, v: np.ndarray,
           radius: float) -> tuple[np.ndarray, np.ndarray]:
    """Where he ends up, and his velocity, when he moves from q to new (n, 2) among solid tiles:
    he is a circle that is pushed out of a tile the shortest way and keeps the speed along it,
    so a corner turns him aside instead of stopping him (docs/spikes.md, C27)."""
    g = world.grid
    r, c = _tiles(world, q)
    off = np.empty_like(new)
    off[:, 0], off[:, 1] = new[:, 0] - g.g0_x - c * S.TILE, new[:, 1] - g.g0_y - r * S.TILE
    gap = S.TILE / 2 - np.abs(off)                           # to the edges of his tile he's nearest
    close = gap < radius
    if not close.any():
        return new, v
    side = np.where(off < 0, -1, 1)
    r2 = np.minimum(np.maximum(r + side[:, 1], 0), g.h - 1)
    c2 = np.minimum(np.maximum(c + side[:, 0], 0), g.w - 1)
    push = np.zeros_like(new)
    push[:, 0], push[:, 1] = solid[r, c2], solid[r2, c]
    push *= close * (radius - gap)
    vel = np.where((push > 0) & (v * side > 0), 0.0, v)
    # The tile across the corner, where neither tile beside it is solid.
    corner = close[:, 0] & close[:, 1] & solid[r2, c2] & ~solid[r, c2] & ~solid[r2, c]
    if corner.any():
        near = np.maximum(gap, 0.0)
        inside = (gap <= 0).all(1)
        near[inside] = 1e-6
        dist = np.maximum(np.hypot(near[:, 0], near[:, 1]), 1e-6)
        corner &= dist < radius
        away = near / dist[:, None]                          # towards his own tile, per side
        inward = np.maximum((vel * side * away).sum(1), 0.0)
        out = away * (radius - dist)[:, None] - np.where(inside[:, None], gap, 0.0)
        push = np.where(corner[:, None], out, push)
        vel = np.where(corner[:, None], vel - (inward[:, None] * away) * side, vel)
    return new - push * side, vel


def _body(world: World, door_idx: int | None,
          through_prickly: bool = False) -> tuple[np.ndarray, np.ndarray, float]:
    """What stops him (h, w), the door `door_idx` if he can leave by it (h, w), and his
    acceleration."""
    g, stats = world.grid, world.stats
    c = g.classes
    solid = ((c[..., CH["wall"]] > 0) | (c[..., CH["rock"]] > 0) | (c[..., CH["shootable"]] > 0)
             | (g.types == GRID_DOOR))
    if through_prickly:
        solid &= ~g.prickly_tiles()
    if not stats.get("can_fly"):
        solid = solid | (c[..., CH["pit"]] > 0)
    exits = np.zeros_like(solid)
    if door_idx is not None:
        r, col = divmod(door_idx, g.w)
        # A bomb jammed in the doorway: he pushes at it instead of leaving.
        jammed = any(math.dist(g.center(col, r), (b["x"], b["y"])) < DOOR_JAM
                     for b in world.raw.get("bombs", []))
        if c[r, col, CH["door_open"]] > 0 and not jammed:
            solid[r, col], exits[r, col] = False, True

    return solid, exits, (physics.MAX_VEL_PER_SPEED * max(float(stats.get("speed", 1.0)), 0.1)
                          * (1 - physics.FRICTION))


def _routes(world: World, door_idx: int | None, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Ways to keep running for `n` updates: each move for COMMIT updates, then straight on one
    way, or round a circle either way. (9, K, n, 2), and whether he has left by then (9, K, n)."""
    g, p = world.grid, world.player
    solid, exits, accel = _body(world, door_idx)
    # The circles: in the middle of the floor, and as near him on all sides as they fit.
    lo = np.array([g.g0_x, g.g0_y]) + S.TILE / 2 + p.r
    hi = np.array([g.g0_x + (g.w - 1) * S.TILE, g.g0_y + (g.h - 1) * S.TILE]) - S.TILE / 2 - p.r
    here, span = np.array([p.x, p.y]), (hi - lo) / 2
    radius = np.minimum(CIRCLE, span)                         # flatter in a narrow room
    centers = np.clip(here + radius * np.vstack([[0, 0], _DIRS[1:]]), lo + radius, hi - radius)
    centers = np.unique(np.vstack([centers, (lo + hi) / 2]).round(), axis=0)
    straight, circles = S.N_MOVE - 1, 2 * len(centers)
    k = straight + circles
    c = np.tile(np.repeat(centers, 2, 0), (S.N_MOVE, 1))      # (9 * circles, 2)
    spin = np.tile((1.0, -1.0), len(centers) * S.N_MOVE)
    first = np.repeat(_DIRS, k, 0)
    dirs = np.tile(np.vstack([_DIRS[1:], np.zeros((circles, 2))]), (S.N_MOVE, 1))
    round_ = np.tile(np.arange(k) >= straight, S.N_MOVE)
    q = np.tile(here.astype(np.float64), (len(first), 1))
    v = np.tile(np.array([p.vx, p.vy], np.float64), (len(first), 1))
    path = np.empty((len(first), n, 2))
    for t in range(n):
        if t >= COMMIT and (t - COMMIT) % COMMIT == 0:
            rel = (q[round_] - c) / radius
            angle = np.arctan2(rel[:, 1], rel[:, 0]) + LEAD * spin
            aim = c + radius * np.stack([np.cos(angle), np.sin(angle)], -1) - q[round_]
            octant = np.round(np.arctan2(aim[:, 1], aim[:, 0]) / (math.pi / 4)) * (math.pi / 4)
            dirs[round_] = np.stack([np.cos(octant), np.sin(octant)], -1)
        was, v = v, v * physics.FRICTION + (first if t < COMMIT else dirs) * accel
        new = q + (was + v) / 2 * physics.VEL_TO_DISP
        q, v = _slide(world, solid, q, new, v, p.r)
        path[:, t] = q
    left = np.logical_or.accumulate(exits[_tiles(world, path)], -1)
    return path.reshape(S.N_MOVE, k, n, 2), left.reshape(S.N_MOVE, k, n)


def _paths(world: World, door_idx: int | None,
           through_prickly: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """Where he'd be over HORIZON updates with move a for COMMIT updates, then move b:
    (9, 9, H, 2), and whether he has left through the door `door_idx` by then.
    `through_prickly`: as if those tiles didn't stop him, to see what would touch one."""
    p = world.player
    solid, exits, accel = _body(world, door_idx, through_prickly)

    def roll(q, v, dirs, n):
        path = np.empty((len(q), n, 2))
        stuck = solid[_tiles(world, q)]                      # inside an obstacle: let him out
        for t in range(n):
            was, v = v, v * physics.FRICTION + dirs * accel
            new = q + (was + v) / 2 * physics.VEL_TO_DISP    # as `physics.glide`
            pushed, slid = _slide(world, solid, q, new, v, p.r)
            q, v = np.where(stuck[:, None], new, pushed), np.where(stuck[:, None], v, slid)
            path[:, t] = q
        return path, q, v

    n = S.N_MOVE
    q0, v0 = np.tile([p.x, p.y], (n, 1)), np.tile([p.vx, p.vy], (n, 1))
    first, q1, v1 = roll(q0, v0, _DIRS, COMMIT)
    rest, _, _ = roll(np.repeat(q1, n, 0), np.repeat(v1, n, 0), np.tile(_DIRS, (n, 1)),
                      HORIZON - COMMIT)
    paths = np.concatenate([np.repeat(first[:, None], n, 1),
                            rest.reshape(n, n, HORIZON - COMMIT, 2)], 2)
    left = np.logical_or.accumulate(exits[_tiles(world, paths)], -1)
    return paths, left
