"""What fights are made of, measured the same way in logged games and in the sim (task T7).

    python -m eval.fights data/eval/<ts>... [--json logged.json]      # real fights
    python -m eval.sim_fights runs/<run>/best.npz [--json sim.json]  # sim rollouts (WSL2)
    python -m eval.fights --compare logged.json sim.json...           # side by side

How tough enemies are, how fast they and their shots move, how much warning comes before a
shot, what turns up during the fight, and what hits him. `Recorder` takes the mod's raw
observations; the sim's states go through `sim/raw.py` first. Boss rooms are room type 5 in the
game, rooms with a boss in the sim. Speeds are world units per game update, `updates` are 1/30 s.
A tear to kill is an enemy's full HP / his damage. No JAX here.
"""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from agent.damage import classify
from agent.world import ROOM_BOSS
from bridge import schema as S
from bridge.encode import ENTITY_FIREPLACE
from tools.names import folder

ATTACK_STATES = range(7, 13)    # NpcState STOMP, ATTACK..ATTACK5: the encoder's `attacking`
HARMLESS = 1 << 31              # ProjectileFlags CANT_HIT_PLAYER
LATE = 30                       # updates into the fight: an enemy seen first after that is new
BORN = 4                        # updates old at most when first seen: it was just put there
DIED_GAP, DIED_NEAR = 20, 60.0  # a new one this soon and this near where one died is its child
SPAWN_NEAR = 80.0               # else one this near a living enemy was put out by it
FAST, DASH = 6.0, 13.0          # the sim's bosses dash at 6 to 13
SHORT_WARNING = 10              # updates; the sim's shortest telegraph
MERGE = 6                       # shots at most this many updates apart are one volley
CAUSES = ("contact", "shot", "laser", "explosion", "creep", "spikes", "other")


def _dist(a, b) -> float:
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


