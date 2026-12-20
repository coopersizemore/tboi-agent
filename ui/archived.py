"""What `tools.archive` moved into `_archive/` folders, for the dashboard's collapsed
"Archived" sections: runs, BC datasets and sessions, each with why it was archived
(from the folder's MANIFEST.jsonl). Read-only: archived policies and datasets are
on another schema, so the dashboard offers no actions on them, only their details.
"""

from __future__ import annotations

import json
from pathlib import Path

from ui import catalog

ARCHIVE = "_archive"


def _manifest(top: Path) -> dict[str, dict]:
    """MANIFEST.jsonl entries by destination path (relative to the repo)."""
    out: dict[str, dict] = {}
    mf = top / "MANIFEST.jsonl"
    if mf.exists():
        for ln in mf.read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(ln)
            except json.JSONDecodeError:
                continue
            out[e.get("to", "")] = e
    return out


def _dirs(top: Path, is_item) -> list[Path]:
    """Item folders anywhere under an _archive folder (e.g. schema-v5/<run>)."""
    if not top.is_dir():
        return []
    found, stack = [], [top]
    while stack:
        d = stack.pop()
        for c in sorted(d.iterdir()):
            if c.is_dir():
                (found.append(c) if is_item(c) else stack.append(c))
    return found


def _info(d: Path, man: dict[str, dict]) -> dict:
    e = man.get(catalog.rel(d), {})
    return {"reason": e.get("reason", ""), "archived": e.get("when", ""),
            "archived_from": e.get("from", "")}


def runs(root: Path | None = None) -> list[dict]:
    root = root or catalog.ROOT
    top = root / "runs" / ARCHIVE
    man = _manifest(top)
    out = []
    for d in _dirs(top, lambda c: (c / "config.json").exists()):
        e = catalog.run_entry(d)
        # `name` is what /api/run takes (a path under runs/); `label` is the run's own name.
        out.append({**e, "label": d.name, "name": d.relative_to(root / "runs").as_posix(),
                    **_info(d, man)})
    return sorted(out, key=lambda r: r["label"])


def datasets(root: Path | None = None) -> list[dict]:
    root = root or catalog.ROOT
    top = root / "data" / "bc" / ARCHIVE
    man = _manifest(top)
    return [{**catalog.dataset_entry(d), **_info(d, man)}
            for d in _dirs(top, lambda c: (c / "summary.json").exists())]


def sessions(root: Path | None = None) -> list[dict]:
    root = root or catalog.ROOT
    out = []
    for kind in catalog.SESSION_KINDS:
        top = root / "data" / kind / ARCHIVE
        man = _manifest(top)
        for d in _dirs(top, lambda c: (c / "raw.jsonl.gz").exists()
                       or any(c.glob("chunk_*.npz"))):
            out.append({**catalog.session_entry(d), "kind": kind, **_info(d, man)})
    return sorted(out, key=lambda s: s["name"], reverse=True)


def archived() -> dict[str, list[dict]]:
    return {"runs": runs(), "datasets": datasets(), "sessions": sessions()}
