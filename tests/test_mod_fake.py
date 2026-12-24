"""The real mod (mod/*.lua) in a fake game under Lua 5.3 and 5.4, wired to the real Bridge.

The harness lives with the modding skill (.claude/skills/isaac-modding-api/scripts/
fake_game.py, also runnable by hand). It needs lupa and the installed game's
enums.lua, so it's skipped where either is missing (WSL, CI).
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT / ".claude" / "skills" / "isaac-modding-api" / "scripts" / "fake_game.py"


def _harness():
    spec = importlib.util.spec_from_file_location("fake_game", HARNESS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("ver", ["lua53", "lua54"])
def test_mod_runs_in_a_fake_game(ver, tmp_path, monkeypatch):
    pytest.importorskip(f"lupa.{ver}")
    monkeypatch.chdir(ROOT)                    # the harness loads mod/main.lua by relative path
    fg = _harness()
    if not Path(fg.GAME_SCRIPTS, "enums.lua").exists():
        pytest.skip("the game's resources/scripts aren't installed here")
    lines = fg.run_version(ver, str(tmp_path))
    assert lines[0].startswith(f"{ver}: OK")
    fg.check_port(ver)
