"""Room controller: the mid tier (SPEC §9).

Given the high level's goal for this room (a door, the trapdoor, a tile, or
nothing), it picks a mode each decision step:

    COMBAT   targets present            -> the low level (tier "low"): the scripted
                                           BaselineCombat, or a trained PolicyCombat;
                                           also when the only enemies can't be hurt
                                           right now (closed Host, invulnerable phase)
    WAIT     room not clear, nothing to shoot yet (spawning, burrowed)
    PUZZLE   room not clear, nothing to shoot, an unpressed pressure plate
    CLEANUP  room clear, wanted pickups on the floor
    NAVIGATE walk to the goal (door: reach the tile inside it, then push through)
    BLOCKED  poop / TNT / fireplace on the path: stand and shoot it
    STUCK    no progress for a while: random moves for a short time

Everything except COMBAT and WAIT is tier "mid" for damage attribution. In a cleared room,
on the way to a plate, in APPROACH and in STUCK, the mode's move is steered around danger
(agent/dodge.py).
"""

from __future__ import annotations

import json
import math
import random
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from agent.astar import COST_SHOOTABLE, INF, distance_field, room_cost
from agent.baseline_combat import BaselineCombat, walk_dist
from agent.dodge import HARMLESS, Dodger
from agent.firing import aimed_shot, firing_spot
from agent.navigation import (
    Navigator,
    avoid_spikes,
    crosses_spikes,
    direction_to_move,
    direction_to_shoot,
    fire_at,
    over_cycling,
)
from agent.world import (
    GRID_PRESSURE_PLATE,
    GRID_TRAPDOOR,
    PICKUP_COIN,
    PICKUP_COLLECTIBLE,
    PICKUP_HEART,
    PICKUP_LIL_BATTERY,
    PICKUP_PILL,
    PICKUP_TAROTCARD,
    PICKUP_TRINKET,
    PLATE_PRESSED,
    Pickup,
    World,
)
from bridge import schema as S

CONFIG = Path(__file__).parent / "config" / "items.toml"
CATALOG = Path(__file__).parents[1] / "eval" / "catalog" / "catalog.json"   # item qualities

WAIT_LIMIT = 450          # steps (30 s) waiting for something to shoot before moving on
PUZZLE_TRIES = 3          # failed walks to a plate before fighting unhurtable enemies instead
GUARDED_LIMIT = 1350      # steps (90 s) when the enemies are there but can't be hurt yet
CLEAR_FIGHT_LIMIT = 600   # steps spent fighting leftovers in an already clear room
CLEANUP_LIMIT = 450       # steps spent collecting pickups per room
PUSH_LIMIT = 40           # steps pushing into a door before calling it failed
WANDER_STEPS = 30         # length of a STUCK random walk
COMBAT_STALL = 60         # steps (4 s) of combat without moving a tile or hurting anything
COMBAT_DRY = 225          # steps (15 s) with targets and nothing hurt, however much he moves
                          # (6 times in 669 logged rooms, never against a boss)
APPROACH_STEPS = 150      # steps (10 s) at most walking to where the enemies can be shot
APPROACH_TRIES = 3        # approaches in a row that hurt nothing before walking right up to them
GUARDED_STANDOFF = 2.5    # tiles from an enemy that can't be hurt now (a Host opens up close by)
SPOT_REACH = 6.0          # world units off the firing line that are close enough
# EntityType: can never be hurt, so walking up to them gets nothing but hits (Poky, Eternal
# Fly, Wall Hugger, Stoney, and the stone turrets).
UNHURTABLE = HARMLESS | {44, 96, 218, 302}
DODGE_LIMIT = 300         # steps (20 s) of dodging per room before walking on through (never stuck)
DODGE_GIVE_UP = 45        # steps (3 s) of dodging on the way to one pickup before leaving it
PICKUP_REACH = 24.0       # world units: close enough that the pickup was collected
CHEST_OPENED = 0          # ChestSubType
COLLECTIBLE_NULL = 0      # empty pedestal
# Walking onto one of these while holding one swaps them: the held one drops.
SWAPPABLE = frozenset({PICKUP_TRINKET, PICKUP_PILL, PICKUP_TAROTCARD})
TRINKET_ID_MASK = 0x7FFF  # TrinketType: strips TRINKET_GOLDEN_FLAG (0x8000)
FIRE_KEEP = 64.0          # world units to stay back from a fire being shot
WANDER_LOOK = 48.0        # world units ahead a STUCK random move must keep off spikes
# A trapdoor stays shut (state 0) while the player is close and opens once
# they're about 90-130 units away (seen in logs). Stand-on-it wait: ~150 frames.
TRAPDOOR_CLOSED = 0
TRAPDOOR_CLEAR = 140.0    # world units to back off from a closed trapdoor


