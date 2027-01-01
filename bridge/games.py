"""The copies of the game that can be open at once (docs/several-games.md).

Each has its own bridge port and its own save slot. Steam's slot 1 is the user's own and never
the bot's. Steam's saves only have three slots, so games 3 and 4 use the game's other set of
three, files in Documents. Slot 1 of that set stays empty: if Steam Cloud is ever left off, the
user sees at once that this isn't their save. scripts/launch_game.ps1 opens the copies (it has
the same numbers) and notes their process ids in data/games/.
"""

from __future__ import annotations

import argparse
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

from bridge.schema import DEFAULT_PORT

ROOT = Path(__file__).resolve().parent.parent
PORTS = {1: DEFAULT_PORT, 2: 8125, 3: 8126, 4: 8127}     # 8124: the eval queue's lock
SLOTS = {1: 2, 2: 3, 3: 2, 4: 3}            # game -> save slot
OWN_SAVES = (3, 4)                          # not Steam's slots: files in Documents
CHOICES = "|".join(map(str, PORTS))         # of `--game`, for the help
EXE = "isaac-ng.exe"
NOTE_S = 300.0      # the launcher writes its note within this of the start (it waits up to 2 min)


def game_port(text: str) -> int:
    """argparse type of `--game`: that game's port."""
    try:
        return PORTS[int(text)]
    except (KeyError, ValueError):
        raise argparse.ArgumentTypeError(
            f"{text!r}: choose from {', '.join(map(str, PORTS))}") from None


def process_exe(pid: int) -> str:
    """File name of a running process, or ""."""
    if sys.platform != "win32":
        return ""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    k.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    k.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                             ctypes.POINTER(wintypes.DWORD))
    h = k.OpenProcess(0x1000, False, pid)            # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        code, n = wintypes.DWORD(), wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(n.value)
        if not k.GetExitCodeProcess(h, ctypes.byref(code)) or code.value != 259:   # ended
            return ""
        if not k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            return ""
        return Path(buf.value).name.lower()
    finally:
        k.CloseHandle(h)


def is_open(game: int, home: Path | None = None) -> bool:
    """Whether the copy the launcher started as this game is still running."""
    path = (home or ROOT / "data" / "games") / f"{game}.json"
    try:
        pid = int(json.loads(path.read_text(encoding="utf-8-sig"))["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return process_exe(pid) == EXE


def noted_process(game: int, procs: dict[int, dict], home: Path | None = None) -> int | None:
    """The open copy the launcher noted as this game. None without a note, or if its process id
    has since gone to another copy (the noted one started just before the note was written)."""
    path = (home or ROOT / "data" / "games") / f"{game}.json"
    try:
        note = json.loads(path.read_text(encoding="utf-8-sig"))
        pid, port, written = int(note["pid"]), int(note["port"]), path.stat().st_mtime
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if pid not in procs or port != PORTS[game]:
        return None
    return pid if -5.0 <= written - procs[pid]["start"] <= NOTE_S else None


def find_process(game: int, procs: dict[int, dict],
                 home: Path | None = None) -> tuple[int | None, str]:
    """(process id of this game, ""), or (None, why not): no key must go to another copy.

    `procs`: the running copies, {pid: {"start": time, "ports": local ports it is connected
    to}}. A live connection says which is which. Without one: the launcher's note; and game 1,
    which may have been started from Steam, is the only copy that is neither noted as another
    game nor connected as one.
    """
    port = PORTS[game]
    unsure = f"couldn't tell which game is on port {port}: no key pressed"
    mine = [pid for pid, p in procs.items() if port in p["ports"]]
    if mine:
        return (mine[0], "") if len(mine) == 1 else (None, unsure)
    noted = {n: noted_process(n, procs, home) for n in PORTS}
    others = {pid for n, pid in noted.items() if n != game and pid}
    others |= {pid for pid, p in procs.items() if set(p["ports"]) & set(PORTS.values())}
    if noted[game]:
        return (None, unsure) if noted[game] in others else (noted[game], "")
    free = [pid for pid in procs if pid not in others] if game == 1 else []
    if not free:
        return None, f"no isaac window of game {game}"
    return (free[0], "") if len(free) == 1 else (None, unsure)


def in_a_run(port: int, wait: float = 6.0) -> bool:
    """Listen for a moment: the mod calls every few seconds once a run is on."""
    try:
        with socket.create_server(("127.0.0.1", port)) as s:
            s.settimeout(wait)
            hang_up(s.accept()[0])
            return True
    except OSError:                                  # nobody called, or the port is taken
        return False


def hang_up(conn: socket.socket, wait: float = 1.0) -> None:
    """Close a connection from the mod so that it notices. Closing with its hello unread resets
    the connection, and the game's LuaSocket takes a reset for silence when it doesn't wait
    (`receive(0)`): on a death screen, where the mod sends nothing, it then believed for hours
    that it was connected and never called again (C50)."""
    with conn:
        conn.settimeout(wait)
        try:
            conn.recv(65536)                         # the hello
            conn.shutdown(socket.SHUT_WR)            # the mod reads this as closed...
            end = time.monotonic() + wait
            while conn.recv(65536) and time.monotonic() < end:
                pass                                 # ...and closes its side
        except OSError:
            pass


def press_space(port: int) -> str:
    """Press space in the window of the game that is connected to this port, and in no other
    (tools/press_space.ps1). Takes the focus for about a second. Returns what happened."""
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                            str(ROOT / "tools" / "press_space.ps1"), "-Port", str(port)],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)
    except (OSError, subprocess.SubprocessError) as e:
        return f"couldn't press space: {e}"
    return r.stdout.strip() or "couldn't press space"