class Recorder:
    """Raw observations, in order, to a list of fights (`fights`)."""

    def __init__(self) -> None:
        self.fights: list[dict] = []
        self.cur: dict | None = None
        self.prev: dict | None = None

    def close(self, outcome: str = "") -> None:
        f, self.cur = self.cur, None
        if f and f["steps"] > 3:
            f["outcome"] = outcome
            f["tracks"] = [{k: v for k, v in t.items() if k != "at"}
                           | {"last": (t["at"]["x"], t["at"]["y"])} for t in f["tracks"]]
            self.fights.append(f)
        if outcome:
            self.prev = None

    def obs(self, m: dict) -> None:
        r, p, fr = m["room"], m["player"], m["frame"]
        key = (r.get("stage"), r.get("list_idx", r.get("idx")))
        npcs = [n for n in m["npcs"] if n.get("active") and n["type"] != ENTITY_FIREPLACE]
        if self.cur is not None and (self.cur["key"] != key or r.get("clear")):
            self.close()
        if r.get("clear") or not npcs:
            self.prev = m
            return
        f = self.cur
        if f is None:
            f = self.cur = {
                "key": key, "boss": r.get("type") == ROOM_BOSS, "start": fr, "steps": 0,
                "damage": max(float(p.get("damage", 3.5)), 0.1),
                "fire_delay": float(p.get("max_fire_delay", 10)),
                "n": [], "n_shots": [], "tracks": [], "hits": [], "shots": []}
        f["steps"] += 1
        f["end"] = fr
        f["n"].append(len(npcs))
        f["n_shots"].append(len(m["projectiles"]))
        self._enemies(f, npcs, p, fr)
        self._shots(f, m, fr, key)
        self.prev = m

    def _enemies(self, f: dict, npcs: list[dict], p: dict, fr: int) -> None:
        used = set()
        for n in npcs:
            kind, born = (n["type"], n["var"]), fr - n.get("age", 0)
            near = [(_dist(t["at"], n), i) for i, t in enumerate(f["tracks"])
                    if i not in used and t["seen"] < fr and t["kind"] == kind
                    and abs(t["born"] - born) <= 3]
            if near and min(near)[0] < 200:
                i = min(near)[1]
                t = f["tracks"][i]
            else:
                i = len(f["tracks"])
                t = {"kind": kind, "born": born, "first": fr, "boss": bool(n.get("boss")),
                     "segment": bool(n.get("segment")), "hp": float(n["max_hp"]),
                     "size": float(n["size"]), "start_dist": _dist(n, p),
                     "where": (n["x"], n["y"]), "age": fr - born,
                     "speed": [], "solid": [], "hurtable": False, "attack": None, "warned": None,
                     "volleys": []}
                f["tracks"].append(t)
            used.add(i)
            t["at"], t["seen"] = {"x": n["x"], "y": n["y"], "sub": n.get("sub")}, fr
            t["speed"].append(math.hypot(n["vx"], n["vy"]))
            t["solid"].append(n.get("coll", 1) != 0)
            t["hurtable"] |= bool(n.get("vuln", True)) and not n.get("invinc")
            # The attack state may end with the shot, so the last one counts too.
            before, now = t["attack"], n.get("state") in ATTACK_STATES
            t["attack"] = (before if before is not None else fr) if now else None
            t["warned"] = before if before is not None else t["attack"]

    def _shots(self, f: dict, m: dict, fr: int, key: tuple) -> None:
        old = []
        q = self.prev
        if q and (q["room"].get("stage"), q["room"].get("list_idx", q["room"].get("idx"))) == key:
            dt = max(fr - q["frame"], 1)
            old = [{"x": s["x"] + s["vx"] * dt, "y": s["y"] + s["vy"] * dt}
                   for s in q["projectiles"]]
        volleys: dict[int, int] = defaultdict(int)
        for s in m["projectiles"]:
            v = math.hypot(s["vx"], s["vy"])
            j = min(range(len(old)), key=lambda j: _dist(old[j], s), default=None)
            if j is not None and _dist(old[j], s) < max(14.0, v):
                old.pop(j)
                continue
            flags = int(s.get("flags", 0))
            if flags & HARMLESS:
                continue
            by = s.get("spawner")                    # the sim doesn't say
            near = [(_dist(t["at"], s), i) for i, t in enumerate(f["tracks"])
                    if t["seen"] == fr and by in (None, t["kind"][0])]
            i = min(near)[1] if near and min(near)[0] < 150 else None
            warning = None
            if i is not None:
                volleys[i] += 1
                w = f["tracks"][i]["warned"]
                warning = 0 if w is None else fr - w
            f["shots"].append({"speed": v, "explodes": bool(flags & S.PROJ_EXPLODES),
                               "warning": warning, "by": i})
        for i, n in volleys.items():
            v = f["tracks"][i]["volleys"]
            if v and fr - v[-1][2] <= MERGE:
                v[-1][1] += n
                v[-1][2] = fr
            else:
                v.append([fr, n, fr])

    def hit(self, cause: str, kind: tuple | None = None, sub: int | None = None) -> None:
        """He was hit since the last observation. For contact, `kind` is the culprit's type
        and variant (the nearest one is taken), or `sub` its slot in the sim."""
        f, q = self.cur, self.prev
        if f is None or q is None:
            return
        h = {"cause": cause, "at": q["frame"] - f["start"]}
        if cause == "contact":
            who = [(_dist(t["at"], q["player"]), i) for i, t in enumerate(f["tracks"])
                   if t["seen"] >= q["frame"] - 6
                   and (t["at"]["sub"] == sub if sub is not None else t["kind"] == kind)]
            if who:
                t = f["tracks"][min(who)[1]]
                h |= {"speed": max(t["speed"][-4:]), "by_boss": t["boss"],
                      "late": t["first"] - f["start"] > LATE}
        elif cause == "shot" and q["projectiles"]:
            s = min(q["projectiles"], key=lambda s: _dist(s, q["player"]))
            h["speed"] = math.hypot(s["vx"], s["vy"])
        f["hits"].append(h)


# --------------------------------------------------------------------------- logged games

def from_session(session: Path) -> list[dict]:
    from eval.run_report import _run_lines, cause_of
    from eval.triage import _hit
    rec = Recorder()
    for lines in _run_lines(session):
        for line in lines:
            if '"player"' not in line and '"damage"' not in line:
                continue
            try:
                m = json.loads(line)["msg"]
            except (json.JSONDecodeError, KeyError):
                break
            if m.get("t") == "obs" and "player" in m:
                if m.get("mode") == "control":
                    rec.obs(m)
                else:
                    rec.close()
            elif m.get("name") == "damage" and rec.cur and rec.prev:
                rt = int(rec.prev["room"].get("type", 1))
                if classify(int(m.get("flags", 0)), rt, m.get("source_type")) == "hit":
                    cause = cause_of(_hit(m, rec.prev, {}))
                    rec.hit(cause if cause in CAUSES else "other",
                            (m.get("source_type"), m.get("source_variant")))
        rec.close()
    return rec.fights


