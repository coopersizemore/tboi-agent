"""Names of session and results folders: <date>-<time>[-p<port>]-<fighter>-<eval>.

The stamp comes first and is what the tools match on (`STAMP_RE`, `eval.triage.find_session`);
the rest is for people. Folders from before 12-25 were just a stamp, or a stamp and a fighter.
`tools.rename_data` completes their names, always by adding to the end, so `find` still leads
from an old name (in docs, shell history, job records) to the folder.
"""

from __future__ import annotations

import re
from pathlib import Path

from bridge.schema import STAMP_RE

COPY_RE = re.compile(r"-v(\d+)$")            # a copy by tools.reencode: <session>-v<schema>


def label(fighter: str, what: str) -> str:
    """The part after the stamp. Safe as a folder name."""
    parts = [re.sub(r"[^\w.+-]+", "_", x).strip("-") for x in (fighter, what)]
    return "-".join(x for x in parts if x)


def with_label(stamp: str, text: str) -> str:
    return f"{stamp}-{text}" if text else stamp


def stamp_of(name: str) -> str:
    """Date, time and port: which game started it when."""
    m = STAMP_RE.match(name)
    return m.group(0) if m else ""


def same_folder(old: str, new: str) -> bool:
    """Whether `new` is `old`, or `old` with its name completed."""
    return new == old or (new.startswith(old + "-") and bool(stamp_of(old))
                          and stamp_of(old) == stamp_of(new))


def copy_of(folder: Path) -> str | None:
    """The original's name if the folder is a re-encoded copy next to it. The end alone doesn't
    say: fighters are called `...-v25`, too."""
    m = COPY_RE.search(folder.name)
    orig = folder.name[: m.start()] if m else ""
    return orig if orig and stamp_of(orig) and find(folder.with_name(orig)).is_dir() else None


def find(path: Path | str) -> Path:
    """The folder, also by its old, shorter name. The path itself if nothing (or more than one
    folder) fits, so that the caller's own error names what was asked for."""
    path = Path(path)
    if path.exists() or not stamp_of(path.name) or not path.parent.is_dir():
        return path
    fits = [d for d in path.parent.glob(f"{path.name}-*")
            if d.is_dir() and same_folder(path.name, d.name)
            and not re.fullmatch(r"-v\d+", d.name[len(path.name):])]
    return fits[0] if len(fits) == 1 else path


def folder(text: str) -> Path:
    """argparse type for a session or results folder."""
    return find(text)
