"""Failure triage for room-eval runs (SPEC §16 M5): why did the policy get hit or fail?

    python -m eval.triage eval/results/<ts>-<run> [more results dirs of the same policy]
    python -m eval.triage eval/results/<ts> --session data/eval/<ts> --demos data/demos
    -> prints the report and writes triage.md next to the first results dir's summary.md

Every hit the bot took (tier `low`; takeover and F5 hits are the human's) is put in
one bucket, checked in this order:

- **sim-missing**: the mechanic behind it isn't in the sim at all (circular or
  special lasers, exploding shots, shockwaves). The fix is a sim feature:
  sim/ and a new PPO run.
- **sim-partial**: the sim has a rough version (bosses are bigger, usually armed
  archetypes with generic moves since v1.7, not each boss's own attacks; arcing shots
  are straight in the sim). Fix in the sim when it keeps showing up.

Modeled since: guarded enemies and axis chargers v1.3, big and L rooms v1.4, creep
(damaging, slowing, slippery) v1.5, shooters that move (armed movers) v1.6, boss
movesets (windup, slam, dash, burst, summon) v1.7, straight lasers (enemies and a boss
laser move), troll bombs and exploding flies v1.9, homing and curving shots, worm
chains and orbiters v1.10 (segmented enemies stay "partial": each boss's own parts
aren't modeled). Laser and explosion hits are told
apart by the damage event's DamageFlag, since their source is usually the enemy
that fired or dropped them.
- **demo-coverage**: the sim has it, but the human demos and corrections have few
  steps with this enemy type in the room (< LOW_DEMO_STEPS). Matters for BC and BC
  fine-tuning: collect takeover corrections in rooms with it.
- **policy**: both cover it. A training problem (more steps, reward, curriculum),
  or a sim/real mismatch in a mechanic the sim has: watch the replay.

What an enemy type *does* is measured from the eval session itself (a profile per
type.variant: moves, shoots, jumps, flies, boss, segmented), not from a table, so
new enemies are triaged without editing this file. The thresholds are heuristics.

Failed challenges (death, timeout) are listed with their hits by bucket and, for
timeouts, the enemies still alive at the end.

Aim: every player tear the bot fired in the challenge room is followed from obs to
obs (tears have no id: matched by predicted position) and counts as **on target** if
its path crosses a tangible enemy (piercing tears count once), **damaging** if that
enemy could be hurt then. Shots are broken down by the distance to the nearest enemy
at firing, whether it was moving, and whether any enemy was **lined up** in the
tear's path then (aiming at someone, as opposed to leading a target or spraying).
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from agent.damage import DAMAGE_ACID, DAMAGE_SPIKES, classify
from bridge import schema as S
from bridge.logger import read_raw
from bridge.schema import STAMP_RE
from tools.names import folder
from ui.analysis import src_name

ROOT = Path(__file__).resolve().parents[1]
ROOM_DEBUG_IDX = -3
LOW_DEMO_STEPS = 150            # 10 s of human play with the enemy in the room
MOVING_SPEED = 0.5              # world units/update at the 75th percentile: it moves
DASH_RATIO, DASH_MIN = 2.5, 4.0  # p95 speed this many times p50 and above DASH_MIN: charges
JUMP_OFF_Y = -8.0               # PositionOffset.Y below this: in the air
DAMAGE_EXPLOSION = 1 << 2       # enums.lua DamageFlag
DAMAGE_LASER = 1 << 3
# Explosions the sim has: troll and super troll bombs, and flies (v1.9) and walkers (v1.14)
# that explode when they die (schema.EXPLODING_ENEMIES).
BOMB_TROLL_VARIANTS = (3, 4)
T_BOMB, T_LASER, T_PROJECTILE, T_FIREPLACE, T_EFFECT = 4, 7, 9, 33, 1000
BUCKETS = ("sim-missing", "sim-partial", "demo-coverage", "policy")
COVER_CACHE = ".triage_cover.json"
COVER_VERSION = 1
UPDATES_PER_OBS = 2             # one obs per decision step = 2 game updates
TEAR_MATCH = 16.0               # world units between a tear's predicted and seen position
TILE = 40.0
AIM_BINS = ((0, 2, "< 2 tiles"), (2, 4, "2-4"), (4, 6, "4-6"), (6, 1e9, "6+"))


# --------------------------------------------------------------------------- profiles

@dataclass
class Profile:
    """What one enemy type.variant did across a session."""
    key: str
    name: str
    steps: int = 0
    speeds: list[float] = field(default_factory=list)
    air_steps: int = 0
    intangible_steps: int = 0
    invuln_steps: int = 0        # not vulnerable or invincible (Poky, Wall Hugger, ...)
    shot_steps: int = 0          # steps with a live projectile spawned by this type
    boss: bool = False
    segment: bool = False
    flying: bool = False

    def stats(self) -> dict:
        sp = np.array(self.speeds or [0.0])
        p50, p75, p95 = (float(np.percentile(sp, q)) for q in (50, 75, 95))
        return {"p50": p50, "p75": p75, "p95": p95,
                "moves": p75 > MOVING_SPEED,
                "dashes": p95 > DASH_MIN and p95 > DASH_RATIO * max(p50, 0.1),
                "jumps": self.air_steps >= 3 or self.intangible_steps >= 3,
                "shoots": self.shot_steps >= 3,
                "invulnerable": self.invuln_steps > 0.8 * max(self.steps, 1)}

    def behavior(self) -> str:
        st = self.stats()
        tags = [t for t, on in (("boss", self.boss), ("segmented", self.segment),
                                ("invulnerable", st["invulnerable"]),
                                ("flying", self.flying), ("moves", st["moves"]),
                                ("dashes", st["dashes"]), ("jumps", st["jumps"]),
                                ("shoots", st["shoots"])) if on]
        return ", ".join(tags) or "stationary"


def coverage(prof: Profile | None) -> tuple[str, str]:
    """(sim status: modeled | partial | missing, the mechanic) for an enemy type."""
    if prof is None:
        return "partial", "unknown enemy (never seen in an obs)"
    st = prof.stats()
    if prof.segment:     # sim v1.10 has generic worms and orbiters, not each boss's parts
        return "partial", "segmented enemy (worm, chain, orbiter)"
    if prof.boss:
        return "partial", "boss pattern (sim: generic slam/dash/burst/summon moves)"
    if st["shoots"] and st["moves"] and not st["dashes"]:
        return "modeled", "shooter that moves"     # sim v1.6 armed movers
    if st["dashes"]:
        return "modeled", "dash (sim v1.12: axis charges, aimed dashes, ambushes)"
    if st["invulnerable"]:
        # sim v1.3 guards: timed, opens when the player is near (Host), never (Death's Head)
        return "modeled", "guarded enemy"
    if st["shoots"]:
        return "modeled", "stationary shooter"
    if st["jumps"]:
        return "modeled", "hopper/jumper"
    if st["moves"]:
        return "modeled", "fly" if prof.flying else "chaser"
    return "partial", "stationary contact enemy"


def projectile_coverage(p: dict, spawner: Profile | None) -> tuple[str, str]:
    flags = int(p.get("flags", 0))
    if flags & S.PROJ_HOMING:
        return "modeled", "homing shot"                # sim v1.10
    if flags & S.PROJ_CURVED:
        return "modeled", "curved shot"                # sim v1.10: steady turns, orbits
    if flags & S.PROJ_EXPLODES:
        return "missing", "exploding shot"
    if spawner is not None:
        status, mech = coverage(spawner)
        if status != "modeled":
            return status, mech
    if abs(float(p.get("fall_accel", 0))) > 0.05:
        return "partial", "arcing shot (sim shots fly straight)"
    return "modeled", "straight shot"


# --------------------------------------------------------------------------- session walk

@dataclass
class Hit:
    challenge: str | None
    source: str                  # "type.var" of the enemy (or the hazard entity)
    name: str
    room_shape: int
    kind: str                    # hazard | npc | shot
    status: str = ""             # modeled | partial | missing (set by finalize)
    mechanic: str = ""
    shot: dict | None = None     # the projectile that hit (kind "shot")
    enemy: bool = False          # the source is an enemy type (demo coverage applies)
    bucket: str = ""
    demo_steps: int = 0

    def finalize(self, profiles: dict[str, Profile]) -> None:
        """Classify against the whole session's profiles (a type's behavior is only
        known once it has been watched for a while, not at its first hit)."""
        if self.kind == "npc":
            self.enemy = self.source in profiles
            self.status, self.mechanic = coverage(profiles.get(self.source))
        elif self.kind == "shot":
            spawner = profiles.get(self.source)
            self.enemy = spawner is not None
            self.status, self.mechanic = projectile_coverage(self.shot or {}, spawner)
        elif self.mechanic in ("laser", "explosion"):
            self.enemy = self.source in profiles     # the enemy that fired or dropped it


@dataclass
class Shot:
    dist: float                  # tiles from the tear's first position to the nearest enemy edge
    moving: bool                 # that enemy was moving
    lined_up: bool               # some enemy was in the tear's path when it was first seen
    on_target: bool = False      # the path crossed a tangible enemy
    damaging: bool = False       # ... one that could be hurt


def _seg_dist(ax: float, ay: float, bx: float, by: float, px: float, py: float) -> float:
    """Distance from point p to the segment a-b."""
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(ax + t * dx - px, ay + t * dy - py)


def _targets(npcs: list[dict]) -> list[dict]:
    return [n for n in npcs if n.get("active", True) and n.get("coll", 1) != 0]


class TearTracker:
    """Follows the player's tears across obs and scores each finished one (a Shot)."""

    def __init__(self) -> None:
        self.live: list[tuple[dict, Shot]] = []
        self.done: list[Shot] = []

    def step(self, tears: list[dict], npcs: list[dict]) -> None:
        targets = _targets(npcs)
        for t, shot in self.live:      # the path since the last obs, against this obs' enemies
            ex = t["x"] + UPDATES_PER_OBS * t.get("vx", 0.0)
            ey = t["y"] + UPDATES_PER_OBS * t.get("vy", 0.0)
            for n in targets:
                if _seg_dist(t["x"], t["y"], ex, ey, n["x"], n["y"]) <= n.get("size", 10) + \
                        t.get("size", 7):
                    shot.on_target = True
                    shot.damaging |= bool(n.get("vuln", True)) and not n.get("invinc")
        new = list(tears)
        kept: list[tuple[dict, Shot]] = []
        pairs = sorted(
            ((math.hypot(t["x"] + UPDATES_PER_OBS * t.get("vx", 0.0) - u["x"],
                         t["y"] + UPDATES_PER_OBS * t.get("vy", 0.0) - u["y"]), i, j)
             for i, (t, _) in enumerate(self.live) for j, u in enumerate(new)),
            key=lambda x: x[0])
        used_i, used_j = set(), set()
        for d, i, j in pairs:
            if d > TEAR_MATCH or i in used_i or j in used_j:
                continue
            used_i.add(i)
            used_j.add(j)
            kept.append((new[j], self.live[i][1]))
        self.done += [shot for i, (_, shot) in enumerate(self.live) if i not in used_i]
        for j, u in enumerate(new):
            if j not in used_j:
                kept.append((u, self._fired(u, targets)))
        self.live = kept

    @staticmethod
    def _fired(t: dict, targets: list[dict]) -> Shot:
        if not targets:
            return Shot(dist=float("inf"), moving=False, lined_up=False)
        near = min(targets, key=lambda n: math.hypot(n["x"] - t["x"], n["y"] - t["y"])
                   - n.get("size", 10))
        dist = max(0.0, math.hypot(near["x"] - t["x"], near["y"] - t["y"])
                   - near.get("size", 10)) / TILE
        vx, vy = t.get("vx", 0.0), t.get("vy", 0.0)
        speed = math.hypot(vx, vy)
        lined = False
        if speed > 0:
            ux, uy = vx / speed, vy / speed
            for n in targets:
                rx, ry = n["x"] - t["x"], n["y"] - t["y"]
                ahead = rx * ux + ry * uy
                side = abs(rx * uy - ry * ux)
                lined |= ahead > 0 and side <= n.get("size", 10) + t.get("size", 7)
        moving = math.hypot(near.get("vx", 0.0), near.get("vy", 0.0)) > MOVING_SPEED
        return Shot(dist=dist, moving=moving, lined_up=lined)

    def close(self) -> None:
        """Leaving the room or handing over: tears still in flight aren't scored."""
        self.live = []


