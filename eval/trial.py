"""Is anything broken? Checks a short trial of full runs before the queue spends a day on them.

    python -m eval.trial eval/results/<ts> [more] [--reference eval/results/<ts> ...]
    -> prints what is wrong; exit code 1 if anything is

Twice on 2026-12-25 a long eval was restarted because a person noticed what a script could
have: the strategy layer was off though it should have been on, and friendly NPCs counted as
enemies, so he "fought" in cleared rooms most of the time. So this looks at what was asked
(abilities, mod, schema, decision log), how the runs ended, what he did (controller modes,
apart in cleared and uncleared rooms; long stays) and how fast the game ran.

Behaviour limits are per run, and a reference only loosens them (to a margin past its own
range): a trial of 3 runs is too small to test a mean. One run past a fight-share limit is
enough; stuck runs and long stays happen by themselves, so those take two.
"""

from __future__ import annotations

import argparse
import gzip
import itertools
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from eval import run_report as RR
from eval.run_eval import same_seed
from eval.triage import find_session, read_results
from tools import perf
from tools.names import folder

CACHE = ".trial.json"
VERSION = 1
FIGHT_MODES = ("combat", "approach")
MIN_STEPS = 600          # a logged run shorter than 40 s says nothing about shares
MIN_CLEARED = 300        # ... nor do fewer cleared-room steps than this (20 s)
MIN_UNCLEARED = 300

# Absolute limits, calibrated on the 225 runs of the 1225-2342xx endless jobs (their worst run
# in the comment). A reference can loosen a limit, never tighten it.
CLEARED_FIGHT_MAX = 0.30     # share of cleared-room steps in combat/approach; 0.05 (bug: 0.6+)
UNCLEARED_FIGHT_MIN = 0.50   # share of uncleared-room steps in combat/approach; 0.81
CLEARED_STUCK_MAX = 0.30     # share of cleared-room steps in stuck/blocked/idle; 0.44 (one run)
MARGIN = 0.10                # how far past the reference's range a run must be
LONG_STAY = 3000             # decision steps in one room (200 s; eval stops at 3600); 6% of runs
MIN_FPS = 24.0               # the game runs at 30; a session mean below this is a slow machine
BAD_OUTCOMES = ("seed_failed", "restarted", "skipped")   # the eval itself went wrong
STALLED = ("stuck", "timeout")                           # happen alone; two of three don't


@dataclass
class Problem:
    key: str
    text: str


@dataclass
class Run:
    """What one run of a session log shows about behaviour."""
    seed: str
    arm: str = ""
    cleared: Counter = field(default_factory=Counter)      # steps per mode in cleared rooms
    uncleared: Counter = field(default_factory=Counter)    # ... and in uncleared ones
    stay: int = 0                                          # longest stay in one room, in steps
    fps: float | None = None

    @property
    def steps(self) -> int:
        return sum(self.cleared.values()) + sum(self.uncleared.values())

    def to_json(self) -> dict:       # not asdict(): it breaks Counters
        return {**vars(self), "cleared": dict(self.cleared), "uncleared": dict(self.uncleared)}

    @classmethod
    def from_json(cls, d: dict) -> Run:
        return cls(**{**d, "cleared": Counter(d["cleared"]), "uncleared": Counter(d["uncleared"])})


# --------------------------------------------------------------------------- the log

def walk_run(records: list[dict]) -> Run | None:
    """One run's log records. None if the bot never played it. Counts the same steps as
    run_report (the bot's own), but keeps the mode apart by whether the room was clear."""
    run = Run(str(records[0]["msg"].get("seed", "")))
    obs: dict | None = None
    room_key, stay, rows = None, 0, []
    for rec in records:
        m = rec["msg"]
        t = m.get("t")
        if rec["dir"] == "in" and t == "obs":
            rows.append({"wall": rec.get("wall", 0.0), "frame": int(m.get("frame", 0)),
                         "render_max_ms": None, "slow": None, "lua_ms": None, "mode": None})
            if "player" in m:
                obs = m
        elif rec["dir"] == "out" and t == "act" and obs is not None \
                and m.get("frame") == obs.get("frame"):
            dbg = m.get("dbg") or {}
            mode = dbg.get("mode", "")
            if not mode or obs.get("mode") == "record" or m.get("takeover"):
                continue
            room = obs.get("room", {})
            run.arm = run.arm or str(dbg.get("arm", ""))
            (run.cleared if room.get("clear") else run.uncleared)[mode] += 1
            key = (room.get("stage"), room.get("list_idx", room.get("idx")))
            stay = stay + 1 if key == room_key else 1
            room_key = key
            run.stay = max(run.stay, stay)
    fps = perf.table(rows, bucket_s=float("inf")) if rows else []
    run.fps = fps[0]["fps"] if fps else None
    return run if run.steps else None


def _walk_lines(lines: list[str]) -> dict | None:
    records = []
    for line in lines:
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            break
    run = walk_run(records) if records else None
    return run.to_json() if run else None


