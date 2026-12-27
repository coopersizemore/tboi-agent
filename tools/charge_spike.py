"""Measure in the game how the items that charge behave (tasks C11, T11, H18).

    python -m tools.charge_spike [--game 2] [--items 399 680 275] [--fine]

For each item it starts a new run, gives the item, stands still in the empty first room and
holds fire for different times, then lets go and notes what comes out: beams and rings of his
own, the knife, and what the charging familiars do. It also turns while charging, and lets go for
only 1, 2 or 4 decisions. About a minute per item. The report goes to data/spikes/, and the
session is logged like any other (data/agent/).

`--fine` is the second look: the charge time to 2 updates, every direction, letting go while he
walks, and how soon it is charged again. About two minutes per item.

It answers what agent/config/charge.toml marks [VERIFY]. Needs mod 0.4.3. Take the game from the
eval queue first (`python -m eval.evalq give --game <n>`).
"""

from __future__ import annotations

import argparse
import time
from dataclasses import dataclass, field
from pathlib import Path

from bridge import schema as S
from bridge.games import CHOICES, game_port
from bridge.server import Controller, serve
from tools.names import label

OUT = Path("data/spikes")
ITEMS = {399: "Maw of the Void", 680: "Montezuma's Revenge", 275: "Lil Brimstone",
         384: "Lil Gurdy", 679: "Lil Abaddon",
         118: "Brimstone", 114: "Mom's Knife", 229: "Monstro's Lung"}
E, SOUTH = S.SHOOT.index("E"), S.SHOOT.index("S")
FINE = {399: (76, 90), 680: (76, 90), 275: (30, 46), 679: (30, 46), 118: (30, 46),
        229: (46, 62)}     # updates between which the first look put the full charge
SETTLE = 90                # updates after a restart or a new item before anything counts
WALK = 10                  # updates of walking before a release
WATCH = 100                # updates without fire after each trial
GIVE_UP = 300              # updates to wait for the item to show up in `held`


@dataclass(frozen=True)
class Trial:
    what: str
    plan: tuple[tuple[int, int], ...]      # (shot, updates), then WATCH without fire
    release: int                           # the part of the plan where he lets go; len = the end
    walk: int = 0                          # he moves this way in the last WALK updates of fire


def trials() -> list[Trial]:
    out = [Trial(f"hold {n}", ((E, n),), 1) for n in (10, 20, 30, 45, 60, 75, 90, 120)]
    out.append(Trial("hold 60 east, 60 south", ((E, 60), (SOUTH, 60)), 2))
    out += [Trial(f"hold 120, off {n}, on 40", ((E, 120), (0, n), (E, 40)), 1) for n in (2, 4, 8)]
    # A short pause half way: if it loses the charge, nothing comes out at the end.
    out += [Trial(f"hold 60, off {n}, hold 60", ((E, 60), (0, n), (E, 60)), 3) for n in (2, 4)]
    return out


def fine_trials(item: int) -> list[Trial]:
    low, high = FINE[item]
    out = [Trial(f"hold {n}", ((E, n),), 1) for n in range(low, high, 2)]
    out += [Trial(f"hold 100 {d}", ((S.SHOOT.index(d), 100),), 1) for d in "NSW"]
    out += [Trial(f"hold 100 E, walking {d}", ((E, 100),), 1, S.MOVE.index(d)) for d in "NSEW"]
    # The first release sets it off. When does the next one?
    out += [Trial(f"hold 120, off 2, hold {n}", ((E, 120), (0, 2), (E, n)), 3)
            for n in (50, 70, 90, 110, 150)]
    return out