# --------------------------------------------------------------------------- policy

@dataclass
class ItemPolicy:
    allowed_rooms: frozenset[int]
    take: frozenset[int]
    red_hearts: frozenset[int]
    skip_hearts: frozenset[int]
    blocklist: frozenset[int]
    trinket_blocklist: frozenset[int] = frozenset()
    skip_coins: frozenset[int] = frozenset()
    spike_health: int = 6              # half hearts (red + soul) needed to cross spikes for an item
    spike_quality: int = 2             # ... and the lowest item quality worth it
    quality: dict[int, int] = field(default_factory=dict)      # collectible id -> 0-4

    @classmethod
    def load(cls, path: Path | str = CONFIG) -> ItemPolicy:
        with open(path, "rb") as f:
            c = tomllib.load(f)
        with open(CATALOG, encoding="utf-8") as f:
            quality = {i["id"]: i["quality"] for i in json.load(f)["items"] if i["type"] != 2}
        return cls(allowed_rooms=frozenset(c["rooms"]["allowed"]),
                   take=frozenset(c["pickups"]["take"]),
                   red_hearts=frozenset(c["pickups"]["red_hearts"]),
                   skip_hearts=frozenset(c["pickups"]["skip_hearts"]),
                   blocklist=frozenset(c["collectibles"]["blocklist"]),
                   trinket_blocklist=frozenset(c.get("trinkets", {}).get("blocklist", [])),
                   skip_coins=frozenset(c["pickups"].get("skip_coins", [])),
                   spike_health=c["spikes"]["min_health"],
                   spike_quality=c["spikes"]["min_quality"],
                   quality=quality)

    def worth_spikes(self, pk: Pickup, player: dict) -> bool:
        """Is it worth a full heart to walk over spikes for this? (The user's rule, 2026-12-22.)"""
        return (pk.var == PICKUP_COLLECTIBLE and _health(player) >= self.spike_health
                and self.quality.get(pk.sub, 0) >= self.spike_quality)

    def wants(self, pk: Pickup, player: dict) -> bool:
        if pk.price != 0:                       # shop items and devil deals
            return False
        if pk.var == PICKUP_COLLECTIBLE:
            return pk.sub != COLLECTIBLE_NULL and pk.sub not in self.blocklist
        if pk.var == PICKUP_TRINKET and (pk.sub & TRINKET_ID_MASK) in self.trinket_blocklist:
            return False
        if pk.var == PICKUP_HEART:
            if pk.sub in self.red_hearts:
                return player.get("hearts", 0) < player.get("max_hearts", 0)
            return pk.sub not in self.skip_hearts
        if pk.var == PICKUP_COIN and pk.sub in self.skip_coins:
            return False
        if pk.var == 50 and pk.sub == CHEST_OPENED:
            return False
        if pk.var == PICKUP_LIL_BATTERY:
            # A battery can't be picked up while the active item is full: the
            # bot pushed against one for 30 s.
            return (player.get("active", 0) > 0
                    and player.get("active_charge", 0) < player.get("active_max", 0))
        if pk.var in SWAPPABLE and not _slot_free(pk.var, player):
            return False
        return pk.var in self.take


def _slot_free(var: int, player: dict) -> bool:
    """Is there room for this trinket / pocket item without swapping out a held one?

    Unknown (mod older than 0.3, which doesn't report held items) counts as free;
    the room controller's touched-set guards against swap loops then.
    """
    if var == PICKUP_TRINKET:
        if "trinket0" not in player:
            return True
        held = sum(1 for k in ("trinket0", "trinket1") if player.get(k, 0))
        return held < max(1, int(player.get("max_trinkets", 1)))
    if "card" not in player:
        return True
    return not player.get("card", 0) and not player.get("pill", 0)