def walk_session(session: Path, workers: int = RR.WORKERS) -> list[Run]:
    """Every run the bot played in a session (cached in the session folder, as run_report's,
    so a reference of hundreds of runs is read once)."""
    st = (session / "raw.jsonl.gz").stat()
    stamp = [st.st_size, st.st_mtime, VERSION]
    cache = session / CACHE
    try:
        c = json.loads(cache.read_text(encoding="utf-8"))
        if c["stamp"] == stamp:
            return [Run.from_json(d) for d in c["runs"]]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    batches = RR._run_lines(session)
    if workers <= 1:
        out = [_walk_lines(b) for b in batches]
    else:
        out = []
        with ProcessPoolExecutor(workers, initializer=RR._low_priority) as pool:
            while some := list(itertools.islice(batches, workers * 2)):   # few runs in memory
                out += pool.map(_walk_lines, some)
    runs = [d for d in out if d]
    try:
        cache.write_text(json.dumps({"stamp": stamp, "runs": runs}), encoding="utf-8")
    except OSError:
        pass
    return [Run.from_json(d) for d in runs]


def versions(session: Path, lines: int = 200) -> tuple[set[str], set[int]]:
    """The mod versions that said hello and the schema versions the bridge sent with, from
    the head of the log. The bridge's `v`, not the mod's: an older mod schema is accepted."""
    mods: set[str] = set()
    schemas: set[int] = set()
    try:
        with gzip.open(session / "raw.jsonl.gz", "rt", encoding="utf-8") as f:
            for line in itertools.islice(f, lines):
                try:
                    rec = json.loads(line)
                    m = rec["msg"]
                    if rec["dir"] == "out":
                        schemas.add(int(m["v"]))
                    elif m.get("t") == "hello":
                        mods.add(str(m.get("mod_version")))
                except (ValueError, KeyError, TypeError):
                    continue
    except (OSError, EOFError):
        pass
    return mods, schemas


def session_of(results: Path) -> Path | None:
    """The session of a results dir, looked for beside it (<root>/eval/results/<name> ->
    <root>/data/eval) so a copy of the code elsewhere finds it, else where triage looks."""
    beside = results.resolve().parents[2] / "data" / "eval"
    return find_session(results, beside) or find_session(results)


# --------------------------------------------------------------------------- shares

def shares(run: Run) -> dict[str, float]:
    """The behaviour numbers of one run that have a limit. A part with too few steps is
    left out rather than judged."""
    out: dict[str, float] = {}
    c, u = sum(run.cleared.values()), sum(run.uncleared.values())
    if c >= MIN_CLEARED:
        out["cleared_fight"] = sum(run.cleared[m] for m in FIGHT_MODES) / c
        out["cleared_stuck"] = sum(run.cleared[m] for m in ("stuck", "blocked", "idle")) / c
    if u >= MIN_UNCLEARED:
        out["uncleared_fight"] = sum(run.uncleared[m] for m in FIGHT_MODES) / u
    return out


def limit(key: str, reference: list[dict[str, float]]) -> float:
    """The floor (uncleared_fight) or ceiling a run is judged by: the absolute one, loosened
    to MARGIN past the reference's own range."""
    seen = [r[key] for r in reference if key in r]
    if key == "uncleared_fight":
        return min([UNCLEARED_FIGHT_MIN] + ([min(seen) - MARGIN] if seen else []))
    base = CLEARED_FIGHT_MAX if key == "cleared_fight" else CLEARED_STUCK_MAX
    return max([base] + ([max(seen) + MARGIN] if seen else []))


SHARE_TEXT = {
    "cleared_fight": "of the steps in cleared rooms were fighting (combat or approach)",
    "cleared_stuck": "of the steps in cleared rooms were stuck, blocked or idle",
    "uncleared_fight": "of the steps in uncleared rooms were fighting (combat or approach)",
}


def behaviour(runs: list[Run], reference: list[Run]) -> list[Problem]:
    runs = [r for r in runs if r.steps >= MIN_STEPS]
    if not runs:
        return [Problem("behaviour", f"No logged run has {MIN_STEPS} bot steps to judge.")]
    refs = [shares(r) for r in reference if r.steps >= MIN_STEPS]
    mine = [(r, shares(r)) for r in runs]
    out = []
    for key, what in SHARE_TEXT.items():
        lim = limit(key, refs)
        low = key == "uncleared_fight"
        past = [(r, s[key]) for r, s in mine
                if key in s and (s[key] < lim if low else s[key] > lim)]
        if len(past) >= (min(2, len(runs)) if key == "cleared_stuck" else 1):
            r, v = (min if low else max)(past, key=lambda p: p[1])
            out.append(Problem(key, f"{v:.0%} {what} in run {r.seed} "
                                    f"(limit {lim:.0%}; {len(past)} of {len(runs)} runs past it)."))
    long = [r for r in runs if r.stay >= LONG_STAY]
    if len(long) >= 2:
        out.append(Problem("long_stay", f"{len(long)} of {len(runs)} runs spent "
                                        f"{LONG_STAY} steps or more in one room (longest "
                                        f"{max(r.stay for r in long)})."))
    fps = [r.fps for r in runs if r.fps]
    if fps and sum(fps) / len(fps) < MIN_FPS:
        out.append(Problem("fps", f"The game ran at {sum(fps) / len(fps):.1f} fps over "
                                  f"{len(fps)} runs (limit {MIN_FPS:.0f}, full speed 30)."))
    return out


