"""Folder names (tools/names.py) and completing old ones (tools/rename_data.py)."""

import json
import os
from pathlib import Path

import pytest

from eval import evalq
from eval.triage import find_session
from tools import names, rename_data

OLD = 1_700_000_000


def _results(root: Path, name: str, rows: list[dict], summary: str = "") -> Path:
    d = root / "eval" / "results" / name
    d.mkdir(parents=True)
    if rows:
        (d / "results.jsonl").write_text("\n".join(map(json.dumps, rows)))
    if summary:
        (d / "summary.md").write_text(summary)
    _age(d)
    return d


def _session(root: Path, name: str, kind: str = "eval") -> Path:
    d = root / "data" / kind / name
    d.mkdir(parents=True)
    (d / "raw.jsonl.gz").write_bytes(b"x")
    _age(d)
    return d


def _age(d: Path) -> None:
    for f in d.iterdir():
        os.utime(f, (OLD, OLD))
    os.utime(d, (OLD, OLD))


ROOM = {"challenge": "r001", "suite": "rooms-wide", "low_level": "ppo-x", "player": "bot"}
RUN = {"seed": "AAAA BBBB", "low_level": "ppo-x"}


def test_an_old_name_leads_to_the_completed_folder(tmp_path):
    new = tmp_path / "20260101-000000-ppo-x-endless"
    other = tmp_path / "20260101-000000-p8125-ppo-x-endless"
    new.mkdir()
    other.mkdir()
    assert names.find(tmp_path / "20260101-000000") == new
    assert names.find(tmp_path / "20260101-000000-ppo-x") == new
    assert names.find(tmp_path / "20260101-000000-p8125") == other      # the other game's
    gone = tmp_path / "20260101-000001"
    assert names.find(gone) == gone
    (tmp_path / "20260101-000000-ppo-y-endless").mkdir()                # two arms: don't guess
    assert names.find(tmp_path / "20260101-000000") == tmp_path / "20260101-000000"


def test_a_fighter_called_v25_is_not_a_reencoded_copy(tmp_path):
    for n in ("20260101-000000-ppo-x-play", "20260101-000000-ppo-x-play-v8", "20260102-000000-v25"):
        (tmp_path / n).mkdir()
    assert names.copy_of(tmp_path / "20260101-000000-ppo-x-play-v8") == "20260101-000000-ppo-x-play"
    assert names.copy_of(tmp_path / "20260102-000000-v25") is None


def test_rename_completes_names_and_undo_takes_them_back(tmp_path):
    rooms = _results(tmp_path, "20260101-000001-ppo-x", [ROOM])
    runs = _results(tmp_path, "20260102-000001-p8125", [RUN], "# Eval: deep\n")
    empty = _results(tmp_path, "20260103-000001-ppo-x", [])
    _session(tmp_path, "20260101-000002")
    _session(tmp_path, "20260102-000000-p8125")
    _session(tmp_path, "20260102-000000")                  # the other game: nobody's
    demo = _session(tmp_path, "20260101-000000", "demos")

    rename_data.main([], root=tmp_path)
    assert rooms.exists() and runs.exists()                # a dry run
    rename_data.main(["--apply"], root=tmp_path)
    got = {d.name for k in ("eval/results", "data/eval") for d in (tmp_path / k).iterdir()}
    assert got == {"20260101-000001-ppo-x-rooms-wide", "20260102-000001-p8125-ppo-x-deep",
                   empty.name, "20260101-000002-ppo-x-rooms-wide",
                   "20260102-000000-p8125-ppo-x-deep", "20260102-000000"}
    assert demo.exists()                                   # its name decides the data split
    assert rename_data.plan(tmp_path).moves == []
    # The log of an eval is still found, by the new and the old name.
    d = names.find(rooms)
    assert find_session(d, tmp_path / "data" / "eval").name == "20260101-000002-ppo-x-rooms-wide"

    rename_data.main(["--undo"], root=tmp_path)
    assert rooms.exists() and runs.exists() and not d.exists()


@pytest.mark.parametrize("alive", [True, False])
def test_rename_keeps_off_what_the_queue_uses(tmp_path, alive):
    done = _results(tmp_path, "20260101-000001-ppo-x", [ROOM])
    going = _results(tmp_path, "20260102-000001-ppo-x", [RUN])
    log = _session(tmp_path, "20260102-000002")
    home = tmp_path / "data" / "evalq"
    for jid, status, d in (("a", "done", done), ("b", "queued", going)):
        evalq.write_json(home / "jobs" / f"{jid}.json", {"id": jid, "order": 1})
        evalq.write_json(home / "state" / f"{jid}.json", {
            "status": status, "results": [d.relative_to(tmp_path).as_posix()]})
    if alive:
        import time
        evalq.write_json(home / "runner.json", {"time": time.time(), "state": "playing"})
    rename_data.main(["--apply"], root=tmp_path)
    assert going.exists() and log.exists()                 # the eval goes on into it
    job = evalq.Store(home, tmp_path).job("a")
    assert done.exists() == alive
    assert (tmp_path / job["results"][0] / "results.jsonl").exists()


def test_a_folder_in_use_is_left(tmp_path):
    d = _results(tmp_path, "20260101-000001-ppo-x", [ROOM])
    os.utime(d / "results.jsonl")
    assert rename_data.plan(tmp_path).moves == []