@dataclass
class Attempt:
    seed: str
    variant: int | None = None
    hits: list[Hit] = field(default_factory=list)
    alive_end: list[str] = field(default_factory=list)
    shots: list[Shot] = field(default_factory=list)


def _key(t, v) -> str:
    return f"{t}.{v}"


def _nearest(items: list[dict], px: float, py: float) -> dict | None:
    return min(items, key=lambda e: math.hypot(e["x"] - px, e["y"] - py) - e.get("size", 0),
               default=None)


def walk_session(session: Path) -> tuple[list[Attempt], dict[str, Profile]]:
    """Challenge attempts (episodes that reached the debug room) and enemy profiles."""
    profiles: dict[str, Profile] = {}
    attempts: list[Attempt] = []
    cur: Attempt | None = None
    last: dict | None = None
    tracker = TearTracker()

    def end_tracking() -> None:
        if cur is not None:
            cur.shots += tracker.done
        tracker.done = []
        tracker.close()

    def prof(npc: dict) -> Profile:
        k = _key(npc.get("type"), npc.get("var"))
        if k not in profiles:
            profiles[k] = Profile(k, src_name(npc.get("type"), npc.get("var")))
        return profiles[k]

    for rec in read_raw(session):
        m = rec["msg"]
        t = m.get("t")
        if rec["dir"] == "out":
            continue
        if t == "event":
            name = m.get("name")
            if name == "game_started" and not m.get("continued"):
                end_tracking()
                cur = Attempt(str(m.get("seed", "")))
                attempts.append(cur)
            elif name == "damage" and last is not None and cur is not None:
                if m.get("tier", "low") == "low":
                    h = _hit(m, last, profiles)
                    if h:
                        cur.hits.append(h)
        elif t == "obs" and "player" in m:
            room = m.get("room", {})
            if int(room.get("idx", 0)) != ROOM_DEBUG_IDX or cur is None:
                end_tracking()
                last = m
                continue
            cur.variant = room.get("variant", cur.variant)
            if m.get("mode") != "control":
                end_tracking()
                last = m          # the human played this step (F5): not the bot's
                continue
            tracker.step(m.get("tears", []), m.get("npcs", []))
            npcs = [n for n in m.get("npcs", []) if n.get("active")]
            spawners = {p.get("spawner") for p in m.get("projectiles", [])}
            for n in npcs:
                p = prof(n)
                p.steps += 1
                p.speeds.append(math.hypot(n.get("vx", 0), n.get("vy", 0)))
                p.air_steps += float(n.get("off_y", 0)) < JUMP_OFF_Y
                p.intangible_steps += n.get("coll", 1) == 0
                p.invuln_steps += (not n.get("vuln", True)) or bool(n.get("invinc"))
                p.shot_steps += n.get("type") in spawners
                p.boss |= bool(n.get("boss"))
                p.segment |= bool(n.get("segment"))
                p.flying |= bool(n.get("flying"))
            cur.alive_end = sorted({prof(n).name for n in npcs})
            last = m
    end_tracking()
    for a in attempts:
        for h in a.hits:
            h.finalize(profiles)
    return [a for a in attempts if a.variant is not None], profiles