# --------------------------------------------------------------------------- the check

def check_rows(rows: list[dict], abilities: bool) -> list[Problem]:
    if not rows:
        return [Problem("no_rows", "The trial has no results rows.")]
    out = []
    wrong = sum(r.get("abilities") is not abilities for r in rows)
    if wrong:
        out.append(Problem("abilities", f"{wrong} of {len(rows)} runs don't have the strategy "
                                        f"layer {'on' if abilities else 'off'} as asked."))
    bad = Counter(r.get("outcome") for r in rows if r.get("outcome") in BAD_OUTCOMES
                  or r.get("outcome") is None)
    if bad:
        out.append(Problem("outcome", f"{sum(bad.values())} of {len(rows)} runs ended as "
                                      f"{', '.join(sorted(map(str, bad)))}."))
    stalled = sum(r.get("outcome") in STALLED for r in rows)
    if stalled >= 2:
        out.append(Problem("stalled", f"{stalled} of {len(rows)} runs ended stuck or timed out."))
    return out


def _check_dir(d: Path, abilities: bool, mod_version: str | None,
               schema_version: int | None, rows: list[dict], sessions: dict) -> list[Problem]:
    try:
        rows += read_results(d)
    except (SystemExit, OSError, ValueError) as e:
        return [Problem("unreadable", f"Can't read the results of {d.name}: {e}.")]
    session = session_of(d)
    if session is None:
        return [Problem("session", f"Can't find the session log of {d.name}.")]
    sessions[session] = d
    out = []
    mods, schemas = versions(session)
    for key, want, got in (("mod_version", mod_version, mods),
                           ("schema_version", schema_version, schemas)):
        if want is not None and got != {want}:
            out.append(Problem(key, f"Session {session.name} has {key.replace('_', ' ')} "
                                    f"{', '.join(map(str, sorted(got))) or 'none'}, "
                                    f"expected {want}."))
    if abilities:
        path = session / "decisions.jsonl"
        if not path.exists() or not path.read_text(encoding="utf-8", errors="replace").strip():
            out.append(Problem("decisions", f"Session {session.name} has no strategy decisions "
                                            "though the strategy layer should be on."))
    return out


def check(results: list[Path], *, abilities: bool, reference: list[Path] = (),
          mod_version: str | None = None, schema_version: int | None = None) -> list[Problem]:
    """What is wrong with a trial; an empty list means it passed. Missing or odd logs are
    problems too, never exceptions."""
    problems: list[Problem] = []
    rows: list[dict] = []
    sessions: dict[Path, Path] = {}
    for d in map(Path, results):
        try:
            problems += _check_dir(d, abilities, mod_version, schema_version, rows, sessions)
        except Exception as e:     # an odd log must fail the trial, not the queue
            problems.append(Problem("unreadable", f"Can't check {d.name}: {e!r}."))
    problems += check_rows([r for r in rows if isinstance(r, dict)], abilities)
    runs: list[Run] = []
    for s in sessions:
        try:
            runs += walk_session(s)
        except Exception as e:
            problems.append(Problem("unreadable", f"Can't read the log of {s.name}: {e!r}."))
    # Only the runs the trial reports, where rows say which those are.
    seeds = [str(r.get("seed", "")) for r in rows if isinstance(r, dict)]
    runs = [r for r in runs if any(same_seed(r.seed, s) for s in seeds)] or runs
    ref: list[Run] = []
    for d in map(Path, reference):
        try:
            session = session_of(d)
            if session is not None and session not in sessions:
                ref += walk_session(session)
        except Exception:          # a reference only loosens limits: without it they are tighter
            continue
    if sessions:
        problems += behaviour(runs, ref)
    return list({(p.key, p.text): p for p in problems}.values())


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Is anything broken in a trial of full runs?")
    p.add_argument("results", nargs="+", type=folder)
    p.add_argument("--reference", nargs="+", type=folder, default=[])
    p.add_argument("--no-abilities", action="store_true", help="the strategy layer should be off")
    p.add_argument("--mod-version")
    p.add_argument("--schema-version", type=int)
    a = p.parse_args(argv)
    problems = check(a.results, abilities=not a.no_abilities, reference=a.reference,
                     mod_version=a.mod_version, schema_version=a.schema_version)
    for x in problems:
        print(f"{x.key}: {x.text}")
    if problems:
        raise SystemExit(1)
    print("trial passed")


if __name__ == "__main__":
    main()
