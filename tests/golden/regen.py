"""Regenerate expected arrays for the golden tests.

Each `<name>.json` holds a list of raw messages from the mod (as logged). Its
expected output `<name>.npz` holds the stacked encoded observations.

Run only after an intentional encoder or schema change, and review the diff:

    python -m tests.golden.regen            # all cases
    python -m tests.golden.regen synthetic_1x1

A full regen then archives what the code's schema can't use any more (runs,
BC datasets, re-encoded session copies on another schema: `tools.archive`).
`--no-archive` skips that.

To add a real case, copy a few consecutive `obs` messages from a session's
raw.jsonl.gz into a new .json file (the first one must carry `room.grid`).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

from bridge import schema as S
from bridge.encode import Encoder

HERE = Path(__file__).parent


def encode_case(messages: list[dict]) -> dict[str, np.ndarray]:
    enc = Encoder()
    prev = (0, 0)
    steps = []
    for msg in messages:
        obs, _ = enc.encode(msg, prev)
        prev = S.input_bits_to_action(int(msg.get("human", 0)))
        steps.append(obs)
    return {k: np.stack([o[k] for o in steps]) for k in S.OBS_SPEC}


def main(names: list[str], archive: bool = True) -> None:
    cases = [HERE / f"{n}.json" for n in names] if names else sorted(HERE.glob("*.json"))
    for case in cases:
        messages = json.loads(case.read_text(encoding="utf-8"))
        out = encode_case(messages)
        np.savez_compressed(case.with_suffix(".npz"), schema_version=S.SCHEMA_VERSION, **out)
        print(f"wrote {case.with_suffix('.npz').name} ({len(messages)} steps)")
    if archive and not names:          # a full regen: the step a schema bump ends with
        from tools import archive as arch
        arch.main(["--apply"])


if __name__ == "__main__":
    args = sys.argv[1:]
    main([a for a in args if a != "--no-archive"], archive="--no-archive" not in args)