def _hit(ev: dict, last: dict, profiles: dict[str, Profile]) -> Hit | None:
    """A bot hit from a damage event and the obs before it (classified later)."""
    rt = last.get("room", {}).get("type", 1)
    if classify(int(ev.get("flags", 0)), rt, ev.get("source_type")) != "hit":
        return None
    st, sv = ev.get("source_type"), ev.get("source_variant")
    flags = int(ev.get("flags", 0))
    pl = last["player"]
    h = Hit(None, _key(st, sv), src_name(st, sv),
            int(last.get("room", {}).get("shape", 1)), "hazard")
    if flags & DAMAGE_ACID:
        h.status, h.mechanic = "modeled", "creep"      # sim v1.5 (damaging creep)
    elif flags & DAMAGE_EXPLOSION or st == T_BOMB:
        sim_has = (st, sv) in S.EXPLODING_ENEMIES or (st == T_BOMB and sv in BOMB_TROLL_VARIANTS)
        h.status, h.mechanic = (("modeled", "explosion") if sim_has
                                else ("missing", "explosion (other)"))
    elif flags & DAMAGE_LASER or st == T_LASER:
        circle = any(z.get("circle") for z in last.get("lasers", []))
        h.status, h.mechanic = (("partial", "laser (circular)") if circle
                                else ("modeled", "laser"))
    elif st == T_EFFECT:
        h.status, h.mechanic = "missing", "hazard effect (shockwave, ...)"
    elif st in (None, 0):
        h.status, h.mechanic = (("modeled", "spikes") if flags & DAMAGE_SPIKES
                                else ("partial", "grid hazard"))
    elif st == T_FIREPLACE:
        h.status, h.mechanic = "modeled", "fireplace"
    elif st == T_PROJECTILE:
        p = _nearest(last.get("projectiles", []), pl["x"], pl["y"])
        if p is None:
            h.status, h.mechanic = "partial", "shot not in the last obs"
        else:
            h.kind, h.shot = "shot", p
            n = _nearest([n for n in last.get("npcs", []) if n.get("type") == p.get("spawner")],
                         pl["x"], pl["y"])
            if n is not None:
                h.source = _key(n.get("type"), n.get("var"))
                h.name = src_name(n.get("type"), n.get("var"))
            else:
                h.source, h.name = f"{p.get('spawner')}.?", src_name(p.get("spawner"), "?")
    else:
        h.kind = "npc"
    return h


