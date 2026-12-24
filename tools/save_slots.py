"""Set up the bot's save slots (docs/several-games.md). Your slot 1 is only ever read.

    python -m tools.save_slots                    # what is in each slot; changes nothing
    python -m tools.save_slots --unlock same      # slots 2 and 3 become copies of slot 1
    python -m tools.save_slots --unlock all       # the same, with every achievement unlocked
    python -m tools.save_slots --restore data/save_backups/<ts>     # undo
    python -m tools.save_slots --extra same       # the saves of games 3 and 4, from slot 1

`all` may also give your Steam account the achievements it doesn't have yet: the game reports
what a save has unlocked, and that can't be taken back. `same` adds none, and keeps new evals
comparable with those played in slot 1 (an unlock puts items into the pools).

Games 3 and 4 don't use Steam's slots but slots 2 and 3 of the game's own files in Documents:
`--extra` fills those, and only needs these two games closed. Slot 1 there stays empty, so that
you'd notice if the game ever opened with Steam Cloud off.

For the others, close the game and Steam first; it refuses otherwise. Every save file is copied to
data/save_backups/<ts>/ before anything is written.

File format (Repentance+, `ISAACNGSAVE10R`): 16 bytes of header, then chunks of (type, size,
count, data). Chunk 1 is one byte per achievement; entry 0 is unused. The last 4 bytes are a
CRC32 from byte 16 on, with a table built by signed shifts. Checked on 78 of the user's files.
"""

from __future__ import annotations

import argparse
import os
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

from bridge import games

ROOT = Path(__file__).resolve().parent.parent
STEAM = Path(r"C:\Program Files (x86)\Steam")
BACKUPS = ROOT / "data" / "save_backups"
HEADER = b"ISAACNGSAVE10R  "
NAME = "rep+persistentgamedata{}.dat"
RUN = "rep+gamestate{}.dat"                  # the run "Continue" goes on with
OWN, BOT = 1, (2, 3)
EXTRA = Path.home() / "Documents" / "My Games" / "Binding of Isaac Repentance+"
EXTRA_NAME, EXTRA_RUN = "persistentgamedata{}.dat", "gamestate{}.dat"
FIRST = 20                                   # chunk 1 starts here


def _table() -> list[int]:
    out = []
    for c in range(256):
        for _ in range(8):
            half = (c >> 1) | (c & 0x80000000)
            c = half ^ 0xEDB88320 if c & 1 else half
        out.append(c)
    return out


TABLE = _table()


def checksum(data: bytes) -> int:
    """Of a whole file; its last 4 bytes, the old checksum, don't count."""
    c = 0x01234589
    for b in data[16:-4]:
        c = TABLE[(c ^ b) & 0xFF] ^ (c >> 8)
    return c ^ 0xFFFFFFFF


def check(data: bytes, what: str = "save") -> None:
    if len(data) < 100 or data[:16] != HEADER:
        raise ValueError(f"{what}: not a Repentance+ save this tool knows")
    if checksum(data) != struct.unpack("<I", data[-4:])[0]:
        raise ValueError(f"{what}: the checksum is wrong")
    kind, size, count = struct.unpack_from("<3I", data, FIRST)
    if kind != 1 or size != count or FIRST + 12 + count > len(data) - 4 \
            or set(data[FIRST + 12:FIRST + 12 + count]) - {0, 1}:
        raise ValueError(f"{what}: the achievements aren't where they should be")


def achievements(data: bytes) -> bytes:
    n = struct.unpack_from("<I", data, FIRST + 8)[0]
    return data[FIRST + 12:FIRST + 12 + n]


def unlocked(data: bytes) -> bytes:
    """The same save with every achievement."""
    check(data)
    n = len(achievements(data))
    out = bytearray(data)
    out[FIRST + 13:FIRST + 12 + n] = b"\x01" * (n - 1)
    out[-4:] = struct.pack("<I", checksum(bytes(out)))
    check(bytes(out))
    return bytes(out)


def find_folder() -> Path:
    found = [p.parent for p in STEAM.glob(f"userdata/*/250900/remote/{NAME.format(OWN)}")]
    if len(found) != 1:
        raise ValueError(f"found {len(found)} Steam save folders: say which with --folder")
    return found[0]


def extra_open(home: Path | None = None) -> list[int]:
    return [n for n in games.OWN_SAVES if games.is_open(n, home)]


def describe_extra(folder: Path) -> str:
    lines = []
    for game in games.OWN_SAVES:
        path = folder / EXTRA_NAME.format(games.SLOTS[game])
        if path.exists():
            data = path.read_bytes()
            check(data, path.name)
            a = achievements(data)
            what = f"{sum(a)} of {len(a) - 1} achievements"
        else:
            what = "no save yet (--extra same)"
        lines.append(f"game {game}, slot {games.SLOTS[game]} of its own set: {what}")
    return "\n".join(lines)


