"""Audit bot sessions from their raw logs: what happened, what hurt, where it stalled.

    python .claude/skills/isaac-agent-debugging/scripts/audit_run.py data/eval/<ts> [more sessions]

Run from the repo root. Works on any session dir with raw.jsonl.gz (data/agent,
data/eval, data/demos). Reports per session:
  - mod version, episodes (seed, how each ended, highest stage)
  - every hit: episode, room type, what the agent was doing (from the act's
    `dbg` field; "?" for sessions recorded before dbg existed), damage class,
    source entity name, hearts before, and whether the player was pinned
  - pinned stretches: >= PIN_STEPS steps holding a move without moving, with
    the blocker (grid tile or nearest enemy)
  - the longest rooms (steps spent) and lockstep timeouts

Entity names come from the game's resources/scripts/enums.lua if it's found.
"""

from __future__ import annotations

import math
import re
import sys
from collections import Counter, deque
from pathlib import Path

sys.path.insert(0, ".")

from agent.damage import classify  # noqa: E402
from agent.world import World  # noqa: E402
from bridge import schema as S  # noqa: E402
from bridge.logger import read_raw  # noqa: E402

ENUMS = Path(r"C:\Program Files (x86)\Steam\steamapps\common\The Binding of Isaac Rebirth"
             r"\resources\scripts\enums.lua")
PIN_STEPS = 10
ROOM_NAMES = {1: "normal", 2: "shop", 4: "treasure", 5: "boss", 6: "miniboss", 7: "secret",
              10: "curse", 13: "sacrifice", 14: "devil", 15: "angel"}


def entity_names() -> dict[int, str]:
    if not ENUMS.exists():
        return {}
    text = ENUMS.read_text(encoding="utf-8", errors="replace")
    block = re.search(r"^EntityType = \{(.*?)^\}", text, re.S | re.M)
    if not block:
        return {}
    out = {}
    for name, val in re.findall(r"ENTITY_(\w+)\s*=\s*(\d+)", block.group(1)):
        out.setdefault(int(val), name.lower())
    return out


NAMES = entity_names()


def src_name(t, v) -> str:
    if t in (None, 0):
        return f"grid/{v}"
    return f"{NAMES.get(t, t)}/{v}"


def audit(path: str) -> list[dict]:
    w = World()
    last = None
    ep = 0
    episodes: list[dict] = []
    hits: list[dict] = []
    pins: list[tuple] = []
    room_steps: Counter = Counter()
    timeouts = 0
    mod = "?"
    dbg = None
    hist: deque = deque(maxlen=12)
    run, run_start = 0, None
    prev_pos = None

    for rec in read_raw(path):
        m = rec.get("msg", rec)
        t = m.get("t")
        out = rec.get("dir") == "out"
        if t == "hello" and not out:
            mod = m.get("mod_version", mod)
        elif t == "event" and not out:
            name = m.get("name")
            if name == "game_started" and not m.get("continued"):
                ep += 1
                episodes.append({"ep": ep, "seed": m.get("seed"), "end": "running", "stage": 0})
            elif name == "game_end" and episodes:
                episodes[-1]["end"] = "death" if m.get("gameover", True) else "ended"
            elif name == "new_level" and episodes:
                episodes[-1]["stage"] = max(episodes[-1]["stage"], int(m.get("stage", 0)))
            elif name == "damage" and last is not None:
                p = last["player"]
                pts = [h[0] for h in hist]
                pinned = (len(hist) >= 8 and sum(1 for h in hist if h[1]) >= 8
                          and max(math.dist(pts[0], q) for q in pts) < 12)
                rt = last["room"].get("type", 1)
                hits.append({
                    "ep": ep, "room": ROOM_NAMES.get(rt, rt),
                    "mode": (dbg or {}).get("mode", "?"), "tier": m.get("tier"),
                    "class": classify(int(m.get("flags", 0)), rt, m.get("source_type")),
                    "src": src_name(m.get("source_type"), m.get("source_variant")),
                    "amount": m.get("amount"), "hearts": p.get("hearts"), "pinned": pinned,
                })
        elif t == "obs" and not out:
            last = m
            w.update(m)
            timeouts += bool(m.get("timeout"))
            if episodes:
                episodes[-1]["stage"] = max(episodes[-1]["stage"], int(m["room"].get("stage", 0)))
            room_steps[(ep, m["room"].get("list_idx"), ROOM_NAMES.get(m["room"].get("type"),
                                                                     m["room"].get("type")))] += 1
        elif t == "act" and out and last is not None and m.get("frame") == last.get("frame"):
            dbg = m.get("dbg")
            pos = (last["player"]["x"], last["player"]["y"])
            hist.append((pos, m["move"]))
            if m["move"] and prev_pos is not None and math.dist(pos, prev_pos) < 1.5:
                if run == 0:
                    run_start = (ep, last["frame"], pos, m["move"])
                run += 1
            else:
                if run >= PIN_STEPS and w.grid is not None:
                    _, frame, ppos, mv = run_start
                    dx, dy = S.MOVE_VEC[mv]
                    tile = w.grid.tile_of(ppos[0] + dx * 14, ppos[1] + dy * 14)
                    if not w.grid.walkable(*tile):
                        why = f"grid type {int(w.grid.types[tile[1], tile[0]])}"
                    else:
                        near = min((math.dist(ppos, (n["x"], n["y"])) - n["size"]
                                    for n in last.get("npcs", [])), default=None)
                        why = f"enemy {near:.0f} away" if near is not None else "nothing visible"
                    pins.append((run_start[0], frame, run, S.MOVE[mv], why))
                run = 0
            prev_pos = pos

    print(f"\n=== {path}  (mod {mod}, timeouts {timeouts})")
    for e in episodes:
        print(f"  ep {e['ep']}: seed {e['seed']}  end {e['end']}  max stage {e['stage']}")
    print(f"  hits ({len(hits)}):")
    for h in hits:
        print(f"    ep {h['ep']} {h['room']:<9} mode {h['mode']:<8} {h['class']:<11} "
              f"{h['src']:<22} -{h['amount']} hearts {h['hearts']}"
              + ("  PINNED" if h["pinned"] else ""))
    print(f"  pinned stretches (>= {PIN_STEPS} steps): {len(pins)}")
    for ep_, frame, n, mv, why in pins[:12]:
        print(f"    ep {ep_} frame {frame}: {n} steps holding {mv}, blocked by {why}")
    print("  longest rooms (ep, list_idx, type): steps")
    for k, v in room_steps.most_common(5):
        print(f"    {k}: {v}")
    return hits


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    allh = []
    for p in sys.argv[1:]:
        allh += audit(p)
    if len(sys.argv) > 2:
        real = [h for h in allh if h["class"] == "hit"]
        by_mode = dict(Counter(h["mode"] for h in real))
        print(f"\nALL: {len(real)} unintentional hits; by mode {by_mode}; "
              f"pinned {sum(h['pinned'] for h in real)}")
        print("  top sources:", Counter(h["src"] for h in real).most_common(8))


if __name__ == "__main__":
    main()