# --------------------------------------------------------------------------- demo coverage

def session_cover(session: Path) -> Counter:
    """Human-labelled steps (record mode, takeover overrides) per enemy type.variant
    and per bare type ("type.*"), cached in the session folder."""
    raw = session / "raw.jsonl.gz"
    stamp = [raw.stat().st_size, raw.stat().st_mtime, COVER_VERSION]
    cache = session / COVER_CACHE
    if cache.exists():
        try:
            c = json.loads(cache.read_text(encoding="utf-8"))
            if c.get("stamp") == stamp:
                return Counter(c["counts"])
        except (ValueError, KeyError):
            pass
    counts: Counter = Counter()
    pending: dict | None = None

    def add(m: dict) -> None:
        keys = {_key(n.get("type"), n.get("var")) for n in m.get("npcs", []) if n.get("active")}
        for k in keys:
            counts[k] += 1
        for t in {k.split(".")[0] for k in keys}:
            counts[f"{t}.*"] += 1

    try:
        for rec in read_raw(session):
            m = rec["msg"]
            if rec["dir"] == "out":
                if m.get("t") == "act" and pending is not None and m.get("takeover"):
                    add(pending)
                pending = None
            elif m.get("t") == "obs" and "player" in m:
                pending = None
                if m.get("mode") == "control":
                    pending = m
                else:
                    add(m)
    except (OSError, EOFError, gzip.BadGzipFile):
        return counts
    try:
        cache.write_text(json.dumps({"stamp": stamp, "counts": counts}), encoding="utf-8")
    except OSError:
        pass
    return counts