# --------------------------------------------------------------------------- measures

def _q(v) -> list[float] | None:
    v = np.asarray(list(v), float)
    return [round(float(x), 2) for x in np.percentile(v, (10, 50, 90))] if len(v) else None


def _share(v) -> float | None:
    v = list(v)
    return round(float(np.mean(v)), 4) if v else None


def _tears(f: dict, t: dict) -> int:
    return math.ceil(t["hp"] / f["damage"])


def dashes(t: dict) -> list[tuple[float, int]]:
    """(top speed, observations) of every stretch faster than FAST on the ground."""
    out: list[tuple[float, int]] = []
    top, n = 0.0, 0
    for v, solid in [*zip(t["speed"], t["solid"], strict=True), (0.0, True)]:
        if v > FAST and solid:
            top, n = max(top, v), n + 1
        elif n:
            out.append((top, n))
            top, n = 0.0, 0
    return out


def origin(f: dict, i: int) -> str | None:
    """Where the late enemy `i` of fight `f` came from: "death" (put where one had just
    died), "living" (put out beside a living one), None (not late, older, or neither)."""
    t = f["tracks"][i]
    if t["first"] - f["start"] <= LATE or t["age"] > BORN:
        return None
    others = [u for j, u in enumerate(f["tracks"]) if j != i]
    if any(0 <= t["first"] - u["seen"] <= DIED_GAP and u["first"] < t["first"] - BORN
           and u["seen"] < f["end"] and math.dist(u["last"], t["where"]) < DIED_NEAR
           for u in others):
        return "death"
    near = [math.dist(u["last"], t["where"]) for u in others
            if u["first"] < t["first"] <= u["seen"]]
    return "living" if near and min(near) < SPAWN_NEAR else None


