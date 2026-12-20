"""Session analysis from the raw log and chunks, cached per session.

One pass over `raw.jsonl.gz` gives:
- summary: mod version, steps, duration, episodes, rooms, hits, deaths, who
  played (human / scripted / a policy run), mean game fps
- timeline: hits, room changes, level changes, deaths and mode switches by step
  index (the same index the replay uses: the count of `obs` before the event)
- hits with what the agent was doing (the act's `dbg.mode`), the damage class
  and the source entity's name
- room visits with steps and hits; game speed per minute (tools.perf)
- the action distribution while an active enemy is in the room, per player
  (human, scripted, or the policy run's name), from the chunks' actions

Steps where an eval harness drives the game (restart, seed, stage, goto, the gap
between challenges, idling after the suite) are "setup": nobody plays them, so
they are left out of `players` (counted in `setup_steps`) and of the actions.

The result is cached in `<session>/.ui_analysis.json`, keyed on the raw log's
size and mtime, so each session is read once.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

import numpy as np

from agent.damage import classify
from bridge import schema as S
from bridge.logger import load_session, read_raw
from tools.perf import table as perf_table

VERSION = 2
CACHE = ".ui_analysis.json"
ENUMS = Path(r"C:\Program Files (x86)\Steam\steamapps\common\The Binding of Isaac Rebirth"
             r"\resources\scripts\enums.lua")
ROOM_NAMES = {1: "normal", 2: "shop", 4: "treasure", 5: "boss", 6: "miniboss", 7: "secret",
              10: "curse", 13: "sacrifice", 14: "devil", 15: "angel"}


@lru_cache(maxsize=1)
def entity_names() -> dict[int, str]:
    if not ENUMS.exists():
        return {}
    text = ENUMS.read_text(encoding="utf-8", errors="replace")
    block = re.search(r"^EntityType = \{(.*?)^\}", text, re.S | re.M)
    if not block:
        return {}
    out: dict[int, str] = {}
    for name, val in re.findall(r"ENTITY_(\w+)\s*=\s*(\d+)", block.group(1)):
        out.setdefault(int(val), name.lower())
    return out


def src_name(t, v) -> str:
    if t in (None, 0):
        return f"grid/{v}"
    return f"{entity_names().get(t, t)}/{v}"


def _key(session: Path) -> list:
    raw = session / "raw.jsonl.gz"
    chunks = sorted(session.glob("chunk_*.npz"))
    st = raw.stat() if raw.exists() else None
    return [VERSION, st.st_size if st else 0, st.st_mtime if st else 0, len(chunks)]


def cached(session: Path) -> dict | None:
    f = session / CACHE
    if not f.exists():
        return None
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return d if d.get("key") == _key(session) else None


def cached_summary(session: Path) -> dict | None:
    d = cached(session)
    return d["summary"] if d else None


def analyze(session: Path, use_cache: bool = True) -> dict:
    if use_cache:
        d = cached(session)
        if d:
            return d
    d = _analyze(session)
    d["key"] = _key(session)
    try:
        (session / CACHE).write_text(json.dumps(d, separators=(",", ":")), encoding="utf-8")
    except OSError:
        pass
    return d


SETUP = "setup"


def _player(control: bool, dbg: dict | None) -> str:
    if not control:
        return "human"
    dbg = dbg or {}
    if "room_eval" in dbg or "eval" in dbg:     # an eval controller between runs
        return SETUP
    return dbg.get("low") or "scripted"


def _analyze(session: Path) -> dict:
    mod = "?"
    step = 0                        # obs seen so far = step index of the next obs
    last_obs: dict | None = None
    dbg: dict | None = None
    episodes: list[dict] = []
    timeline: list[dict] = []
    hits: list[dict] = []
    visits: list[dict] = []
    perf_rows: list[dict] = []
    combat: list[bool] = []         # per step: an active enemy in the room
    players: list[str] = []         # per step: who acted (filled from the act)
    modes_seen: Counter = Counter()
    walls: list[float] = []
    took = False                    # the last act was a takeover (human) step

    def visit_for(room: dict) -> dict:
        key = (len(episodes), room.get("list_idx", room.get("idx")))
        if not visits or visits[-1]["_k"] != key:
            visits.append({"_k": key, "ep": len(episodes), "room": room.get("idx"),
                           "type": ROOM_NAMES.get(room.get("type"), room.get("type")),
                           "start": step, "steps": 0, "hits": 0})
        return visits[-1]

    for rec in read_raw(session):
        m = rec.get("msg", rec)
        t = m.get("t")
        out = rec.get("dir") == "out"
        if t == "hello" and not out:
            mod = m.get("mod_version", mod)
        elif t == "obs" and not out:
            last_obs = m
            room = m.get("room", {})
            v = visit_for(room)
            v["steps"] += 1
            combat.append(any(n.get("active") for n in m.get("npcs", [])))
            players.append("human" if m.get("mode") == "record" else "scripted")
            walls.append(rec.get("wall", 0.0))
            perf_rows.append({"wall": rec.get("wall", 0.0), "frame": int(m.get("frame", 0)),
                              "render_max_ms": m.get("render_max_ms"),
                              "slow": m.get("slow_frames"), "lua_ms": m.get("lua_ms"),
                              "mode": m.get("mode")})
            if episodes:
                episodes[-1]["stage"] = max(episodes[-1]["stage"], int(room.get("stage", 0)))
            step += 1
        elif t == "act" and out:
            if "dbg" in m:
                dbg = m.get("dbg")
            if dbg and dbg.get("mode"):
                modes_seen[dbg["mode"]] += 1
            if last_obs is not None and m.get("frame") == last_obs.get("frame"):
                took = bool(m.get("takeover"))      # the human overrode the agent
                if players:
                    players[-1] = _player(last_obs.get("mode") != "record" and not took, dbg)
        elif t == "event" and not out:
            name = m.get("name")
            i = max(step - 1, 0)
            if name == "game_started" and not m.get("continued"):
                episodes.append({"ep": len(episodes) + 1, "seed": m.get("seed"),
                                 "end": "running", "stage": 0, "start": step})
                timeline.append({"i": step, "kind": "start", "text": f"run {m.get('seed')}"})
            elif name == "game_end":
                if episodes:
                    episodes[-1]["end"] = "death" if m.get("gameover", True) else "ended"
                timeline.append({"i": i, "kind": "death" if m.get("gameover", True) else "end",
                                 "text": "death" if m.get("gameover", True) else "run ended"})
            elif name == "new_room":
                rt = ROOM_NAMES.get(m.get("room_type"), m.get("room_type"))
                timeline.append({"i": step, "kind": "room", "text": f"room {m.get('idx')} ({rt})"})
            elif name == "new_level":
                timeline.append({"i": step, "kind": "level", "text": f"stage {m.get('stage')}"})
            elif name == "mode":
                timeline.append({"i": step, "kind": "mode", "text": f"mode {m.get('mode')}"})
            elif name == "damage" and last_obs is not None:
                rt = last_obs.get("room", {}).get("type", 1)
                cls = classify(int(m.get("flags", 0)), rt, m.get("source_type"))
                control = last_obs.get("mode") != "record" and not took
                h = {"i": i, "ep": len(episodes),
                     "room": ROOM_NAMES.get(rt, rt),
                     "mode": (dbg or {}).get("mode", "?") if control else "human",
                     "player": _player(control, dbg),
                     "tier": m.get("tier"), "class": cls,
                     "src": src_name(m.get("source_type"), m.get("source_variant")),
                     "amount": m.get("amount"),
                     "hearts": last_obs.get("player", {}).get("hearts")}
                hits.append(h)
                if visits:
                    visits[-1]["hits"] += 1
                timeline.append({"i": i, "kind": "hit",
                                 "text": f"hit by {h['src']} ({h['mode']}, {cls})"})

    for v in visits:
        del v["_k"]
    perf = perf_table(perf_rows) if perf_rows else []
    fps = [r["fps"] for r in perf if r["fps"]]
    real_hits = [h for h in hits if h["class"] == "hit"]
    pl = Counter(players)
    setup_steps = pl.pop(SETUP, 0)
    summary = {
        "mod": mod, "steps": step,
        "minutes": round((walls[-1] - walls[0]) / 60, 1) if len(walls) > 1 else 0,
        "episodes": len(episodes),
        "deaths": sum(e["end"] == "death" for e in episodes),
        "max_stage": max((e["stage"] for e in episodes), default=0),
        "rooms": len(visits), "hits": len(real_hits),
        "hits_per_room": round(len(real_hits) / max(len(visits), 1), 2),
        "players": dict(pl.most_common()),
        "setup_steps": setup_steps,
        "fps": round(sum(fps) / len(fps), 1) if fps else None,
        "fps_min": round(min(fps), 1) if fps else None,
    }
    return {
        "summary": summary, "episodes": episodes, "timeline": timeline, "hits": hits,
        "hits_by": {
            "mode": dict(Counter(h["mode"] for h in real_hits).most_common()),
            "source": dict(Counter(h["src"] for h in real_hits).most_common(12)),
            "room": dict(Counter(h["room"] for h in real_hits).most_common()),
            "player": dict(Counter(h["player"] for h in real_hits).most_common()),
        },
        "modes": dict(modes_seen.most_common()),
        "visits": sorted(visits, key=lambda v: -v["steps"])[:15],
        "perf": perf,
        "actions": _actions(session, combat, players),
    }


def _actions(session: Path, combat: list[bool], players: list[str]) -> dict:
    """Move/shoot counts per player on steps with an active enemy in the room."""
    try:
        data = load_session(session)
    except (FileNotFoundError, OSError, ValueError):
        return {}
    n = min(len(combat), len(data["act/move"]))
    if n == 0:
        return {}
    move, shoot = data["act/move"][:n], data["act/shoot"][:n]
    mask = np.array(combat[:n])
    pl = np.array(players[:n])
    out = {}
    for who in sorted(set(pl[mask].tolist()) - {SETUP}):
        sel = mask & (pl == who)
        out[who] = {"n": int(sel.sum()),
                    "move": np.bincount(move[sel], minlength=len(S.MOVE)).tolist(),
                    "shoot": np.bincount(shoot[sel], minlength=len(S.SHOOT)).tolist()}
    return out


# ---------------------------------------------------------------- across runs

def action_distribution(analyses: list[dict]) -> dict:
    """Pool per-player action counts over many sessions."""
    pool: dict[str, dict] = {}
    for a in analyses:
        for who, d in (a.get("actions") or {}).items():
            p = pool.setdefault(who, {"n": 0, "sessions": 0, "move": [0] * len(S.MOVE),
                                      "shoot": [0] * len(S.SHOOT)})
            p["n"] += d["n"]
            p["sessions"] += 1
            p["move"] = [x + y for x, y in zip(p["move"], d["move"], strict=True)]
            p["shoot"] = [x + y for x, y in zip(p["shoot"], d["shoot"], strict=True)]
    return {"move_labels": list(S.MOVE), "shoot_labels": list(S.SHOOT), "players": pool}


def hits_by_mode(analyses: list[dict]) -> dict:
    pool: dict[str, Counter] = {}
    for a in analyses:
        for h in a.get("hits", []):
            if h["class"] == "hit":
                pool.setdefault(h["player"], Counter())[h["mode"]] += 1
    return {k: dict(v.most_common()) for k, v in pool.items()}


def room_matrix(evals: list[dict], results: dict[str, list[dict]]) -> dict:
    """Room-eval challenges x fighters: clears / attempts and mean hits.

    `evals` are catalog.eval_entry dicts (kind == rooms); `results` maps their path
    to the results list. Grouped by the suite title and the fighter.
    """
    suites: dict[str, dict] = {}
    for e in evals:
        if e["kind"] != "rooms":
            continue
        suite = re.sub(r"^Room eval:\s*", "", e["title"]).split(" (")[0] or "rooms"
        s = suites.setdefault(suite, {"fighters": [], "rows": {}})
        f = e["fighter"]
        if f not in s["fighters"]:
            s["fighters"].append(f)
        for r in results[e["path"]]:
            if r.get("outcome") in ("empty", "setup_failed", "retried"):
                continue
            cid = r.get("challenge") or r.get("seed")
            row = s["rows"].setdefault(cid, {"id": cid, "room": r.get("goto"),
                                             "boss": bool(r.get("boss")),
                                             "depth": r.get("depth"), "cells": {}})
            c = row["cells"].setdefault(f, {"k": 0, "n": 0, "hits": 0})
            c["n"] += 1
            c["k"] += r.get("outcome") == "success"
            c["hits"] += r.get("hits_total", 0)
    for s in suites.values():
        s["rows"] = sorted(s["rows"].values(), key=lambda r: r["id"])
    return suites