def demo_cover(roots: list[Path]) -> tuple[Counter, int]:
    total: Counter = Counter()
    n = 0
    for root in roots:
        if not root.exists():
            continue
        dirs = [root] if (root / "raw.jsonl.gz").exists() else sorted(
            d for d in root.iterdir()
            if (d / "raw.jsonl.gz").exists() and "_archive" not in d.parts)
        for d in dirs:
            total += session_cover(d)
            n += 1
    return total, n


def bucket(h: Hit, cover: Counter) -> str:
    if h.status == "missing":
        return "sim-missing"
    if h.status == "partial":
        return "sim-partial"
    if h.enemy:
        h.demo_steps = int(cover.get(h.source, 0))
        if h.demo_steps < LOW_DEMO_STEPS:
            return "demo-coverage"
    return "policy"


# --------------------------------------------------------------------------- results


def list_sessions(sessions_root: Path) -> list[tuple[datetime, str | None, Path]]:
    """(start, port tag, folder) of everything named like a session, latest first."""
    if not sessions_root.exists():
        return []
    out = [(datetime.strptime(m["ts"], "%Y%m%d-%H%M%S"), m["port"], d)
           for d in sessions_root.iterdir() if (m := STAMP_RE.match(d.name))]
    return sorted(out, key=lambda s: s[0], reverse=True)     # stable: ties stay in folder order