def measure(fights: list[dict]) -> dict:
    """Lists are p10, p50, p90; the rest are means or shares (0-1). None: nothing to measure."""
    if not fights:
        return {"fights": 0}
    tracks = [(f, t) for f in fights for t in f["tracks"]]
    hits = [h for f in fights for h in f["hits"]]
    contact = [h for h in hits if h["cause"] == "contact" and "speed" in h]
    shot = [h for h in hits if h["cause"] == "shot" and "speed" in h]
    shots = [s for f in fights for s in f["shots"]]
    warned = [s["warning"] for s in shots if s["warning"] is not None]
    # Where he can be touched: an enemy in the air or underground can't hurt him.
    speed = np.array([v for _, t in tracks for v, ok in zip(t["speed"], t["solid"], strict=True)
                      if ok])
    late = [t["first"] - f["start"] > LATE for f, t in tracks]
    came = [origin(f, i) for f in fights for i in range(len(f["tracks"]))]
    # At the start of fights with a boss: the bosses, and the others beside them.
    starts = [[t["boss"] for t in f["tracks"] if t["first"] - f["start"] <= 2] for f in fights]
    beside = [len(s) - sum(s) for s in starts if any(s)]
    by_boss = {b: [s["speed"] for f in fights for s in f["shots"]
                   if s["by"] is not None and f["tracks"][s["by"]]["boss"] == b
                   and not s["explodes"]] for b in (True, False)}
    minutes = sum(f["end"] - f["start"] for f in fights) / 1800
    dash = [d for _, t in tracks if t["boss"] for d in dashes(t)]
    tough = [max((_tears(f, t) for t in f["tracks"] if t["boss"] and t["hurtable"]), default=None)
             for f in fights]
    gaps = [float(np.median(np.diff([v[0] for v in t["volleys"]]))) for _, t in tracks
            if len(t["volleys"]) > 1]
    cause = Counter(h["cause"] for h in hits)
    room = [sum(_tears(f, t) for t in f["tracks"] if t["hurtable"] and not t["segment"])
            for f in fights]
    return {
        "fights": len(fights), "hits": len(hits),
        "hits_per_fight": round(len(hits) / len(fights), 3),
        "hits_per_minute": round(len(hits) / max(minutes, 1e-9), 2),
        "seconds": _q((f["end"] - f["start"]) / 30 for f in fights),
        "over_60s": _share(f["end"] - f["start"] >= 1790 for f in fights),
        "over_120s": _share(f["end"] - f["start"] >= 3590 for f in fights),
        "damage": _q(f["damage"] for f in fights),
        "fire_delay": _q(f["fire_delay"] for f in fights),
        "tears_room": _q(room), "tears_boss": _q(t for t in tough if t is not None),
        "enemies_start": _q(f["n"][0] for f in fights),
        "bosses_start": _q(sum(s) for s in starts if any(s)),
        "beside_boss": _q(beside),
        "beside_boss_mean": round(float(np.mean(beside)), 2) if beside else None,
        "beside_boss_none": _share(n == 0 for n in beside),
        "enemies_on_screen": round(float(np.mean([n for f in fights for n in f["n"]])), 2),
        "late_enemies": _share(late),
        "fights_with_late": _share(any(t["first"] - f["start"] > LATE for t in f["tracks"])
                                   for f in fights),
        "late_from_death": _share(c == "death" for c in came),
        "late_beside_living": _share(c == "living" for c in came),
        "speed_over_6": _share(speed > FAST), "speed_over_13": _share(speed > DASH),
        "boss_dash_speed": _q(d[0] for d in dash), "boss_dash_updates": _q(2 * d[1] for d in dash),
        "boss_dashes_per_minute": round(len(dash) / max(minutes, 1e-9), 2),
        "cause": {c: round(cause[c] / max(len(hits), 1), 3) for c in CAUSES},
        "contact_over_6": _share(h["speed"] > FAST for h in contact),
        "contact_over_13": _share(h["speed"] > DASH for h in contact),
        "contact_late": _share(h["late"] for h in contact),
        "shots_per_minute": round(len(shots) / max(minutes, 1e-9), 1),
        "shots_on_screen": round(float(np.mean([n for f in fights for n in f["n_shots"]])), 2),
        "shot_speed": _q(s["speed"] for s in shots),
        "shots_over_10": _share(s["speed"] > 10.1 for s in shots),
        "boss_shot_speed": _q(by_boss[True]),
        "other_shot_speed": _q(by_boss[False]),
        "other_shots_over_10": _share(v > 10.1 for v in by_boss[False]),
        "hit_shot_speed": _q(h["speed"] for h in shot),
        "hit_shots_over_10": _share(h["speed"] > 10.1 for h in shot),
        "exploding_shots": _share(s["explodes"] for s in shots),
        "short_warning": _share(w < SHORT_WARNING for w in warned),
        "no_warning": _share(w == 0 for w in warned),
        "volley_shots": _q(v[1] for _, t in tracks for v in t["volleys"]),
        "volley_gap": _q(gaps),
    }


def summary(fights: list[dict]) -> dict:
    return {"normal": measure([f for f in fights if not f["boss"]]),
            "boss": measure([f for f in fights if f["boss"]])}


def _cell(v) -> str:
    if v is None:
        return "-"
    if isinstance(v, list):
        return " / ".join(f"{x:.3g}" for x in v)
    if isinstance(v, dict):
        return ", ".join(f"{k} {x:.0%}" for k, x in v.items() if x)
    return f"{v:g}"


def table(sides: dict[str, dict]) -> list[str]:
    out = []
    for kind in ("normal", "boss"):
        out += ["", f"**{kind.capitalize()} rooms**", "",
                "| measure | " + " | ".join(sides) + " |", "|---" * (len(sides) + 1) + "|"]
        keys = dict.fromkeys(k for s in sides.values() for k in s[kind])
        out += [f"| {k} | " + " | ".join(_cell(s[kind].get(k)) for s in sides.values()) + " |"
                for k in keys]
    return out[1:]


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="What fights are made of")
    ap.add_argument("sessions", nargs="*", type=folder, help="data/eval/<ts> folders")
    ap.add_argument("--json", type=Path, help="also write the measures to this file")
    ap.add_argument("--compare", nargs="+", type=Path, default=[], metavar="JSON",
                    help="show measures written before side by side")
    args = ap.parse_args(argv)
    if bool(args.sessions) == bool(args.compare):
        ap.error("give sessions to measure, or --compare")
    if args.compare:
        sides = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in args.compare}
    else:
        from eval.run_report import _low_priority
        _low_priority()
        sides = {"logged": summary([f for s in args.sessions for f in from_session(s)])}
    print("\n".join(table(sides)))
    if args.json:
        args.json.write_text(json.dumps(sides["logged"], indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
