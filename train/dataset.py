"""Behavior-cloning dataset: human demo sessions -> (observation, action) arrays (SPEC §12.2).

    python -m train.dataset data/demos                       # every session under data/demos
    python -m train.dataset data/demos/20261216-234922 ... --name first
    -> data/bc/<name>/{train,val}.npz, summary.json, summary.md

NumPy only (no JAX), so it runs on Windows and in WSL.

What's kept (M3 decisions, SPEC §16):
- Only steps the **low level** would own: the room controller's COMBAT and WAIT
  modes, computed offline with the same `World` and `fight_mode` the live agent
  uses. `mode` says which (WAIT steps' shoot label is the human's, but the live
  agent ignores the policy's shoot there; training can mask it).
- Only **human** steps, no timeouts, and only once the room grid is known.
  Human steps are record-mode play (`source` 0, "demo") and takeover overrides
  in control mode (`source` 1, "correction": the act carries `takeover: true`,
  bridge/server.py). Corrections are the DAgger data (SPEC §12.4): states the
  agent reached, labeled by the human; train.bc can weight them up.
- Sessions recorded with mod 0.2 or newer (older ones lack the raw fields the
  v5 encoder reads), unless `--allow-old`.

Observations are encoded from each session's raw log with the current encoder,
so the dataset always matches the current schema and re-encoding first is never
needed. Re-encoded copies (`<ts>-v5`) hold the same raw log and are skipped as
duplicates.

Splits are by **room visit** (session + episode + the n-th room entered in
that run), never by frame: a visit goes to val when a hash of its id falls under
`--val-pct`, so adding sessions never moves an existing visit between splits.
Whole runs were too coarse: free play gives one run per game (1.6k-13k samples
each, 6 runs in the first 52k samples), so holding out runs gave val sets of
0-25% of the data, all from one game or all from room-eval challenges. Room
visits are a few hundred samples each, so the hash lands near the target share
and every session contributes. Frames of one fight never straddle the split.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from agent.room_controller import LOW_LEVEL_MODES, fight_mode, new_room_state
from agent.world import World
from bridge import schema as S
from bridge.encode import Encoder
from bridge.logger import read_raw
from bridge.server import event_effects

MIN_MOD_VERSION = (0, 2, 0)
MODES = LOW_LEVEL_MODES                     # index stored in `mode`: 0 combat, 1 wait
SOURCES = ("demo", "correction")            # index stored in `source`
HALF_KEYS = ("tiles",)                      # 0/1 channels and `spikes_flip`: stored as float16
OUT_ROOT = Path("data/bc")


# --------------------------------------------------------------------------- sessions

def find_sessions(paths: list[Path]) -> list[Path]:
    """Session dirs (holding raw.jsonl.gz) among `paths` and their direct children."""
    out = []
    for p in paths:
        if (p / "raw.jsonl.gz").exists():
            out.append(p)
        elif p.is_dir():
            out.extend(sorted(c for c in p.iterdir() if (c / "raw.jsonl.gz").exists()))
        else:
            raise SystemExit(f"not a session or a folder of sessions: {p}")
    return out


def _raw_identity(session: Path) -> str:
    """Same raw log -> same id (re-encoded copies keep the original raw log)."""
    raw = session / "raw.jsonl.gz"
    h = hashlib.sha1(str(raw.stat().st_size).encode())
    with open(raw, "rb") as f:
        h.update(f.read(1 << 16))
    return h.hexdigest()


def _version(s: str | None) -> tuple[int, ...]:
    try:
        return tuple(int(x) for x in str(s).split("."))
    except ValueError:
        return (0,)


def is_val_unit(unit_id: str, val_pct: float) -> bool:
    """`unit_id` is a room visit, "<session>/<episode>/<visit>"."""
    h = int(hashlib.sha1(unit_id.encode()).hexdigest()[:8], 16)
    return (h % 10000) < val_pct * 100


# --------------------------------------------------------------------------- extraction

@dataclass
class SessionSamples:
    name: str
    mod_version: str | None
    obs: dict[str, list] = field(default_factory=lambda: {k: [] for k in S.OBS_SPEC})
    move: list[int] = field(default_factory=list)
    shoot: list[int] = field(default_factory=list)
    mode: list[int] = field(default_factory=list)
    source: list[int] = field(default_factory=list)
    episode: list[int] = field(default_factory=list)
    visit: list[int] = field(default_factory=list)      # n-th room entered in the episode
    frame: list[int] = field(default_factory=list)
    dropped: Counter = field(default_factory=Counter)   # why steps were not kept
    steps: int = 0
    corrections: int = 0                                # takeover steps seen (kept or not)


def extract_session(session: Path) -> SessionSamples:
    """Walk one session's raw log: encode every obs, label it, keep low-level human steps."""
    out = SessionSamples(session.name, None)
    encoder, world = Encoder(), World()
    room_state = new_room_state(-1, 0)
    episode, visit, prev = 0, 0, (0, 0)
    pending = None            # a control step waiting for its act (a takeover makes it a label)

    def label(m: dict, obs: dict, info, move: int, shoot: int, source: int) -> None:
        nonlocal room_state, visit
        step = int(m.get("step", out.steps))
        mode = None
        if world.grid_ok:
            if world.room_id != room_state.room_id:
                room_state = new_room_state(world.room_id, step)
                visit += 1
            mode = fight_mode(world, room_state, step)
        if m.get("timeout"):
            out.dropped["timeout"] += 1
        elif not world.grid_ok or info.grid_missing:
            out.dropped["no_grid"] += 1
        elif mode not in MODES:
            out.dropped[f"mode_{mode or 'mid'}"] += 1
        else:
            for k in S.OBS_SPEC:
                out.obs[k].append(obs[k])
            out.move.append(move)
            out.shoot.append(shoot)
            out.mode.append(MODES.index(mode))
            out.source.append(source)
            out.episode.append(episode)
            out.visit.append(visit)
            out.frame.append(int(m.get("frame", 0)))

    for rec in read_raw(session):
        m = rec["msg"]
        t = m.get("t")
        if rec["dir"] != "in":
            if t == "act":        # the reply to a control step: the next step's prev
                prev = (int(m.get("move", 0)), int(m.get("shoot", 0)))
                if pending is not None and m.get("frame") == pending[0].get("frame"):
                    if m.get("takeover"):     # the human overrode the agent: a correction
                        out.corrections += 1
                        label(*pending, prev[0], prev[1], SOURCES.index("correction"))
                    else:                     # the agent acted: not a label
                        out.dropped["agent_control"] += 1
                    pending = None
            continue
        if pending is not None:   # a control step that got no act (timeout, disconnect)
            out.dropped["agent_control"] += 1
            pending = None
        if t == "hello":
            out.mod_version = m.get("mod_version")
            encoder.reset()
        elif t == "event":
            new_episode, reset_encoder = event_effects(m)
            if new_episode:
                episode += 1
                visit = 0
                prev = (0, 0)
                world.reset()
                room_state = new_room_state(-1, 0)
            if reset_encoder:
                encoder.reset()
        elif t == "obs" and "player" in m:
            out.steps += 1
            obs, info = encoder.encode(m, prev)
            world.update(m)
            if m.get("mode") == "control":
                prev = (0, 0)         # replaced by the outgoing act; stays a no-op on a timeout
                pending = (m, obs, info)
                continue
            move, shoot = S.input_bits_to_action(int(m.get("human", 0)))
            label(m, obs, info, move, shoot, SOURCES.index("demo"))
            prev = (move, shoot)
    if pending is not None:
        out.dropped["agent_control"] += 1
    return out


