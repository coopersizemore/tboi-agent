"""Re-encode a recorded session with the current encoder and schema.

Sessions keep every raw message from the mod (raw.jsonl.gz), so when the schema
or encoder changes, old recordings can be converted instead of re-recorded:

    python -m tools.reencode data/demos/<session>              # -> data/demos/<session>-v<N>
    python -m tools.reencode data/demos/<session> --out data/demos/new_name

The original session is never modified. Limits: a field the mod didn't send at
recording time can't be recovered. The encoder falls back to its default for it
(for example bombs recorded before schema v3 have no `age`, so it reads as 0).
The tool prints which fields were missing.
"""

from __future__ import annotations

import argparse
import shutil
from collections import Counter
from pathlib import Path

from bridge import schema as S
from bridge.encode import Encoder
from bridge.logger import DemoLogger, read_raw
from bridge.server import event_effects
from tools.names import folder

# Raw fields that newer encoders use and older mods may not have sent.
EXPECTED_FIELDS = {
    "bombs": ("age", "radius_mult"),
}


def reencode(session: Path, out: Path) -> dict:
    """Rebuild `out` from `session`'s raw log. Returns a summary."""
    records = list(read_raw(session))
    if not records:
        raise SystemExit(f"no raw messages in {session}")

    # Actions the bridge sent in control mode, by position in the log: each obs
    # is answered by the next outgoing act for the same frame.
    act_after: dict[int, dict] = {}
    pending: dict[int, int] = {}   # frame -> index of the control obs waiting for its act
    for i, rec in enumerate(records):
        m = rec["msg"]
        if rec["dir"] == "in" and m.get("t") == "obs" and m.get("mode") == "control":
            pending[m.get("frame")] = i
        elif rec["dir"] == "out" and m.get("t") == "act" and m.get("frame") in pending:
            act_after[pending.pop(m["frame"])] = m

    writer = DemoLogger(out.parent, session=out.name, write_raw=False)
    shutil.copyfile(session / "raw.jsonl.gz", out / "raw.jsonl.gz")

    encoder = Encoder()
    episode, prev = 0, (0, 0)
    missing: Counter = Counter()
    unanswered = 0
    for i, rec in enumerate(records):
        m = rec["msg"]
        if rec["dir"] != "in":
            continue
        t = m.get("t")
        if t == "hello":
            encoder.reset()
        elif t == "event":
            new_episode, reset_encoder = event_effects(m)
            if new_episode:
                episode += 1
                prev = (0, 0)
            if reset_encoder:
                encoder.reset()
        elif t == "obs":
            for key, fields in EXPECTED_FIELDS.items():
                for item in m.get(key, []):
                    for f in fields:
                        if f not in item:
                            missing[f"{key}.{f}"] += 1
            obs, _ = encoder.encode(m, prev)
            control = m.get("mode") == "control"
            if control:
                act = act_after.get(i)
                if act is None:
                    unanswered += 1   # timed out: the mod applied a no-op
                    move, shoot = 0, 0
                else:
                    move, shoot = int(act["move"]), int(act["shoot"])
            else:
                move, shoot = S.input_bits_to_action(int(m.get("human", 0)))
            writer.log_step(obs, (move, shoot, 0), {
                "frame": m.get("frame", 0), "step": m.get("step", 0), "episode": episode,
                "room_idx": m.get("room", {}).get("idx", 0), "human": m.get("human", 0),
                "control": control, "timeout": bool(m.get("timeout")), "wall": rec["wall"],
            })
            prev = (move, shoot)
    writer.close()
    return {"steps": writer.steps, "episodes": episode, "missing": dict(missing),
            "unanswered_control_steps": unanswered}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Re-encode a session with the current schema")
    ap.add_argument("session", type=folder)
    ap.add_argument("--out", type=Path, help="output session dir (default <session>-v<N>)")
    ap.add_argument("--force", action="store_true", help="overwrite an existing output dir")
    args = ap.parse_args(argv)

    session = args.session.resolve()
    out = (args.out or session.with_name(f"{session.name}-v{S.SCHEMA_VERSION}")).resolve()
    if out == session:
        raise SystemExit("output must differ from the input session")
    if out.exists():
        if not args.force:
            raise SystemExit(f"{out} exists (use --force to overwrite)")
        shutil.rmtree(out)

    summary = reencode(session, out)
    print(f"wrote {summary['steps']} steps to {out} with schema v{S.SCHEMA_VERSION} "
          f"({summary['episodes']} new runs started during the session)")
    if summary["missing"]:
        print("fields not in the original recording (encoder defaults used): "
              + ", ".join(f"{k} x{v}" for k, v in summary["missing"].items()))
    if summary["unanswered_control_steps"]:
        print(f"{summary['unanswered_control_steps']} control steps had no action "
              "(timeouts); logged as no-op")


if __name__ == "__main__":
    main()