@dataclass
class Seen:
    """What one trial showed. Times are updates since its release (before it: negative)."""
    trial: Trial
    lasers: list[dict] = field(default_factory=list)
    familiars: list[tuple] = field(default_factory=list)     # (time, var, state, animation)
    knife: dict = field(default_factory=dict)
    tears: int = 0                                           # most in the air after the release
    fire_delay: float | None = None                          # as he lets go
    _live: dict = field(default_factory=dict)
    _last: dict = field(default_factory=dict)

    def note(self, msg: dict, t: int) -> None:
        now = {}
        for z in msg.get("own_lasers") or ():
            key = (z["spawner"], z["var"], bool(z["circle"]), msg["frame"] - z["age"])
            row = self._live.get(key)
            if row is None:
                p = msg["player"]
                row = {"from": {1: "player", 3: f"familiar {z['spawner_var']}"}.get(
                           z["spawner"], z["spawner"]),
                       "var": z["var"], "ring": bool(z["circle"]), "at": t, "last": t,
                       "angle": z["angle"], "size": z["size"], "radius": z["radius"], "length": 0.0,
                       "off": (round(z["x"] - p["x"]), round(z["y"] - p["y"]))}
                self.lasers.append(row)
            row["last"], row["radius"] = t, max(row["radius"], z["radius"])
            if "ex" in z:
                length = ((z["ex"] - z["x"]) ** 2 + (z["ey"] - z["y"]) ** 2) ** 0.5
                row["length"] = max(row["length"], round(length))
            now[key] = row
        self._live = now
        for i, f in enumerate(msg.get("familiars") or ()):
            state = (f["var"], f["state"], f["anim"])
            if self._last.get(i) != state:
                self._last[i] = state
                self.familiars.append((t, *state))
        for k in msg.get("knives") or ():
            self.knife["charge"] = max(self.knife.get("charge", 0), k["charge"])
            self.knife["dist"] = max(self.knife.get("dist", 0), k["dist"])
        if t <= 0:
            self.fire_delay = msg["player"].get("fire_delay")
        else:
            self.tears = max(self.tears, len(msg.get("tears") or ()))


class ChargeSpike(Controller):
    HOTKEYS: dict[str, str] = {}

    def __init__(self, items: list[int], out: Path | None, fine: bool = False) -> None:
        self.items, self.out, self.fine = list(items), out, fine
        self.seen: dict[int, list[Seen]] = {}
        self.stats: dict[int, dict] = {}
        self.missing: list[int] = []
        self.done = False
        self.at = -1                        # the item in turn
        self.commands: list[str | dict] = []
        self.phase, self.since = "next", 0
        self.dbg: dict = {}

    def take_commands(self) -> list[str | dict]:
        out, self.commands = self.commands, []
        return out

    def status(self) -> str:
        if self.done:
            return "charge spike finished: type `quit`"
        what = self.dbg.get("trial", "")
        return f"charge spike {self.at + 1}/{len(self.items)} {self.phase} {what}"

    def debug(self) -> dict:
        return self.dbg

    def on_event(self, msg: dict) -> None:
        if msg.get("name") == "game_started" and self.phase == "restart":
            self.phase, self.since = "settle", None

    def act(self, msg: dict, step: int) -> tuple[int, int]:
        frame = int(msg["frame"])
        if self.since is None:
            self.since = frame
        self.dbg = {}
        if self.done:
            return 0, 0
        item = self.items[self.at] if self.at >= 0 else None
        if self.phase == "next":
            self.at += 1
            if self.at >= len(self.items):
                self._finish()
            else:
                self.phase = "restart"
                self.commands.append("restart 0")
        elif self.phase == "settle" and frame - self.since >= SETTLE:
            self.commands.append(f"giveitem c{item}")
            self.phase, self.since = "give", frame
        elif self.phase == "give":
            held = msg.get("held") or {}
            if f"{item}:" in "," + held.get("items", "") and self._holds(held, item):
                self.phase, self.since = "wait", frame
            elif frame - self.since > GIVE_UP:
                self.missing.append(item)
                self.phase = "next"
        elif self.phase == "wait" and frame - self.since >= SETTLE:
            p = msg["player"]
            self.stats[item] = {k: p.get(k) for k in ("max_fire_delay", "damage", "range")}
            self.seen[item] = [Seen(t) for t in (fine_trials(item) if self.fine else trials())]
            self.phase, self.since, self.trial = "trials", frame, 0
        if self.phase == "trials":
            return self._trial(msg, frame, item)
        return 0, 0

    @staticmethod
    def _holds(held: dict, item: int) -> bool:
        return any(x.split(":")[0] == str(item) for x in held["items"].split(","))

    def _trial(self, msg: dict, frame: int, item: int) -> tuple[int, int]:
        seen = self.seen[item][self.trial]
        plan, t = seen.trial.plan, frame - self.since
        release = sum(n for _, n in plan[:seen.trial.release])
        seen.note(msg, t - release)
        self.dbg = {"spike": item, "trial": seen.trial.what, "t": t - release}
        move = seen.trial.walk if -WALK <= t - release < 0 else 0
        for shot, n in plan:
            if t < n:
                return move, shot
            t -= n
        if t >= WATCH:
            self.trial, self.since = self.trial + 1, frame
            if self.trial >= len(self.seen[item]):
                self.phase = "next"
        return 0, 0

    def _finish(self) -> None:
        self.done = True
        text = report(self.seen, self.stats, self.missing)
        if self.out is not None:
            self.out.parent.mkdir(parents=True, exist_ok=True)
            self.out.write_text(text, encoding="utf-8")
            print(f"\n{text}\nreport: {self.out}\ncharge spike finished: type `quit`")