# --------------------------------------------------------------------------- assembly

def _unit(ss: SessionSamples, i: int) -> str:
    return f"{ss.name}/{ss.episode[i]}/{ss.visit[i]}"


def _stack(parts: list[tuple[SessionSamples, list[int]]]) -> dict[str, np.ndarray]:
    """Rows `idx` of each session, plus run and room-visit indices into `runs`/`rooms`."""
    arrays: dict[str, np.ndarray] = {}
    for k, (shape, dtype) in S.OBS_SPEC.items():
        rows = [np.asarray(ss.obs[k][i]) for ss, idx in parts for i in idx]
        dt = np.float16 if k in HALF_KEYS else dtype
        arrays[f"obs/{k}"] = (np.stack(rows).astype(dt) if rows
                              else np.zeros((0, *shape), dt))
    runs: list[str] = []
    rooms: list[str] = []
    run_idx, room_idx = [], []
    for ss, idx in parts:
        for i in idx:
            rid, uid = f"{ss.name}/{ss.episode[i]}", _unit(ss, i)
            if not runs or runs[-1] != rid:
                runs.append(rid)
            if not rooms or rooms[-1] != uid:
                rooms.append(uid)
            run_idx.append(len(runs) - 1)
            room_idx.append(len(rooms) - 1)

    def col(name: str, dtype) -> np.ndarray:
        return np.array([getattr(ss, name)[i] for ss, idx in parts for i in idx], dtype)

    arrays["act/move"] = col("move", np.int8)
    arrays["act/shoot"] = col("shoot", np.int8)
    arrays["mode"] = col("mode", np.int8)
    arrays["source"] = col("source", np.int8)
    arrays["frame"] = col("frame", np.int32)
    arrays["run"] = np.array(run_idx, np.int32)
    arrays["room"] = np.array(room_idx, np.int32)
    arrays["schema_version"] = np.array(S.SCHEMA_VERSION, np.int32)
    arrays["runs"] = np.array(runs)
    arrays["rooms"] = np.array(rooms)
    return arrays


