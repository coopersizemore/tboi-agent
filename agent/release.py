"""Letting go of fire on purpose, for items that charge while he shoots (task C11).

Maw of the Void, Montezuma's Revenge and Lil Brimstone charge while a fire button is held and go
off when it is let go. The fighter knows nothing of them: it pauses for a single decision 80 to
100 times a minute of fight, which throws most charges away, and lets go of a full one only by
accident. `ChargeRelease` sits behind any fighter and changes nothing but `shoot`:

- while such an item charges in a fight, it holds the last direction through short pauses;
- when everything is charged and an enemy is where the attack goes, it lets go for a moment.

Without such an item (or with a mod before 0.4.2, which doesn't say what he holds) it does
nothing. The charge is counted from the decisions played, since the game doesn't report it.
[VERIFY in the game, `tools/charge_spike.py`: the numbers in config/charge.toml, that turning
keeps the charge, and that a pause of one decision loses it.]
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from agent.world import Enemy, World
from bridge import schema as S

CONFIG = Path(__file__).parent / "config" / "charge.toml"
MAX_DT = 4                 # updates between two decisions: more is a pause or a new run
DIRS = {"N": (0, -1), "S": (0, 1), "W": (-1, 0), "E": (1, 0)}


@dataclass(frozen=True)
class ChargeItem:
    id: int
    name: str
    charge: float          # updates of holding fire until it is full
    kind: str              # "ring" or "beam"
    source: str            # "player" or "familiar"
    reach: float
    on: bool = True
    familiar: int = 0      # FamiliarVariant, for source "familiar"
    dir: int = 1           # beams: 1 the way he shoots, -1 the other way
    half: float = 0.0      # beams: half the width
    mult: float = 0.0      # damage to each enemy hit, times his own
    flat: float = 0.0      # ... or as it is

    def damage(self, world: World) -> float:
        return self.flat + self.mult * float(world.stats.get("damage", 0.0))

    def sources(self, world: World) -> list[tuple[float, float]]:
        if self.source == "player":
            return [(world.player.x, world.player.y)]
        return [(f["x"], f["y"]) for f in world.raw.get("familiars") or ()
                if f["var"] == self.familiar]

    def hits(self, x: float, y: float, shoot: int, e: Enemy) -> bool:
        dx, dy = e.x - x, e.y - y
        if self.kind == "ring":
            return dx * dx + dy * dy <= (self.reach + e.r) ** 2
        ux, uy = DIRS[S.SHOOT[shoot]]
        along = (dx * ux + dy * uy) * self.dir
        return 0 < along <= self.reach + e.r and abs(dx * uy - dy * ux) <= self.half + e.r

    def worth(self, world: World, shoot: int) -> float:
        """Damage it would do if it went off now, no more than the enemies have left."""
        damage = self.damage(world)
        return sum(min(damage, e.hp) for x, y in self.sources(world) for e in world.targets
                   if self.hits(x, y, shoot, e))


@dataclass(frozen=True)
class ReleaseConfig:
    steps: int
    hold_gap: int
    min_tears: float
    items: dict[int, ChargeItem]

    @classmethod
    def load(cls, path: Path = CONFIG) -> ReleaseConfig:
        conf = tomllib.loads(path.read_text(encoding="utf-8"))
        items = {}
        for key, c in conf["item"].items():
            c = dict(c)
            items[int(key)] = ChargeItem(id=int(key), source=c.pop("from"), **c)
        return cls(items=items, **conf["release"])


class ChargeRelease:
    def __init__(self, conf: ReleaseConfig | None = None) -> None:
        self.conf = conf or ReleaseConfig.load()
        self.releases = 0
        self.reset()

    def reset(self) -> None:
        """A new run. A new room keeps the charge: he may hold fire through the door."""
        self.charge: dict[int, float] = {}         # item -> updates charged
        self._frame: int | None = None
        self._played = 0                           # the shot played at that frame
        self._pause = 0                            # decisions in a row the fighter didn't shoot
        self._letting_go = 0                       # decisions of a release still to come
        self.debug: dict = {}

    def steer(self, world: World, shoot: int, fighting: bool) -> int:
        """The shot to play instead of `shoot`. Call it on every decision, whoever makes it;
        only while `fighting` (the fighter has the controls) does it change anything."""
        self._count(world)
        held = [i for i in self.conf.items.values() if i.on and (world.items or {}).get(i.id)]
        out = self._choose(world, shoot, held) if held and fighting else shoot
        if not (held and fighting):
            self._pause = self._letting_go = 0
        self._played = out
        self.debug = {}
        if held:
            self.debug["charge"] = {str(i.id): round(min(self._full(i), 1.0), 2) for i in held}
            if out != shoot:
                self.debug["release" if out == 0 else "hold"] = [shoot, out]
        return out

    # ------------------------------------------------------------------

    def _full(self, item: ChargeItem) -> float:
        return self.charge.get(item.id, 0.0) / item.charge

    def _count(self, world: World) -> None:
        """Bring the charges up to this observation: what was played since the last one."""
        frame = int(world.raw.get("frame", 0))
        dt = frame - self._frame if self._frame is not None else 0
        self._frame = frame
        if not self._played or not 0 <= dt <= MAX_DT:
            self.charge.clear()
            return
        items = world.items or {}
        self.charge = {i: self.charge.get(i, 0.0) + dt for i in self.conf.items if items.get(i)}

    def _choose(self, world: World, shoot: int, held: list[ChargeItem]) -> int:
        if self._letting_go:
            self._letting_go -= 1
            return 0
        self._pause = 0 if shoot else self._pause + 1
        if not shoot:
            if not (self._played and world.targets and self._pause <= self.conf.hold_gap):
                return 0
            shoot = self._played
        # One release sets off everything: a half-charged item would lose what it has.
        if all(self._full(i) >= 1 for i in held):
            tear = float(world.stats.get("damage", 0.0))
            # The attack goes the way he was shooting, not the way he is about to.
            aim = self._played or shoot
            if sum(i.worth(world, aim) for i in held) >= self.conf.min_tears * tear > 0:
                self.releases += 1
                self._letting_go = self.conf.steps - 1
                return 0
        return shoot
