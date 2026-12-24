"""The copies of the game that can be open at once (docs/two-games.md).

Each has its own bridge port and its own save slot. Slot 1 is the user's own and never the
bot's. scripts/launch_game.ps1 opens them and notes game 2's process id in data/games/.
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
from pathlib import Path

from bridge.schema import DEFAULT_PORT

ROOT = Path(__file__).resolve().parent.parent
PORTS = {1: DEFAULT_PORT, 2: 8125}          # 8124 is the eval queue's lock
SLOTS = {1: 2, 2: 3}                        # game -> save slot
EXE = "isaac-ng.exe"


def game_port(text: str) -> int:
    """argparse type of `--game`: the port of game 1 or 2."""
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


def in_a_run(port: int, wait: float = 6.0) -> bool:
    """Listen for a moment: the mod calls every few seconds once a run is on."""
    try:
        with socket.create_server(("127.0.0.1", port)) as s:
            s.settimeout(wait)
            s.accept()[0].close()
            return True
    except OSError:                                  # nobody called, or the port is taken
        return False