def find_session(results_dir: Path, sessions_root: Path = ROOT / "data" / "eval",
                 slack_s: int = 5, listed: list | None = None) -> Path | None:
    """The eval session a results dir came from: the latest session that started no later
    than the results dir (+ a few seconds), from the same game (port): several can play at
    once. --repeat runs share the first run's session.
    Looking up many: pass `listed=list_sessions(sessions_root)`, so the folder is read once."""
    m = STAMP_RE.match(results_dir.name)
    if not m:
        return None
    t = datetime.strptime(m["ts"], "%Y%m%d-%H%M%S") + timedelta(seconds=slack_s)
    for start, port, d in list_sessions(sessions_root) if listed is None else listed:
        if port == m["port"] and start <= t and (d / "raw.jsonl.gz").exists():
            return d
    return None


def read_results(d: Path) -> list[dict]:
    path = d / "results.jsonl"
    if not path.exists():
        raise SystemExit(f"no results.jsonl in {d}")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def _variant(goto: str) -> int | None:
    try:
        return int(str(goto).rsplit(".", 1)[-1])
    except ValueError:
        return None


def label_attempts(attempts: list[Attempt], results: list[dict]) -> dict[int, dict]:
    """Attempt index -> its results row, matched in order on (run seed, room variant)."""
    queues: dict[tuple, list[dict]] = defaultdict(list)
    for r in results:
        queues[(str(r.get("run_seed", "")).upper(), _variant(r.get("goto", "")))].append(r)
    out = {}
    for i, a in enumerate(attempts):
        q = queues.get((a.seed.upper(), a.variant))
        if q:
            out[i] = q.pop(0)
    return out


# --------------------------------------------------------------------------- report

def triage(results_dirs: list[Path], sessions: list[Path], demo_roots: list[Path]) -> dict:
    results = [r for d in results_dirs for r in read_results(d)]
    cover, n_demo = demo_cover(demo_roots)
    hits: list[Hit] = []
    shots: dict[str, list[Shot]] = defaultdict(list)     # challenge -> its shots
    failures: list[dict] = []
    profiles: dict[str, Profile] = {}
    for s in sessions:
        attempts, profs = walk_session(s)
        for k, p in profs.items():
            if k not in profiles or p.steps > profiles[k].steps:
                profiles[k] = p
        rows = label_attempts(attempts, results)
        for i, a in enumerate(attempts):
            r = rows.get(i)
            if r is None:
                continue
            shots[r["challenge"]] += a.shots
            for h in a.hits:
                h.challenge = r["challenge"]
                h.bucket = bucket(h, cover)
                hits.append(h)
            if r["outcome"] in ("death", "timeout"):
                failures.append({"challenge": r["challenge"], "outcome": r["outcome"],
                                 "boss": r.get("boss"), "goto": r.get("goto"),
                                 "hits": Counter(h.bucket for h in a.hits),
                                 "sources": Counter(h.name for h in a.hits),
                                 "alive_end": a.alive_end if r["outcome"] == "timeout" else []})
    fighters = sorted({r.get("low_level", "?") for r in results})
    return {"results_dirs": [str(d) for d in results_dirs], "sessions": [str(s) for s in sessions],
            "fighters": fighters, "challenges": len(results), "hits": hits, "shots": shots,
            "failures": failures, "profiles": profiles, "demo_sessions": n_demo,
            "cover": cover, "results_hits": sum(int(r.get("hits", {}).get("low", 0))
                                                for r in results)}