def build(sessions: list[Path], val_pct: float = 15.0, allow_old: bool = False
          ) -> tuple[dict[str, dict[str, np.ndarray]], dict]:
    """Returns ({"train": arrays, "val": arrays}, summary)."""
    seen: dict[str, str] = {}
    skipped: dict[str, str] = {}
    extracted: list[SessionSamples] = []
    for s in sessions:
        ident = _raw_identity(s)
        if ident in seen:
            skipped[s.name] = f"same raw log as {seen[ident]}"
            continue
        seen[ident] = s.name
        ss = extract_session(s)
        if not allow_old and _version(ss.mod_version) < MIN_MOD_VERSION:
            skipped[s.name] = f"mod {ss.mod_version} < 0.2 (lacks v5 raw fields; --allow-old)"
            continue
        extracted.append(ss)

    units = sorted({_unit(ss, i) for ss in extracted for i in range(len(ss.move))})
    val_units = {u for u in units if is_val_unit(u, val_pct)}
    if not val_units and len(units) >= 2 and val_pct > 0:
        # Too few room visits for the hash to pick one: take the one with the lowest hash.
        val_units = {min(units, key=lambda u: hashlib.sha1(u.encode()).hexdigest())}
    elif len(val_units) == len(units) >= 2:
        # ...or it picked all of them: keep the one with the highest hash for training.
        val_units.discard(max(units, key=lambda u: hashlib.sha1(u.encode()).hexdigest()))
    parts: dict[str, list[tuple[SessionSamples, list[int]]]] = {"train": [], "val": []}
    per_session = []
    for ss in extracted:
        is_val = [_unit(ss, i) in val_units for i in range(len(ss.move))]
        val_idx = [i for i, v in enumerate(is_val) if v]
        train_idx = [i for i, v in enumerate(is_val) if not v]
        parts["train"].append((ss, train_idx))
        parts["val"].append((ss, val_idx))
        per_session.append({
            "name": ss.name, "mod_version": ss.mod_version, "steps": ss.steps,
            "kept": len(ss.move), "dropped": dict(ss.dropped),
            "corrections": sum(ss.source),
            "runs": len({ss.episode[i] for i in range(len(ss.move))}),
            "rooms": {sp: len({_unit(ss, i) for i in idx})
                      for sp, idx in (("train", train_idx), ("val", val_idx))},
            "samples": {"train": len(train_idx), "val": len(val_idx)},
        })

    data = {sp: _stack(parts[sp]) for sp in ("train", "val")}
    summary = {
        "schema_version": S.SCHEMA_VERSION,
        "built": time.strftime("%Y-%m-%d %H:%M:%S"),
        "val_pct": val_pct,
        "split_unit": "room visit",
        "sessions": per_session,
        "skipped_sessions": skipped,
        "splits": {sp: split_summary(d) for sp, d in data.items()},
    }
    return data, summary


def split_summary(d: dict[str, np.ndarray]) -> dict:
    n = len(d["act/move"])
    mode = Counter(MODES[i] for i in d["mode"].tolist())
    return {
        "samples": n,
        "runs": len(d["runs"]),
        "rooms": len(d["rooms"]),
        "modes": dict(mode),
        "sources": dict(Counter(SOURCES[i] for i in d["source"].tolist())),
        "move": _balance(d["act/move"], S.MOVE),
        "shoot": _balance(d["act/shoot"], S.SHOOT),
        "shoot_combat_only": _balance(d["act/shoot"][d["mode"] == 0], S.SHOOT),
    }