def _health(player: dict) -> int:
    return int(player.get("hearts", 0)) + int(player.get("soul", 0))


# --------------------------------------------------------------------------- goals

@dataclass
class Goal:
    kind: str = "idle"                    # idle | door | trapdoor | tile
    slot: int = -1                        # door slot, for kind == "door"
    tile: tuple[int, int] | None = None   # for kind == "tile"
    target_room: int = -1                 # where the strategy is heading (for logs)


@dataclass
class RoomOutput:
    move: int
    shoot: int
    mode: str
    tier: str                    # "low" (combat) or "mid"
    event: str | None = None     # arrived | door_failed | no_path | stuck | wait_timeout | ...
    wanted: int | None = None    # the move the mode asked for, when dodging replaced it


@dataclass
class _RoomState:
    room_id: int
    entered: int
    wait_since: int | None = None
    wait_timed_out: bool = False
    clear_fight: int = 0
    cleanup: int = 0
    push_slot: int | None = None
    push_since: int = 0
    wander_until: int = -1
    wander_move: tuple[int, int] = (0, 0)
    stall: tuple[int, float, float, float] | None = None   # combat watchdog (step, x, y, hp)
    dry_since: int | None = None        # last step something was hurt, or no targets were there
    last_hp: float = 0.0
    approach_until: int = -1
    approach_hp: float = 0.0
    approach_fails: int = 0             # approaches in a row that hurt nothing
    approach_at: tuple[float, float] | None = None      # the enemy approached
    approach_spot: tuple[float, float] | None = None    # where to shoot it from
    puzzle_fails: int = 0               # tries at reaching the plate that got nowhere
    ignored: set[tuple[int, int, int]] = field(default_factory=set)   # pickups (var, col, row)
    pickup: tuple[int, int, int] | None = None   # the one being walked to
    crossing: tuple[int, int, int] | None = None   # the one spikes are being crossed for
    dodges: int = 0                     # steps dodged in this room
    pickup_dodges: Counter = field(default_factory=Counter)   # ... on the way to each pickup