def _pct(k: int, n: int) -> str:
    return f"{k / n:.0%}" if n else "-"


def aim_stats(shots: list[Shot]) -> dict:
    n = len(shots)
    return {"n": n, "on": sum(s.on_target for s in shots), "dmg": sum(s.damaging for s in shots),
            "lined": sum(s.lined_up for s in shots)}


def aim_markdown(by_challenge: dict[str, list[Shot]], worst: int = 6,
                 min_shots: int = 20) -> list[str]:
    shots = [s for ss in by_challenge.values() for s in ss]
    if not shots:
        return []
    a = aim_stats(shots)
    lines = ["", "## Aim (player tears)", "",
             f"- {a['n']} tears scored: **{_pct(a['on'], a['n'])} on target** "
             f"({_pct(a['dmg'], a['n'])} on an enemy that could be hurt); "
             f"{_pct(a['lined'], a['n'])} had an enemy lined up when fired", "",
             "| nearest enemy at firing | tears | on target | lined up | on target when lined up |",
             "|---|---|---|---|---|"]
    rows = [(label, [s for s in shots if lo <= s.dist < hi]) for lo, hi, label in AIM_BINS]
    rows += [("moving", [s for s in shots if s.moving and s.dist < 1e9]),
             ("still", [s for s in shots if not s.moving and s.dist < 1e9])]
    for label, ss in rows:
        st = aim_stats(ss)
        lined = [s for s in ss if s.lined_up]
        lines.append(f"| {label} | {st['n']} | {_pct(st['on'], st['n'])} | "
                     f"{_pct(st['lined'], st['n'])} | "
                     f"{_pct(sum(s.on_target for s in lined), len(lined))} |")
    ranked = sorted(((c, aim_stats(ss)) for c, ss in by_challenge.items()
                     if len(ss) >= min_shots), key=lambda kv: kv[1]["on"] / kv[1]["n"])
    if ranked:
        lines += ["", f"Least accurate challenges (at least {min_shots} tears): "
                  + ", ".join(f"{c} {_pct(st['on'], st['n'])} of {st['n']}"
                              for c, st in ranked[:worst])]
    return lines


