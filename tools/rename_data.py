"""Completes the names of old session and results folders (tools/names.py):
<date>-<time>[-p<port>][-<fighter>]  ->  ...-<fighter>-<eval>.

    python -m tools.rename_data            # what would be renamed, and what is left alone
    python -m tools.rename_data --apply
    python -m tools.rename_data --undo     # every rename back

Run it again any time: it only does what is left. It covers eval/results, data/eval and
data/agent. Names only grow at the end, so tools that match on the stamp work as before and
`tools.names.find` leads from an old name to its folder. Each rename is in data/RENAMES.jsonl.

Left alone:
- data/demos and data/takeover: train.dataset splits training from validation by the session's
  name, so another name would mix the two;
- eval/baselines: in git, and docs and protocols point to them;
- whatever an eval still plays, and, while the queue's runner is on, results of any of its jobs:
  it keeps their paths. With the runner off, the paths in its job records are changed, too;
- folders without results (cut short before the first one), and copies by tools.reencode.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

from eval.suite_id import eval_name
from eval.triage import find_session
from tools.names import copy_of, label, same_folder, stamp_of, with_label

ROOT = Path(__file__).resolve().parents[1]
LOG = "data/RENAMES.jsonl"
QUIET_S = 900                    # written to more recently than this: maybe still in use
NO_ABILITIES = "-no-abilities"


@dataclass
class Plan:
    moves: list[tuple[Path, Path]] = field(default_factory=list)
    kept: list[tuple[Path, str]] = field(default_factory=list)       # folder, why


def _rows(d: Path) -> list[dict]:
    out = []
    try:
        for line in (d / "results.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                out.append(json.loads(line))
    except (OSError, json.JSONDecodeError):
        pass
    return out


def fighter_of(rows: list[dict]) -> str:
    """Who played, as new folders say it (a person's rows also name the idle bot)."""
    if rows and all(r.get("player") == "human" for r in rows):
        return "human"
    names = list(dict.fromkeys(r.get("low_level") or "scripted" for r in rows))
    return "-vs-".join(names)


def results_name(d: Path, rows: list[dict]) -> str:
    """The full name of a results folder. What it has after the stamp stays: an arm's name, or
    `-takeover`, isn't in the rows."""
    what = eval_name(d, rows) or ""
    stamp = stamp_of(d.name)
    had = d.name[len(stamp):].strip("-")
    if had == what or had.endswith(f"-{what}"):
        return d.name
    return with_label(stamp, label(had or fighter_of(rows), what))


def _agent_label(session: Path) -> str:
    """Fighter and task of an agent.run session, from its first steps."""
    try:
        with gzip.open(session / "raw.jsonl.gz", "rt", encoding="utf-8") as f:
            for i, line in enumerate(f):
                if i > 5000:
                    break
                if '"dbg"' in line:
                    dbg = json.loads(line)["msg"].get("dbg") or {}
                    if dbg.get("task"):
                        return label(dbg.get("low") or "scripted", dbg["task"])
    except (OSError, EOFError, ValueError, KeyError):
        pass
    return ""


def _touched(d: Path) -> float:
    return max((f.stat().st_mtime for f in d.iterdir() if not f.name.startswith(".")),
               default=d.stat().st_mtime)


def _dirs(top: Path) -> list[Path]:
    return sorted(d for d in top.iterdir() if d.is_dir() and stamp_of(d.name)) \
        if top.is_dir() else []


def plan(root: Path = ROOT, now: float | None = None) -> Plan:
    from eval import evalq
    now = now or time.time()
    out = Plan()
    store = evalq.Store(root / "data" / "evalq", root)
    on = store.runner()["alive"]
    queued, playing = set(), set()
    for job in store.jobs():
        dirs = {(root / d).resolve() for d in job["results"]}
        queued |= dirs
        if job["status"] in evalq.OPEN:
            playing |= dirs
    results = _dirs(root / "eval" / "results")
    rows = {d: _rows(d) for d in results}

    def put(d: Path, name: str, why: str = "") -> None:
        if name == d.name:
            return
        if not why and now - _touched(d) < QUIET_S:
            why = "written to in the last minutes"
        if not why and d.with_name(name).exists():
            why = f"{name} exists"
        if why:
            out.kept.append((d, why))
        else:
            out.moves.append((d, d.with_name(name)))

    played: dict[Path, list[Path]] = {}              # session -> its results folders
    for d in results:
        if not rows[d]:
            out.kept.append((d, "no results in it"))
            continue
        if rows[d][0].get("player") != "human":
            if s := find_session(d, root / "data" / "eval"):
                # An eval without a log (--no-log) would find an older one: a day is generous.
                if stamp_of(s.name)[:8] == d.name[:8] or _covers(s, d):
                    played.setdefault(s, []).append(d)
        real = d.resolve()
        if eval_name(d, rows[d]) == "unknown":
            out.kept.append((d, "can't tell which suite it played"))
            continue
        put(d, results_name(d, rows[d]), "an eval still plays into it" if real in playing else
            "the queue's runner is on and knows it by this name" if on and real in queued else "")

    for s in _dirs(root / "data" / "eval"):
        if copy_of(s):
            continue
        ds = played.get(s, [])
        if not ds:
            if s.name == stamp_of(s.name):
                out.kept.append((s, "no results belong to it"))
            continue
        # Repeats share a session, and so do arms: then all of them are named.
        texts = list(dict.fromkeys(
            results_name(d, rows[d])[len(stamp_of(d.name)):].strip("-") for d in ds))
        whats = {eval_name(d, rows[d]) or "" for d in ds}
        if "unknown" in whats:
            out.kept.append((s, "can't tell which suite it played"))
            continue
        if len(texts) > 1 and len(whats) == 1:
            what = whats.pop()
            texts = ["-vs-".join(t.removesuffix(f"-{what}") for t in texts) + f"-{what}"]
        if len(texts) != 1:
            out.kept.append((s, "several evals in one session"))
        elif s.name == stamp_of(s.name):
            put(s, with_label(s.name, texts[0]),
                "an eval still plays into it" if any(d.resolve() in playing for d in ds) else "")
    for s in _dirs(root / "data" / "agent"):
        if s.name == stamp_of(s.name) and (text := _agent_label(s)):
            put(s, with_label(s.name, text))
    return out


def _covers(session: Path, results: Path) -> bool:
    """A session from the day before that was still being written when these results began."""
    began = time.mktime(time.strptime(results.name[:15], "%Y%m%d-%H%M%S"))
    return (session / "raw.jsonl.gz").stat().st_mtime > began


def _rel(p: Path, root: Path) -> str:
    return p.relative_to(root).as_posix()


def _queue_paths(root: Path, names: dict[str, str]) -> None:
    """The queue's job records name results folders."""
    from eval.evalq import read_json, write_json
    for path in (root / "data" / "evalq" / "state").glob("*.json"):
        state = read_json(path, {})
        new = [names.get(d, d) for d in state.get("results", [])]
        if new != state.get("results", []):
            write_json(path, state | {"results": new})


def move(moves: list[tuple[Path, Path]], root: Path = ROOT) -> tuple[int, list[str]]:
    """Renames folder by folder. One that is open somewhere is skipped, and said."""
    done: dict[str, str] = {}
    failed = []
    (root / LOG).parent.mkdir(parents=True, exist_ok=True)
    with open(root / LOG, "a", encoding="utf-8") as log:
        for a, b in moves:
            try:
                if b.exists():
                    raise FileExistsError(f"{b.name} exists")
                os.rename(a, b)
            except OSError as e:
                failed.append(f"{_rel(a, root)}: {e.strerror or e}")
                continue
            done[_rel(a, root)] = _rel(b, root)
            log.write(json.dumps({"when": time.strftime("%Y-%m-%d %H:%M:%S"),
                                  "from": _rel(a, root), "to": _rel(b, root)}) + "\n")
            log.flush()
    _queue_paths(root, done)
    return len(done), failed


def undo_plan(root: Path = ROOT) -> list[tuple[Path, Path]]:
    path = root / LOG
    if not path.exists():
        return []
    out, seen = [], set()
    for line in reversed(path.read_text(encoding="utf-8").splitlines()):
        e = json.loads(line)
        a, b = root / e["to"], root / e["from"]
        if a.is_dir() and a not in seen and same_folder(b.name, a.name):
            seen.add(a)
            out.append((a, b))
    return out


def main(argv: list[str] | None = None, root: Path = ROOT) -> None:
    ap = argparse.ArgumentParser(description="Name old data folders after fighter and eval")
    ap.add_argument("--apply", action="store_true", help="rename them (else: list)")
    ap.add_argument("--undo", action="store_true", help="every rename back")
    args = ap.parse_args(argv)
    if args.undo:
        from eval import evalq
        if evalq.Store(root / "data" / "evalq", root).runner()["alive"]:
            raise SystemExit("the eval queue's runner is on and may use these folders: stop it "
                             "first")
        n, failed = move(undo_plan(root), root)
        print("\n".join([f"{n} folders have their old name back", *failed]))
        return
    p = plan(root)
    for a, b in p.moves:
        print(f"{_rel(a, root)}  ->  {b.name}")
    if p.kept:
        print("\nLeft alone:")
        for d, why in p.kept:
            print(f"  {_rel(d, root)}: {why}")
    if not args.apply:
        print(f"\n{len(p.moves)} to rename. Do it: python -m tools.rename_data --apply")
        return
    n, failed = move(p.moves, root)
    print("\n".join([f"\nrenamed {n} of {len(p.moves)}", *failed]))


if __name__ == "__main__":
    main()