def _balance(a: np.ndarray, names: tuple[str, ...]) -> dict[str, float]:
    counts = np.bincount(a.astype(np.int64), minlength=len(names)) if len(a) else np.zeros(
        len(names), np.int64)
    total = max(int(counts.sum()), 1)
    return {name: round(int(c) / total, 4) for name, c in zip(names, counts, strict=True)}


# --------------------------------------------------------------------------- io

def save(out: Path, data: dict[str, dict[str, np.ndarray]], summary: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for split, arrays in data.items():
        np.savez_compressed(out / f"{split}.npz", **arrays)
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (out / "summary.md").write_text(summary_markdown(summary), encoding="utf-8")


def load_split(path: Path | str) -> dict[str, np.ndarray]:
    """Load train.npz / val.npz with observations back in their schema dtypes."""
    with np.load(path) as z:
        d = {k: z[k] for k in z.files}
    if int(d["schema_version"]) != S.SCHEMA_VERSION:
        raise ValueError(f"{path} is schema v{int(d['schema_version'])}, code is "
                         f"v{S.SCHEMA_VERSION}: rebuild the dataset")
    for k, (_, dtype) in S.OBS_SPEC.items():
        d[f"obs/{k}"] = d[f"obs/{k}"].astype(dtype, copy=False)
    if "source" not in d:          # datasets built before takeover: all demos
        d["source"] = np.zeros(len(d["act/move"]), np.int8)
    return d


def summary_markdown(s: dict) -> str:
    lines = [f"# BC dataset (schema v{s['schema_version']}, built {s['built']})", ""]
    lines += ["| split | samples | runs | room visits | combat | wait | corrections |",
              "|---|---|---|---|---|---|---|"]
    for sp, d in s["splits"].items():
        lines.append(f"| {sp} | {d['samples']} | {d['runs']} | {d['rooms']} | "
                     f"{d['modes'].get('combat', 0)} | {d['modes'].get('wait', 0)} | "
                     f"{d.get('sources', {}).get('correction', 0)} |")
    for head in ("move", "shoot", "shoot_combat_only"):
        lines += ["", f"**{head}** (fraction of samples, train / val)", ""]
        names = list(s["splits"]["train"][head])
        lines.append("| " + " | ".join(names) + " |")
        lines.append("|" + "---|" * len(names))
        for sp in ("train", "val"):
            lines.append("| " + " | ".join(f"{s['splits'][sp][head][k]:.3f}" for k in names)
                         + " |")
    lines += ["", "## Sessions", "",
              "| session | mod | steps | kept | corrections | runs | val rooms | val samples "
              "| dropped |",
              "|---|---|---|---|---|---|---|---|---|"]
    for ss in s["sessions"]:
        dropped = ", ".join(f"{k} {v}" for k, v in sorted(ss["dropped"].items()))
        rooms = ss["rooms"]["train"] + ss["rooms"]["val"]
        share = ss["samples"]["val"] / max(ss["kept"], 1)
        lines.append(f"| {ss['name']} | {ss['mod_version']} | {ss['steps']} | {ss['kept']} | "
                     f"{ss.get('corrections', 0)} | {ss['runs']} | {ss['rooms']['val']}/{rooms} | "
                     f"{ss['samples']['val']} ({share:.0%}) | {dropped} |")
    if s["skipped_sessions"]:
        lines += ["", "Skipped: " + "; ".join(f"{k} ({v})"
                                              for k, v in s["skipped_sessions"].items())]
    lines += ["", f"Split by {s.get('split_unit', 'run')}, {s['val_pct']:g}% held out by hash."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Build a BC dataset from demo sessions")
    ap.add_argument("paths", nargs="+", type=Path,
                    help="session dirs, or folders of sessions (e.g. data/demos)")
    ap.add_argument("--name", default=None, help="output name under data/bc (default: timestamp)")
    ap.add_argument("--out-root", type=Path, default=OUT_ROOT)
    ap.add_argument("--val-pct", type=float, default=15.0,
                    help="share of room visits held out")
    ap.add_argument("--allow-old", action="store_true", help="include mod < 0.2 sessions")
    args = ap.parse_args(argv)

    sessions = find_sessions(args.paths)
    if not sessions:
        raise SystemExit("no sessions found")
    data, summary = build(sessions, args.val_pct, args.allow_old)
    out = args.out_root / (args.name or time.strftime("%Y%m%d-%H%M%S"))
    save(out, data, summary)
    print(summary_markdown(summary))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
