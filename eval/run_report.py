"""What hurt, killed and stalled the bot in full-run evals (task E2).

    python -m eval.run_report eval/results/<ts>-<run> [more results dirs]
    python -m eval.run_report <before...> --vs <after...>
    -> prints the report and writes run_report.md next to the first (after) results.jsonl

For floor evals and endless runs; room suites have eval.triage and eval.aggregate.
Every hit goes to the first area below that fits, the same order as the hand-made
report on the first 100 endless runs, so the numbers can be compared with it:

- plate:    an unpressed plate, and every active enemy is one that can't be hurt
- cleared:  the room was already clear
- approach: the controller was in `approach`, `stuck` or `blocked`
- puzzle:   it was walking to a plate
- boss:     a boss room
- normal:   any other room, split by cause (contact, shot, laser, explosion, ...)

The first four belong to the scripted controller, the last two to the fighter.
"Last hit" is the hit that ended a run that died. Damage is in half hearts.

Only the bot's own steps count (not F5 steps, nor the gaps between runs), and only
runs with a row in results.jsonl. One pass over a session's raw log is cached in
`<session>/.run_report.json`. --vs tests differences by shuffling whole runs between
the two groups, since hits within a run aren't independent.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import statistics
from collections import Counter, defaultdict, deque
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from agent.damage import classify
from agent.world import (
    GRID_PRESSURE_PLATE,
    LAST_TREASURE_STAGE,
    PICKUP_COIN,
    PLATE_PRESSED,
    ROOM_BOSS,
    ROOM_SHOP,
    ROOM_TREASURE,
)
from bridge.encode import ENTITY_FIREPLACE, GRID_SPIKES_ONOFF
from eval.aggregate import fisher_p, perm_p, wilson
from eval.counting import boss_fights
from eval.run_eval import same_seed
from eval.triage import _hit, find_session, read_results
from tools.names import folder
from ui.analysis import ROOM_NAMES, src_name

CACHE = ".run_report.json"
VERSION = 3
WORKERS = 3                     # few and low priority: the game may be running an eval
GRID_SPIKES = 8                 # enums.lua GridEntityType
COIN_STICKY = 6                 # enums.lua CoinSubType
STICKY_NEAR, STICKY_STEPS = 60.0, 75    # pushing at one: this close, for 5 s
LOW_HEALTH = 3                  # half hearts on entering a room
NEAR = 60.0                     # world units (1.5 tiles) to an enemy's center
APPROACH_MODES = ("approach", "stuck", "blocked")
AREAS = ("plate", "cleared", "approach", "puzzle", "boss", "normal")
CONTROLLER = AREAS[:4]
AREA_TEXT = {"plate": "Plate room, only unhurtable enemies", "cleared": "Room already clear",
             "approach": "`approach` / `stuck` / `blocked` modes",
             "puzzle": "Walking to a plate (`puzzle`)",
             "boss": "Boss rooms", "normal": "Normal rooms"}
N_PERM = 5000
GOALS = frozenset((ROOM_BOSS, ROOM_TREASURE, ROOM_SHOP))    # the rooms worth finding on a floor


# --------------------------------------------------------------------------- one run

@dataclass
class Visit:
    """One stay in a room."""
    stage: int
    room: int
    type: int
    clear_in: bool
    hp_in: float
    hp_out: float = 0.0
    clear_out: bool = False
    steps: int = 0
    fought: bool = False         # an active enemy while the room wasn't clear
    boss: str = ""
    boss_hp: float = 0.0
    fight_steps: int = 0         # steps with an active enemy while it wasn't clear
    near_steps: int = 0          # ... within NEAR of one
    plate_steps: int = 0         # steps in the "plate" area
    sticky_steps: int = 0        # collecting right next to a sticky nickel
    modes: Counter = field(default_factory=Counter)
    alive: list[str] = field(default_factory=list)      # active enemies at the last step
    found: bool = False          # boss, treasure room and shop all known by the end of it
    gained: float = 0.0          # half hearts
    spent: float = 0.0           # ... lost on purpose: sacrifices, a curse room's door
    items: int = 0               # collectibles gained


@dataclass
class RunHit:
    visit: int
    stage: int
    mode: str
    area: str
    cause: str
    source: str
    amount: float


@dataclass
class RunLog:
    seed: str
    steps: int = 0
    modes: Counter = field(default_factory=Counter)      # steps per controller mode
    areas: Counter = field(default_factory=Counter)      # steps per area
    visits: list[Visit] = field(default_factory=list)
    hits: list[RunHit] = field(default_factory=list)
    gained: Counter = field(default_factory=Counter)     # half hearts gained per stage
    arm: str = ""                # which setup played it (evals with several)
    outcome: str = ""            # from results.jsonl
    stage: int = 0
    # Room types seen on the current floor, doors included.
    known: list = field(default_factory=lambda: [0, set()], repr=False)

    def to_json(self) -> dict:       # not asdict(): it breaks Counters
        return {**{k: v for k, v in vars(self).items() if k != "known"},
                "modes": dict(self.modes), "areas": dict(self.areas),
                "gained": dict(self.gained),
                "visits": [{**vars(v), "modes": dict(v.modes)} for v in self.visits],
                "hits": [vars(h) for h in self.hits]}

    @classmethod
    def from_json(cls, d: dict) -> RunLog:
        return cls(**{**d, "modes": Counter(d["modes"]), "areas": Counter(d["areas"]),
                      "gained": Counter({int(k): v for k, v in d["gained"].items()}),
                      "visits": [Visit(**{**v, "modes": Counter(v["modes"])})
                                 for v in d["visits"]],
                      "hits": [RunHit(**h) for h in d["hits"]]})


def area_of(plate: bool, mode: str, clear: bool, room_type: int) -> str:
    if plate:
        return "plate"
    if clear:
        return "cleared"
    if mode in APPROACH_MODES:
        return "approach"
    if mode == "puzzle":
        return "puzzle"
    return "boss" if room_type == ROOM_BOSS else "normal"


def cause_of(h) -> str:
    """The kind of damage of a triage.Hit."""
    if h.kind == "npc":
        return "contact"
    if h.kind == "shot" or h.mechanic.startswith("shot"):
        return "shot"
    for word in ("laser", "explosion", "creep", "spikes"):
        if word in h.mechanic:
            return word
    return "other"


def _health(p: dict) -> float:
    return float(p.get("hearts", 0) + p.get("soul", 0) + p.get("eternal", 0))


def _unpressed(grid: dict) -> bool:
    plate = str(GRID_PRESSURE_PLATE)
    types = grid["types"].split(",")
    if plate not in types:
        return False
    return any(t == plate and int(s) != PLATE_PRESSED
               for t, s in zip(types, grid["states"].split(","), strict=True))


def walk_run(records: list[dict]) -> RunLog | None:
    """One run's log records, starting at its `game_started`. None if the bot never
    played it (the run an eval restarts out of to set the seed)."""
    run = RunLog(str(records[0]["msg"].get("seed", "")))
    obs: dict | None = None
    grid_room, plates = None, False      # an unpressed plate in grid_room
    plate = clear = False                # about the last obs
    mode = ""                            # of the bot's last step; "" while it isn't playing
    active: list[dict] = []
    health: float | None = None          # at the bot's last step
    items: int | None = None
    for rec in records:
        m = rec["msg"]
        t = m.get("t")
        if rec["dir"] == "in" and t == "obs" and "player" in m:
            obs = m
            room = m.get("room", {})
            rid = room.get("list_idx", room.get("idx"))
            if room.get("grid"):
                grid_room, plates = rid, _unpressed(room["grid"])
            active = [n for n in m.get("npcs", [])
                      if n.get("active") and n.get("type") != ENTITY_FIREPLACE]
            clear = bool(room.get("clear"))
            plate = (plates and grid_room == rid and not clear and bool(active)
                     and not any(n.get("vuln", True) for n in active))
        elif rec["dir"] == "out" and t == "act" and obs is not None \
                and m.get("frame") == obs.get("frame"):
            dbg = m.get("dbg") or {}
            mode = "" if obs.get("mode") == "record" or m.get("takeover") else dbg.get("mode", "")
            run.arm = run.arm or str(dbg.get("arm", ""))
            if mode:
                _step(run, obs, active, mode, plate, clear)
                now = _health(obs["player"])
                if health is not None and now > health:
                    run.gained[run.visits[-1].stage] += now - health
                    run.visits[-1].gained += now - health
                health = now
                n = obs["player"].get("n_items")
                if n is not None:
                    run.visits[-1].items += max(0, n - (n if items is None else items))
                    items = n
            elif "eval" not in dbg:
                health = items = None        # someone else played: not the bot's gain
        elif t == "event" and m.get("name") == "damage" and mode and run.visits:
            _damage(run, m, obs, mode, plate, clear)
    return run if run.steps else None


def _step(run: RunLog, obs: dict, active: list[dict], mode: str, plate: bool,
          clear: bool) -> None:
    room, p = obs["room"], obs["player"]
    key = (int(room.get("stage", 0)), room.get("list_idx", room.get("idx", -1)))
    v = run.visits[-1] if run.visits else None
    if v is None or (v.stage, v.room) != key:
        v = Visit(*key, int(room.get("type", 1)), clear, _health(p))
        run.visits.append(v)
    if run.known[0] != v.stage:
        run.known = [v.stage, set()]
    if not v.found:
        run.known[1].update((v.type, *(d.get("target_type") for d in room.get("doors") or ())))
        v.found = (GOALS if v.stage <= LAST_TREASURE_STAGE else {ROOM_BOSS}) <= run.known[1]
    run.steps += 1
    run.modes[mode] += 1
    run.areas[area_of(plate, mode, clear, v.type)] += 1
    v.steps += 1
    v.modes[mode] += 1
    v.hp_out, v.clear_out = _health(p), clear
    if active and not clear:
        v.fought = True
        v.fight_steps += 1
        v.near_steps += any(abs(n["x"] - p["x"]) < NEAR and abs(n["y"] - p["y"]) < NEAR
                            and (n["x"] - p["x"]) ** 2 + (n["y"] - p["y"]) ** 2 < NEAR ** 2
                            for n in active)
    v.plate_steps += plate
    v.alive = sorted({src_name(n.get("type"), n.get("var")) for n in active})
    if v.type == ROOM_BOSS and not clear:
        for n in active:
            if n.get("boss") and n.get("max_hp", 0) > v.boss_hp:
                v.boss, v.boss_hp = src_name(n.get("type"), n.get("var")), n["max_hp"]
    if mode == "cleanup" and any(
            c.get("var") == PICKUP_COIN and c.get("sub") == COIN_STICKY
            and abs(c["x"] - p["x"]) + abs(c["y"] - p["y"]) < STICKY_NEAR
            for c in obs.get("pickups", [])):
        v.sticky_steps += 1


def _damage(run: RunLog, ev: dict, obs: dict, mode: str, plate: bool, clear: bool) -> None:
    rt = int(obs["room"].get("type", 1))
    if classify(int(ev.get("flags", 0)), rt, ev.get("source_type")) != "hit":
        run.visits[-1].spent += float(ev.get("amount", 1))
        return
    h = _hit(ev, obs, {})
    v = run.visits[-1]
    run.hits.append(RunHit(len(run.visits) - 1, v.stage, mode, area_of(plate, mode, clear, rt),
                           cause_of(h), h.name, float(ev.get("amount", 1))))


# --------------------------------------------------------------------------- a session

def _run_lines(session: Path) -> Iterator[list[str]]:
    """The raw log's lines, one batch per run. Tolerates a truncated tail. A session that
    joined a run already going has no start: then all of it is one run."""
    batch: list[str] = []
    head: list[str] | None = []
    try:
        with gzip.open(session / "raw.jsonl.gz", "rt", encoding="utf-8") as f:
            for line in f:
                if '"game_started"' in line and _starts_run(line):
                    if batch:
                        yield batch
                    batch, head = [line], None
                elif batch:
                    batch.append(line)
                elif head is not None:
                    head.append(line)
    except EOFError:
        pass
    if batch or head:
        yield batch or head


def _starts_run(line: str) -> bool:
    try:
        m = json.loads(line)["msg"]
    except (json.JSONDecodeError, KeyError):
        return False
    return m.get("name") == "game_started" and not m.get("continued")


def _walk_lines(lines: list[str]) -> dict | None:
    records = []
    for line in lines:
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            break
    run = walk_run(records)
    return run.to_json() if run else None


def _low_priority() -> None:
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetPriorityClass(ctypes.c_void_p(k.GetCurrentProcess()), 0x4000)   # below normal
    else:
        os.nice(10)


def walk_session(session: Path, workers: int = WORKERS) -> list[RunLog]:
    """Every run the bot played in a session, in order (cached in the session folder)."""
    st = (session / "raw.jsonl.gz").stat()
    stamp = [st.st_size, st.st_mtime, VERSION]
    cache = session / CACHE
    if cache.exists():
        try:
            c = json.loads(cache.read_text(encoding="utf-8"))
            if c["stamp"] == stamp:
                return [RunLog.from_json(d) for d in c["runs"]]
        except (ValueError, KeyError, TypeError):
            pass
    if workers <= 1:
        out = [_walk_lines(b) for b in _run_lines(session)]
    else:
        out, waiting = [], deque()
        with ProcessPoolExecutor(workers, initializer=_low_priority) as pool:
            for batch in _run_lines(session):
                waiting.append(pool.submit(_walk_lines, batch))
                if len(waiting) > workers + 1:           # keep few runs in memory
                    out.append(waiting.popleft().result())
            out += [w.result() for w in waiting]
    runs = [d for d in out if d]
    try:
        cache.write_text(json.dumps({"stamp": stamp, "runs": runs}), encoding="utf-8")
    except OSError:
        pass
    return [RunLog.from_json(d) for d in runs]


@dataclass
class Group:
    names: list[str]
    fighters: list[str]
    runs: list[RunLog]
    missing: list[str]           # seeds with a results row but no logged run


def load_group(dirs: list[Path], sessions: list[Path] | None = None,
               workers: int = WORKERS) -> Group:
    runs, missing, fighters = [], [], set()
    for d in dirs:
        rows = read_results(d)
        if any("challenge" in r for r in rows):
            raise SystemExit(f"{d} is a room-suite eval: use eval.triage and eval.aggregate")
        found = sessions or [s for s in [find_session(d)] if s]
        if not found:
            raise SystemExit(f"couldn't find the session of {d}: pass --session")
        logs = [r for s in found for r in walk_session(s, workers)]
        for r in rows:
            # Runs from before 2026-12-23 don't say so, but had no strategy layer.
            old = "abilities" not in r
            fighters.add(r.get("low_level", "scripted") + ("-no-abilities" if old else ""))
            i = next((i for i, x in enumerate(logs) if same_seed(x.seed, str(r["seed"]))
                      and x.arm == r.get("arm", "")), None)
            if i is None:
                missing.append(str(r["seed"]))
                continue
            run = logs.pop(i)
            run.outcome, run.stage = r["outcome"], int(r["stage_reached"])
            runs.append(run)
    if not runs:
        raise SystemExit("none of the runs in results.jsonl are in the session's log")
    return Group([d.name for d in dirs], sorted(fighters), runs, missing)


# --------------------------------------------------------------------------- measures

@dataclass
class Measure:
    """total(num) / total(den) over runs; `task` is the docs/TASKS.md row it judges."""
    task: str
    name: str
    num: Callable[[RunLog], float]
    den: Callable[[RunLog], float]
    scale: float = 1.0
    percent: bool = False


def _hits(cond: Callable[[RunHit], bool]) -> Callable[[RunLog], float]:
    return lambda r: sum(cond(h) for h in r.hits)


def _visits(cond: Callable[[Visit], bool]) -> Callable[[RunLog], float]:
    return lambda r: sum(cond(v) for v in r.visits)


def last_hit(r: RunLog) -> RunHit | None:
    return r.hits[-1] if r.outcome == "death" and r.hits else None


def _one(_: RunLog) -> float:
    return 1.0


def _rooms(r: RunLog) -> float:
    return len(r.visits)


def _is_fight(v: Visit) -> bool:
    return v.fought and v.type != ROOM_BOSS


def _is_boss_fight(v: Visit) -> bool:
    return v.type == ROOM_BOSS and bool(v.boss)


def _damage_in(cond: Callable[[Visit], bool]) -> Callable[[RunLog], float]:
    """Damage taken in such rooms before they were clear."""
    return lambda r: sum(h.amount for h in r.hits
                         if h.area != "cleared" and cond(r.visits[h.visit]))


def _ended_in_plate_room(r: RunLog) -> float:
    return r.outcome == "death" and r.visits[-1].plate_steps > 0


def floor_starts(r: RunLog) -> list[float]:
    """Health on arriving at each stage after the first."""
    return [b.hp_in for a, b in zip(r.visits, r.visits[1:], strict=False) if b.stage > a.stage]


# Counts are per room entered, not per run: a bot that survives longer meets more of
# everything, and per run it would look worse for it.
MEASURES = [
    Measure("C1", "Deaths in plate rooms, per 100 runs", _ended_in_plate_room, _one, 100),
    Measure("C2", "Hits from on/off spikes, per 100 rooms",
            _hits(lambda h: h.source == f"grid/{GRID_SPIKES_ONOFF}"), _rooms, 100),
    Measure("C3", "Hits in cleared rooms, per 100 rooms",
            _hits(lambda h: h.area == "cleared"), _rooms, 100),
    Measure("C4", "Rooms spent pushing at a sticky nickel, per 100 rooms",
            _visits(lambda v: v.sticky_steps >= STICKY_STEPS), _rooms, 100),
    Measure("C5", "Hits per 1,000 `approach` steps", _hits(lambda h: h.mode == "approach"),
            lambda r: r.modes["approach"], 1000),
    Measure("C5", "Hits per 1,000 `stuck` steps", _hits(lambda h: h.mode == "stuck"),
            lambda r: r.modes["stuck"], 1000),
    Measure("C5, C8", "Runs that ended stuck", lambda r: r.outcome == "stuck", _one, 1, True),
    Measure("C9", "Hits from plain spikes in cleared rooms, per 100 rooms",
            _hits(lambda h: h.source == f"grid/{GRID_SPIKES}" and h.area == "cleared"),
            _rooms, 100),
    Measure("", "Share of damage in the controller's areas",
            lambda r: sum(h.amount for h in r.hits if h.area in CONTROLLER),
            lambda r: sum(h.amount for h in r.hits), 1, True),
    Measure("T1", "Hits from explosions, per 100 rooms",
            _hits(lambda h: h.cause == "explosion"), _rooms, 100),
    Measure("T1", "Hits from lasers, per 100 rooms",
            _hits(lambda h: h.cause == "laser"), _rooms, 100),
    Measure("T2", "Damage per normal fight", _damage_in(_is_fight), _visits(_is_fight)),
    Measure("T3", "Damage per boss fight", _damage_in(_is_boss_fight),
            lambda r: len(boss_fights(r.visits))),
    Measure("T3", "Boss fights won", lambda r: sum(f.won for f in boss_fights(r.visits)),
            lambda r: len(boss_fights(r.visits)), 1, True),
    Measure("S5", f"Boss fights entered with {LOW_HEALTH} half hearts or less",
            lambda r: sum(f.hp_in <= LOW_HEALTH for f in boss_fights(r.visits)),
            lambda r: len(boss_fights(r.visits)), 1, True),
    Measure("S3-S6", "Health on reaching a new floor", lambda r: sum(floor_starts(r)),
            lambda r: len(floor_starts(r))),
]


def ratio(num: np.ndarray, den: np.ndarray) -> float:
    return float(num.sum() / den.sum()) if den.sum() else float("nan")


def ratio_perm_p(a: tuple[np.ndarray, np.ndarray], b: tuple[np.ndarray, np.ndarray],
                 n: int = N_PERM, seed: int = 0) -> float:
    """Two-sided p for a difference in total(num)/total(den), shuffling runs between groups."""
    num, den = (np.concatenate([x, y]).astype(float) for x, y in zip(a, b, strict=True))
    obs = abs(ratio(*a) - ratio(*b))
    if not np.isfinite(obs) or obs == 0:
        return 1.0
    k = len(a[0])
    order = np.random.default_rng(seed).permuted(np.tile(np.arange(len(num)), (n, 1)), axis=1)
    nums, dens = num[order], den[order]
    da, db = dens[:, :k].sum(1), dens[:, k:].sum(1)
    ok = (da > 0) & (db > 0)             # a shuffle with nothing to divide by says nothing
    diff = np.abs(nums[ok, :k].sum(1) / da[ok] - nums[ok, k:].sum(1) / db[ok])
    return float(((diff >= obs - 1e-9).sum() + 1) / (ok.sum() + 1))


def _values(m: Measure, runs: list[RunLog]) -> tuple[np.ndarray, np.ndarray]:
    return (np.array([m.num(r) for r in runs], float), np.array([m.den(r) for r in runs], float))


def _fmt(m: Measure, x: float) -> str:
    if not np.isfinite(x):
        return "-"
    return f"{x:.0%}" if m.percent else f"{x * m.scale:.2f}"


# --------------------------------------------------------------------------- report

def _table(head: list[str], rows: list[list]) -> list[str]:
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head),
            *("| " + " | ".join(str(c) for c in r) + " |" for r in rows), ""]


def _pct(a: float, b: float) -> str:
    return f"{a / b:.0%}" if b else "-"


def _top(names, n: int = 5) -> str:
    return ", ".join(f"{k} {c}" for k, c in Counter(names).most_common(n)) or "-"


def _room(v: Visit) -> str:
    return f"{ROOM_NAMES.get(v.type, v.type)} room, stage {v.stage}"


def _checks(a: Group, b: Group | None) -> list[str]:
    rows = []
    for m in MEASURES:
        va = _values(m, a.runs)
        row = [m.task, m.name, _fmt(m, ratio(*va)), f"{va[0].sum():g} / {va[1].sum():g}"]
        if b:
            vb = _values(m, b.runs)
            row = [m.task, m.name, _fmt(m, ratio(*va)), _fmt(m, ratio(*vb)),
                   f"{va[0].sum():g} / {va[1].sum():g}", f"{vb[0].sum():g} / {vb[1].sum():g}",
                   f"{ratio_perm_p(va, vb):.3f}"]
        rows.append(row)
    head = (["task", "measure", "before", "after", "counts before", "counts after", "p"] if b
            else ["task", "measure", "value", "counts"])
    return ["## Numbers to judge tasks by", "", *_table(head, rows)]


def _progress(a: Group, b: Group) -> list[str]:
    sa, sb = [r.stage for r in a.runs], [r.stage for r in b.runs]
    lines = ["## Progress", "",
             f"- mean furthest stage: {statistics.mean(sa):.2f} vs. {statistics.mean(sb):.2f} "
             f"(permutation p = {perm_p(sa, sb):.3f})"]
    for s in (4, 6):
        ka, kb = (sum(x >= s for x in xs) for xs in (sa, sb))
        lines.append(f"- reached stage {s}: {ka}/{len(sa)} vs. {kb}/{len(sb)} "
                     f"(Fisher p = {fisher_p(ka, len(sa), kb, len(sb)):.3f})")
    return [*lines, ""]


def _overview(g: Group) -> list[str]:
    n = len(g.runs)
    k = sum(r.stage >= 4 for r in g.runs)
    lo, hi = wilson(k, n)
    hits = [h for r in g.runs for h in r.hits]
    lines = [f"- runs: {', '.join(f'`{x}`' for x in g.names)}; fighter {', '.join(g.fighters)}",
             f"- {n} runs: {_top(r.outcome for r in g.runs)}; mean furthest stage "
             f"{statistics.mean(r.stage for r in g.runs):.2f}; reached stage 4: {k}/{n} "
             f"(95% CI {lo:.0%} to {hi:.0%})",
             f"- {len(hits)} hits, {sum(h.amount for h in hits):g} half hearts"]
    if g.missing:
        lines.append(f"- **not in the log, left out:** {', '.join(g.missing)}")
    return [*lines, ""]


def _stages(g: Group) -> list[str]:
    rows = []
    for s in range(1, max(r.stage for r in g.runs) + 1):
        here = [(r, v) for r in g.runs for v in r.visits if v.stage == s]
        fights = [(r, v) for r, v in here if _is_fight(v)]
        dmg = sum(h.amount for r in g.runs for h in r.hits
                  if h.stage == s and h.area != "cleared" and _is_fight(r.visits[h.visit]))
        first = {id(r): v.hp_in for r, v in reversed(here)}      # the stage's first visit wins
        ended = Counter(r.outcome for r in g.runs if r.stage == s)
        rows.append([s, sum(r.stage >= s for r in g.runs), ended["death"], ended["stuck"],
                     f"{statistics.mean(first.values()):.1f}" if first else "-",
                     len(fights), f"{dmg / len(fights):.2f}" if fights else "-"])
    return ["## By stage", "", *_table(["stage", "runs that got there", "died there",
                                        "stuck there", "health on arrival", "normal fights",
                                        "damage per fight"], rows)]


def _areas(g: Group) -> list[str]:
    hits = [h for r in g.runs for h in r.hits]
    total = sum(h.amount for h in hits)
    ends = [h for r in g.runs if (h := last_hit(r))]
    steps = sum((r.areas for r in g.runs), Counter())

    def row(name: str, area: str, cause: str | None = None) -> list:
        def fits(h: RunHit) -> bool:
            return h.area == area and cause in (None, h.cause)
        hs = [h for h in hits if fits(h)]
        dmg = sum(h.amount for h in hs)
        per_k = f"{1000 * len(hs) / steps[area]:.1f}" if steps[area] else "-"
        return [name, len(hs), f"{dmg:g}", _pct(dmg, total), sum(fits(h) for h in ends),
                per_k, _top(h.source for h in hs)]

    rows = [row(AREA_TEXT[a], a) for a in AREAS]
    causes = Counter(h.cause for h in hits if h.area == "normal")
    rows += [row(f"– {c}", "normal", c) for c, _ in causes.most_common()]
    ctl = sum(h.amount for h in hits if h.area in CONTROLLER)
    n_end = sum(h.area in CONTROLLER for h in ends)
    return ["## Where the damage came from", "",
            f"The first four rows are the scripted controller's: {ctl:g} of {total:g} half hearts "
            f"({_pct(ctl, total)}) and the last hit in {n_end} of {len(ends)} deaths.", "",
            *_table(["area", "hits", "damage", "share", "last hit of a run",
                     "hits per 1,000 steps", "main sources"], rows)]


def _modes(g: Group) -> list[str]:
    steps = sum((r.modes for r in g.runs), Counter())
    hits: dict[str, list[RunHit]] = defaultdict(list)
    for r in g.runs:
        for h in r.hits:
            hits[h.mode].append(h)
    ends = Counter(h.mode for r in g.runs if (h := last_hit(r)))
    rows = [[f"`{m}`", n, len(hits[m]), f"{sum(h.amount for h in hits[m]):g}",
             f"{1000 * len(hits[m]) / n:.1f}", ends[m], _top((h.cause for h in hits[m]), 3)]
            for m, n in steps.most_common()]
    return ["## By controller mode", "",
            *_table(["mode", "steps", "hits", "damage", "hits per 1,000 steps",
                     "last hit of a run", "causes"], rows)]


def _plates(g: Group) -> list[str]:
    rows = []
    for i, r in enumerate(g.runs):
        for j, v in enumerate(r.visits):
            if not v.plate_steps:
                continue
            last = j == len(r.visits) - 1
            hs = [h for h in r.hits if h.visit == j]
            rows.append([i, _room(v), v.plate_steps, len(hs), f"{sum(h.amount for h in hs):g}",
                         f"{v.hp_in:g}", r.outcome if last else
                         "cleared" if v.clear_out else "left", ", ".join(v.alive) or "-"])
    lines = ["## Plate rooms with only unhurtable enemies left", ""]
    if not rows:
        return [*lines, "None.", ""]
    ended = sum(x[6] in ("death", "stuck") for x in rows)
    return [*lines, f"{len(rows)} rooms; {ended} ended the run.", "",
            *_table(["run", "room", "steps like that", "hits", "damage", "health on entry",
                     "ended", "alive at the end"], sorted(rows, key=lambda x: -x[2]))]


def _cleared(g: Group) -> list[str]:
    hs = [h for r in g.runs for h in r.hits if h.area == "cleared"]
    rows = [[f"{c} ({s})", n, f"{sum(h.amount for h in hs if (h.cause, h.source) == (c, s)):g}",
             _top((h.mode for h in hs if (h.cause, h.source) == (c, s)), 3)]
            for (c, s), n in Counter((h.cause, h.source) for h in hs).most_common(12)]
    return ["## Cleared rooms", "",
            f"{len(hs)} hits, {len(hs) / len(g.runs):.2f} per run. Most common:", "",
            *(_table(["cause (source)", "hits", "damage", "mode"], rows) if rows else [])]


def _bosses(g: Group) -> list[str]:
    fights = [(r, f) for r in g.runs for f in boss_fights(r.visits)]
    by: dict[str, list] = defaultdict(list)
    for r, f in fights:
        by[f.boss].append((r, f))

    def hits_in(fs: list) -> list[RunHit]:
        return [h for r, f in fs for h in r.hits if h.visit in f.visits and h.area != "cleared"]

    rows = []
    for name, fs in sorted(by.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        hs = hits_in(fs)
        rows.append([name, f"{sum(f.won for _, f in fs)}/{len(fs)}",
                     f"{sum(h.amount for h in hs) / len(fs):.1f}", _top(h.cause for h in hs)])
    lines = ["## Bosses", "", f"{len(fights)} fights, "
             f"{sum(f.won for _, f in fights)} won."]
    for text, fs in ((f"{LOW_HEALTH} half hearts or less",
                      [x for x in fights if x[1].hp_in <= LOW_HEALTH]),
                     ("more", [x for x in fights if x[1].hp_in > LOW_HEALTH])):
        won = sum(f.won for _, f in fs)
        lines.append(f"- entered with {text}: {won}/{len(fs)} won ({_pct(won, len(fs))})")
    return [*lines, "", *_table(["boss", "won", "damage per fight", "hits by cause"], rows)]


def _ends(g: Group) -> list[str]:
    """Runs that neither died nor finished."""
    rows = []
    for i, r in enumerate(g.runs):
        if r.outcome in ("stuck", "timeout", "chest_unopened", "restarted"):
            v = r.visits[-1]
            rows.append([i, r.seed, r.outcome, f"{_room(v)}{' (clear)' if v.clear_out else ''}",
                         v.steps, _top(v.modes.elements(), 3), ", ".join(v.alive) or "-"])
    return ["## Stuck runs", "",
            *(_table(["run", "seed", "outcome", "last room", "steps in it", "modes",
                      "alive at the end"], rows) if rows else ["None.", ""])]


def report(a: Group, b: Group | None = None) -> str:
    """One group's report; with b, a is the "before" and the details are b's."""
    lines = ["# Full-run report", ""]
    g = b or a
    if b:
        lines += ["## Before", "", *_overview(a), "## After", "", *_overview(b),
                  *_progress(a, b)]
    else:
        lines += _overview(a)
    from eval import budget, full_clear  # they build on this module

    lines += ["## Health budget", "", *budget.table(
        budget.compare(a.runs, b.runs) if b else budget.measure(a.runs))]
    lines += full_clear.section(a.runs, b.runs if b else None)
    lines += _checks(a, b)
    if b:
        lines += ["Later floors are harder, so a group that gets further can look worse per "
                  "room or per fight: check \"By stage\". p-values are per row, with no "
                  "correction for the number of rows.", "",
                  "# Before, in detail", "", *_stages(a), *_areas(a), "# After, in detail", ""]
    lines += [*_stages(g), *_areas(g), *_modes(g), *_plates(g), *_cleared(g), *_bosses(g),
              *_ends(g), "Run numbers count from 0, in results.jsonl order. Areas are defined in "
                         "eval/run_report.py."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="What hurt, killed and stalled the bot in full runs")
    ap.add_argument("results", nargs="+", type=folder,
                    help="floor or endless eval/results/<ts> dirs")
    ap.add_argument("--vs", nargs="+", type=folder,
                    help="later runs to compare with the first group")
    ap.add_argument("--session", type=folder, action="append", default=None,
                    help="the data/eval session(s) of the first group; default: found from the "
                         "results' timestamps")
    ap.add_argument("--out", type=Path, default=None,
                    help="default: run_report.md in the first results dir (of --vs if given)")
    args = ap.parse_args(argv)
    a = load_group(args.results, args.session)
    b = load_group(args.vs) if args.vs else None
    text = report(a, b)
    out = args.out or (args.vs or args.results)[0] / "run_report.md"
    out.write_text(text, encoding="utf-8")
    print(text)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
