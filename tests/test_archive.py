"""tools/archive.py: what the current schema can't use moves to _archive/, nothing else."""

from __future__ import annotations

import json

import numpy as np

from agent import policy_net as net
from bridge import schema as S
from tools import archive

V = S.SCHEMA_VERSION
OLD = 5                                                # before a change that isn't appended


def _policy(path, schema):
    arch = net.Arch(trunk=(8,), vec_hidden=4, ent_hidden=4, tile_hidden=4, conv=(2, 2))
    net.save(path, net.init_params(arch, 0), net.identity_stats(), arch)
    if schema != V:                                    # rewrite the descriptor's schema
        with np.load(path) as z:
            arrays = {k: z[k] for k in z.files}
        desc = json.loads(str(arrays["descriptor"]))
        desc["schema_version"] = schema
        arrays["descriptor"] = np.array(json.dumps(desc))
        np.savez(path, **arrays)


def _tree(root):
    runs = root / "runs"
    _policy(runs / "old" / "policy.npz", OLD)        # past a non-appending change
    (runs / "old.log").write_text("log")
    _policy(runs / "upgradable" / "policy.npz", V - 1)  # only short of appended features
    _policy(runs / "current" / "policy.npz", V)
    (runs / "training").mkdir()                        # no policy yet: stays
    for name, v in (("bc-old", V - 1), ("bc-new", V)):
        (root / "data" / "bc" / name).mkdir(parents=True)
        (root / "data" / "bc" / name / "summary.json").write_text(
            json.dumps({"schema_version": v}))
    demos = root / "data" / "demos"
    for name in ("20261216-011630", f"20261216-011630-v{V - 1}", f"20261216-011630-v{V}",
                 f"20261217-000000-v{V - 1}"):         # last: original gone, so it stays
        (demos / name).mkdir(parents=True)


def test_plan_picks_only_what_the_schema_cant_use(tmp_path):
    _tree(tmp_path)
    got = {mv.src.relative_to(tmp_path).as_posix(): mv.dst.relative_to(tmp_path).as_posix()
           for mv in archive.plan(tmp_path)}
    assert got == {
        "runs/old": f"runs/_archive/schema-v{OLD}/old",
        "data/bc/bc-old": f"data/bc/_archive/schema-v{V - 1}/bc-old",
        f"data/demos/20261216-011630-v{V - 1}":
            f"data/demos/_archive/20261216-011630-v{V - 1}",
    }


def test_copies_from_a_second_game_are_matched_to_their_own_original(tmp_path):
    demos = tmp_path / "data" / "demos"
    copy = f"20260101-000000-p8125-v{V - 1}"
    (demos / "20260101-000000").mkdir(parents=True)
    (demos / copy).mkdir()
    assert archive.plan(tmp_path) == []            # the other game's session isn't its original
    (demos / "20260101-000000-p8125").mkdir()
    assert [mv.src.name for mv in archive.plan(tmp_path)] == [copy]


def test_apply_moves_logs_and_is_idempotent(tmp_path, capsys):
    _tree(tmp_path)
    assert len(archive.main([], root=tmp_path)) == 3   # dry run: nothing moves
    assert (tmp_path / "runs" / "old").is_dir()
    archive.main(["--apply"], root=tmp_path)
    dst = tmp_path / "runs" / "_archive" / f"schema-v{OLD}"
    assert (dst / "old" / "policy.npz").exists() and (dst / "old.log").exists()
    assert not (tmp_path / "runs" / "old").exists()
    assert (tmp_path / "runs" / "current").is_dir() and (tmp_path / "runs" / "training").is_dir()
    entries = [json.loads(x) for x in
               (tmp_path / "runs" / "_archive" / "MANIFEST.jsonl").read_text().splitlines()]
    assert entries[0]["from"] == "runs/old" and entries[0]["also"] == ["old.log"]
    assert "commit" in entries[0]["git"]
    assert archive.main(["--apply"], root=tmp_path) == []   # _archive itself is skipped
    assert "nothing to move" in capsys.readouterr().out