def fill_extra(steam: Path, folder: Path, how: str, replace: bool = False,
               backups: Path = BACKUPS) -> Path | None:
    """The saves of games 3 and 4 from slot 1. Returns the backup's folder, if there was
    anything to keep."""
    own = (steam / NAME.format(OWN)).read_bytes()
    check(own, f"slot {OWN}")
    new = unlocked(own) if how == "all" else own
    old = [folder / n.format(games.SLOTS[g]) for g in games.OWN_SAVES
           for n in (EXTRA_NAME, EXTRA_RUN) if (folder / n.format(games.SLOTS[g])).exists()]
    if old and not replace:
        raise ValueError(f"there already is {old[0].name}: --replace overwrites it")
    saved = None
    if old:
        saved = backups / (time.strftime("%Y%m%d-%H%M%S") + "-extra")
        saved.mkdir(parents=True)
        for f in old:
            shutil.copy2(f, saved / f.name)
            if (saved / f.name).read_bytes() != f.read_bytes():
                raise OSError(f"the backup of {f.name} differs from the file")
    for g in games.OWN_SAVES:
        put(folder / EXTRA_NAME.format(games.SLOTS[g]), new)
        (folder / EXTRA_RUN.format(games.SLOTS[g])).unlink(missing_ok=True)
    return saved


def running() -> list[str]:
    if sys.platform != "win32":
        return []
    out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                         check=True, stdin=subprocess.DEVNULL).stdout.lower()
    return [n for n in ("isaac-ng.exe", "steam.exe") if f'"{n}"' in out]


def describe(folder: Path) -> str:
    lines = []
    for n in (OWN, *BOT):
        path = folder / NAME.format(n)
        if not path.exists():
            lines.append(f"slot {n}: empty")
            continue
        data = path.read_bytes()
        check(data, f"slot {n}")
        a = achievements(data)
        lines.append(f"slot {n}: {sum(a)} of {len(a) - 1} achievements"
                     + (", a run to continue" if (folder / RUN.format(n)).exists() else "")
                     + (" (yours)" if n == OWN else f" (the bot's, game {n - 1})"))
    return "\n".join(lines)


def backup(folder: Path, root: Path = BACKUPS) -> Path:
    dst = root / time.strftime("%Y%m%d-%H%M%S")
    dst.mkdir(parents=True)
    for f in sorted(folder.glob("rep+*.dat")):
        shutil.copy2(f, dst / f.name)
        if (dst / f.name).read_bytes() != f.read_bytes():
            raise OSError(f"the backup of {f.name} differs from the file")
    return dst


def put(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".new")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def fill(folder: Path, how: str, replace: bool = False, backups: Path = BACKUPS) -> Path:
    """Slots 2 and 3 from slot 1. Returns the backup's folder."""
    own = (folder / NAME.format(OWN)).read_bytes()
    check(own, f"slot {OWN}")
    new = unlocked(own) if how == "all" else own
    for n in BOT:
        path = folder / NAME.format(n)
        if (folder / RUN.format(n)).exists() and not replace:
            raise ValueError(f"slot {n} has a run in progress: --replace gives it up")
        if path.exists() and not replace:
            data = path.read_bytes()
            check(data, f"slot {n}")
            if sum(achievements(data)):
                raise ValueError(f"slot {n} has achievements of its own: --replace overwrites it")
    saved = backup(folder, backups)
    for n in BOT:
        put(folder / NAME.format(n), new)
        (folder / RUN.format(n)).unlink(missing_ok=True)       # belongs to the old file
    return saved


def restore(folder: Path, saved: Path, backups: Path = BACKUPS) -> Path:
    """Slots 2 and 3 as they were in a backup. Slot 1 stays as it is now."""
    if not (saved / NAME.format(OWN)).exists():
        raise ValueError(f"{saved} isn't a backup of the saves")
    before = backup(folder, backups)
    for n in BOT:
        for name in (NAME.format(n), RUN.format(n)):
            if (saved / name).exists():
                put(folder / name, (saved / name).read_bytes())
            else:
                (folder / name).unlink(missing_ok=True)
    return before


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="The bot's save slots (2 and 3)")
    what = ap.add_mutually_exclusive_group()
    what.add_argument("--unlock", choices=("same", "all"),
                      help="fill slots 2 and 3: slot 1's unlocks, or every achievement")
    what.add_argument("--extra", choices=("same", "all"),
                      help="fill the saves of games 3 and 4 the same way")
    what.add_argument("--restore", type=Path, metavar="BACKUP", help="put slots 2 and 3 back")
    ap.add_argument("--replace", action="store_true", help="even if they were used")
    ap.add_argument("--folder", type=Path, help="Steam's save folder (default: found)")
    ap.add_argument("--extra-folder", type=Path, default=EXTRA, help="the saves of games 3 and 4")
    args = ap.parse_args(argv)
    try:
        folder = args.folder or find_folder()
        if args.unlock or args.restore:
            if up := running():
                raise ValueError(f"close {' and '.join(up)} first (Steam: menu Steam > Exit)")
            saved = fill(folder, args.unlock, args.replace) if args.unlock \
                else restore(folder, args.restore)
            print(f"backup: {saved}")
        if args.extra:
            if up := extra_open():
                raise ValueError(f"close game {' and '.join(map(str, up))} first")
            if saved := fill_extra(folder, args.extra_folder, args.extra, args.replace):
                print(f"backup: {saved}")
        print(describe(folder))
        print(describe_extra(args.extra_folder))
    except (ValueError, OSError) as e:
        raise SystemExit(str(e)) from None


if __name__ == "__main__":
    main()
