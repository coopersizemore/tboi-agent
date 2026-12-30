"""Copy the mod as committed into the folder the game loads (data/mod).

With the game's mods/isaac_agent linked there (scripts/install_mod.ps1), edits and
merges in mod/ reach no running game until a release is installed, so mod changes
can be merged while evals play.

    python -m tools.mod_release [commit]     # install (default HEAD)
    python -m tools.mod_release --status     # what is installed, and what the game loads
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GAME_DIR = Path(r"C:\Program Files (x86)\Steam\steamapps\common"
                r"\The Binding of Isaac Rebirth")
STAMP = "release.json"
RELOAD = ("Open games load it after `luamod isaac_agent` in the console, or a restart. "
          "Restart the Python side too.")


def _git(root: Path, *args: str) -> bytes:
    # stdin=DEVNULL: see tools/provenance.py (a piped stdin can hang a child on Windows).
    p = subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                       stdin=subprocess.DEVNULL, timeout=60)
    if p.returncode:
        raise ValueError(p.stderr.decode(errors="replace").strip() or f"git {args[0]} failed")
    return p.stdout


def _resolve(commit: str, root: Path) -> str:
    return _git(root, "rev-parse", "--short", "--verify", f"{commit}^{{commit}}").decode().strip()


def _constant(main_lua: str, name: str) -> str | None:
    m = re.search(rf'^local {name}\s*=\s*"?([\w.]+)"?', main_lua, re.M)
    return m.group(1) if m else None


def mod_version(commit: str = "HEAD", root: Path = ROOT) -> str | None:
    """MOD_VERSION in mod/main.lua at a commit."""
    text = _git(root, "show", f"{commit}:mod/main.lua").decode("utf-8", errors="replace")
    return _constant(text, "MOD_VERSION")


def _export(commit: str, root: Path) -> dict[str, bytes]:
    """The files under mod/ at a commit (never the working tree), by path inside mod/."""
    tar = _git(root, "archive", "--format=tar", commit, "--", "mod")
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        files = {m.name.removeprefix("mod/"): t.extractfile(m).read()
                 for m in t.getmembers() if m.isfile()}
    if "main.lua" not in files:
        raise ValueError(f"no mod/main.lua at {commit}")
    return files


def _replace(src: Path, dst: Path) -> None:
    for attempt in range(20):
        try:
            os.replace(src, dst)
            return
        except PermissionError:      # a game or a virus scanner has it open for a moment
            if attempt == 19:
                raise
            time.sleep(0.1)


def install(commit: str = "HEAD", root: Path = ROOT, dest: Path | None = None) -> dict:
    """Make dest hold mod/ as of `commit`; returns what release.json says.

    dest itself is kept (the game's junction points at it). Files are written beside
    it first and then renamed in one by one, so none is ever half-written. release.json
    goes first and comes back last: an interrupted install reads as not installed.
    """
    dest = Path(dest) if dest else root / "data" / "mod"
    rev = _resolve(commit, root)
    files = _export(rev, root)
    text = files["main.lua"].decode("utf-8", errors="replace")
    schema = _constant(text, "SCHEMA_VERSION")
    info = {"commit": rev, "mod_version": _constant(text, "MOD_VERSION"),
            "schema_version": int(schema) if schema else None,
            "time": datetime.now().isoformat(timespec="seconds")}

    dest.mkdir(parents=True, exist_ok=True)
    real = os.path.join(os.path.realpath(dest.parent), dest.name)
    if os.path.normcase(os.path.realpath(dest)) != os.path.normcase(real):
        # Replacing and deleting through a link would hit a checkout's own mod/.
        raise ValueError(f"{dest} is a link; remove it first")

    staging = dest.parent / f".{dest.name}-staging-{os.getpid()}"
    try:
        for name, data in {**files, STAMP: json.dumps(info, indent=2).encode()}.items():
            (staging / name).parent.mkdir(parents=True, exist_ok=True)
            (staging / name).write_bytes(data)
        (dest / STAMP).unlink(missing_ok=True)
        for name in sorted(files, key=lambda n: n == "main.lua"):   # main.lua last
            (dest / name).parent.mkdir(parents=True, exist_ok=True)
            _replace(staging / name, dest / name)
        # Deepest first, so emptied folders go too. *.it is the game's own
        # (disable.it: the user turned the mod off in its menu).
        for path in sorted(dest.rglob("*"), key=lambda p: len(p.parts), reverse=True):
            if path.is_dir():
                if not any(path.iterdir()):
                    path.rmdir()
            elif path.relative_to(dest).as_posix() not in files and path.suffix != ".it":
                path.unlink()
        _replace(staging / STAMP, dest / STAMP)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return info


def installed(root: Path = ROOT, dest: Path | None = None) -> dict | None:
    """The installed release, or None if there is none or an install didn't finish."""
    dest = Path(dest) if dest else root / "data" / "mod"
    try:
        return json.loads((dest / STAMP).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def loads(game_dir: Path = GAME_DIR, root: Path = ROOT) -> tuple[str, Path | None]:
    """What the game's mods/isaac_agent is: (kind, the folder it points to).

    kind: "release" (this repo's data/mod), "checkout" (a checkout's mod/), "other",
    "folder" (a real folder) or "none".
    """
    link = game_dir / "mods" / "isaac_agent"
    if not os.path.lexists(link):
        return "none", None
    target = Path(os.path.realpath(link))
    same = os.path.normcase(os.path.abspath(link.parent.resolve() / link.name))
    if os.path.normcase(target) == same:
        return "folder", target
    if os.path.normcase(target) == os.path.normcase(os.path.realpath(root / "data" / "mod")):
        return "release", target
    if target.name == "mod" and (target.parent / ".git").exists():
        return "checkout", target
    return "other", target


def status(root: Path = ROOT, game_dir: Path = GAME_DIR) -> str:
    """What is installed, what HEAD has and what the game loads, as text."""
    rel = installed(root)
    head = _resolve("HEAD", root)
    lines = []
    if rel:
        lines.append(f"installed: commit {rel['commit']}, mod {rel['mod_version']}, "
                     f"schema {rel['schema_version']}, {rel['time']}")
    else:
        lines.append("installed: nothing (or an install that didn't finish)")
    note = ""
    if rel:
        try:
            differs = _git(root, "diff", "--name-only", rel["commit"], head, "--", "mod")
            note = "mod/ differs from the installed release" if differs.strip() \
                else "same mod/ as installed"
        except ValueError:
            note = "installed commit isn't in this repo"
    lines.append(f"HEAD:      commit {head}, mod {mod_version(head, root)}"
                 + (f" ({note})" if note else ""))
    kind, target = loads(game_dir, root)
    says = {"release": f"the release folder {target}",
            "checkout": f"a checkout's mod/: {target} (edits and merges there reach games)",
            "other": f"something else: {target}",
            "folder": f"a real folder, not a link: {target}",
            "none": "nothing: the mod isn't installed (scripts/install_mod.ps1)"}
    lines.append(f"game loads: {says[kind]}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("commit", nargs="?", default="HEAD", help="commit to install")
    ap.add_argument("--status", action="store_true", help="only report")
    ap.add_argument("--game-dir", type=Path, default=GAME_DIR)
    ap.add_argument("--quiet", action="store_true", help="for install_mod.ps1: no advice")
    args = ap.parse_args(argv)
    try:
        if args.status:
            print(status(ROOT, args.game_dir))
            return 0
        info = install(args.commit, ROOT)
    except ValueError as e:
        print(f"error: {e}")
        return 1
    print(f"Installed mod {info['mod_version']} (schema {info['schema_version']}, commit "
          f"{info['commit']}) into {ROOT / 'data' / 'mod'}")
    if not args.quiet:
        if loads(args.game_dir, ROOT)[0] == "release":
            print(RELOAD)
        else:
            print("The game doesn't load this folder: run scripts/install_mod.ps1.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
