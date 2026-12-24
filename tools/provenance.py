"""Which code produced an artifact: the git commit and whether the tree had local edits.

Recorded in eval summaries and training runs (`config.json`, `summary.md`, the
exported policy's meta), so a result can be traced back to its code.
"""

from __future__ import annotations

import os
import subprocess

# The repo lives on the Windows drive and training runs in WSL. WSL's git sees
# every file as modified (Windows file modes and CRLF line endings) unless told
# to ignore both; on Windows these match the checkout's settings anyway.
_GIT = ["git", "-c", "core.filemode=false", "-c", "core.autocrlf=true"]


def _git(*args: str) -> str:
    # stdin=DEVNULL: the bridge's stdin thread sits in a blocking read, and on
    # Windows a child inheriting a *pipe* stdin (the dashboard's jobs) can't start
    # until that read completes, so this hung the eval until the next stdin line.
    return subprocess.run([*_GIT, *args], capture_output=True, stdin=subprocess.DEVNULL,
                          text=True, check=True, timeout=10).stdout.strip()


def git_info() -> dict:
    """{"commit": short hash or "unknown", "dirty": tracked files differ from it}."""
    if os.environ.get("TBOI_REV"):       # the eval queue runs a frozen copy of this commit
        return {"commit": os.environ["TBOI_REV"], "dirty": False}
    try:
        commit = _git("rev-parse", "--short", "HEAD")
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return {"commit": "unknown", "dirty": False}
    try:
        dirty = bool(_git("status", "--porcelain", "--untracked-files=no"))
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        dirty = False
    return {"commit": commit, "dirty": dirty}


def git_rev() -> str:
    """The short commit, with "+dirty" when tracked files had local edits."""
    info = git_info()
    return info["commit"] + ("+dirty" if info["dirty"] else "")
