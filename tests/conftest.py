"""`--shard I/N`: run every N-th collected test, starting at the I-th (1-based).

CI spreads the slow sim tests over several machines with it (.github/workflows/ci.yml).
Together the N shards run every test exactly once, new ones included.
"""

from __future__ import annotations

import pytest


def _shard(text: str) -> tuple[int, int]:
    i, n = (int(x) for x in text.split("/"))
    if not 1 <= i <= n:
        raise ValueError(text)
    return i, n


def pytest_addoption(parser):
    parser.addoption("--shard", type=_shard, metavar="I/N", help="run the I-th of N parts")


# Last, so it counts only the tests left after -k and the like.
@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    shard = config.getoption("--shard")
    if shard:
        i, n = shard
        config.hook.pytest_deselected(items=[t for k, t in enumerate(items) if k % n != i - 1])
        items[:] = items[i - 1::n]