def report_markdown(t: dict) -> str:
    hits: list[Hit] = t["hits"]
    n = max(len(hits), 1)
    lines = ["# Failure triage", "",
             f"- fighter: {', '.join(t['fighters'])}; {t['challenges']} challenges from "
             + ", ".join(f"`{Path(d).name}`" for d in t["results_dirs"]),
             "- sessions: " + ", ".join(f"`{Path(s).name}`" for s in t["sessions"]),
             f"- bot hits attributed: {len(hits)} "
             f"(the results count {t['results_hits']} low-level hits)",
             f"- demo coverage from {t['demo_sessions']} human/takeover sessions; "
             f"low = under {LOW_DEMO_STEPS} steps with the enemy in the room", "",
             "| bucket | hits | share | what to do |", "|---|---|---|---|"]
    todo = {"sim-missing": "add the mechanic to the sim, retrain PPO",
            "sim-partial": "refine the sim if it keeps showing up",
            "demo-coverage": "collect takeover corrections in rooms with these enemies",
            "policy": "covered both ways: train more / reward / watch the replay"}
    by_bucket = Counter(h.bucket for h in hits)
    for b in BUCKETS:
        lines.append(f"| {b} | {by_bucket[b]} | {by_bucket[b] / n:.0%} | {todo[b]} |")

    mech: dict[str, list[Hit]] = defaultdict(list)
    for h in hits:
        if h.bucket.startswith("sim"):
            mech[f"{h.bucket}: {h.mechanic}"].append(h)
    if mech:
        lines += ["", "## Sim gaps by hits", "", "| mechanic | hits | challenges | sources |",
                  "|---|---|---|---|"]
        for k, hs in sorted(mech.items(), key=lambda kv: -len(kv[1])):
            lines.append(f"| {k} | {len(hs)} | {len({h.challenge for h in hs})} | "
                         + ", ".join(f"{s} x{c}" for s, c in Counter(h.name for h in hs)
                                     .most_common(4)) + " |")

    src: dict[str, list[Hit]] = defaultdict(list)
    for h in hits:
        src[h.source].append(h)
    lines += ["", "## Hits by source", "",
              "| source | hits | behavior (measured) | sim | demo steps | bucket |",
              "|---|---|---|---|---|---|"]
    for k, hs in sorted(src.items(), key=lambda kv: -len(kv[1])):
        p = t["profiles"].get(k)
        h0 = hs[0]
        demo = max(h.demo_steps for h in hs)
        buckets = ", ".join(f"{b} x{c}" for b, c in Counter(h.bucket for h in hs).most_common())
        lines.append(f"| {h0.name} | {len(hs)} | {p.behavior() if p else '-'} | "
                     f"{h0.status}: {h0.mechanic} | {demo if demo else '-'} | {buckets} |")
    odd_rooms = Counter(h.room_shape for h in hits if h.room_shape != 1)
    if odd_rooms:
        lines += ["", "Hits in rooms other than 1x1 (the sim lays out all shapes since v1.4): "
                      + ", ".join(f"shape {s} x{c}" for s, c in odd_rooms.most_common())]

    lines += aim_markdown(t.get("shots") or {})

    if t["failures"]:
        lines += ["", "## Failed challenges", "",
                  "| challenge | outcome | room | hits by bucket | top sources "
                  "| alive at the end |",
                  "|---|---|---|---|---|---|"]
        for f in t["failures"]:
            boss = " (boss)" if f["boss"] else ""
            lines.append(
                f"| {f['challenge']} | {f['outcome']} | `{f['goto']}`{boss} | "
                + (", ".join(f"{b} {c}" for b, c in f["hits"].most_common()) or "-") + " | "
                + (", ".join(f"{s} x{c}" for s, c in f["sources"].most_common(3)) or "-") + " | "
                + (", ".join(f["alive_end"]) or "-") + " |")
    lines += ["", "Buckets are heuristics from the logs (eval/triage.py); confirm a sim gap "
                  "in the replay before building it."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Why did the policy get hit? Sim gap vs demo "
                                             "coverage vs policy, per hit and per failure")
    ap.add_argument("results", nargs="+", type=folder, help="eval/results/<ts> dirs")
    ap.add_argument("--session", type=folder, action="append", default=None,
                    help="the data/eval session(s); default: found from the results' timestamps")
    ap.add_argument("--demos", type=Path, nargs="*",
                    default=[ROOT / "data" / "demos", ROOT / "data" / "takeover"],
                    help="human sessions for demo coverage (default data/demos data/takeover)")
    ap.add_argument("--out", type=Path, default=None, help="default: <first results dir>/triage.md")
    args = ap.parse_args(argv)
    sessions = args.session
    if not sessions:
        found = {find_session(d) for d in args.results}
        if None in found:
            raise SystemExit("couldn't find the session for a results dir: pass --session")
        sessions = sorted(found)
    t = triage(args.results, sessions, args.demos)
    text = report_markdown(t)
    out = args.out or args.results[0] / "triage.md"
    out.write_text(text, encoding="utf-8")
    print(text)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