def report(seen: dict[int, list[Seen]], stats: dict[int, dict], missing: list[int]) -> str:
    out = ["# Items that charge: what the game does", "",
           "Times are game updates (30 a second) since he let go; negative is before that. "
           "For the numbers marked [VERIFY] in `agent/config/charge.toml`.", ""]
    for item, rows in seen.items():
        s = stats.get(item, {})
        out += [f"## {ITEMS.get(item, item)} ({item})", "",
                f"MaxFireDelay {s.get('max_fire_delay')}, damage {s.get('damage')}, "
                f"range {s.get('range')}", "",
                "| Trial | Beams and rings | Familiar: state, animation | Knife | Tears "
                "| FireDelay |",
                "|---|---|---|---|---|---|"]
        for r in rows:
            lasers = "; ".join(
                f"{'ring' if z['ring'] else 'beam'} var {z['var']} from {z['from']} "
                f"at {z['at']} to {z['last']}, "
                + (f"radius {z['radius']}" if z["ring"] else
                   f"angle {z['angle']}, length {z['length']}, size {z['size']}")
                + f", off {z['off'][0]},{z['off'][1]}" for z in r.lasers) or "none"
            fam = "; ".join(f"{t}: {st} {anim}" for t, _, st, anim in r.familiars) or "-"
            knife = (f"charge {r.knife['charge']}, distance {r.knife['dist']}" if r.knife else "-")
            out.append(f"| {r.trial.what} | {lasers} | {fam} | {knife} | {r.tears} | "
                       f"{r.fire_delay} |")
        out.append("")
    if missing:
        out += ["Never showed up among his items: " + ", ".join(str(ITEMS.get(i, i))
                                                               for i in missing), ""]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Measure the items that charge, in the game")
    p.add_argument("--items", nargs="+", type=int, metavar="ID")
    p.add_argument("--fine", action="store_true", help="the second, closer look")
    p.add_argument("--port", type=int, default=S.DEFAULT_PORT)
    p.add_argument("--game", dest="port", type=game_port, default=argparse.SUPPRESS,
                   metavar=CHOICES, help="which open copy of the game (docs/several-games.md)")
    args = p.parse_args(argv)
    items = args.items or list(FINE if args.fine else ITEMS)
    if args.fine and (no := [i for i in items if i not in FINE]):
        p.error(f"--fine doesn't cover {no}")
    args.mode, args.out, args.no_log, args.delay_ms = "control", "data/agent", False, 0.0
    args.session_label = label("charge-spike", "")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    serve(args, ChargeSpike(items, OUT / f"{stamp}-charge{'-fine' if args.fine else ''}.md",
                            args.fine))


if __name__ == "__main__":
    main()
