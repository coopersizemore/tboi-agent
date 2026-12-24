"""scripts/launch_game.ps1 with a stand-in for the game, which reads and writes options.ini and
log.txt the way the real one does. Nothing here touches the real game or its files."""

import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from bridge import games

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "launch_game.ps1"
STAND_IN = r"""
using System; using System.IO; using System.Text; using System.Threading;
public class P { public static void Main() {
  string dir = File.ReadAllText("savedir.txt").Trim(), ini = Path.Combine(dir, "options.ini");
  string text = File.ReadAllText(ini);
  bool cloud = text.Contains("SteamCloud=1") || File.Exists("stubborn.txt");
  string port = Environment.GetEnvironmentVariable("ISAAC_AGENT_PORT");
  File.WriteAllText("port-" + port + ".txt", Environment.GetEnvironmentVariable("SteamAppId"));
  File.WriteAllText(Path.Combine(dir, "log.txt"), "[INFO] - Loading PersistentData 1 from "
    + (cloud ? "SteamCloud!" : "local folder!") + "\n");
  for (int i = 0; i < 600 && !File.Exists("quit-" + port + ".txt"); i++) Thread.Sleep(100);
  File.WriteAllText(ini, text);                     // its settings, as it read them
} }
"""


@pytest.fixture(scope="module")
def stand_in(tmp_path_factory):
    exe = tmp_path_factory.mktemp("exe") / "isaac-stand-in.exe"
    src = exe.with_suffix(".cs")
    src.write_text(STAND_IN)
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    f"Add-Type -Path '{src}' -OutputAssembly '{exe}' "
                    "-OutputType ConsoleApplication"], check=True, stdin=subprocess.DEVNULL)
    return exe


class Laptop:
    def __init__(self, tmp: Path, exe: Path) -> None:
        self.dir, self.saves, self.notes = tmp / "game", tmp / "my saves", tmp / "notes"
        self.dir.mkdir()
        self.saves.mkdir()
        self.exe = self.dir / f"stand-in-{tmp.name[-12:]}.exe"     # its own process name
        shutil.copy(exe, self.exe)
        (self.dir / "savedir.txt").write_text(str(self.saves))
        self.ini = self.saves / "options.ini"
        self.ini.write_bytes(b"[Options]\r\nLanguage=0\r\nSteamCloud=1\r\nWindowWidth=960\r\n")
        self.first = self.ini.read_bytes()
        for n in (2, 3):
            (self.saves / f"persistentgamedata{n}.dat").write_bytes(b"save")

    def launch(self, *more: str) -> subprocess.CompletedProcess:
        out = self.dir / "out.txt"         # a file: the copies would keep a pipe open
        with open(out, "w") as f:
            r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                                str(SCRIPT), "-GameDir", str(self.dir), "-Exe", self.exe.name,
                                "-SaveDir", str(self.saves), "-Notes", str(self.notes),
                                "-Steam", "explorer", "-WaitSeconds", "1", "-ProofSeconds", "10",
                                "-Force", *more],
                               stdout=f, stderr=f, stdin=subprocess.DEVNULL, timeout=60)
        r.stdout = re.sub(r"\s+", " ", out.read_text(errors="replace"))
        return r

    def pid(self, n: int) -> int:
        return json.loads((self.notes / f"{n}.json").read_text())["pid"]

    def open(self) -> int:
        r = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {self.exe.name}", "/FO", "CSV",
                            "/NH"], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        return r.stdout.count(".exe")

    def quit(self) -> None:
        for port in games.PORTS.values():
            (self.dir / f"quit-{port}.txt").write_text("")


@pytest.fixture
def laptop(tmp_path, stand_in):
    x = Laptop(tmp_path, stand_in)
    yield x
    x.quit()
    end = time.time() + 10
    while x.open() and time.time() < end:
        time.sleep(0.2)


def _until(true, seconds=15.0):
    end = time.time() + seconds
    while not true() and time.time() < end:
        time.sleep(0.1)
    return true()


def test_the_script_has_the_same_numbers_as_the_code():
    text = SCRIPT.read_text()

    def table(name):
        body = re.search(rf"^\${name} = @{{(.+?)}}", text, re.M).group(1)
        return {int(a): int(b) for a, b in re.findall(r"(\d+) = (\d+)", body)}
    assert table("Ports") == games.PORTS and table("Slots") == games.SLOTS
    own = re.search(r"^\$OwnSaves = ([\d, ]+)", text, re.M).group(1)
    assert tuple(map(int, own.split(","))) == games.OWN_SAVES


def test_opens_four_and_leaves_the_settings_as_they_were(laptop):
    for n, port in games.PORTS.items():
        r = laptop.launch()
        assert r.returncode == 0 and f"Game {n} is open" in r.stdout, r.stdout
        assert f"SAVE SLOT {games.SLOTS[n]}" in r.stdout
        assert (laptop.dir / f"port-{port}.txt").read_text() == "250900"
        cloud = "local folder" not in (laptop.saves / "log.txt").read_text()
        assert cloud == (n not in games.OWN_SAVES)
        assert laptop.ini.read_bytes() == laptop.first
    assert laptop.open() == 4 and len({laptop.pid(n) for n in games.PORTS}) == 4
    r = laptop.launch()
    assert r.returncode and "All four" in r.stdout
    # Game 4 writes the settings it started with, Steam Cloud off, when it closes.
    (laptop.dir / f"quit-{games.PORTS[4]}.txt").write_text("")
    assert _until(lambda: laptop.open() == 3)
    time.sleep(0.5)
    assert _until(lambda: laptop.ini.read_bytes() == laptop.first)
    (laptop.dir / f"quit-{games.PORTS[4]}.txt").unlink()
    assert "Game 4 is open" in laptop.launch().stdout


def test_a_copy_that_uses_steams_saves_anyway_is_closed(laptop):
    (laptop.dir / "stubborn.txt").write_text("")
    r = laptop.launch("-Game", "3")
    assert r.returncode and "closed again" in r.stdout, r.stdout
    assert laptop.open() == 0 and not (laptop.notes / "3.json").exists()
    assert laptop.ini.read_bytes() == laptop.first


def test_needs_its_save_and_repairs_the_setting_for_game_1(laptop):
    (laptop.saves / "persistentgamedata2.dat").unlink()
    r = laptop.launch("-Game", "3")
    assert r.returncode and "tools.save_slots --extra same" in r.stdout
    laptop.ini.write_bytes(laptop.first.replace(b"SteamCloud=1", b"SteamCloud=0"))
    r = laptop.launch()
    assert "Game 1 is open" in r.stdout and laptop.ini.read_bytes() == laptop.first
