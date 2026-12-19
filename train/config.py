"""TOML training configs with `section.key=value` overrides (shared by train.bc and train.ppo)."""

from __future__ import annotations

import tomllib
from pathlib import Path


def load_toml(path: Path | str, overrides: list[str] | None = None) -> dict:
    """TOML config plus `section.key=value` overrides (values parsed as TOML)."""
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    return apply_overrides(cfg, overrides)


def apply_overrides(cfg: dict, overrides: list[str] | None) -> dict:
    """Apply `section.key=value` overrides in place; a key must exist with the same kind."""
    for item in overrides or []:
        key, _, raw = item.partition("=")
        if not _:
            raise SystemExit(f"--set wants section.key=value, got {item!r}")
        try:
            value = tomllib.loads(f"v = {raw}")["v"]
        except tomllib.TOMLDecodeError:
            value = raw                                  # a bare string
        node = cfg
        *parents, leaf = key.split(".")
        for p in parents:
            node = node.setdefault(p, {})
        if leaf not in node and parents:
            raise SystemExit(f"unknown config key {key!r}")
        if leaf in node and not _same_kind(node[leaf], value):
            raise SystemExit(f"{key}: expected {type(node[leaf]).__name__}, got {raw!r}")
        node[leaf] = value
    return cfg


def _same_kind(old, new) -> bool:
    """int and float mix freely; otherwise the override keeps the default's type."""
    num = (int, float)
    if isinstance(old, bool) or isinstance(new, bool):
        return isinstance(old, bool) and isinstance(new, bool)
    if isinstance(old, num) and isinstance(new, num):
        return True
    return type(old) is type(new)
