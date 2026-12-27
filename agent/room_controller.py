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
    USE      press the active item or card/pill button (agent/use_items.py)
    BOMB     put a bomb where the goal says, get clear, wait for it
    OPEN     walk into a chest or key block until it opens, or into a machine until it has had
             enough
    TAP      onto the spikes of a sacrifice room, once
    CLIMB    back up the ladder of a crawl space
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

from agent import health_value
from agent.astar import COST_SHOOTABLE, INF, astar, distance_field, room_cost
from agent.baseline_combat import BaselineCombat, walk_dist
from agent.bombing import (
    CLEAR_OF_BLAST,
    Breach,
    blasts,
    fire_shots,
    own_bombs,
    plan_breach,
    retreat,
    safe_shots,
    standing,
    tnt_tiles,
)
from agent.dodge import HARMLESS, ROAMING, Dodger
from agent.firing import aimed_shot, firing_spot
from agent.item_values import ItemValues
from agent.loot import COINS, unsafe
from agent.loot import load_config as loot_config
from agent.machines import held as amount
from agent.navigation import (
    Navigator,
    avoid_spikes,
    brake_to,
    crosses_spikes,
    direction_to_move,
    direction_to_shoot,
    fire_at,
    over_cycling,
    tnt_at,
)
from agent.rooms import Rooms
from agent.shopping import Shopping, allowed, keepers, payable, value_of
from agent.shopping import cost as price_of
from agent.spindown import CAR_BATTERY, gains, result
from agent.strategy.options import Decider, Decision, Option
from agent.strategy.rules import RulesChooser, ValueChooser
from agent.use_items import CONFIG as USE_CONFIG
from agent.use_items import ItemUser, health, red_missing, red_room
from agent.world import (
    CHEST_BROWN,
    CHEST_MIMIC,
    CHEST_SPIKED,
    CHEST_WOODEN,
    CHESTS,
    GRID_PRESSURE_PLATE,
    GRID_ROCK_SPIKED,
    GRID_STAIRS,
    GRID_TRAPDOOR,
    HIDDEN,
    PICKUP_BED,
    PICKUP_BOMB,
    PICKUP_COIN,
    PICKUP_COLLECTIBLE,
    PICKUP_HEART,
    PICKUP_LIL_BATTERY,
    PICKUP_PILL,
    PICKUP_TAROTCARD,
    PICKUP_TRINKET,
    PLATE_PRESSED,
    ROOM_CRAWLSPACE,
    ROOM_LIBRARY,
    TROLL_BOMBS,
    Enemy,
    Pickup,
    World,
    bombs_held,
    keys_held,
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
SPIN_WAIT = 30            # steps for the pedestals to change after Spindown Dice
REWIND_WINDOW = 90        # steps (6 s) in which leaving a room is the Glowing Hourglass's doing
TNT_CLEAR = 95.0          # ... from all that go off with it, if there is no better place
TNT_LIMIT = 225           # steps (15 s) to set off a barrel from a safe place, walk included
TNT_SETTLE = 8            # steps to stay there after: barrels go off one after another
FIRE_LIMIT = 150          # steps (10 s) to put out a fire in the way, walk included
TNT_WANDERS = 2           # random walks per room that hold fire near TNT
COMBAT_STALL = 60         # steps (4 s) of combat without moving a tile or hurting anything
COMBAT_DRY = 225          # steps (15 s) with targets and nothing hurt, however much he moves
                          # (6 times in 669 logged rooms, never against a boss)
APPROACH_STEPS = 150      # steps (10 s) at most walking to where the enemies can be shot
APPROACH_TRIES = 3        # approaches in a row that hurt nothing before walking right up to them
NO_PROGRESS = 450         # steps (30 s) without a new low of enemy health: one target
GUARDED_STANDOFF = 2.5    # tiles from an enemy that can't be hurt now (a Host opens up close by)
SPOT_REACH = 6.0          # world units off the firing line that are close enough
# EntityType: can never be hurt, so walking up to them gets nothing but hits (Poky, Eternal
# Fly, Wall Hugger, Stoney, and the stone turrets).
UNHURTABLE = HARMLESS | ROAMING
DODGE_LIMIT = 300         # steps (20 s) of dodging per room before walking on through (never stuck)
DODGE_GIVE_UP = 45        # steps (3 s) of dodging on the way to one pickup before leaving it
PICKUP_REACH = 24.0       # world units: close enough that the pickup was collected
PUSH_GIVE_UP = 45         # steps (3 s) of walking at a pickup without moving: can't reach it
# The big chest (C39). After Isaac and ???, a touch as it appears does nothing for as long as he
# stays on it: only a new one opens it. Seen in the game 12-27.
CHEST_ON = 30.0                    # this near, he is touching it
CHEST_WAIT = 45                    # steps (3 s) on it with nothing happening, then step off
CHEST_OFF = 2 * S.TILE             # this far, the next touch is a new one
CHEST_BACK = 90                    # steps to get that far, then walk in again anyway
PUSH_MOVED = 10.0         # world units that count as having moved (a step's walk is about 8)
BOMB_TRIES = 3            # presses that drop no bomb before giving up on it
BOMB_WAIT = 8             # steps for a pressed bomb to show up
BOMB_SETTLE = 6           # steps after the blast before judging it (rocks, doors, drops)
BOMB_LIMIT = 300          # steps (20 s) for one bomb, walk included
ONCE_WAIT = 60            # steps to stand and wait to use up a one-use item
BREACH_LIMIT = 900        # steps (60 s) of opening a blocked way per room
TNT_KEEP = 100.0          # world units to stay back from a barrel being shot
TNT_PATIENCE = 45         # steps of trying to get that far before shooting it anyway
# HeartSubType -> half hearts healed: full, half, double, scared.
RED_VALUE = {1: 2, 2: 1, 5: 4, 9: 2}
HEART_FIT = 0.75          # share of a red heart that must heal, or it is left for later
# Total half hearts at which he takes a red heart even if most of it is wasted, by how soon
# he can come back for it: exploring | next stop the boss | leaving the floor.
HEART_NEED = {"save": 3, "boss": 4, "leave": 99}
COST_SAVED_HEART = 4.0    # walk around a heart left for later
# Walking onto a priced thing buys it. High, not solid: he must never be shut in by one.
COST_FOR_SALE = 5.0
COST_FOR_HEALTH = 50.0    # ... a deal, and a little (COST_NEAR_DEAL) for the tiles around it
COST_NEAR_DEAL = 3.0
BUY_WAIT = 45             # steps on top of something he wants to buy before giving up on it
CHEST_OPENED = 0          # ChestSubType
COST_CHEST = 5.0          # walk around a closed chest that isn't the goal: it would take a key
COST_BAD_CHEST = 50.0     # ... or hurt (spiked, mimic)
COST_SWAP = 50.0          # a card or pill, while he holds one: walking over it swaps them (user)
OPEN_LIMIT = 225          # steps (15 s) for one chest or key block, walk included
COST_HATCH = 50.0         # a crawl space's hatch: there is no way about in there yet (S14); a
                          # trapdoor that isn't the goal
PLAY_LIMIT = 900          # steps (60 s) at one machine
PLAY_NEAR = 44.0          # world units from the tile beside the machine
PLAY_DRY = 90             # steps next to it without it taking anything
PLAY_PUSH = 20            # steps of walking into it, then ...
PLAY_BACK = 4             # ... this many of stepping back
CLIMB_PUSH = 90           # steps up the ladder before shaking loose
BED_REACH = 40.0          # world units
BED_WAIT = 45             # steps on a bed before he has slept in it
CHEST_MOVED = 60.0        # world units a chest may have been pushed and still be the same one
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
    quality: dict[int, int] = field(default_factory=dict)      # collectible id -> 0-4
    actives: frozenset[int] = frozenset()     # collectible ids that are active items
    quest: frozenset[int] = frozenset()       # never rerolled (key pieces and the like)
    spindown_ids: frozenset[int] = frozenset()   # what Spindown Dice can turn an item into
    useful_pills: frozenset[int] | None = None   # identified pills worth taking (None: all)
    rock_cards: frozenset[int] = frozenset()     # cards that break every rock in the room

    @classmethod
    def load(cls, path: Path | str = CONFIG) -> ItemPolicy:
        with open(path, "rb") as f:
            c = tomllib.load(f)
        with open(CATALOG, encoding="utf-8") as f:
            items = [i for i in json.load(f)["items"] if i["type"] != 2]
        with open(USE_CONFIG, "rb") as f:
            use = tomllib.load(f)
        pills = use["pills"]
        locked = frozenset(use["spindown"]["locked"])
        return cls(allowed_rooms=frozenset(c["rooms"]["allowed"]),
                   take=frozenset(c["pickups"]["take"]),
                   red_hearts=frozenset(c["pickups"]["red_hearts"]),
                   skip_hearts=frozenset(c["pickups"]["skip_hearts"]),
                   blocklist=frozenset(c["collectibles"]["blocklist"]),
                   trinket_blocklist=frozenset(c.get("trinkets", {}).get("blocklist", [])),
                   skip_coins=frozenset(c["pickups"].get("skip_coins", [])),
                   quality={i["id"]: i["quality"] for i in items},
                   actives=frozenset(i["id"] for i in items if i["type"] == 3),
                   quest=frozenset(i["id"] for i in items if i.get("quest")),
                   spindown_ids=frozenset(i["id"] for i in items if not i["hidden"]) - locked,
                   useful_pills=frozenset(e for kinds in pills.values() for e in kinds),
                   rock_cards=frozenset(use["cards"]["rocks"]))

    def red_heart(self, sub: int, player: dict, hearts: str) -> bool:
        """Take this red heart now? Not if most of it would be wasted and it can be fetched
        later (`hearts`: a key of HEART_NEED), unless health is low. A heart bigger than he
        could ever need counts by what he can use: with one container a double heart never
        heals more than one."""
        missing = red_missing(player)
        if missing <= 0:
            return False
        if health(player) <= HEART_NEED[hearts]:
            return True
        # On red hearts alone he can't be alive with none, so one half is always there.
        most = red_room(player) - (0 if player.get("soul", 0) else 1)
        size = RED_VALUE.get(sub, 2)
        return min(size, missing) >= HEART_FIT * min(size, max(most, 1))

    def harmful(self, pk: Pickup) -> bool:
        """On a blocklist: better not even touched."""
        return (pk.var == PICKUP_COLLECTIBLE and pk.sub in self.blocklist
                or pk.var == PICKUP_TRINKET
                and (pk.sub & TRINKET_ID_MASK) in self.trinket_blocklist)

    def wants(self, pk: Pickup, player: dict, hearts: str = "leave") -> bool:
        if pk.price != 0:                       # shop items and devil deals
            return False
        if pk.var == PICKUP_COLLECTIBLE:
            if pk.sub == COLLECTIBLE_NULL or self.harmful(pk):
                return False
            held = int(player.get("active", 0))
            if held in self.actives and pk.sub in self.actives:   # taking it drops the held one
                return self.quality.get(pk.sub, 0) > self.quality.get(held, 0)
            return True
        if self.harmful(pk):
            return False
        if pk.var == PICKUP_HEART:
            if pk.sub in self.red_hearts:
                return self.red_heart(pk.sub, player, hearts)
            if player.get("can_soul") is False and pk.sub in (3, 6, 8):    # soul, black, half
                return False
            return pk.sub not in self.skip_hearts
        if pk.var == PICKUP_COIN and pk.sub in self.skip_coins:
            return False
        if pk.var in CHESTS and pk.sub == CHEST_OPENED:
            return False
        if pk.var == PICKUP_BOMB and pk.sub in TROLL_BOMBS:    # out of a red chest, about to be lit
            return False
        if pk.var == PICKUP_LIL_BATTERY:
            # A battery can't be picked up while the active item is full: the
            # bot pushed against one for 30 s.
            return (player.get("active", 0) > 0
                    and player.get("active_charge", 0) < player.get("active_max", 0))
        if (pk.var == PICKUP_PILL and pk.pill_effect is not None
                and self.useful_pills is not None and pk.pill_effect not in self.useful_pills):
            return False                        # known to be bad: it would only fill the slot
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


def _would_swap(pk: Pickup, player: dict) -> bool:
    """A free card or pill that would take the place of the one he holds?"""
    return (pk.var in (PICKUP_PILL, PICKUP_TAROTCARD) and pk.price == 0
            and not _slot_free(pk.var, player))


# --------------------------------------------------------------------------- goals

@dataclass
class Goal:
    # idle | door | trapdoor | beam | tile | bomb | open | unlock | reach | play | tap | climb
    kind: str = "idle"
    slot: int = -1                        # door slot, for kind == "door"
    # "tile"; "bomb": where to put it; "open": the chest; "unlock": where to push from;
    # "reach": what to clear the way to; "play": the machine; "tap": the spikes
    tile: tuple[int, int] | None = None
    target_room: int = -1                 # where the strategy is heading (for logs)
    # "bomb": the rock, or the map cell of a secret room; "unlock": the key block; "play": where
    # to walk into the machine from
    aim: tuple[int, int] | None = None
    var: int = 0                          # "open", "play": which kind of chest or machine
    spend: int = 0                        # "open", "reach", "play": what to spend at most
    each: int = 1                         # "play": ... at a time
    pay: str = ""                         # "play": coins | hearts | keys | bombs
    why: str = ""                         # errand: tinted | secret | hearts | breach | ...
    hearts: str = "leave"                 # how freely to take red hearts (HEART_NEED)
    breach: bool = False                  # "door": bomb or blow up rocks in the way
    to_boss: bool = False


@dataclass
class RoomOutput:
    move: int
    shoot: int
    mode: str
    tier: str                    # "low" (combat) or "mid"
    event: str | None = None     # arrived | door_failed | no_path | stuck | wait_timeout | ...
    wanted: int | None = None    # the move the mode asked for, when dodging replaced it
    press: str | None = None     # button to press once: bomb | item | pillcard


@dataclass
class _BombJob:
    stand: tuple[int, int]
    since: int
    pressed: int | None = None       # step of the last press
    tries: int = 0
    had: int = 0                     # bombs held at the last press
    seen: dict | None = None         # the bomb, once it is there
    gone: int | None = None          # step it was gone
    away: tuple[int, int] | None = None


@dataclass
class _RoomState:
    room_id: int
    entered: int
    wait_since: int | None = None
    wait_timed_out: bool = False
    clear_fight: int = 0
    cleanup: int = 0
    push_slot: int | None = None
    push_since: int = 0                 # moved on while he isn't pushing: 40 steps of pushing
    push_last: int = 0                  # last step on the way through the door
    wander_until: int = -1
    wander_move: tuple[int, int] = (0, 0)
    wandered: int = -1                  # the last random walk's end, and how many there were
    wanders: int = 0
    stall: tuple[int, float, float, float] | None = None   # combat watchdog (step, x, y, hp)
    dry_since: int | None = None        # last step something was hurt, or no targets were there
    last_hp: float = 0.0
    approach_until: int = -1
    approach_hp: float = 0.0
    approach_fails: int = 0             # approaches in a row that hurt nothing
    approach_at: tuple[float, float] | None = None      # the enemy approached
    approach_spot: tuple[float, float] | None = None    # where to shoot it from
    low_hp: float | None = None         # lowest total enemy health so far (C37)
    low_at: int = 0                     # step of the last new low
    low_kinds: set[tuple[int, int]] = field(default_factory=set)    # (type, var) counted in it
    focus: tuple[int, int, float, float, int] | None = None     # (type, var, x, y, of its kind)
    puzzle_fails: int = 0               # tries at reaching the plate that got nowhere
    ignored: set[tuple[int, int, int]] = field(default_factory=set)   # pickups (var, col, row)
    pickup: tuple[int, int, int] | None = None   # the one being walked to
    on_chest: int | None = None         # the step he got onto the big chest
    off_chest: int | None = None        # ... or began to step off it again
    chosen: Pickup | None = None        # ... as last seen: kept until taken or given up
    # Walking at a pickup: (it, where he was when he last moved, steps since)
    pushing: tuple[tuple[int, int, int], tuple[float, float], int] | None = None
    crossing: tuple[int, int, int] | None = None   # the one spikes are being crossed for
    dodges: int = 0                     # steps dodged in this room
    bomb: _BombJob | None = None
    breach: Breach | None = None        # what is being done about the rocks in the way
    breach_steps: int = 0
    breach_room: tuple | None = None    # the rocks and barrels it was planned for
    job: tuple | None = None            # the chest, block or way being opened: (goal's kind and
    #                                     tile, first step, keys or bombs held then)
    paid: int = 0                       # given to the machine; ...
    paid_at: int = 0                    # ... step of the last time, or of getting there
    had: int = 0                        # what he had of it last step
    turned: int = 0                     # last step he was at it (he picks things up in between)
    items: tuple = ()                   # the items here when he started
    ladder: tuple[float, float] | None = None      # where he came into a crawl space
    climb_since: int | None = None
    bed_steps: int = 0
    once_wait: int = 0
    buying: Pickup | None = None        # what he chose to buy
    buy_wait: int = 0
    tnt_since: int | None = None        # backing off from a barrel since
    # The barrel being shot from a safe place: (it, from where, shot, step to give up at)
    tnt_job: tuple[tuple[int, int], tuple[int, int], int, int] | None = None
    tnt_wait: int = -1                  # step until which its neighbors may still go off
    tnt_failed: bool = False
    # The fire being put out: (it, from where, shot, step to give up at)
    fire_job: tuple[tuple[int, int], tuple[int, int], int, int] | None = None
    fires_failed: set[tuple[int, int]] = field(default_factory=set)
    fires_round: set[tuple[int, int]] = field(default_factory=set)    # walked around instead
    # Spindown Dice was pressed: (step, {tile: (item there, what it should turn into)})
    spun: tuple[int, dict] | None = None
    spin: tuple | None = None           # what it would do now (RoomController._spin)
    pickup_dodges: Counter = field(default_factory=Counter)   # ... on the way to each pickup


class RoomController:
    def __init__(self, policy: ItemPolicy | None = None, seed: int = 0,
                 combat=None, use: ItemUser | None = None,
                 decider: Decider | None = None) -> None:
        """`combat`: the low level, anything with `act(world) -> (move, shoot)`,
        `reset()`, `observe(obs)` and `debug` (BaselineCombat by default).
        `use`: who presses the active item and card/pill buttons (default: nobody).
        `decider`: who chooses what to take, reroll and use (default: today's rules)."""
        self.decider = decider or Decider(ValueChooser() if use is not None else RulesChooser())
        self.policy = policy or ItemPolicy.load()
        self.combat = combat if combat is not None else BaselineCombat()
        self.nav = Navigator()
        self.dodger = Dodger()
        self.use = use
        self.values = ItemValues.load()
        self.chests = {int(k): v for k, v in loot_config()["chests"].items()}
        self.shopping = None if use is None else Shopping(self.policy, self.values)
        self.rooms = None if use is None else Rooms(use=use.rules)
        self.beds: set[tuple[int, int]] = set()      # (stage, room) slept in this run
        # (stage, room, var, col, row) of pickups he walked at and couldn't get to
        self.unreachable: set[tuple[int, int, int, int, int]] = set()
        self.rng = random.Random(seed)
        self.counts: Counter = Counter()     # stuck, door_failed, wait_timeout, ...
        self.touched_items: set[int] = set()  # collectibles touched this run (active swaps)
        # "?" pedestals already taken from: (stage, room, tile). If one still shows "?", that is
        # the active he dropped there, or it couldn't be taken.
        self.touched_blind: set[tuple] = set()
        # (variant, subtype) of trinkets/pills/cards touched this run; only used
        # when the mod doesn't report held items.
        self.touched_swaps: set[tuple[int, int]] = set()
        self.state = _RoomState(-1, 0)
        self._before: tuple | None = None    # what he had touched, on entering the room

    def reset_run(self) -> None:
        self.counts.clear()
        self.touched_items.clear()
        self.touched_blind.clear()
        self.beds.clear()
        self.unreachable.clear()
        self.touched_swaps.clear()
        self.state = _RoomState(-1, 0)
        self.nav.reset()
        self.dodger.forget()
        self._before = None
        if self.use is not None:
            self.use.new_run()

    def rewound(self, world: World, step: int) -> int | None:
        """The room that was just taken back (Glowing Hourglass), once. What he touched there is
        forgotten; its fresh state comes with the next room."""
        was = None if self.use is None else self.use.rewinding
        if was is None:
            return None
        if (world.stage, world.room_id) == was[:2]:
            if world.room_clear:                  # he fought it out: the press did nothing
                self.use.rewinding = None
            return None
        self.use.rewinding = None
        stage, room, since = was
        if world.stage != stage or step - since > REWIND_WINDOW:
            return None
        if self._before is not None:
            items, blind, swaps, beds = self._before
            self.touched_items, self.touched_blind = set(items), set(blind)
            self.touched_swaps, self.beds = set(swaps), set(beds)
        self.counts["rewound"] += 1
        self.decider.outcome("use", "rewound")
        return room

    # ------------------------------------------------------------------ main

    def act(self, world: World, goal: Goal, step: int) -> RoomOutput:
        st = self.state
        if world.room_id != st.room_id:
            st = self.state = _RoomState(world.room_id, step)
            st.ignored = {u[2:] for u in self.unreachable
                          if u[:2] == (world.stage, world.room_id)}
            self.nav.reset()
            self.combat.reset()
            self.dodger.reset()
            self._before = (set(self.touched_items), set(self.touched_blind),
                            set(self.touched_swaps), set(self.beds))
            if self.use is not None:
                self.use.new_room(world)
        self._check_spin(world, step)
        if st.ladder is None:
            st.ladder = world.player.x, world.player.y
        st.pickup = None
        self.nav.over_spikes = False
        self.dodger.watch(world)
        out = self._decide(world, goal, step)
        if (out.mode in ("puzzle", "approach", "stuck", "blocked")
                or (out.tier == "mid" and world.room_clear)):
            self._dodge(world, goal, out)
        if out.tier == "low" or out.mode in ("approach", "stuck"):
            self._keep_off(world, goal, out)
        if out.mode == "cleanup":
            self._push(world, out)
        return out

    def _push(self, world: World, out: RoomOutput) -> None:
        """Give up a pickup he walks at without getting anywhere: across a pit, behind a
        pedestal. For the whole floor: he'd only push at it again on the next visit. Steps
        with no move (a wait), or steered around something, don't count."""
        st, p = self.state, world.player
        if (st.pickup is None or not out.move or out.wanted is not None
                or world.stats.get("holding")):
            return
        was = st.pushing
        if was is None or was[0] != st.pickup or math.dist(was[1], (p.x, p.y)) > PUSH_MOVED:
            st.pushing = st.pickup, (p.x, p.y), 0
            return
        st.pushing = st.pickup, was[1], was[2] + 1
        if was[2] + 1 >= PUSH_GIVE_UP:
            st.ignored.add(st.pickup)
            self.unreachable.add((world.stage, world.room_id, *st.pickup))
            self.counts["pickup_unreachable"] += 1

    def _keep_off(self, world: World, goal: Goal, out: RoomOutput) -> None:
        """While he fights, keep him off what costs something to touch, whoever fights."""
        move, priced = out.move, []
        if self.shopping is not None:
            # Whatever has a price is a wall: touching it buys it. The fighter doesn't see
            # prices (12-24: a deal nobody chose, and his D6 swapped for its item). Likewise
            # a card or pill he would swap his own for.
            priced = [(pk.x, pk.y) for pk in world.pickups
                      if pk.price != 0 and pk.sub != 0 or _would_swap(pk, world.stats)]
            if priced:
                move = self.dodger.keep_away(world, move, priced)
        # Nor does the fighter see pedestals and the way down. What to take is decided once the
        # fight is over: until then no swapping of actives (12-24: D6 and book, 20 times), and no
        # falling down the hole with leftovers still about (21 of 230 floors ended like that,
        # one with an item on the boss room's pedestal).
        later = [(pk.x, pk.y) for pk in world.pickups if self._decide_later(world, pk)]
        if world.room_clear and out.tier == "low":
            later += [world.grid.center(*t) for t in world.grid.tiles_of_type(GRID_TRAPDOOR)]
            later += world.lights
        if later:
            move = self.dodger.keep_away(world, move, priced + later)
        # Machines and beggars take their price too (3 logged hits in fights), but a touch is
        # still better than a hit. In a cleared room he may be there to play one. Spiked rocks
        # look like any other rock to the fighter.
        slots = bool(world.slots) and not (goal.kind == "play" and world.room_clear)
        if slots or (world.grid.types == GRID_ROCK_SPIKED).any():
            move = self.dodger.keep_off_machines(world, move, priced + later, slots)
        if move != out.move:
            out.wanted = out.move if out.wanted is None else out.wanted
            out.move = move

    def _decide_later(self, world: World, pk: Pickup) -> bool:
        """A free pedestal that a touch in passing could spoil: an active that swaps his own out,
        one of a choice, or a blocklisted item."""
        if pk.var != PICKUP_COLLECTIBLE or pk.price != 0 or pk.sub == COLLECTIBLE_NULL:
            return False
        return (pk.group != 0 or self.policy.harmful(pk)
                or pk.sub in self.policy.actives and bool(world.stats.get("active")))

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
        # Nor onto plain spikes by sliding or cutting a corner, unless they are the way.
        spikes = None
        if not (done or st.crossing is not None and st.crossing == st.pickup
                or self.nav.over_spikes or out.mode == "tap"):
            clock = world.spike_clock
            spikes = world.grid.spikes if clock is None else world.grid.spikes & ~clock.cycling
        move = self.dodger.steer(world, out.move, door, only_bombs=done, keep_off=spikes,
                                 machines=not (goal.kind == "play" and out.mode == "open"))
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
            if st.wander_until != st.wandered:
                st.wandered, st.wanders = st.wander_until, st.wanders + 1
            # Re-pick every 6 steps, or now if the current move heads onto spikes
            # (a random walk in a spike maze killed the bot at one heart).
            if (st.wander_until - step) % 6 == 0 or not self._wander_safe(world, st.wander_move[0]):
                safe = [m for m in range(1, S.N_MOVE) if self._wander_safe(world, m)]
                move = self.rng.choice(safe or range(1, S.N_MOVE))   # none safe: on a spike already
                st.wander_move = (move, self.rng.randrange(S.N_SHOOT))
            # No shots in the dark beside a barrel of TNT, unless it is what holds him up.
            move, shoot = st.wander_move
            p, center = world.player, world.grid.center
            if st.wanders <= TNT_WANDERS and any(math.dist(center(*t), (p.x, p.y)) < CLEAR_OF_BLAST
                                                 for t in tnt_tiles(world)):
                shoot = 0
            return RoomOutput(move, shoot, "stuck", "mid")

        out = self._fight_or_wait(world, step)
        if out is not None:
            if out.mode in ("combat", "approach"):
                out.press = self._button(world, goal, step, fighting=True)
            return out
        cost = self._walk_cost(world, goal)
        if st.bomb is not None and st.bomb.pressed is not None:
            return self._bomb(world, cost, st.bomb.stand, step)      # lit: get clear first
        out = self._puzzle(world, cost, step)
        if out is not None:
            return out
        spin = st.spin = self._spin(world, step, goal.hearts)
        take, reroll = self._pedestals(world, step, spin)
        buy, reroll_offers = self._offers(world, step, goal, spin)
        if not take and reroll is None:
            reroll = reroll_offers
        press = self._button(world, goal, step, fighting=False, reroll=None if take else reroll)
        if (not press and self.use is not None and st.once_wait < ONCE_WAIT
                and self.use.once_due(world, step)):
            st.once_wait += 1                    # still lifting it: don't walk out with it
            return RoomOutput(0, 0, "use", "mid")
        rerolling = reroll is not None and not take
        if press or rerolling:                   # rerolling: don't walk into the item meanwhile
            return RoomOutput(0, 0, "use", "mid", press=press)
        out = self._cleanup(world, cost, step, goal.hearts, take, buy)
        if out is not None:
            return out
        if reroll is not None:                   # what he wanted to take first is out of reach
            press = self._button(world, goal, step, fighting=False, reroll=reroll)
            return RoomOutput(0, 0, "use", "mid", press=press)
        return self._goal(world, cost, goal, step)

    def _button(self, world: World, goal: Goal, step: int, fighting: bool,
                reroll: tuple[str, tuple] | None = None) -> str | None:
        """The button to press now, if any. `reroll`: the one that was chosen to reroll with."""
        use = self.use
        if use is None:
            return None
        due: dict[str, tuple] = {}                   # button -> (what is held, why)
        if reroll and use.free(world) and use.ready(*reroll, step):
            spins = reroll[0] == "item" and reroll[1][0] in use.rules.actives["spindown"]
            due[reroll[0]] = (reroll[1], "spin" if spins else "reroll")
        options = use.menu(world, fighting, step, self.state.breach is not None, goal.to_boss,
                           swap=not fighting and self._other_card_here(world),
                           trapped=self.rooms.trapped(world))
        if options:
            s = world.stats
            state = {"room": world.room_id, "type": world.room_type, "clear": world.room_clear,
                     "fighting": fighting, "health": health(s),
                     "danger": round(use.danger.ahead(world), 1) if fighting else 0,
                     "missing": red_missing(s)}
            chosen, why = self.decider.ask(Decision("use", state, [*options, Option("hold")]),
                                           log=False)
            if chosen.skill == "use":
                due.setdefault(chosen.plan[0], (chosen.plan[1], why))
        if not due:
            return None
        button = min(due)                            # "item" before "pillcard"
        n, (held, why) = len(use.used), due[button]
        use.press(button, held, why, step)
        if len(use.used) > n:
            self.counts[f"use_{button}_{why.replace(' ', '_')}"] += 1
            if why == "rewind":
                use.rewound_from(world, step)
        if why == "spin" and self.state.spin is not None:      # what should come of it
            self.state.spun = step, {t: (f["item"], f["spins_to"])
                                     for t, f in self.state.spin[1].items()
                                     if f["item"] != HIDDEN}
        return button

    def _other_card_here(self, world: World) -> bool:
        """Does a card or pill he would take, had he not one already, lie within reach?"""
        s = world.stats
        if not world.room_clear or not (s.get("card") or s.get("pill")):
            return False
        grid, p, free = world.grid, world.player, {**s, "card": 0, "pill": 0}
        tiles = [grid.tile_of(pk.x, pk.y) for pk in world.pickups
                 if pk.var in (PICKUP_PILL, PICKUP_TAROTCARD) and self.policy.wants(pk, free)
                 and (pk.var, *grid.tile_of(pk.x, pk.y)) not in self.state.ignored]
        if not tiles:
            return False
        field = distance_field(avoid_spikes(grid, room_cost(world)), grid.tile_of(p.x, p.y))
        return any(grid.inside(c, r) and field[r, c] < INF for c, r in tiles)

    def _spin(self, world: World, step: int, phase: str) -> tuple | None:
        """What Spindown Dice would do here: (button and held, {tile: facts}, total gain), over
        all pedestals, priced ones too. None without it, or with a quest item about."""
        use, policy, s = self.use, self.policy, world.stats
        if use is None or not world.room_clear or (spinner := use.spinner(world, step)) is None:
            return None
        items = [pk for pk in world.pickups
                 if pk.var == PICKUP_COLLECTIBLE and pk.sub != COLLECTIBLE_NULL]
        if not items or any(pk.sub in policy.quest for pk in items):
            return None
        steps = 2 if CAR_BATTERY in self.touched_items else 1
        held = int(s.get("active", 0))
        held_value = self.values.worth(held, s)
        purse, conf = self.shopping.purse(world, phase), self.shopping.conf

        def value(item: int) -> int:
            return 0 if item == 0 or item in policy.blocklist else self.values.worth(item, s)

        facts = []
        for pk in items:
            # What a "?" becomes is as unknown as what it is.
            to = HIDDEN if pk.sub == HIDDEN else result(pk.sub, policy.spindown_ids, steps)
            f = {"spins_to": None if to == HIDDEN else to, "group": pk.group, "cost": 0}
            for key, item in (("", pk.sub), ("spun_", to)):
                f[key + "value"] = value(item)
                f[key + "active"] = item in policy.actives
                f[key + "once"] = use.once(world, item)
                if pk.price != 0:                        # the price stays [VERIFY]
                    offer = {"price": pk.price, "value": value(item), "what": "item"}
                    f[key + "can"] = payable(pk.price) and allowed(purse, [offer], conf)
                    f["cost"] = f["cost"] or f[key + "can"] and -value_of(purse, [
                        {**offer, "value": 0, "group": 0, "active": False, "once": False}], conf)
            facts.append(f)
        each, total = gains(facts, held_value, self.values.limits)
        tiles = {world.grid.tile_of(pk.x, pk.y):
                 {"item": pk.sub, "spins_to": f["spins_to"], "spun_value": f["spun_value"],
                  "gain": g} for pk, f, g in zip(items, facts, each, strict=True)}
        return spinner, tiles, total

    def _check_spin(self, world: World, step: int) -> None:
        """Did the pedestals turn into what the table said? Logged, to check the rule."""
        st = self.state
        if st.spun is None:
            return
        since, was = st.spun
        now = {world.grid.tile_of(pk.x, pk.y): pk.sub for pk in world.pickups
               if pk.var == PICKUP_COLLECTIBLE}
        changed = any(now.get(t, 0) != old for t, (old, _) in was.items())
        if not changed:
            charged = (int(world.stats.get("active_charge", 0))
                       >= int(world.stats.get("active_max", 0)))
            if step - since <= SPIN_WAIT:
                return
            if charged:                              # the press did nothing
                st.spun = None
                return
        for tile, (old, predicted) in was.items():
            got = now.get(tile, 0)
            if got == HIDDEN:
                continue
            event = "spin_as_predicted" if got == predicted else "spin_mismatch"
            self.counts[event] += 1
            self.decider.lines.append({"t": "spin", "event": event, "room": world.room_id,
                                       "tile": list(tile), "was": old,
                                       "predicted": predicted, "got": got})
        st.spun = None

    def _pedestals(self, world: World, step: int, spin: tuple | None = None,
                   ) -> tuple[dict[tuple[int, int], Option], tuple[str, tuple] | None]:
        """What to do about the free items in a cleared room: the tiles to take from, and what
        to reroll (or spin down) the rest with once those are taken. Each pedestal is its own
        decision, with all of them in view."""
        s, grid, policy = world.stats, world.grid, self.policy
        items = [pk for pk in world.pickups if pk.var == PICKUP_COLLECTIBLE
                 and pk.sub != COLLECTIBLE_NULL and pk.price == 0]
        if not items or not world.room_clear:
            return {}, None
        reroller = self.use.reroller(world, step) if self.use is not None else None
        held = int(s.get("active", 0))
        if (reroller is not None and reroller[1][0] in self.use.rules.no_actives
                and any(pk.sub == HIDDEN or pk.sub in policy.actives for pk in items)):
            reroller = None                      # Void would swallow an active as well
        # None: not for him to know (HIDDEN).
        seen = {grid.tile_of(pk.x, pk.y): {
            "item": pk.sub if pk.sub != HIDDEN else None,
            "quality": policy.quality.get(pk.sub, 0) if pk.sub != HIDDEN else None,
            "value": 0 if pk.sub in policy.blocklist else self.values.worth(pk.sub, s),
            "active": pk.sub in policy.actives if pk.sub != HIDDEN else None,
            "quest": pk.sub in policy.quest,
            "once": self.use is not None and self.use.once(world, pk.sub),
            "wanted": policy.wants(pk, s), "group": pk.group} for pk in items}
        for pk, item in zip(items, seen.values(), strict=True) if len(seen) == len(items) else ():
            if item["active"] and (pk.touched or pk.sub in self.touched_items):
                item["old"] = True                   # he held it before
        if world.room_type == ROOM_LIBRARY and self.rooms is not None:
            c, had = self.rooms.conf["library"], self.touched_items | {held}
            books = frozenset(c["books"])
            for item in seen.values() if len(books & had) < c["want"] else ():
                if item["item"] in books - had and not item["group"]:
                    item["book"] = True              # three different ones make him Bookworm
        state = {"room": world.room_id, "type": world.room_type, "stage": world.stage,
                 "health": health(s), "max_hearts": int(s.get("max_hearts", 0)), "held": held,
                 "held_value": self.values.worth(held, s) if held in policy.actives else None,
                 "blind": any(pk.sub == HIDDEN for pk in items),
                 "items": list(seen.values())}
        if spin is not None:
            state["spin_total"] = spin[2]
            for tile, item in seen.items():
                item |= {k: spin[1][tile][k] for k in ("spins_to", "spun_value", "gain")}
        take, reroll, spun = {}, False, False
        for n, (tile, item) in enumerate(seen.items()):
            options = []
            if item["item"] not in policy.blocklist:
                args = {k: item[k] for k in ("item", "quality", "value", "wanted")}
                if held in policy.actives and item["active"]:
                    args |= {"once": item["once"], "drops": held,
                             "drops_quality": policy.quality.get(held, 0),
                             "drops_value": state["held_value"]}
                options.append(Option("take", args))
            if reroller is not None:
                options.append(Option("reroll", {"with": reroller[1][0]}))
            if spin is not None:
                options.append(Option("spin", {"with": spin[0][1][0], "becomes": item["spins_to"],
                                               "total": spin[2]}))
            chosen, _ = self.decider.ask(
                Decision("pedestal", {**state, "item": item["item"], "this": n},
                         [*options, Option("leave")]), world.room_id, tile)
            if chosen.skill == "take":
                take[tile] = chosen
            reroll |= chosen.skill == "reroll"
            spun |= chosen.skill == "spin"
        if spun:
            return take, spin[0]
        return take, reroller if reroll else None

    def _offers(self, world: World, step: int, goal: Goal, spin: tuple | None = None,
                ) -> tuple[Pickup | None, tuple[str, tuple] | None]:
        """What to buy next of all that has a price in a cleared room, or what to reroll (or
        spin down) it with. One decision for the lot (agent/shopping.py)."""
        st, shop, priced = self.state, self.shopping, [p for p in world.pickups if p.price != 0]
        if shop is None or not world.room_clear:
            return None, None
        was, st.buying = st.buying, None
        if was is not None and not any(
                (p.var, p.sub, p.price) == (was.var, was.sub, was.price)
                and math.dist((p.x, p.y), (was.x, was.y)) < S.TILE / 2 for p in priced):
            self.counts["bought"] += 1
            self.decider.outcome("offer", "bought")
            st.buy_wait = 0
        tile_of = world.grid.tile_of
        found = shop.offers([p for p in priced if (p.var, *tile_of(p.x, p.y)) not in st.ignored],
                            world.stats, lambda i: self.use.once(world, i))
        # A spin may make something of what he has no use for now.
        if spin is not None and not any(
                pk.var == PICKUP_COLLECTIBLE and pk.sub != COLLECTIBLE_NULL for pk in priced):
            spin = None
        if not found and spin is None:
            return None, None
        offers = [fact for _, fact in found]
        state = {"room": world.room_id, "type": world.room_type,
                 **shop.purse(world, goal.hearts), "offers": offers}
        if spin is not None:
            for pk, f in found:
                if f["what"] == "item":
                    f |= {k: spin[1][tile_of(pk.x, pk.y)][k] for k in ("spins_to", "gain")}
            state["spin_total"] = spin[2]
        options = [Option("buy", {"offer": n, "what": f["what"], "id": f["id"]}, cost=price_of(f),
                          plan=pk)
                   for n, (pk, f) in enumerate(found) if allowed(state, [f], shop.conf)]
        conf, reroller = shop.conf["reroll"], self.use.reroller(world, step)
        if (reroller is not None and goal.hearts in conf["from_phase"]
                and reroller[1][0] not in conf["not_with"]
                and any(f["what"] == "item" and shop.could_pay(state, f) for f in offers)):
            options.append(Option("reroll", {"with": reroller[1][0]}))
        if spin is not None:
            options.append(Option("spin", {"with": spin[0][1][0], "total": spin[2]}))
        chosen, _ = self.decider.ask(Decision("offer", state, [*options, Option("leave")]))
        if chosen.skill == "spin":
            return None, spin[0]
        if chosen.skill == "reroll":
            return None, reroller
        st.buying = chosen.plan if chosen.skill == "buy" else None
        return st.buying, None

    def _worth_spikes(self, world: World, pk: Pickup, phase: str) -> bool:
        """Is what lies there worth walking over spikes for? (agent/health_value.py)"""
        stats, model = world.stats, health_value.default()
        price = model.conf["spikes"]["crossing"]
        if not model.keeps(stats, health_value.damage(stats, price)):
            return False
        value = 0.0
        if pk.var == PICKUP_COLLECTIBLE:
            value = self.values.worth(pk.sub, stats)
        elif self.shopping is not None:              # without abilities: items only
            if pk.var == PICKUP_COIN:
                coins = int(stats.get("coins", 0))
                value = model.coins(coins, coins + COINS.get(pk.sub, 0))
            elif pk.var in self.chests:
                value = self.chests[pk.var]
            elif (fact := self.shopping.fact(pk, stats)) is not None:
                value = value_of(self.shopping.purse(world, phase), [fact], self.shopping.conf)
        return model.pays(value, model.damage_cost(stats, price, world.stage))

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
        focused = self._focus(world, step, move, shoot)
        if focused is not None:
            return focused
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
            self.nav.goal = None                      # a new walk, though maybe to the same tile
            return self._approach(world, step, move, shoot)
        return RoomOutput(move, shoot, "combat", "low")

    def _no_progress(self, world: World, step: int) -> bool:
        """No new low of the enemies' total health for NO_PROGRESS steps.

        Any damage resets the stall watchdogs, and Boils grow back: a fight can go on for
        4 minutes without getting anywhere. The total counts burrowed enemies too (or going
        under would look like damage). A kind not seen before adds its health to the low: a
        second wave, what an enemy splits into.
        """
        st = self.state
        enemies = [e for e in world.enemies if e.type not in UNHURTABLE]
        total = sum(e.hp for e in enemies)
        new = sum(e.hp for e in enemies if (e.type, e.var) not in st.low_kinds)
        st.low_kinds.update((e.type, e.var) for e in enemies)
        if st.low_hp is None or total == 0:
            st.low_hp, st.low_at = total, step
        elif new:
            st.low_hp, st.low_at = min(st.low_hp + new, total), step
        elif total < st.low_hp - 0.5:
            st.low_hp, st.low_at = total, step
        return step - st.low_at > NO_PROGRESS

    def _focus(self, world: World, step: int, move: int, shoot: int) -> RoomOutput | None:
        """A fight that gets nowhere: APPROACH one enemy, and no other until it dies.

        "It dies": there is one fewer of its kind. The mod sends no id, so it is followed as
        the nearest of its kind to where it last was. Another NO_PROGRESS steps without a
        new low and another enemy is picked. None: fight as usual.

        Never with a boss there: there is nothing to choose between, and the scripted approach
        would stand in for the fighter until it died (COMBAT_DRY covers "nothing hurt").
        """
        st = self.state
        if any(e.boss for e in world.enemies):
            st.low_hp = None                          # the 30 s start when no boss is left
            return None if st.focus is None else self._unfocus(step)
        stuck = self._no_progress(world, step)
        if st.focus is not None:
            kind, (x, y), count = st.focus[:2], st.focus[2:4], st.focus[4]
            same = [e for e in world.enemies if (e.type, e.var) == kind]
            if len(same) < count:                     # dead
                return self._unfocus(step)
            target = min(same, key=lambda e: math.hypot(e.x - x, e.y - y))
            st.focus = (*kind, target.x, target.y, len(same))
        if stuck and world.targets:
            others = world.targets
            if st.focus is not None:                  # that one can't be killed: another
                others = [e for e in others if e != target]
                if not others:                        # no other: the usual fight for a while
                    return self._unfocus(step)
            grid, p = world.grid, world.player
            field = distance_field(avoid_spikes(grid, self._cost(world)), grid.tile_of(p.x, p.y))
            spot = firing_spot(world, field, others)          # the quickest to get a shot at
            target = spot[0] if spot else min(others, key=lambda e: walk_dist(grid, field, e))
            count = sum((e.type, e.var) == (target.type, target.var) for e in world.enemies)
            st.focus = (target.type, target.var, target.x, target.y, count)
            st.low_at, st.approach_fails = step, 0
            st.approach_spot, self.nav.goal = None, None
            self.counts["no_progress"] += 1
        if st.focus is None or not (target.active and target.tangible and target.vulnerable):
            return None                               # burrowed, shut: the usual fight
        st.stall, st.dry_since, st.approach_until = None, step, -1      # theirs start after
        return self._approach(world, step, move, shoot, target)

    def _unfocus(self, step: int) -> None:
        """Back to the usual fight, with its watchdogs and the 30 s started afresh."""
        st = self.state
        st.focus = st.stall = st.approach_spot = None
        st.approach_until, st.dry_since, st.low_at = -1, step, step

    def _approach(self, world: World, step: int, move: int, shoot: int,
                  only: Enemy | None = None) -> RoomOutput:
        grid, p, st = world.grid, world.player, self.state
        cost = self._cost(world)
        field = distance_field(avoid_spikes(grid, cost), grid.tile_of(p.x, p.y))
        enemies = world.targets or [e for e in world.threats if e.type not in UNHURTABLE]
        if only is not None:                  # it can be hurt, so there are targets
            enemies = [only]
        if not enemies:
            return RoomOutput(move, shoot, "combat", "low")
        if st.approach_fails <= APPROACH_TRIES:
            spot = firing_spot(world, field, enemies,
                               **({} if world.targets else {"standoff": GUARDED_STANDOFF}),
                               keep=st.approach_spot)
            if spot is not None:
                # What can't be hurt now is waited for: a closed Host opened after 60 updates on
                # average with him near, and after 500 while tears kept hitting it.
                fire = (aimed_shot(world, enemies) or shoot) if world.targets else 0
                return self._to_spot(world, cost, spot, step, fire)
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
        if world.grid.tile_of(p.x, p.y) == tile:
            self.nav.goal = None                     # pushed off it later: a new walk, not "stuck"
        else:
            out = self._navigate(world, cost, tile, step, "approach")
            if out.mode == "blocked":
                return RoomOutput(out.move, out.shoot, "approach", "low")
            if out.event == "stuck":
                self.nav.goal = None                 # another full try after the random walk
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
        tile = self._next_plate(world, cost, plates)
        out = self._navigate(world, cost, tile, step, "puzzle", arrive=8.0)
        if out.event == "no_path":
            self.state.puzzle_fails = PUZZLE_TRIES
        elif out.event == "stuck":
            self.state.puzzle_fails += 1
        return out

    @staticmethod
    def _next_plate(world: World, cost: np.ndarray,
                    plates: list[tuple[int, int]]) -> tuple[int, int]:
        """The plate with the shortest walk. One walled in by rocks or pits is left until
        pressing another has opened the way to it: going for the nearest in a straight line,
        he stood still for 2 minutes (12-25, `d.438`)."""
        p, grid = world.player, world.grid
        start = grid.tile_of(p.x, p.y)
        # Around spikes that stay up if there is such a way, over any of them if not.
        for c in (over_cycling(world, cost), cost):
            field = distance_field(c, start)
            walk = {t: field[t[1], t[0]] for t in plates}
            if any(math.isfinite(d) for d in walk.values()):
                break
        return min(plates, key=lambda t: (walk[t], math.dist(grid.center(*t), (p.x, p.y))))

    def _cleanup(self, world: World, cost: np.ndarray, step: int, hearts: str,
                 take: dict[tuple[int, int], Option], buy: Pickup | None = None,
                 ) -> RoomOutput | None:
        """Collect what is worth it. `take`: the tiles of the pedestals to take from. `buy`:
        the priced thing to walk onto, once nothing free is left (coins!)."""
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
        holes = () if self.shopping is None else [
            *grid.tiles_of_type(GRID_TRAPDOOR), *(grid.tile_of(*at) for at in world.lights)]
        no_coins = unsafe(world, stats)
        wanted = []
        for pk in world.pickups:
            col, row = grid.tile_of(pk.x, pk.y)
            wants = (pk == buy if pk.price != 0
                     else (col, row) in take if pk.var == PICKUP_COLLECTIBLE
                     else self._tired(world) if pk.var == PICKUP_BED
                     else self.policy.wants(pk, stats, hearts))
            if (pk.var, col, row) in st.ignored or not wants:
                continue
            if no_coins and pk.var == PICKUP_COIN and pk.price == 0:
                continue
            if (col, row) in holes:
                continue                         # he gets it on the way down
            if (pk.price == 0 and pk.var == PICKUP_COLLECTIBLE
                    and self._touched(world, pk, (col, row), take)):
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
            if not on_foot and not paid and not self._worth_spikes(world, pk, hearts):
                continue                         # only reachable over spikes: not worth a heart
            wanted.append((p.dist(pk.x, pk.y), pk, (col, row), not on_foot))
        if len(wanted) > 1:
            wanted = [w for w in wanted if w[1] != buy]
        # One red heart at a time, the one that heals most (then wastes least, then nearest).
        red = [w for w in wanted if w[1].var == PICKUP_HEART and w[1].sub in RED_VALUE]
        if len(red) > 1:
            def fit(w):
                size = RED_VALUE[w[1].sub]
                return -min(size, red_missing(stats)), size, w[0]
            best = min(red, key=fit)
            wanted = [w for w in wanted if w is best or all(w is not r for r in red)]
        if not wanted:
            return None
        st.cleanup += 1
        # Stick to the one he set out for: with two at the same distance, each step towards one
        # made the other nearer (80K2 79VR: 450 steps left and right). It may be sliding.
        was = st.chosen

        def moved(w) -> float:                  # from where the chosen one was last seen
            return math.dist((was.x, was.y), (w[1].x, w[1].y))

        same = [] if was is None else [
            w for w in wanted
            if (w[1].var, w[1].sub) == (was.var, was.sub) and moved(w) < S.TILE]
        dist, pk, tile, over_spikes = (min(same, key=moved) if same
                                       else min(wanted, key=lambda w: w[0]))
        st.chosen = pk
        st.pickup = (pk.var, *tile)
        st.crossing = st.pickup if over_spikes else None
        if pk == buy and dist < PICKUP_REACH and not stats.get("holding"):
            st.buy_wait += 1
            if st.buy_wait > BUY_WAIT:               # it won't sell
                st.buy_wait, st.buying = 0, None
                st.ignored.add(st.pickup)
                self.counts["buy_failed"] += 1
                self.decider.outcome("offer", "buy_failed")
        # Standing on what he buys or sleeps in has its own limit.
        if pk == buy and dist < PICKUP_REACH or pk.var == PICKUP_BED and dist < BED_REACH:
            st.pushing = None
        if pk.var == PICKUP_BED and dist < BED_REACH:
            st.bed_steps += 1
            if st.bed_steps > BED_WAIT:              # it works once, and doesn't show it
                self.beds.add((world.stage, world.room_id))
        if dist < PICKUP_REACH and pk.var in SWAPPABLE:
            self.touched_swaps.add((pk.var, pk.sub))
        if dist < PICKUP_REACH and pk.var == PICKUP_COLLECTIBLE:
            if pk.wait > 0 or stats.get("holding"):      # (can't take one while lifting another)
                # Fresh pedestal (boss items): it can't be taken for ~20 frames.
                # Stand on it until it can; don't write it off as touched yet.
                move = 0 if dist < 6 else direction_to_move(pk.x - p.x, pk.y - p.y)
                return RoomOutput(move, 0, "cleanup", "mid")
            if pk.sub == HIDDEN:
                self.touched_blind.add((world.stage, world.room_id, tile))
            else:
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

    def _forget_unreachable(self, world: World) -> None:
        self.state.ignored.clear()
        self.unreachable -= {u for u in self.unreachable
                             if u[:2] == (world.stage, world.room_id)}

    def _tired(self, world: World) -> bool:
        return (self.rooms is not None and (world.stage, world.room_id) not in self.beds
                and self.rooms.tired(world.stats))

    def _touched(self, world: World, pk: Pickup, tile: tuple[int, int],
                 take: dict[tuple[int, int], Option]) -> bool:
        """Has he taken from this pedestal before, so that it would only swap back? A swap for an
        active worth more can't go back and forth: that is how he undoes a bad blind one."""
        if pk.sub == HIDDEN:
            return (world.stage, world.room_id, tile) in self.touched_blind
        args = take[tile].args
        if pk.sub in self.policy.actives and not world.stats.get("active"):
            return False                         # what he held is used up: take the old one back
        gain = "drops" in args and (args["once"] or args["value"] > args["drops_value"])
        return pk.sub in self.touched_items and not gain

    @staticmethod
    def _on_spikes(world: World) -> bool:
        p, k = world.player, 0.7 * world.player.r
        return any(world.grid.spiky(*world.grid.tile_of(p.x + dx, p.y + dy))
                   for dx in (-k, k) for dy in (-k, k))

    def _goal(self, world: World, cost: np.ndarray, goal: Goal, step: int) -> RoomOutput:
        if goal.kind == "door":
            return self._door(world, cost, goal.slot, step, goal.breach)
        if goal.kind == "bomb" and goal.tile is not None:
            return self._bomb(world, cost, goal.tile, step)
        if goal.kind in ("open", "unlock", "reach") and goal.tile is not None:
            job = (goal.kind, goal.tile)
            have = (bombs_held(world.stats) if goal.kind == "reach"
                    else keys_held(world.stats))
            if self.state.job is None or self.state.job[0] != job:
                self.state.job = (job, step, have)
            _, since, had = self.state.job
            out = getattr(self, "_" + goal.kind)(world, cost, goal, step, had - have)
            if out.event is None and goal.kind != "reach" and step - since > OPEN_LIMIT:
                out = RoomOutput(0, 0, "open", "mid", goal.kind + "_failed")
            if out.event is not None:
                self.state.job = None
                self.counts[out.event] += 1
            return out
        if goal.kind in ("play", "tap") and goal.tile is not None:
            what = goal.pay or "health"
            have = health(world.stats) if goal.kind == "tap" else amount(world.stats, what)
            st, job = self.state, (goal.kind, goal.tile)
            if st.job is None or st.job[0] != job:
                st.job, st.paid, st.paid_at, st.had = (job, step, have), 0, step, have
                st.items, st.turned = _items(world), step
            st.paid_at += max(0, step - st.turned - 1)
            st.turned = step
            if have < st.had:
                st.paid, st.paid_at = st.paid + st.had - have, step
            st.had = have
            out = getattr(self, "_" + goal.kind)(world, cost, goal, step, have)
            if out.event is None and step - st.job[1] > (
                    PLAY_LIMIT if goal.kind == "play" else OPEN_LIMIT):
                out = RoomOutput(0, 0, "open", "mid", goal.kind + "_failed")
            if out.event is not None:
                st.job = None
                self.counts[out.event] += 1
            return out
        if goal.kind == "climb":
            return self._climb(world, step)
        if goal.kind == "trapdoor":
            tiles = world.grid.tiles_of_type(GRID_TRAPDOOR)
            if not tiles:
                return RoomOutput(0, 0, "navigate", "mid", "no_trapdoor")
            p, grid = world.player, world.grid
            tile = min(tiles, key=lambda t: math.dist(grid.center(*t), (p.x, p.y)))
            cost = cost.copy()
            cost[tile[1], tile[0]] = 1.0             # `_walk_cost` keeps him off it
            if (grid.states[tile[1], tile[0]] == TRAPDOOR_CLOSED
                    and math.dist(grid.center(*tile), (p.x, p.y)) < TRAPDOOR_CLEAR):
                # Shut because we're near it (it was hovered over for ~150 frames
                # once): step back until it opens.
                away = self._away_from(world, cost, tile)
                if away is not None:
                    return self._navigate(world, cost, away, step, "navigate")
            return self._navigate(world, cost, tile, step, "navigate", arrive=6.0)
        if goal.kind == "beam":                      # up to the Cathedral
            p, grid = world.player, world.grid
            if not world.lights:
                return RoomOutput(0, 0, "navigate", "mid", "no_beam")
            x, y = min(world.lights, key=lambda at: math.dist(at, (p.x, p.y)))
            if p.dist(x, y) < S.TILE:                # it needn't stand on a tile's center
                return RoomOutput(direction_to_move(x - p.x, y - p.y), 0, "navigate", "mid")
            cost, tile = cost.copy(), grid.tile_of(x, y)
            cost[tile[1], tile[0]] = 1.0
            return self._navigate(world, cost, tile, step, "navigate")
        if goal.kind == "tile" and goal.tile is not None:
            chest = world.big_chest
            if chest is not None and goal.tile == world.grid.tile_of(chest.x, chest.y):
                away = self._off_the_chest(world, cost, chest, step)
                if away is not None:
                    return self._navigate(world, cost, away, step, "navigate")
            return self._navigate(world, cost, goal.tile, step, "navigate")
        return RoomOutput(0, 0, "idle", "mid")

    def _off_the_chest(self, world: World, cost: np.ndarray, chest: Pickup,
                       step: int) -> tuple[int, int] | None:
        """Where to step while the big chest he stood on did nothing; None: walk into it."""
        st, p, grid = self.state, world.player, world.grid
        d = p.dist(chest.x, chest.y)
        if st.off_chest is not None and (d >= CHEST_OFF or step - st.off_chest > CHEST_BACK):
            st.on_chest = st.off_chest = None
        if st.off_chest is None:
            if d >= CHEST_ON:
                return None
            if st.on_chest is None:
                st.on_chest = step
            if step - st.on_chest <= CHEST_WAIT:
                return None
            st.off_chest = step
            self.counts["chest_retry"] += 1
        # The nearest open tile far enough from it (a hole beside it has no finite cost).
        spots = [(math.dist(grid.center(c, r), (p.x, p.y)), (c, r))
                 for r, c in np.argwhere(cost < INF).tolist()
                 if math.dist(grid.center(c, r), (chest.x, chest.y)) >= CHEST_OFF + S.TILE / 2]
        return min(spots)[1] if spots else None

    def _open(self, world: World, cost: np.ndarray, goal: Goal, step: int,
              spent: int) -> RoomOutput:
        """Walk into the chest until it opens ("open_done"), or has taken `goal.spend` keys."""
        grid, p = world.grid, world.player
        x, y = grid.center(*goal.tile)
        chests = [pk for pk in world.pickups if pk.var == goal.var and pk.sub != CHEST_OPENED
                  and math.dist((pk.x, pk.y), (x, y)) < CHEST_MOVED]
        if not chests or goal.spend and spent >= goal.spend:
            return RoomOutput(0, 0, "open", "mid", "open_done")
        pk = min(chests, key=lambda c: math.dist((c.x, c.y), (x, y)))
        if (p.dist(pk.x, pk.y) < S.TILE
                and not crosses_spikes(grid, (p.x, p.y), (pk.x, pk.y))):
            return RoomOutput(direction_to_move(pk.x - p.x, pk.y - p.y), 0, "open", "mid")
        out = self._navigate(world, cost, grid.tile_of(pk.x, pk.y), step, "open", arrive=4.0,
                             allow_spikes=False)
        out.event = "open_failed" if out.event in ("no_path", "stuck") else None
        return out

    def _unlock(self, world: World, cost: np.ndarray, goal: Goal, step: int,
                spent: int) -> RoomOutput:
        """Push into the key block `goal.aim` from `goal.tile` until it is gone."""
        grid, p = world.grid, world.player
        if grid.walkable(*goal.aim):
            self._forget_unreachable(world)          # what was out of reach may not be now
            return RoomOutput(0, 0, "open", "mid", "unlock_done")
        if grid.tile_of(p.x, p.y) != goal.tile:
            out = self._navigate(world, cost, goal.tile, step, "open", allow_spikes=False)
            out.event = "unlock_failed" if out.event in ("no_path", "stuck") else None
            return out
        x, y = grid.center(*goal.tile)
        dx, dy = goal.aim[0] - goal.tile[0], goal.aim[1] - goal.tile[1]
        off = y - p.y if dx else x - p.x             # line up first, then straight into it
        if abs(off) > SPOT_REACH:
            return RoomOutput(direction_to_move(0 if dx else off, off if dx else 0), 0,
                              "open", "mid")
        return RoomOutput(direction_to_move(dx, dy), 0, "open", "mid")

    def _play(self, world: World, cost: np.ndarray, goal: Goal, step: int,
              have: int) -> RoomOutput:
        """Walk into the machine or beggar, again and again, until it has had `goal.spend`, is
        gone, or has changed the items here (a restock machine)."""
        st, grid, p = self.state, world.grid, world.player
        x, y = grid.center(*goal.tile)
        here = any(m.get("var") == goal.var and math.dist((m["x"], m["y"]), (x, y)) < S.TILE
                   for m in world.raw.get("slots", []))
        if (not here or st.paid + goal.each > goal.spend or have < goal.each
                or _items(world) != st.items):
            return RoomOutput(0, 0, "open", "mid",
                              "play_done" if st.paid or not here else "play_failed")
        dx, dy = goal.tile[0] - goal.aim[0], goal.tile[1] - goal.aim[1]
        if math.dist(grid.center(*goal.aim), (p.x, p.y)) > PLAY_NEAR:
            st.paid_at = max(st.paid_at, step - PLAY_PUSH)
            out = self._navigate(world, cost, goal.aim, step, "open", allow_spikes=False)
            if out.event in ("no_path", "stuck"):
                out.event = "play_done" if st.paid else "play_failed"
            else:
                out.event = None
            return out
        self.nav.goal = None                         # the next walk there starts its clock anew
        if step - st.paid_at > PLAY_DRY:             # broken, or it takes nothing from him
            return RoomOutput(0, 0, "open", "mid", "play_done" if st.paid else "play_failed")
        sx, sy = grid.center(*goal.aim)
        off = sy - p.y if dx else sx - p.x           # line up first, then straight into it
        if abs(off) > SPOT_REACH:
            return RoomOutput(direction_to_move(0 if dx else off, off if dx else 0), 0,
                              "open", "mid")
        away = (step - st.job[1]) % (PLAY_PUSH + PLAY_BACK) >= PLAY_PUSH
        return RoomOutput(direction_to_move(-dx if away else dx, -dy if away else dy), 0,
                          "open", "mid")

    def _tap(self, world: World, cost: np.ndarray, goal: Goal, step: int,
             have: int) -> RoomOutput:
        """Stand on the spikes until they have hurt him once."""
        if self.state.paid:
            return RoomOutput(0, 0, "tap", "mid", "tap_done")
        if world.grid.tile_of(world.player.x, world.player.y) == goal.tile:
            # Still invincible from the last time. Not up to `nav`: it went to and fro over the
            # center until it called that stuck (12-24). The job's time limit ends it.
            return RoomOutput(brake_to(world, *world.grid.center(*goal.tile)), 0, "tap", "mid")
        out = self._navigate(world, cost, goal.tile, step, "tap", arrive=6.0)
        out.event = "tap_failed" if out.event in ("no_path", "stuck") else None
        return out

    def _climb(self, world: World, step: int) -> RoomOutput:
        """Out of a crawl space the way he came: below the ladder, then up. A stopgap (S14):
        nothing here knows about falling or jumping."""
        st, dx = self.state, self.state.ladder[0] - world.player.x
        st.climb_since = step if st.climb_since is None else st.climb_since
        if step - st.climb_since > CLIMB_PUSH:
            st.climb_since = None
            st.wander_until = step + WANDER_STEPS
        up = abs(dx) <= SPOT_REACH
        return RoomOutput(direction_to_move(0 if up else dx, -1 if up else 0), 0, "climb", "mid")

    def _reach(self, world: World, cost: np.ndarray, goal: Goal, step: int,
               spent: int) -> RoomOutput:
        """Clear the rocks on the way to `goal.tile`, with at most `goal.spend` bombs. The
        pickups themselves are then `_cleanup`'s."""
        st, grid, p = self.state, world.grid, world.player
        if st.bomb is None or st.bomb.pressed is None:
            if astar(avoid_spikes(grid, cost), grid.tile_of(p.x, p.y), goal.tile) is not None:
                st.bomb = st.breach = None
                self._forget_unreachable(world)      # it was out of reach until now
                return RoomOutput(0, 0, "bomb", "mid", "reach_done")
            if spent > goal.spend or spent == goal.spend > 0:
                return RoomOutput(0, 0, "bomb", "mid", "reach_failed")
        out = self._open_way(world, cost, goal.tile, step)
        if out is None:
            return RoomOutput(0, 0, "bomb", "mid", "reach_failed")
        if out.event in ("no_path", "stuck"):        # on the way to where he shoots a barrel from
            out.event = "reach_failed"
        else:
            out.event = None
        return out

    def _bomb(self, world: World, cost: np.ndarray, stand: tuple[int, int],
              step: int) -> RoomOutput:
        """Walk to `stand`, drop a bomb, get out of its reach and wait for it. Ends with the
        event "bombed" (it went off; whether it helped is for the caller to see) or
        "bomb_failed"."""
        st, grid, p = self.state, world.grid, world.player
        job = st.bomb
        if job is None or (job.pressed is None and job.stand != stand):
            job = st.bomb = _BombJob(stand, step)
        mine = own_bombs(world)
        if job.pressed is not None and mine:
            job.seen = max(mine, key=lambda b: b.get("age", 0))
            job.gone = None
        elif (job.pressed is not None and job.seen is None and step - job.pressed >= BOMB_WAIT
                and bombs_held(world.stats) < job.had):
            x, y = grid.center(*stand)               # came and went while something else ran
            job.seen = {"x": x, "y": y}
        if job.seen is not None:
            if not mine:
                job.gone = step if job.gone is None else job.gone
                if step - job.gone >= BOMB_SETTLE:
                    st.bomb = None
                    self.counts["bombed"] += 1
                    return RoomOutput(0, 0, "bomb", "mid", "bombed")
            return self._get_clear(world, cost, job, step)
        if step - job.since > BOMB_LIMIT:
            return self._bomb_failed()
        if job.pressed is not None:
            if step - job.pressed < BOMB_WAIT:
                return self._get_clear(world, cost, job, step)
            job.pressed = None                       # no bomb came of it
        if bombs_held(world.stats) <= 0 or not world.can_press or job.tries >= BOMB_TRIES:
            return self._bomb_failed()
        x, y = grid.center(*stand)
        if math.dist((x, y), (p.x, p.y)) > 10:
            if grid.tile_of(p.x, p.y) == stand:
                return RoomOutput(direction_to_move(x - p.x, y - p.y), 0, "bomb", "mid")
            out = self._navigate(world, cost, stand, step, "bomb", arrive=8.0)
            return self._bomb_failed() if out.event in ("no_path", "stuck") else out
        if world.stats.get("holding"):
            return RoomOutput(0, 0, "bomb", "mid")
        job.away = retreat(world, cost, stand, (x, y))
        if job.away is None:
            return self._bomb_failed()
        job.pressed, job.tries = step, job.tries + 1
        job.had = bombs_held(world.stats)
        return RoomOutput(0, 0, "bomb", "mid", press="bomb")

    def _bomb_failed(self) -> RoomOutput:
        self.state.bomb = None
        self.counts["bomb_failed"] += 1
        return RoomOutput(0, 0, "bomb", "mid", "bomb_failed")

    def _get_clear(self, world: World, cost: np.ndarray, job: _BombJob, step: int) -> RoomOutput:
        """Walk to the tile picked when the bomb went down (another if the blast is bigger)."""
        grid, p, b = world.grid, world.player, job.seen
        scale = float(b.get("radius_mult") or 1.0) if b else 1.0
        if b and job.away is not None:
            at = (b["x"], b["y"])
            if math.dist(grid.center(*job.away), at) < CLEAR_OF_BLAST * scale - S.TILE / 4:
                job.away = retreat(world, cost, grid.tile_of(p.x, p.y), at, scale) or job.away
        if job.away is None:
            return RoomOutput(0, 0, "bomb", "mid")
        if grid.tile_of(p.x, p.y) == job.away:
            # Not at the near edge of the tile, up to 20 units closer to the bomb.
            x, y = grid.center(*job.away)
            at = (b["x"], b["y"]) if b else grid.center(*job.stand)
            if math.dist((p.x, p.y), at) >= math.dist((x, y), at) - 6:
                return RoomOutput(0, 0, "bomb", "mid")
            return RoomOutput(direction_to_move(x - p.x, y - p.y), 0, "bomb", "mid")
        res = self.nav.to_tile(world, cost, job.away, step, allow_spikes=False)
        return RoomOutput(res.move, 0, "bomb", "mid")

    def _open_way(self, world: World, cost: np.ndarray, tile: tuple[int, int],
                  step: int) -> RoomOutput | None:
        """One step of clearing the rocks on the only way to `tile`: a card that breaks them,
        a TNT barrel, or a bomb. None if nothing can be done."""
        st = self.state
        st.breach_steps += 1
        room = tile, tuple(standing(world)), tuple(tnt_tiles(world))
        if st.breach is not None and room == st.breach_room:
            # One plan until the rocks change. Made anew from where he stands, it flipped
            # between a bomb and a barrel every 3 steps.
            plan = st.breach
        else:
            plan = plan_breach(world, cost, tile,
                               bombs_held(world.stats) if world.can_press else 0)
            st.breach_room = room
        if plan is None or st.breach_steps > BREACH_LIMIT:
            st.breach = None
            return None
        if st.breach is None:
            self.counts["breach"] += 1
        st.breach = plan
        if plan.kind == "bomb":
            out = self._bomb(world, cost, plan.stand, step)
            if out.event == "bomb_failed":
                st.breach = None
                return None
            out.event = None                         # not an errand: look at the way again
            return out
        out = self._navigate(world, cost, plan.stand, step, "breach", arrive=8.0)
        if out.event == "arrived":
            return RoomOutput(0, plan.shoot, "breach", "mid")
        return out

    def _door(self, world: World, cost: np.ndarray, slot: int, step: int,
              breach: bool = False) -> RoomOutput:
        st = self.state
        door = next((d for d in world.doors if d.slot == slot), None)
        if door is None:
            return RoomOutput(0, 0, "navigate", "mid", "door_failed")
        grid, p = world.grid, world.player
        col, row = door.idx % grid.w, door.idx // grid.w
        dx, dy = door.direction
        door_xy = grid.center(col, row)
        inside = (col - dx, row - dy)
        if st.push_slot == slot:
            # A fight or a coin can call him away from the doorway. That time isn't pushing: it
            # counted once, and doors failed as soon as he set out for them again.
            st.push_since += step - st.push_last - 1
            st.push_last = step
            if step - st.push_since > PUSH_LIMIT:
                st.push_slot = None
                self.counts["door_failed"] += 1
                return RoomOutput(0, 0, "navigate", "mid", "door_failed")
            if grid.tile_of(p.x, p.y) in (inside, (col, row)):
                return RoomOutput(direction_to_move(door_xy[0] - p.x, door_xy[1] - p.y), 0,
                                  "navigate", "mid")
            st.push_since += 1                       # walking back to it
        if breach and st.push_slot is None:
            if astar(cost, grid.tile_of(p.x, p.y), inside, goal_ok_if_blocked=False) is None:
                out = self._open_way(world, cost, inside, step)
                if out is not None:
                    return out
            else:
                st.breach = None
        out = self._navigate(world, cost, inside, step, "navigate", arrive=14.0)
        if out.event == "arrived":
            if st.push_slot != slot:
                st.push_slot, st.push_since = slot, step
            st.push_last = step
            out = RoomOutput(direction_to_move(door_xy[0] - p.x, door_xy[1] - p.y), 0,
                             "navigate", "mid")
        elif out.event == "no_path":
            self.counts["door_failed"] += 1
            out.event = "door_failed"
        return out

    # ------------------------------------------------------------------ helpers

    def _navigate(self, world: World, cost: np.ndarray, tile: tuple[int, int], step: int,
                  mode: str, arrive: float = 12.0, allow_spikes: bool = True) -> RoomOutput:
        out = self._safe_shot(world, cost, step) or self._fire_shot(world, cost, step)
        if out is not None:
            return out
        if self.state.fires_round:
            cost = self._round_fires(world, cost, tile)
        res = self.nav.to_tile(world, cost, tile, step, arrive=arrive, allow_spikes=allow_spikes)
        if res.status == "moving":
            return RoomOutput(res.move, 0, mode, "mid")
        if res.status == "arrived":
            return RoomOutput(0, 0, mode, "mid", "arrived")
        if res.status == "blocked":
            if tnt_at(world, res.blocker) and self._plan_shot(world, cost, res.blocker, step):
                return self._safe_shot(world, cost, step) or RoomOutput(0, 0, "blocked", "mid")
            if fire_at(world, res.blocker) and self._plan_fire(world, cost, res.blocker, tile,
                                                               step):
                return self._fire_shot(world, cost, step) or RoomOutput(0, 0, "blocked", "mid")
            return self._shoot_blocker(world, res.blocker, step)
        if res.status == "stuck":
            self.counts["stuck"] += 1
            self.state.wander_until = step + WANDER_STEPS
            return RoomOutput(0, 0, "stuck", "mid", "stuck")
        self.counts["no_path"] += 1
        return RoomOutput(0, 0, mode, "mid", "no_path")

    def _plan_shot(self, world: World, cost: np.ndarray, tile: tuple[int, int], step: int) -> bool:
        """Is there a place out of reach of everything that goes off, to shoot the barrel on
        `tile` from, or one that sets it off?"""
        st, g, p = self.state, world.grid, world.player
        if st.tnt_failed:
            return False
        at = g.center(*tile)
        for clear in (CLEAR_OF_BLAST, TNT_CLEAR):
            shots = [(*shot, barrel)
                     for barrel, shot in safe_shots(world, cost, g.tile_of(p.x, p.y), clear).items()
                     if at in blasts(world, g.center(*barrel))]
            if shots:
                break
        if shots:
            _, stand, shoot, barrel = min(shots)
            st.tnt_job = barrel, stand, shoot, step + TNT_LIMIT
        return bool(shots)

    def _safe_shot(self, world: World, cost: np.ndarray, step: int) -> RoomOutput | None:
        """One step of the barrel being shot from afar, if there is one."""
        st = self.state
        if st.tnt_job is None:
            return RoomOutput(0, 0, "blocked", "mid") if step < st.tnt_wait else None
        barrel, stand, shoot, until = st.tnt_job
        if not tnt_at(world, barrel):
            st.tnt_job, st.tnt_wait = None, step + TNT_SETTLE
            return RoomOutput(0, 0, "blocked", "mid")
        if step < until:
            res = self.nav.to_tile(world, cost, stand, step, arrive=8.0, allow_spikes=False)
            if res.status == "arrived":
                return RoomOutput(0, shoot, "blocked", "mid")
            if res.status == "moving":
                return RoomOutput(res.move, 0, "blocked", "mid")
        st.tnt_job, st.tnt_failed = None, True       # the old way: as far off as he gets
        return None

    def _plan_fire(self, world: World, cost: np.ndarray, fire: tuple[int, int],
                   goal: tuple[int, int], step: int) -> bool:
        """Settle on a place to put out the fire in the way from, or on walking around it.

        Only lining up with it from where he stood kept him swinging back and forth at a bend,
        where no tile in line with it is far enough away (stage 6, 12-24: 990 steps)."""
        st, g, p = self.state, world.grid, world.player
        start = g.tile_of(p.x, p.y)
        shots = [] if fire in st.fires_failed else fire_shots(world, cost, start, fire)
        if shots:
            _, stand, shoot = shots[0]
            st.fire_job = fire, stand, shoot, step + FIRE_LIMIT
            return True
        closed = avoid_spikes(g, cost).copy()
        closed[fire[1], fire[0]] = INF
        if fire in st.fires_round or astar(closed, start, goal) is None:
            return False
        st.fires_round.add(fire)
        return True

    def _fire_shot(self, world: World, cost: np.ndarray, step: int) -> RoomOutput | None:
        """One step of putting out the fire settled on, if there is one."""
        st = self.state
        if st.fire_job is None:
            return None
        fire, stand, shoot, until = st.fire_job
        if fire_at(world, fire):
            if step < until:
                closed = cost.copy()
                closed[fire[1], fire[0]] = INF
                res = self.nav.to_tile(world, closed, stand, step, arrive=8.0, allow_spikes=False)
                if res.status == "arrived":
                    return RoomOutput(0, shoot, "blocked", "mid")
                if res.status == "moving":
                    (fx, fy), p = world.grid.center(*fire), world.player
                    across = fy - p.y if S.SHOOT[shoot] in ("E", "W") else fx - p.x
                    return RoomOutput(res.move, shoot if abs(across) <= 8 else 0, "blocked", "mid")
            st.fires_failed.add(fire)
        st.fire_job = None
        return None

    def _round_fires(self, world: World, cost: np.ndarray, goal: tuple[int, int]) -> np.ndarray:
        """`cost` with the fires he walks around closed, if that leaves a way to `goal`."""
        g, p = world.grid, world.player
        closed = cost.copy()
        for c, r in self.state.fires_round:
            if (c, r) != goal and fire_at(world, (c, r)):
                closed[r, c] = INF
        if astar(avoid_spikes(g, closed), g.tile_of(p.x, p.y), goal) is None:
            return cost
        return closed

    def _shoot_blocker(self, world: World, tile: tuple[int, int], step: int) -> RoomOutput:
        """Line up with the obstacle on one axis and shoot it.

        Fires hurt on contact, so keep FIRE_KEEP away from one along the shot
        axis (it slid into a red fire it was shooting from the next tile).
        A barrel of TNT blows up: hold fire until TNT_KEEP away, if there is room.
        """
        st, tnt = self.state, tnt_at(world, tile)
        if not tnt:
            st.tnt_since = None
        elif st.tnt_since is None:
            st.tnt_since = step
        p = world.player
        bx, by = world.grid.center(*tile)
        dx, dy = bx - p.x, by - p.y
        shoot = direction_to_shoot(dx, dy)
        horizontal = S.SHOOT[shoot] in ("E", "W")
        along, across = (dx, dy) if horizontal else (dy, dx)
        mx = math.copysign(1, across) if abs(across) > 8 else 0
        keep = TNT_KEEP if tnt else FIRE_KEEP if fire_at(world, tile) else 0.0
        ma = -math.copysign(1, along) if abs(along) < keep else 0
        if tnt and ma and step - st.tnt_since < TNT_PATIENCE:
            shoot = 0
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
        """Does `move`, held for a bit, keep the player's hitbox off spike tiles, and him away
        from deals?"""
        if move == 0:
            return True
        grid, p = world.grid, world.player
        vx, vy = S.MOVE_VEC[move]
        n = math.hypot(vx, vy)
        ex, ey = p.x + vx / n * WANDER_LOOK, p.y + vy / n * WANDER_LOOK
        if any(pk.price < 0 and math.dist((ex, ey), (pk.x, pk.y)) < min(S.TILE, p.dist(pk.x, pk.y))
               for pk in world.pickups):
            return False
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

    def _walk_cost(self, world: World, goal: Goal) -> np.ndarray:
        """`_cost`, stepping around red hearts that are being left for later, and around
        whatever has a price."""
        cost, grid = room_cost(world), world.grid
        for c, r in keepers(world) if self.shopping is not None else ():
            if grid.inside(c, r):
                cost[r, c] = INF
        # Down a trapdoor only when that is the goal: he fell in while he was still collecting on
        # 68 of 621 floors, and lost a whole floor on the way to a shopkeeper (12-24).
        holes = [GRID_STAIRS]           # beside the big chest a hole is the Void portal
        if self.shopping is not None or world.big_chest is not None:
            holes.append(GRID_TRAPDOOR)
        hatch = np.isin(grid.types, holes)
        for c, r in (grid.tile_of(*at) for at in world.lights):      # a beam takes him up
            if grid.inside(c, r):
                hatch[r, c] = True
        hatch &= cost < COST_HATCH
        if hatch.any() and world.room_type != ROOM_CRAWLSPACE:
            cost[hatch] = INF                        # solid, so that corners aren't cut either ...
            field_ = distance_field(cost, grid.tile_of(world.player.x, world.player.y))
            ways = [divmod(d.idx, grid.w) for d in world.doors if d.open]
            if any(field_[r, c] == INF for r, c in ways if not hatch[r, c]):
                cost[hatch] = COST_HATCH             # ... unless it lies in the way out
        for pk in world.pickups if self.shopping is not None else ():
            c, r = grid.tile_of(pk.x, pk.y)
            if pk.price == 0 or pk.sub == 0 or not grid.inside(c, r) or cost[r, c] >= INF:
                continue
            if pk.price > 0:
                cost[r, c] = max(cost[r, c], COST_FOR_SALE)
                continue
            around = cost[max(r - 1, 0):r + 2, max(c - 1, 0):c + 2]
            around[around < COST_NEAR_DEAL] = COST_NEAR_DEAL
            cost[r, c] = COST_FOR_HEALTH
        for pk in world.pickups if self.shopping is not None else ():
            c, r = grid.tile_of(pk.x, pk.y)
            if (pk.var in CHESTS and pk.var not in (CHEST_BROWN, CHEST_WOODEN) and pk.sub
                    and pk.price == 0 and grid.inside(c, r)
                    and not (goal.kind == "open" and (c, r) == goal.tile)):
                bad = pk.var in (CHEST_SPIKED, CHEST_MIMIC)
                cost[r, c] = max(cost[r, c], COST_BAD_CHEST if bad else COST_CHEST)
        for pk in world.pickups if self.shopping is not None else ():
            c, r = grid.tile_of(pk.x, pk.y)
            if self.policy.harmful(pk) and pk.price == 0 and grid.inside(c, r):
                cost[r, c] = max(cost[r, c], COST_BAD_CHEST)     # walking over it takes it
            if _would_swap(pk, world.stats) and grid.inside(c, r):
                cost[r, c] = max(cost[r, c], COST_SWAP)
        if world.room_clear and red_missing(world.stats):
            for pk in world.pickups:
                if (pk.var == PICKUP_HEART and pk.price == 0 and pk.sub in RED_VALUE
                        and not self.policy.wants(pk, world.stats, goal.hearts)):
                    c, r = world.grid.tile_of(pk.x, pk.y)
                    if world.grid.inside(c, r) and cost[r, c] < COST_SHOOTABLE:
                        cost[r, c] += COST_SAVED_HEART
        return cost


def _items(world: World) -> tuple:
    return tuple(sorted((pk.sub, world.grid.tile_of(pk.x, pk.y)) for pk in world.pickups
                        if pk.var == PICKUP_COLLECTIBLE))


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