class RoomController:
    def __init__(self, policy: ItemPolicy | None = None, seed: int = 0,
                 combat=None) -> None:
        """`combat`: the low level, anything with `act(world) -> (move, shoot)`,
        `reset()`, `observe(obs)` and `debug` (BaselineCombat by default)."""
        self.policy = policy or ItemPolicy.load()
        self.combat = combat if combat is not None else BaselineCombat()
        self.nav = Navigator()
        self.dodger = Dodger()
        self.rng = random.Random(seed)
        self.counts: Counter = Counter()     # stuck, door_failed, wait_timeout, ...
        self.touched_items: set[int] = set()  # collectibles touched this run (active swaps)
        # (variant, subtype) of trinkets/pills/cards touched this run; only used
        # when the mod doesn't report held items.
        self.touched_swaps: set[tuple[int, int]] = set()
        self.state = _RoomState(-1, 0)

    def reset_run(self) -> None:
        self.counts.clear()
        self.touched_items.clear()
        self.touched_swaps.clear()
        self.state = _RoomState(-1, 0)
        self.nav.reset()

    # ------------------------------------------------------------------ main

    def act(self, world: World, goal: Goal, step: int) -> RoomOutput:
        st = self.state
        if world.room_id != st.room_id:
            st = self.state = _RoomState(world.room_id, step)
            self.nav.reset()
            self.combat.reset()
            self.dodger.reset()
        st.pickup = None
        out = self._decide(world, goal, step)
        if (out.mode in ("puzzle", "approach", "stuck")
                or (out.tier == "mid" and world.room_clear)):
            self._dodge(world, goal, out)
        return out

    def _dodge(self, world: World, goal: Goal, out: RoomOutput) -> None:
        """Steer around what would hit him: the fighter is off, and the modes only see tiles.

        A dodged step doesn't count against the clocks that call a walk stuck or a door
        failed: waiting for a bomb in the doorway isn't either. DODGE_LIMIT keeps that
        from going on forever; after it only bombs, which don't last, are dodged.
        """
        st = self.state
        if self.nav.crossing:
            return                               # timed to the update: stopping is worse
        fight = out.mode in ("approach", "stuck") and not world.room_clear
        # In a fight these modes are short already; what must not go on is failing.
        done = st.approach_fails > APPROACH_TRIES if fight else st.dodges >= DODGE_LIMIT
        door = next((d.idx for d in world.doors if goal.kind == "door" and d.slot == goal.slot),
                    None)
        move = self.dodger.steer(world, out.move, door, only_bombs=done)
        if move == out.move:
            return
        out.wanted, out.move = out.move, move
        st.dodges += not fight
        self.nav.last_progress += 1
        st.push_since += 1
        if st.pickup is not None:
            st.pickup_dodges[st.pickup] += 1
            if st.pickup_dodges[st.pickup] > DODGE_GIVE_UP:
                st.ignored.add(st.pickup)        # e.g. a coin against a fire

    def _decide(self, world: World, goal: Goal, step: int) -> RoomOutput:
        st = self.state
        if step < st.wander_until:
            # Re-pick every 6 steps, or now if the current move heads onto spikes
            # (a random walk in a spike maze killed the bot at one heart).
            if (st.wander_until - step) % 6 == 0 or not self._wander_safe(world, st.wander_move[0]):
                safe = [m for m in range(1, S.N_MOVE) if self._wander_safe(world, m)]
                move = self.rng.choice(safe or range(1, S.N_MOVE))   # none safe: on a spike already
                st.wander_move = (move, self.rng.randrange(S.N_SHOOT))
            return RoomOutput(*st.wander_move, "stuck", "mid")

        out = self._fight_or_wait(world, step)
        if out is not None:
            return out
        cost = self._cost(world)
        out = self._puzzle(world, cost, step)
        if out is not None:
            return out
        out = self._cleanup(world, cost, step)
        if out is not None:
            return out
        return self._goal(world, cost, goal, step)

    # ------------------------------------------------------------------ modes

    def _fight_or_wait(self, world: World, step: int) -> RoomOutput | None:
        mode = fight_mode(world, self.state, step)
        if mode == "combat":
            return self._combat(world, step)
        if mode == "wait":
            move, _ = self.combat.act(world)     # no targets: dodge, drift to the center
            return RoomOutput(move, 0, "wait", "low")
        if mode == "wait_timeout":
            self.counts["wait_timeout"] += 1
            return RoomOutput(0, 0, "wait", "mid", "wait_timeout")
        return None

    def _combat(self, world: World, step: int) -> RoomOutput:
        """The combat bot, with a watchdog that walks it to the enemies when it stalls.

        The combat bot only looks 10 updates ahead, so it can't follow a long or
        winding route: in a room of 1-tile corridors every move hit a wall within
        that window and it stood still for 2300 steps; behind a poop-sealed
        pocket it stood still for 1800. When it neither moves a tile nor hurts
        anything for COMBAT_STALL steps, or hurts nothing for COMBAT_DRY steps (a trained
        policy drifts about in front of an enemy it won't go for), APPROACH: follow
        the A* path (shooting poop in the way) to where an enemy can be shot from a
        distance, dodging, until that enemy is dead or APPROACH_STEPS pass. After
        APPROACH_TRIES that hurt nothing, right up to the nearest enemy whatever the danger: a slow,
        hit-taking baseline is fine, a stuck one isn't.
        """
        st = self.state
        move, shoot = self.combat.act(world)
        p = world.player
        hp = sum(e.hp for e in world.threats)   # damage to anything, guarded or not
        if st.dry_since is None or not world.targets or hp < st.last_hp - 0.5:
            st.dry_since = step
        st.last_hp = hp
        if step < st.approach_until:
            if hp < st.approach_hp - 0.5:
                st.approach_fails, st.approach_hp = 0, hp         # it works: finish this one
                if not self._still_there(world, st.approach_at):
                    st.approach_until = -1
            if step < st.approach_until:
                return self._approach(world, step, move, shoot)
        s, stalled = st.stall, False
        if (s is None or math.hypot(p.x - s[1], p.y - s[2]) > S.TILE or hp < s[3] - 0.5):
            if s is not None and hp < s[3] - 0.5:
                st.approach_fails = 0
            st.stall = (step, p.x, p.y, hp)
        elif step - s[0] > COMBAT_STALL and any(e.type not in UNHURTABLE for e in world.threats):
            stalled = True
        if step - st.dry_since > COMBAT_DRY:
            stalled = True
        if stalled:
            self.counts["combat_stall"] += 1
            st.stall = (step + APPROACH_STEPS, p.x, p.y, hp)
            st.approach_until, st.approach_hp = step + APPROACH_STEPS, hp
            st.approach_fails += 1                    # until something gets hurt
            st.approach_at = st.approach_spot = None
            st.dry_since = step + APPROACH_STEPS
            return self._approach(world, step, move, shoot)
        return RoomOutput(move, shoot, "combat", "low")

    def _approach(self, world: World, step: int, move: int, shoot: int) -> RoomOutput:
        grid, p, st = world.grid, world.player, self.state
        cost = self._cost(world)
        field = distance_field(avoid_spikes(grid, cost), grid.tile_of(p.x, p.y))
        enemies = world.targets or [e for e in world.threats if e.type not in UNHURTABLE]
        if not enemies:
            return RoomOutput(move, shoot, "combat", "low")
        if st.approach_fails <= APPROACH_TRIES:
            spot = firing_spot(world, field, enemies,
                               **({} if world.targets else {"standoff": GUARDED_STANDOFF}),
                               keep=st.approach_spot)
            if spot is not None:
                return self._to_spot(world, cost, spot, step, aimed_shot(world, enemies) or shoot)
        target = min(enemies, key=lambda e: walk_dist(grid, field, e))
        st.approach_at = (target.x, target.y)
        c, r = grid.tile_of(target.x, target.y)
        tile = (min(max(c, 0), grid.w - 1), min(max(r, 0), grid.h - 1))
        out = self._navigate(world, cost, tile, step, "approach", arrive=S.TILE)
        if out.mode == "blocked":
            return RoomOutput(out.move, out.shoot, "approach", "low")
        if out.event == "arrived":                   # next to it: the combat bot's move
            return RoomOutput(move, shoot, "approach", "low")
        if out.event == "no_path":
            self.state.wander_until = step + WANDER_STEPS     # nowhere to go: shake loose
        return RoomOutput(out.move, shoot, out.mode, "low", out.event)

    def _to_spot(self, world: World, cost: np.ndarray, spot, step: int, shoot: int) -> RoomOutput:
        """Walk to a firing spot; on its tile, line up exactly and stand."""
        target, x, y = spot
        p, st = world.player, self.state
        st.approach_at, st.approach_spot = (target.x, target.y), (x, y)
        tile = world.grid.tile_of(x, y)
        if world.grid.tile_of(p.x, p.y) != tile:
            out = self._navigate(world, cost, tile, step, "approach")
            if out.mode == "blocked":
                return RoomOutput(out.move, out.shoot, "approach", "low")
            if out.event != "arrived":
                return RoomOutput(out.move, shoot, out.mode, "low", out.event)
        dx, dy = x - p.x, y - p.y
        move = direction_to_move(dx if abs(dx) > SPOT_REACH else 0,
                                 dy if abs(dy) > SPOT_REACH else 0)
        return RoomOutput(move, shoot, "approach", "low")

    @staticmethod
    def _still_there(world: World, at: tuple[float, float] | None) -> bool:
        return at is not None and any(math.dist(at, (e.x, e.y)) < S.TILE for e in world.threats)

    def _puzzle(self, world: World, cost: np.ndarray, step: int) -> RoomOutput | None:
        if world.room_clear:
            return None
        plates = self._unpressed_plates(world)
        if not plates:
            return None
        p = world.player
        tile = min(plates, key=lambda t: math.dist(world.grid.center(*t), (p.x, p.y)))
        out = self._navigate(world, cost, tile, step, "puzzle", arrive=8.0)
        if out.event == "no_path":
            self.state.puzzle_fails = PUZZLE_TRIES
        elif out.event == "stuck":
            self.state.puzzle_fails += 1
        return out

    def _cleanup(self, world: World, cost: np.ndarray, step: int) -> RoomOutput | None:
        st = self.state
        if not world.room_clear or st.cleanup >= CLEANUP_LIMIT:
            return None
        p, grid, stats = world.player, world.grid, world.stats
        strict = avoid_spikes(grid, cost)
        # Reachable without crossing spikes? (Only worth computing if there are any.)
        safe = distance_field(strict, grid.tile_of(p.x, p.y)) if strict is not cost else None
        # Over spikes that retract counts as reachable: the navigator times the crossing.
        timed = None
        if safe is not None and world.spike_clock is not None and world.spike_clock.cycling.any():
            timed = distance_field(over_cycling(world, cost), grid.tile_of(p.x, p.y))
        held_known = "trinket0" in stats
        wanted = []
        for pk in world.pickups:
            col, row = grid.tile_of(pk.x, pk.y)
            if (pk.var, col, row) in st.ignored or not self.policy.wants(pk, stats):
                continue
            if pk.var == PICKUP_COLLECTIBLE and pk.sub in self.touched_items:
                continue                         # would swap an active item back and forth
            if pk.var in SWAPPABLE and not held_known and (pk.var, pk.sub) in self.touched_swaps:
                continue                         # would swap trinkets/pocket items back and forth
            on_foot = safe is None or (grid.inside(col, row) and safe[row, col] < INF)
            if (not on_foot and timed is not None and grid.inside(col, row)
                    and timed[row, col] < INF and not world.spike_clock.mask[row, col]
                    and (col, row) not in self.nav.timed_failed):
                on_foot = True
            # Already on the spikes for it: the heart is paid, so don't turn back.
            paid = st.crossing == (pk.var, col, row) and self._on_spikes(world)
            if not on_foot and not paid and not self.policy.worth_spikes(pk, stats):
                continue                         # only reachable over spikes: not worth a heart
            wanted.append((p.dist(pk.x, pk.y), pk, (col, row), not on_foot))
        if not wanted:
            return None
        st.cleanup += 1
        dist, pk, tile, over_spikes = min(wanted, key=lambda w: w[0])
        st.pickup = (pk.var, *tile)
        st.crossing = st.pickup if over_spikes else None
        if dist < PICKUP_REACH and pk.var in SWAPPABLE:
            self.touched_swaps.add((pk.var, pk.sub))
        if dist < PICKUP_REACH and pk.var == PICKUP_COLLECTIBLE:
            if pk.wait > 0:
                # Fresh pedestal (boss items): it can't be taken for ~20 frames.
                # Stand on it until it can; don't write it off as touched yet.
                move = 0 if dist < 6 else direction_to_move(pk.x - p.x, pk.y - p.y)
                return RoomOutput(move, 0, "cleanup", "mid")
            self.touched_items.add(pk.sub)
            active = world.stats.get("active")
            if active:
                self.touched_items.add(int(active))
        direct = grid.tile_of(p.x, p.y) == tile or dist < S.TILE
        if direct and (over_spikes or not crosses_spikes(grid, (p.x, p.y), (pk.x, pk.y))):
            return RoomOutput(direction_to_move(pk.x - p.x, pk.y - p.y), 0, "cleanup", "mid")
        out = self._navigate(world, cost, tile, step, "cleanup", allow_spikes=over_spikes)
        if out.event in ("no_path", "stuck"):
            st.ignored.add((pk.var, *tile))
        return out

    @staticmethod
    def _on_spikes(world: World) -> bool:
        p, k = world.player, 0.7 * world.player.r
        return any(world.grid.has(*world.grid.tile_of(p.x + dx, p.y + dy), "spikes")
                   for dx in (-k, k) for dy in (-k, k))

    def _goal(self, world: World, cost: np.ndarray, goal: Goal, step: int) -> RoomOutput:
        if goal.kind == "door":
            return self._door(world, cost, goal.slot, step)
        if goal.kind == "trapdoor":
            tiles = world.grid.tiles_of_type(GRID_TRAPDOOR)
            if not tiles:
                return RoomOutput(0, 0, "navigate", "mid", "no_trapdoor")
            p, grid = world.player, world.grid
            tile = min(tiles, key=lambda t: math.dist(grid.center(*t), (p.x, p.y)))
            if (grid.states[tile[1], tile[0]] == TRAPDOOR_CLOSED
                    and math.dist(grid.center(*tile), (p.x, p.y)) < TRAPDOOR_CLEAR):
                # Shut because we're near it (it was hovered over for ~150 frames
                # once): step back until it opens.
                away = self._away_from(world, cost, tile)
                if away is not None:
                    return self._navigate(world, cost, away, step, "navigate")
            return self._navigate(world, cost, tile, step, "navigate", arrive=6.0)
        if goal.kind == "tile" and goal.tile is not None:
            return self._navigate(world, cost, goal.tile, step, "navigate")
        return RoomOutput(0, 0, "idle", "mid")

    def _door(self, world: World, cost: np.ndarray, slot: int, step: int) -> RoomOutput:
        st = self.state
        door = next((d for d in world.doors if d.slot == slot), None)
        if door is None:
            return RoomOutput(0, 0, "navigate", "mid", "door_failed")
        grid, p = world.grid, world.player
        col, row = door.idx % grid.w, door.idx // grid.w
        dx, dy = door.direction
        door_xy = grid.center(col, row)
        if st.push_slot == slot:
            if step - st.push_since > PUSH_LIMIT:
                st.push_slot = None
                self.counts["door_failed"] += 1
                return RoomOutput(0, 0, "navigate", "mid", "door_failed")
            return RoomOutput(direction_to_move(door_xy[0] - p.x, door_xy[1] - p.y), 0,
                              "navigate", "mid")
        out = self._navigate(world, cost, (col - dx, row - dy), step, "navigate", arrive=14.0)
        if out.event == "arrived":
            st.push_slot, st.push_since = slot, step
            out = RoomOutput(direction_to_move(door_xy[0] - p.x, door_xy[1] - p.y), 0,
                             "navigate", "mid")
        elif out.event == "no_path":
            self.counts["door_failed"] += 1
            out.event = "door_failed"
        return out

    # ------------------------------------------------------------------ helpers

    def _navigate(self, world: World, cost: np.ndarray, tile: tuple[int, int], step: int,
                  mode: str, arrive: float = 12.0, allow_spikes: bool = True) -> RoomOutput:
        res = self.nav.to_tile(world, cost, tile, step, arrive=arrive, allow_spikes=allow_spikes)
        if res.status == "moving":
            return RoomOutput(res.move, 0, mode, "mid")
        if res.status == "arrived":
            return RoomOutput(0, 0, mode, "mid", "arrived")
        if res.status == "blocked":
            return self._shoot_blocker(world, res.blocker)
        if res.status == "stuck":
            self.counts["stuck"] += 1
            self.state.wander_until = step + WANDER_STEPS
            return RoomOutput(0, 0, "stuck", "mid", "stuck")
        self.counts["no_path"] += 1
        return RoomOutput(0, 0, mode, "mid", "no_path")

    @staticmethod
    def _shoot_blocker(world: World, tile: tuple[int, int]) -> RoomOutput:
        """Line up with the obstacle on one axis and shoot it.

        Fires hurt on contact, so keep FIRE_KEEP away from one along the shot
        axis (it slid into a red fire it was shooting from the next tile).
        """
        p = world.player
        bx, by = world.grid.center(*tile)
        dx, dy = bx - p.x, by - p.y
        shoot = direction_to_shoot(dx, dy)
        horizontal = S.SHOOT[shoot] in ("E", "W")
        along, across = (dx, dy) if horizontal else (dy, dx)
        mx = math.copysign(1, across) if abs(across) > 8 else 0
        ma = -math.copysign(1, along) if fire_at(world, tile) and abs(along) < FIRE_KEEP else 0
        move = direction_to_move(ma, mx) if horizontal else direction_to_move(mx, ma)
        return RoomOutput(move, shoot, "blocked", "mid")

    @staticmethod
    def _away_from(world: World, cost: np.ndarray, tile: tuple[int, int]) -> tuple[int, int] | None:
        """Nearest tile on foot at least TRAPDOOR_CLEAR from `tile`'s center."""
        grid, p = world.grid, world.player
        field = distance_field(avoid_spikes(grid, cost), grid.tile_of(p.x, p.y))
        cx, cy = grid.center(*tile)
        far = [(field[r, c], (c, r)) for r in range(grid.h) for c in range(grid.w)
               if field[r, c] < INF and cost[r, c] < COST_SHOOTABLE
               and math.dist(grid.center(c, r), (cx, cy)) >= TRAPDOOR_CLEAR]
        return min(far)[1] if far else None

    @staticmethod
    def _wander_safe(world: World, move: int) -> bool:
        """Does `move`, held for a bit, keep the player's hitbox off spike tiles?"""
        if move == 0:
            return True
        grid, p = world.grid, world.player
        vx, vy = S.MOVE_VEC[move]
        n = math.hypot(vx, vy)
        ex, ey = p.x + vx / n * WANDER_LOOK, p.y + vy / n * WANDER_LOOK
        k = 0.7 * p.r                    # spikes hurt on hitbox overlap, not just the center
        return not any(crosses_spikes(grid, (p.x + ox, p.y + oy), (ex + ox, ey + oy))
                       for ox, oy in ((0, 0), (-k, -k), (k, -k), (-k, k), (k, k)))

    @staticmethod
    def _unpressed_plates(world: World) -> list[tuple[int, int]]:
        g = world.grid
        return [(c, r) for c, r in g.tiles_of_type(GRID_PRESSURE_PLATE)
                if g.states[r, c] != PLATE_PRESSED]

    @staticmethod
    def _cost(world: World) -> np.ndarray:
        return room_cost(world)


