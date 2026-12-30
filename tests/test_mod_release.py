"""tools/mod_release.py and scripts/install_mod.ps1, on a temporary repo and game folder.
Nothing here touches the real game."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tools import mod_release as M

REPO = Path(__file__).resolve().parents[1]
windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t",
                           *args], check=True, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL).stdout


def commit(root: Path, files: dict[str, str | None]) -> str:
    for name, text in files.items():
        path = root / name
        if text is None:
            path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    git(root, "add", "-A")
    git(root, "commit", "-qm", "c")
    return git(root, "rev-parse", "--short", "HEAD").strip()


def main_lua(version: str) -> str:
    return f'local SCHEMA_VERSION = 8\nlocal MOD_VERSION = "{version}"   -- 0.0.1: old\n'


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q")
    (root / ".gitignore").write_text("data/\n__pycache__/\n")
    commit(root, {"mod/main.lua": main_lua("1.0.0"), "mod/old.lua": "old",
                  "mod/sub/deep.lua": "deep"})
    return root


def files(folder: Path) -> list[str]:
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*"))


def test_installs_the_commit_not_the_working_tree(repo):
    (repo / "mod" / "main.lua").write_text("uncommitted")
    (repo / "mod" / "untracked.lua").write_text("x")
    info = M.install(root=repo)
    dest = repo / "data" / "mod"
    assert files(dest) == ["main.lua", "old.lua", "release.json", "sub", "sub/deep.lua"]
    assert "1.0.0" in (dest / "main.lua").read_text()
    assert info == M.installed(repo)
    assert (info["mod_version"], info["schema_version"]) == ("1.0.0", 8)


def test_update_and_go_back_keep_the_folder_and_the_games_own_files(repo):
    first = M.install(root=repo)["commit"]
    dest = repo / "data" / "mod"
    (dest / "disable.it").write_text("")
    inode = dest.stat().st_ino
    commit(repo, {"mod/main.lua": main_lua("1.1.0"), "mod/old.lua": None,
                  "mod/sub/deep.lua": None, "mod/new.lua": "new"})
    assert M.install(root=repo)["mod_version"] == "1.1.0"
    assert files(dest) == ["disable.it", "main.lua", "new.lua", "release.json"]
    assert dest.stat().st_ino == inode
    assert M.mod_version(first, repo) == "1.0.0"
    assert M.install(first, root=repo)["commit"] == first
    assert "old.lua" in files(dest) and "new.lua" not in files(dest)
    assert [p.name for p in dest.parent.iterdir()] == ["mod"]      # no staging left


def test_an_interrupted_install_reads_as_none_and_has_whole_files(repo, monkeypatch):
    M.install(root=repo)
    dest = repo / "data" / "mod"
    commit(repo, {"mod/main.lua": main_lua("1.1.0"), "mod/old.lua": "newer"})
    real, calls = os.replace, []

    def dies_on_the_second(src, dst):
        calls.append(dst)
        if len(calls) == 2:
            raise KeyboardInterrupt
        real(src, dst)

    monkeypatch.setattr(os, "replace", dies_on_the_second)
    with pytest.raises(KeyboardInterrupt):
        M.install(root=repo)
    assert M.installed(repo) is None
    assert (dest / "main.lua").read_text() == main_lua("1.0.0")     # main.lua goes last
    assert [p.name for p in dest.parent.iterdir()] == ["mod"]


def test_a_bad_commit_changes_nothing(repo):
    info = M.install(root=repo)
    with pytest.raises(ValueError):
        M.install("nonsense", root=repo)
    assert M.installed(repo) == info


@windows
def test_install_script_links_switches_and_refuses(repo, tmp_path):
    (repo / "scripts").mkdir()
    (repo / "tools").mkdir()
    for name in ("scripts/install_mod.ps1", "tools/__init__.py", "tools/mod_release.py"):
        shutil.copy(REPO / name, repo / name)
    commit(repo, {})
    game = tmp_path / "game"
    link = game / "mods" / "isaac_agent"
    link.parent.mkdir(parents=True)
    release, checkout = repo / "data" / "mod", repo / "mod"

    def run(*more: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
             str(repo / "scripts" / "install_mod.ps1"), "-GameDir", str(game),
             "-Python", sys.executable, *more],
            capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)

    def points_at(folder: Path) -> bool:
        return os.path.samefile(link, folder)

    p = run()                                                       # fresh
    assert p.returncode == 0, p.stdout + p.stderr
    assert points_at(release) and M.installed(repo)
    assert M.loads(game, repo)[0] == "release"
    assert "Already linked" in run().stdout
    p = run("-Dev")
    assert p.returncode == 0 and points_at(checkout), p.stdout + p.stderr
    assert M.loads(game, repo)[0] == "checkout"
    assert (release / "main.lua").exists()                          # only the link went
    p = run()
    assert p.returncode == 0 and points_at(release), p.stdout + p.stderr
    assert (checkout / "main.lua").exists()
    assert "game loads: the release folder" in M.status(repo, game)
    p = run("-Uninstall")
    assert p.returncode == 0 and not os.path.lexists(link), p.stdout + p.stderr
    assert (release / "main.lua").exists()
    assert M.loads(game, repo)[0] == "none"

    elsewhere = tmp_path / "elsewhere"                              # unknown target
    elsewhere.mkdir()
    (elsewhere / "keep.txt").write_text("x")
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(elsewhere)], check=True,
                   capture_output=True, stdin=subprocess.DEVNULL)
    for more in ((), ("-Dev",)):
        assert run(*more).returncode != 0 and points_at(elsewhere)
    assert M.loads(game, repo)[0] == "other"
    assert run("-Uninstall").returncode == 0                        # removes the link only
    assert (elsewhere / "keep.txt").exists()

    link.mkdir()                                                    # a real folder
    (link / "keep.txt").write_text("x")
    for more in ((), ("-Dev",), ("-Uninstall",)):
        assert run(*more).returncode != 0
    assert (link / "keep.txt").exists()
    assert M.loads(game, repo)[0] == "folder"
