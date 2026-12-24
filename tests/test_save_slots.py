"""tools/save_slots.py on made-up saves: slot 1 is never written, everything can be undone."""

import struct

import pytest

from tools import save_slots as T


def _save(have: int, tail: bytes = b"stats") -> bytes:
    ach = bytes([0]) + b"\x01" * have + b"\x00" * (641 - have)
    d = T.HEADER + b"\x12\x34\x56\x78" + struct.pack("<3I", 1, 642, 642) + ach + tail + bytes(4)
    return d[:-4] + struct.pack("<I", T.checksum(d))


@pytest.fixture
def folder(tmp_path):
    f = tmp_path / "remote"
    f.mkdir()
    for n, have in ((1, 521), (2, 0), (3, 0)):
        (f / T.NAME.format(n)).write_bytes(_save(have))
    (f / T.RUN.format(1)).write_bytes(b"my run")
    return f


def _have(folder, n):
    data = (folder / T.NAME.format(n)).read_bytes()
    T.check(data)
    return sum(T.achievements(data))


@pytest.mark.parametrize("how, want", [("same", 521), ("all", 641)])
def test_fills_the_bots_slots_and_can_undo_it(folder, tmp_path, how, want):
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    saved = T.fill(folder, how, backups=tmp_path / "b")
    assert [_have(folder, n) for n in (1, 2, 3)] == [521, want, want]
    own = (T.NAME.format(1), T.RUN.format(1))
    assert all((folder / n).read_bytes() == before[n] for n in own)
    data = (folder / T.NAME.format(2)).read_bytes()
    assert T.achievements(data)[0] == 0 and data[-9:-4] == b"stats"   # only the unlocks change
    (folder / T.RUN.format(2)).write_bytes(b"the bot's run")
    saved.rename(tmp_path / "first")                  # backups are named by the second
    T.restore(folder, tmp_path / "first", backups=tmp_path / "b")
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before


def test_a_used_slot_or_a_damaged_save_is_left_alone(folder, tmp_path):
    two = folder / T.NAME.format(2)
    two.write_bytes(_save(3))
    with pytest.raises(ValueError, match="achievements of its own"):
        T.fill(folder, "all", backups=tmp_path / "b")
    one = folder / T.NAME.format(1)
    one.write_bytes(one.read_bytes()[:-6] + b"??" + one.read_bytes()[-4:])
    with pytest.raises(ValueError, match="checksum"):
        T.fill(folder, "all", replace=True, backups=tmp_path / "b")
    assert _have(folder, 2) == 3 and _have(folder, 3) == 0 and not (tmp_path / "b").exists()


def test_refuses_while_the_game_is_open(folder, monkeypatch):
    monkeypatch.setattr(T, "running", lambda: ["isaac-ng.exe"])
    with pytest.raises(SystemExit, match="close isaac-ng.exe"):
        T.main(["--unlock", "all", "--folder", str(folder)])
    assert _have(folder, 2) == 0