# --------------------------------------------------------------------------- low-level gate

LOW_LEVEL_MODES = ("combat", "wait")


def new_room_state(room_id: int, step: int) -> _RoomState:
    return _RoomState(room_id, step)


def fight_mode(world: World, st: _RoomState, step: int) -> str | None:
    """Does the low level own this step? "combat", "wait", "wait_timeout" or None.

    COMBAT: there are targets, and the room isn't clear (or leftovers in a
    clear room have been fought for less than CLEAR_FIGHT_LIMIT steps). WAIT:
    the room isn't clear but nothing can be shot yet (spawning, burrowed).
    Enemies that are there but can't be hurt right now (a closed Host, an
    invulnerable phase) are still COMBAT: the fighter has to make them open up
    or wait them out, and it may shoot. That gets GUARDED_LIMIT instead of
    WAIT_LIMIT before the room is given up on; the clock restarts whenever
    something can be hurt.
    With an unpressed plate, though, they are left to PUZZLE.
    Updates the room state's counters. Shared by RoomController and the BC
    dataset builder (train/dataset.py), which trains on exactly these steps.
    """
    if world.targets and (not world.room_clear or st.clear_fight < CLEAR_FIGHT_LIMIT):
        if world.room_clear:
            st.clear_fight += 1
        st.wait_since = None
        return "combat"
    if world.room_clear or st.wait_timed_out:
        return None
    # Enemies that can't be hurt (stone turrets, Pokies) don't hold up a plate: pressing
    # it is what ends the room. Fighting them for GUARDED_LIMIT first cost 8 of 100 runs.
    given_up = st.puzzle_fails >= PUZZLE_TRIES and world.threats
    if (not given_up and RoomController._unpressed_plates(world)
            and not any(e.active and e.vulnerable for e in world.enemies)):
        return None                              # PUZZLE handles it
    if st.wait_since is None:
        st.wait_since = step
    guarded = bool(world.threats)
    if step - st.wait_since < (GUARDED_LIMIT if guarded else WAIT_LIMIT):
        return "combat" if guarded else "wait"
    st.wait_timed_out = True
    return "wait_timeout"
