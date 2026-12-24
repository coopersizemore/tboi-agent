"""Move artifacts the current schema can't use into `_archive/` folders.

    python -m tools.archive            # dry run: what would move, and why
    python -m tools.archive --apply    # move it

Runs automatically (with --apply) at the end of `python -m tests.golden.regen`,
the step every schema bump ends with. Nothing is deleted: every move is listed
in `<archive>/MANIFEST.jsonl` (when, from, to, why, commit), so it can be undone
by moving the folder back. Tools skip `_archive` folders.

What moves (SCHEMA_VERSION = the code's, `bridge/schema.py`):
- runs/<run>/ whose policy.npz was trained on another schema that `agent.policy_net`
  refuses to load -> runs/_archive/schema-v<N>/ (with runs/<run>.log). Policies only
  short of appended player features are upgraded on load, so they stay. Runs without
  a policy.npz yet (still training, or failed) stay.
- data/bc/<name>/ built on another schema -> data/bc/_archive/schema-v<N>/.
- data/<kind>/<ts>-v<N>/, a re-encoded session copy (`tools.reencode`) on another
  schema, when the original <ts>/ is still there -> data/<kind>/_archive/. The
  original keeps the raw log, which `train.dataset` encodes from; it never moves.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from bridge import schema as S
from tools.provenance import git_info

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = "_archive"
SESSION_KINDS = ("demos", "agent", "eval", "takeover")
COPY_RE = re.compile(r"^(?P<orig>\d{8}-\d{6}(?:-p\d{4,5})?)-v(?P<v>\d+)$")


@dataclass
class Move:
    src: Path
    dst: Path
    reason: str
    extra: tuple[Path, ...] = ()      # moved alongside (a run's .log)


def policy_schema(npz: Path) -> int | None:
    """The schema an exported policy was trained on (agent.policy_net's descriptor)."""
    import numpy as np
    try:
        with np.load(npz) as z:
            return json.loads(str(z["descriptor"])).get("schema_version")
    except (OSError, KeyError, ValueError):
        return None


def _json(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _live_dirs(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    return sorted(d for d in root.iterdir() if d.is_dir() and not d.name.startswith("_"))


def plan(root: Path = ROOT, schema: int = S.SCHEMA_VERSION) -> list[Move]:
    moves: list[Move] = []
    runs = root / "runs"
    for d in _live_dirs(runs):
        v = policy_schema(d / "policy.npz") if (d / "policy.npz").exists() else None
        if v is not None and v != schema and not (schema == S.SCHEMA_VERSION
                                                  and S.policy_loadable(v)):
            log = runs / f"{d.name}.log"
            moves.append(Move(d, runs / ARCHIVE / f"schema-v{v}" / d.name,
                              f"policy on schema v{v} (code v{schema}): won't load, retrain",
                              (log,) if log.exists() else ()))
    bc = root / "data" / "bc"
    for d in _live_dirs(bc):
        v = _json(d / "summary.json").get("schema_version")
        if v is not None and v != schema:
            moves.append(Move(d, bc / ARCHIVE / f"schema-v{v}" / d.name,
                              f"dataset on schema v{v} (code v{schema}): rebuild with "
                              "train.dataset"))
    for kind in SESSION_KINDS:
        sroot = root / "data" / kind
        for d in _live_dirs(sroot):
            m = COPY_RE.match(d.name)
            if m and int(m["v"]) != schema and (sroot / m["orig"]).is_dir():
                moves.append(Move(d, sroot / ARCHIVE / d.name,
                                  f"re-encoded copy on schema v{m['v']} (code v{schema}); "
                                  f"the original {m['orig']} keeps the raw log"))
    return moves


def apply(moves: list[Move], root: Path = ROOT) -> None:
    git = git_info()
    when = time.strftime("%Y-%m-%d %H:%M:%S")
    for mv in moves:
        if mv.dst.exists():
            raise SystemExit(f"{mv.dst} already exists: not moving {mv.src}")
    for mv in moves:
        mv.dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(mv.src), str(mv.dst))
        for x in mv.extra:
            shutil.move(str(x), str(mv.dst.parent / x.name))
        top = _archive_root(mv.dst)
        with open(top / "MANIFEST.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"when": when, "from": _rel(mv.src, root),
                                "to": _rel(mv.dst, root), "reason": mv.reason,
                                "also": [x.name for x in mv.extra], "git": git}) + "\n")


def _archive_root(p: Path) -> Path:
    while p.name != ARCHIVE:
        p = p.parent
    return p


def _rel(p: Path, root: Path) -> str:
    try:
        return p.relative_to(root).as_posix()
    except ValueError:
        return str(p)


def main(argv: list[str] | None = None, root: Path = ROOT) -> list[Move]:
    ap = argparse.ArgumentParser(description="Move artifacts the current schema can't use "
                                             "into _archive/ folders")
    ap.add_argument("--apply", action="store_true", help="move them (default: dry run)")
    args = ap.parse_args(argv)
    moves = plan(root)
    if not moves:
        print(f"archive: nothing to move (schema v{S.SCHEMA_VERSION})")
        return moves
    verb = "moved" if args.apply else "would move"
    for mv in moves:
        also = f" (+ {', '.join(x.name for x in mv.extra)})" if mv.extra else ""
        print(f"{verb} {_rel(mv.src, root)}{also} -> {_rel(mv.dst, root)}\n    {mv.reason}")
    if args.apply:
        apply(moves, root)
        print(f"archive: {len(moves)} moved; see MANIFEST.jsonl in each _archive folder")
    else:
        print(f"archive: {len(moves)} to move; run `python -m tools.archive --apply`")
    return moves


if __name__ == "__main__":
    main()
