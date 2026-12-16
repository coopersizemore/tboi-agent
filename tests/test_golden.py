"""Golden tests: recorded raw messages must encode to the stored arrays exactly.

A failure means the encoder's output changed. If the change is intended, bump
SCHEMA_VERSION if the layout changed, then run `python -m tests.golden.regen`.
"""

import json
from pathlib import Path

import numpy as np
import pytest

from bridge import schema as S
from tests.golden.regen import encode_case

GOLDEN = Path(__file__).parent / "golden"
CASES = sorted(GOLDEN.glob("*.json"))


def test_there_is_at_least_one_case():
    assert CASES


@pytest.mark.parametrize("case", CASES, ids=lambda p: p.stem)
def test_golden(case):
    expected = np.load(case.with_suffix(".npz"))
    assert int(expected["schema_version"]) == S.SCHEMA_VERSION, (
        "golden file is from another schema version: regenerate it")
    got = encode_case(json.loads(case.read_text(encoding="utf-8")))
    for key in S.OBS_SPEC:
        np.testing.assert_array_equal(got[key], expected[key], err_msg=key)
