"""Score the secret room guesses (agent/secrets.py) on logged runs.

    python -m tools.secret_eval data/eval/<ts> [more sessions]

Rebuilds the floor map each floor ended with, guesses from it, and checks the guesses
against the hidden doors in the log. The guesses never see those doors.
"""

from __future__ import annotations

import argparse
from collections import Counter

from agent.secrets import candidates
from agent.world import ROOM_SECRET, World, door_cell
from bridge.logger import read_raw
from tools.names import folder


def floors(session: str):
    """(World at the end of a floor, true secret room cells) per floor."""
    w, truth = World(), set()
    for rec in read_raw(session):
        m = rec["msg"]
        if rec["dir"] != "in":
            continue
        if m.get("t") == "event" and m.get("name") in ("game_started", "new_level"):
            if w.floor.rooms:
                yield w, truth
            w, truth = World(), set()
        elif m.get("t") == "obs":
            w.update(m)
            mem = w.floor.rooms.get(w.room_id)
            if mem is None or mem.origin is None or not w.grid_ok:
                continue
            for d in w.doors:
                if d.target_type == ROOM_SECRET:
                    (cx, cy), (dx, dy) = door_cell(w.grid, d), d.direction
                    truth.add((mem.origin[0] + cx + dx, mem.origin[1] + cy + dy))
    if w.floor.rooms:
        yield w, truth


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Hit rate of the secret room guesses on logs")
    p.add_argument("sessions", nargs="+", type=folder)
    args = p.parse_args(argv)
    n = seen = 0
    tries, right, rank = Counter(), Counter(), Counter()
    for session in args.sessions:
        for w, truth in floors(session):
            n += 1
            seen += bool(truth)
            cands = candidates(w.floor)
            hit = next((i for i, c in enumerate(cands) if c.cell in truth), None)
            if truth:
                rank["not a candidate" if hit is None else min(hit + 1, 5)] += 1
            for i, c in enumerate(cands[:3]):
                key = (i + 1, c.touching, len(c.walls))
                tries[key] += 1
                right[key] += c.cell in truth
    print(f"{n} floors, {seen} with a secret room next to a visited room")
    print("rank of the true cell (5 = 5th or later):", dict(sorted(rank.items(), key=str)))
    print("guess  rooms touching  walls seen  right / tries")
    for k in sorted(tries):
        print(f"{k[0]:>5} {k[1]:>15} {k[2]:>11}  {right[k]:>5} / {tries[k]}  "
              f"{right[k] / tries[k]:.0%}")


if __name__ == "__main__":
    main()
