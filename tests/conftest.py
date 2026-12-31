"""`--shard I/N`: run every N-th collected test, starting at the I-th (1-based).

CI spreads the slow sim tests over several machines with it (.github/workflows/ci.yml).
Together the N shards run every test exactly once, new ones included.
"""

from __future__ import annotations

import sys
from pathlib import Path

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


MAPS_FULL = 40_000        # of the 65,530 memory maps Linux allows a process by default


@pytest.fixture(autouse=True)
def _room_for_compiled_programs():
    """Every sim config a test uses compiles its own step, and JAX keeps them all. A process
    that runs out of memory maps dies ("LLVM compilation error: Cannot allocate memory"), so
    drop them in time."""
    yield
    jax = sys.modules.get("jax")
    maps = Path("/proc/self/maps")
    if jax is not None and maps.exists() and len(maps.read_bytes().splitlines()) > MAPS_FULL:
        jax.clear_caches()
