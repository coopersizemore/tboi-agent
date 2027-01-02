"""The high level: lists where he could go next and carries out what is chosen (SPEC §10).

`ScriptedStrategy.goal` builds the "route" menu (agent/strategy/options.py), has the chooser
pick (today: `RulesChooser`, agent/strategy/rules.py) and turns the pick into a `Goal`.

On the menu:
    goto      an unvisited room of an allowed type, or a boss room. Doors that failed are
              left out, and locked ones without a key. When some have failed, they are listed
              again with `breach`: open the way with a TNT barrel or a bomb
    trapdoor  in a cleared boss room, an error room or a black market
    beam      the light up to the Cathedral, in the same places
    finish    the big chest of a last boss (World.big_chest)
    climb     out of a crawl space
    wait      always there, always last
A room that killed him (he revived) is left out of all of these until no other way on is left.
and in cleared rooms, for ERRAND_BUDGET steps per floor, the errands:
    tinted    bomb a tinted rock (soul hearts), or go where a held Hagalaz would break some
              (once there, agent/use_items.py uses it)
    secret    bomb a wall that could hide a secret room (agent/secrets.py)
    hearts    go back for red hearts left behind
    shop      a known shop, for a look or for what was seen there (agent/shopping.py)
    deal      a devil or angel room, likewise
    keeper    bomb a shopkeeper in this room (coins, and a better chance of a deal room)
    machine   bomb the donation machine in this room (coins)
    chest, stone, reach, block    open a chest, or the way to pickups (agent/loot.py)
    room      a special room worth going into (agent/rooms.py); in a sacrifice room, step on
              the spikes
    bedroom   bomb the boards off a bedroom's door
    wall      bomb the way from a secret room into a room next to it
    play      give a machine or beggar something (agent/machines.py)
    wreck     bomb one in this room
Bombs need a mod that takes button presses. A bomb, once chosen, is seen through: spending
it changes the menu. So is opening a chest, a key block or a way.
"""

from __future__ import annotations

from collections import Counter, deque
from dataclasses import replace

from agent.astar import INF, room_cost
from agent.bombing import (
    bomb_spot,
    own_bombs,
    retreat,
    rocks_if_all_broke,
    tinted_rocks,
    walk_field,
)
from agent.exploring import Exploring
from agent.loot import Loot, unsafe
from agent.machines import Machines
from agent.room_controller import RED_VALUE, Goal, ItemPolicy
from agent.rooms import SPECIAL, Rooms, can_pay_door, walls_to
from agent.secrets import candidates, supers
from agent.shopping import (
    OFFER_ROOMS,
    Shopping,
    donation_machines,
    is_locked,
    keepers,
    off_limits,
)
from agent.strategy.options import Decider, Decision, Option
from agent.strategy.rules import RulesChooser, phase_of, way_through
from agent.use_items import health, red_missing
from agent.world import (
    BEDROOMS,
    GRID_TRAPDOOR,
    LAST_TREASURE_STAGE,
    PICKUP_HEART,
    ROOM_ANGEL,
    ROOM_BLACK_MARKET,
    ROOM_BOSS,
    ROOM_CRAWLSPACE,
    ROOM_CURSE,
    ROOM_DEVIL,
    ROOM_ERROR,
    ROOM_PLANETARIUM,
    ROOM_SACRIFICE,
    ROOM_SECRET,
    ROOM_SHOP,
    ROOM_SUPERSECRET,
    ROOM_TREASURE,
    SECRET_TYPES,
    Pickup,
    World,
    bombs_held,
    keys_held,
)
from bridge.encode import GRID_SPIKES

EXPLORE_BUDGET = 9000   # decision steps (10 min) of exploring before heading to the boss
STATS = ("hearts", "max_hearts", "soul", "bombs", "keys", "coins", "active", "active_charge",
         "card", "pill")
CURSE_OF_LABYRINTH = 2  # LevelCurse bit: two floors in one
TRAPDOOR_WAIT = 150     # decision steps (10 s) in a cleared boss room before looking elsewhere
RETRY_WAIT = 150        # ... with no way on before he tries the doors that failed again
ERRAND_BUDGET = 4500    # decision steps (5 min) of errands per floor
SECRETS_LISTED = 3      # likeliest secret room walls on the menu
ROCK_TRIES = 2          # bombs per tinted rock (a super special one takes two)
HEART_TRIPS = 2         # trips to the same room for a heart, or to use a card there
SHOP_TRIPS = 3          # trips to the same shop or deal room
LOOT_TRIPS = 2          # trips to the same room for a chest, stone, reach or block errand
LOOT_FAILS = 3          # of these that came to nothing before a room is left alone
ROOM_TRIPS = {ROOM_SACRIFICE: 4}      # trips to the same special room (he fetches hearts in
#                                       between); the others 2
PLAY_TRIPS = 3          # trips to the same room for a machine or beggar
PLAYS = 8               # times he turns to the same machine
BOARDS = 2              # bombs for a bedroom's door
BEHIND = SECRET_TYPES | {ROOM_DEVIL, ROOM_ANGEL}      # he can get in here from a special room
JOBS = ("bomb", "open", "unlock", "reach", "play", "tap")        # goals that are seen through
# Errands left alone in a room where something roams and he is low (agent/loot.py, `unsafe`).
RISKY = frozenset({"tinted", "secret", "wall", "bedroom", "machine", "keeper", "wreck", "reach"})


class ScriptedStrategy:
    def __init__(self, allowed_rooms: frozenset[int], policy: ItemPolicy | None = None,
                 decider: Decider | None = None, weigh_explore: bool = False) -> None:
        """`policy` turns the errands on: it says which hearts are worth fetching.
        `decider`: who picks from the menu (default: today's rules).
        `weigh_explore`: see the rest of a floor as long as a room is worth its health
        (agent/exploring.py), not from a fixed health on."""
        self.decider = decider or Decider(RulesChooser())
        self.allowed = allowed_rooms
        self.policy = policy
        self.shopping = None if policy is None else Shopping(policy)
        self.loot = None if policy is None else Loot(self.shopping)
        self.rooms = None if policy is None else Rooms()
        self.machines = None if policy is None else Machines(self.shopping, self.rooms.conf)
        self.exploring = (None if policy is None or not weigh_explore
                          else Exploring(self.rooms.conf["explore"], self.loot))
        self.reset()

    def reset(self) -> None:
        self.stage = -1
        self.floor_start = 0
        self.blacklist: set[tuple[int, int]] = set()   # (room list index, door slot)
        self._health = 0
        self._new_floor()

    def _new_floor(self) -> None:
        self.blacklist.clear()
        self.killers: set[int] = set()       # rooms that cost him a life
        self.no_trapdoor: tuple[int, int] | None = None   # (room, first step) waited in vain
        self.dry: set[int] = set()       # cleared boss rooms where no trapdoor came
        self.dead: set[tuple[int, int]] = set()      # doors that failed even with a breach
        self.nowhere: int | None = None              # since when there has been no way on
        self.errand_steps = 0
        self.rocks: Counter = Counter()              # (room, tile) -> bombs spent on it
        #                                              (rocks, shopkeepers, donation machines)
        self.walls: set[tuple[int, int]] = set()     # map cells with no secret room
        self.super_walls: set[tuple[int, int]] = set()    # those bombed for the super secret one
        self.opened: Counter = Counter()             # (errand, room, tile) -> tries at a chest,
        #                                              block or way; (errand, room) -> failures
        if self.loot is not None:
            self.loot.reset()
        self.given: Counter = Counter()              # (room, tile) -> given to that machine
        self.plays: Counter = Counter()              # (room, tile) -> times he turned to it
        self.taps: Counter = Counter()               # room -> uses of its sacrifice spikes
        self._walks: dict[int, tuple] = {}           # room -> (its grid, hearts, reachable?)
        self.trips: Counter = Counter()              # (what for, room) -> trips there
        self.trip: tuple[str, int] | None = None     # the one being made
        self.bombing: Goal | None = None             # what is being bombed or opened (JOBS)
        self._had = (0, 0)                           # hearts, bombs when that was chosen
        self._weighed: tuple | None = None           # (what it depends on, (gain, cost)) of one
        #                                              more room
        self._cache: tuple | None = None             # (what the errands depend on, errands)

    # ------------------------------------------------------------------ interface

    def goal(self, world: World, step: int) -> Goal:
        if world.stage != self.stage:
            self.stage, self.floor_start = world.stage, step
            self._new_floor()
        here, stats = world.room_id, world.stats
        now = health(stats)
        if self._health > 0 and now == 0:            # if he goes on from here, he revived
            self.killers.add(here)
        self._health = now
        timer = self.no_trapdoor
        waited = (here in self.dry
                  or bool(timer and timer[0] == here and step - timer[1] >= TRAPDOOR_WAIT))
        if waited:
            self.dry.add(here)
        options = self._ways(world)
        known = world.floor.rooms.values()
        state = {
            "stage": world.stage, "room": here, "type": world.room_type, "clear": world.room_clear,
            "health": health(stats), **{k: int(stats.get(k, 0)) for k in STATS},
            "bombs": bombs_held(stats), "keys": keys_held(stats),
            "found_boss": any(m.type == ROOM_BOSS for m in known),
            # Down there he left the boss door to look for one, 3 runs of 3, and died (12-24).
            "found_treasure": (world.stage > LAST_TREASURE_STAGE
                               or any(m.type == ROOM_TREASURE for m in known)),
            "want_shop": (self.shopping is not None
                          and world.stage <= self.shopping.conf["look"]["last_stage"]
                          and not any(m.type == ROOM_SHOP for m in known)),
            "explore": step - self.floor_start < EXPLORE_BUDGET,
            "waited": waited,
            # Which way on after It Lives and Hush. `beam_due`: a light to the Cathedral should
            # come here, and the mod can see it (0.4.1). An XL Womb is stage 7, not 8.
            "photo": world.photo,
            "beam_due": "lights" in world.raw and (
                world.stage in (8, 9) or world.stage == 7
                and bool(int(world.room.get("curses", 0)) & CURSE_OF_LABYRINTH)),
            "secret_tries": len(self.walls - self.super_walls),
            "super_tries": len(self.super_walls),
            **self._explore_all(world)}
        way = options[way_through(state, options)[0]]
        if (way.skill != "wait" or not world.room_clear or not self.blacklist
                or world.room_type == ROOM_BOSS and not waited):
            self.nowhere = None
        elif self.nowhere is None:
            self.nowhere = step
        elif step - self.nowhere >= RETRY_WAIT:
            # Every way on has failed him. Standing still helps nothing: try them all again.
            self.nowhere = None
            self.blacklist.clear()
            self.dead.clear()
            options = self._ways(world)
            way = options[way_through(state, options)[0]]
        phase = state["phase"] = phase_of(way)
        if (way.skill == "wait" and world.room_type == ROOM_BOSS and world.room_clear
                and (timer is None or timer[0] != here)):
            self.no_trapdoor = (here, step)          # runs on during an errand
        if self.bombing is not None and self.bombing.target_room != here:
            self.bombing = None                      # he left (a teleport)
        if (self.bombing is not None and self.bombing.why == "tinted"
                and self.bombing.aim not in tinted_rocks(world) and not own_bombs(world)):
            self.bombing = None                      # something else broke it (Hagalaz)
        if (self.bombing is not None and self.bombing.kind == "reach"
                and state["hearts"] > self._had[0] and state["bombs"] >= self._had[1]
                and not own_bombs(world)):
            # Healed before any bomb was spent: a heart back there may be worth none now.
            self.bombing = None
        if (self.bombing is not None and self.bombing.why in RISKY and unsafe(world, stats)
                and not own_bombs(world)):
            self.bombing = None                      # too low for it now (a lit bomb: see it out)
        if self.bombing is not None:
            return replace(self.bombing, hearts=phase)   # spending the bomb must not change it
        if (self.policy is not None and world.room_clear and world.grid_ok
                and self.errand_steps < ERRAND_BUDGET):
            options = self._errands(world, phase) + options
        chosen, _ = self.decider.ask(Decision("route", state, options),
                                          log=world.room_clear)
        errand = chosen.args.get("errand")
        if errand:
            self.errand_steps += 1
            if "card" in chosen.args or chosen.skill == "goto" and (
                    errand in ("hearts", "shop", "deal", "room", "play") or "net" in chosen.args):
                self.trip = ("card" if "card" in chosen.args else errand, chosen.args["room"])
            if chosen.plan.kind in JOBS:
                self.bombing = chosen.plan
                self._had = state["hearts"], state["bombs"]
        # The plan may be a cached one: never hand it out to be changed.
        return replace(chosen.plan, hearts=phase if self.policy is not None else "leave")

    def _explore_all(self, world: World) -> dict:
        """See the rest of the floor before the boss? With the reasons, if they were weighed."""
        if self.rooms is None or world.stage > LAST_TREASURE_STAGE:
            return {"explore_all": False}
        if self.exploring is None:
            return {"explore_all": self.rooms.explore_all(world.stats)}
        # Asked again after each room, and when his health or pockets change; not in a fight, nor
        # because the hearts lying about look different from another room.
        s = world.stats
        key = (sum(m.visited for m in world.floor.rooms.values()), bombs_held(s), keys_held(s),
               *(s.get(k) for k in ("hearts", "max_hearts", "soul", "bone", "coins")))
        settled = world.room_clear and world.grid_ok
        if self._weighed is None or self._weighed[0] != key and settled:
            around = self._around(world, [world.room_id, *self._bfs(world)[0]]) if settled else 0
            self._weighed = key if settled else None, self.exploring.weigh(world, around)
        gain, cost = self._weighed[1]
        return {"explore_all": gain > cost, "room_gain": gain, "room_cost": cost}

    def _around(self, world: World, rooms: list[int]) -> int:
        """Half hearts of red health lying in these rooms. Not behind a curse room's door: that
        costs health again."""
        return sum(RED_VALUE[pk.sub] for r in rooms
                   if r == world.room_id or world.floor.rooms[r].type != ROOM_CURSE
                   for pk in self._red(world, r))

    # ------------------------------------------------------------------ the menu

    def _ways(self, world: World) -> list[Option]:
        """The ways on from here, errands aside."""
        rooms, here = world.floor.rooms, world.room_id
        after_boss = world.room_type == ROOM_BOSS and world.room_clear

        def goto(r: int, first_hop, dist, breach: bool = False) -> Option:
            mem = rooms[r]
            boss, clear = mem.type == ROOM_BOSS, mem.clear and mem.visited
            args = {"room": r, "type": mem.type, "dist": dist[r], "slot": first_hop[r],
                    "clear": clear}
            if breach:
                args["breach"] = True
            if r in self.dry:
                args["dry"] = True
            return Option("goto", args, plan=Goal(
                "door", slot=first_hop[r], target_room=r, breach=breach,
                why="breach" if breach else "", to_boss=boss and not (clear or breach
                                                                      or after_boss)))

        def worth(r: int) -> bool:
            mem = rooms[r]
            return (mem.type == ROOM_BOSS
                    or mem.type in self._allowed - SPECIAL and not mem.visited)

        if world.room_type == ROOM_CRAWLSPACE:
            return [Option("climb", plan=Goal("climb", target_room=here, why="climb")),
                    Option("wait", plan=Goal("idle", target_room=here))]
        # Round the rooms that killed him. Through one only when that leaves nowhere to go. The
        # room he is in counts: else a dead boss's room and the one next to it take turns.
        avoid = self._killers(world)
        if avoid:
            reach = self._bfs(world, failed=None if self.policy is None else self.dead)[0]
            if not any(worth(r) and r not in self.dry for r in (here, *reach)):
                avoid = set()
        first_hop, dist = self._bfs(world, avoid=avoid)
        out = [goto(r, first_hop, dist) for r in first_hop if worth(r)]
        if self.policy is not None and self.blacklist - self.dead:
            # Doors that couldn't be reached, clearing rocks out of the way this time. (Run 67
            # of the endless eval stood idle with 16 bombs.)
            first_hop, dist = self._bfs(world, failed=self.dead, avoid=avoid)
            out += [goto(r, first_hop, dist, breach=True) for r in first_hop
                    if worth(r) and r not in self.dry]
        # Into the big chest: the run ends by the game's own ending, or (with the photo) goes on.
        chest = world.big_chest if after_boss else None
        if chest is not None:
            out.append(Option("finish", plan=Goal(
                "tile", tile=world.grid.tile_of(chest.x, chest.y), target_room=here)))
        elif ((after_boss or world.room_type in (ROOM_ERROR, ROOM_BLACK_MARKET))
                and world.grid.tiles_of_type(GRID_TRAPDOOR)):
            out.append(Option("trapdoor", plan=Goal("trapdoor", target_room=here)))
        if after_boss and world.lights:
            out.append(Option("beam", plan=Goal("beam", target_room=here)))
        return [*out, Option("wait", plan=Goal("idle", target_room=here))]

    def rewound(self, room: int) -> None:
        """Glowing Hourglass took back what happened in `room`. Trips made stay counted, so he
        can't go to and fro for ever."""
        self.bombing = self.trip = self._cache = self.nowhere = None
        if self.no_trapdoor is not None and self.no_trapdoor[0] == room:
            self.no_trapdoor = None
        self.dry.discard(room)
        self.taps.pop(room, None)
        self._walks.pop(room, None)
        for counts, at in ((self.rocks, 0), (self.given, 0), (self.plays, 0), (self.opened, 1)):
            for key in [k for k in counts if k[at] == room]:
                del counts[key]

    def report(self, event: str, world: World, goal: Goal) -> None:
        here = world.room_id
        done, failed = event.endswith("_done"), event.endswith("_failed")
        if event in ("bombed", "no_trapdoor") or done or failed:
            self.decider.outcome("route", event)
        if event == "door_failed" and goal.kind == "door":
            self.blacklist.add((here, goal.slot))
            if goal.breach:
                self.dead.add((here, goal.slot))
        elif goal.kind == "bomb" and event in ("bombed", "bomb_failed"):
            self._cache = self.bombing = None
            if goal.why == "secret":
                if goal.aim in {c.cell for c in supers(world.floor)}:
                    self.super_walls.add(goal.aim)
                self.walls.add(goal.aim)             # if it did open, the cell is a room now
            else:
                self.rocks[(here, goal.aim)] += 1 if event == "bombed" else ROCK_TRIES
        elif goal.kind in ("open", "unlock", "reach") and (done or failed):
            self._cache = self.bombing = None
            why = {"open": "chest", "unlock": "block", "reach": "reach"}[goal.kind]
            self.opened[why, here, goal.aim if why == "block" else goal.tile] += 1
            self.opened[why, here] += failed
        elif goal.kind == "play" and (done or failed):
            self._cache = self.bombing = None
            self.given[here, goal.tile] += goal.spend if done else 0
            self.plays[here, goal.tile] += 1 if done else PLAYS
        elif goal.kind == "tap" and (done or failed):
            self._cache = self.bombing = None
            self.taps[here] += 1 if done else 99

    # ------------------------------------------------------------------ errands

    @property
    def _allowed(self) -> frozenset[int]:
        """Room types to enter. Secret rooms only show up in the map once they are open. The
        SPECIAL ones are errands (`_special`)."""
        if self.policy is None:
            return self.allowed
        return self.allowed | SECRET_TYPES | SPECIAL | {ROOM_PLANETARIUM}

    def _errands(self, world: World, phase: str) -> list[Option]:
        here, s = world.room_id, world.stats
        if self.trip is not None and self.trip[1] == here:
            self.trips[self.trip] += 1
            self.trip = None
        # Searching looks through every remembered room: only when something changed.
        key = (here, phase, id(world.grid), *(s.get(k) for k in (
                   "bombs", "keys", "coins", "active", "active_charge", "pill")), s.get("hearts"),
               s.get("soul"), s.get("bone"), s.get("max_hearts"), s.get("card"),
               len(world.floor.rooms), len(self.walls),
               sum(self.rocks.values()), sum(self.trips.values()), len(self.blacklist),
               s.get("golden_key"), s.get("golden_bomb"), sum(self.opened.values()),
               len(self.killers),
               sum(self.plays.values()), sum(self.taps.values()), s.get("pill_effect"),
               tuple((m.get("var"), m.get("coll")) for m in world.raw.get("slots", [])),
               world.wrecked,
               tuple((p.get("var"), p.get("sub")) for p in world.raw.get("pickups", [])))
        if self._cache is None or self._cache[0] != key:
            first_hop, dist = self._bfs(world)
            if self.blacklist:
                back = self._back(world)
                first_hop = {r: slot for r, slot in first_hop.items() if r in back}
                dist = {r: d for r, d in dist.items() if r in back}
            rooms = [here, *sorted(first_hop, key=lambda r: (dist[r], r))]
            # Back through a curse room's door for something left there: it costs health again.
            near = [r for r in rooms if r == here or world.floor.rooms[r].type != ROOM_CURSE]
            around = self._around(world, near)
            bombs = bombs_held(s) if world.can_press else 0
            found = [*self._hearts(world, near, first_hop, dist, phase),
                     *self._shops(world, near, first_hop, dist, phase),
                     *self._loot(world, near, first_hop, dist, phase, bombs),
                     *self._special(world, rooms, first_hop, dist, phase, around),
                     *self._play(world, near, first_hop, dist, phase, around)]
            if bombs > 0:
                found = [*self._ways_in(world, near, first_hop, dist, bombs, around),
                         *self._secret(world, first_hop, dist),
                         *self._shop_bombs(world, first_hop, dist), *found]
            found = [*self._tinted(world, near, first_hop, dist, bombs), *found]
            # (The secret walls were chosen among the safe rooms: `_walls`.)
            found = [o for o in found if o.args["errand"] not in RISKY - {"secret"}
                     or not unsafe(self._view(world, o.args["room"]), s)]
            self._cache = (key, found)
        return self._cache[1]

    @staticmethod
    def _errand(world: World, why: str, room: int, first_hop, dist, args: dict,
                tile: tuple[int, int] | None = None, aim: tuple[int, int] | None = None,
                **kw) -> Option:
        """Bomb something in this room, or go to the room where the errand is."""
        args = {"errand": why, "room": room, "dist": dist.get(room, 0), **args}
        if aim is not None and room == world.room_id:
            return Option("bomb", args, plan=Goal("bomb", tile=tile, aim=aim, target_room=room,
                                                  why=why), **kw)
        return Option("goto", {**args, "slot": first_hop[room]},
                      plan=Goal("door", slot=first_hop[room], target_room=room, why=why), **kw)

    def _view(self, world: World, room: int) -> World | None:
        """The room as last seen, if it is safe to go back to."""
        if room == world.room_id:
            return world
        mem = world.floor.rooms[room]
        return mem.view if mem.visited and mem.clear else None

    def _tinted(self, world: World, rooms, first_hop, dist, bombs: int) -> list[Option]:
        out = []
        card = int(world.stats.get("card", 0)) if world.can_press else 0
        card = card if card in self.policy.rock_cards else 0
        for room in rooms if bombs or card else ():
            view = self._view(world, room)
            if view is None:
                continue
            if card and room != world.room_id and self.trips["card", room] < HEART_TRIPS:
                rocks = rocks_if_all_broke(view, room_cost(view))
                if rocks:                            # all of them at once, and no bomb spent
                    out.append(self._errand(world, "tinted", room, first_hop, dist,
                                            {"rocks": len(rocks), "card": card},
                                            cost={"cards": 1}))
                    continue
            for rock in tinted_rocks(view) if bombs else ():
                if self.rocks[(room, rock)] >= ROCK_TRIES:
                    continue
                spot = bomb_spot(view, room_cost(view), rock)
                if spot is not None:
                    out.append(self._errand(world, "tinted", room, first_hop, dist,
                                            {"rock": list(rock)}, spot, rock, cost={"bombs": 1}))
        return out

    def _secret(self, world: World, first_hop, dist) -> list[Option]:
        dist = {world.room_id: 0, **dist}
        # A floor has one secret room. What may be left is the super secret one, which touches
        # a single room.
        types = {m.type for m in world.floor.rooms.values()}
        found = ROOM_SECRET in types
        if found and ROOM_SUPERSECRET in types:
            return []                                # never more than one of each (61 floors)
        # Both lists have the likeliest first.
        guesses = [] if found else [
            (c, {}) for c in candidates(world.floor) if c.cell not in self.walls]
        likely = [] if ROOM_SUPERSECRET in types else [
            (c, {"boss": c.boss}) for c in supers(world.floor) if c.cell not in self.walls]
        near = {c.cell for c, _ in likely}
        guesses = [g for g in guesses if g[0].cell not in near]
        return [*self._walls(world, guesses, first_hop, dist),
                *self._walls(world, likely, first_hop, dist)]

    def _walls(self, world: World, guesses, first_hop, dist) -> list[Option]:
        """The first few of these map cells that he can bomb his way into."""
        out = []
        for cand, about in guesses:
            if len(out) >= SECRETS_LISTED:
                break
            for wall in sorted(cand.walls, key=lambda w: dist.get(w.room, INF)):
                if (wall.room != world.room_id
                        and world.floor.rooms[wall.room].type == ROOM_CURSE):
                    continue                         # a guess isn't worth its door, both ways
                view = self._view(world, wall.room) if wall.room in dist else None
                if (view is not None and not unsafe(view, world.stats)
                        and self._can_bomb(view, wall.stand)):
                    out.append(self._errand(
                        world, "secret", wall.room, first_hop, dist,
                        {"cell": list(cand.cell), "touching": cand.touching, **about},
                        wall.stand, cand.cell, cost={"bombs": 1}))
                    break
        return out

    def _loot(self, world: World, near, first_hop, dist, phase: str, bombs: int) -> list[Option]:
        """Chests, and pickups behind rocks or key blocks. `wanted`: worth the bombs or keys."""
        here, out = world.room_id, []
        spare = self.shopping.spare_keys(world, phase)
        for room in near:
            view = self._view(world, room)
            if view is None:
                continue
            for f in self.loot.find(view, world, phase, bombs, spare):
                aim = f.lock or f.tile
                if (self.opened[f.kind, room, aim] or self.opened[f.kind, room] >= LOOT_FAILS
                        or self.rocks[room, f.tile] >= ROCK_TRIES
                        or room != here and self.trips[f.kind, room] >= LOOT_TRIPS):
                    continue
                args = {"errand": f.kind, "room": room, "dist": dist.get(room, 0),
                        "at": list(aim), "worth": f.gain, "net": f.net,
                        "wanted": self.loot.wanted(f, world.stats, room == here)}
                if f.var:
                    args["chest"] = f.var
                cost = {k: n for k, n in (("bombs", f.bombs), ("keys", f.keys)) if n}
                if room != here:
                    out.append(Option("goto", {**args, "slot": first_hop[room]}, cost, plan=Goal(
                        "door", slot=first_hop[room], target_room=room, why=f.kind)))
                    continue
                kind = {"chest": "open", "stone": "bomb", "reach": "reach", "block": "unlock"}
                out.append(Option(kind[f.kind], args, cost, plan=Goal(
                    kind[f.kind], tile=f.stand or f.tile, aim=aim, var=f.var,
                    spend=f.bombs or f.keys, target_room=here, why=f.kind)))
        return out

    # ---- special rooms (S14)

    def _special(self, world: World, near, first_hop, dist, phase, around: int) -> list[Option]:
        """Special rooms he can get to. `wanted`: worth it now."""
        out, here, floor = [], world.room_id, world.floor
        spare = self.shopping.spare_keys(world, phase)
        for room in near:
            mem = floor.rooms.get(room)
            if mem is None or mem.type not in SPECIAL or mem.visited and (
                    mem.type != ROOM_SACRIFICE):
                continue
            by_wall = any(to == room for _, to in floor.ways)
            v = self.rooms.visit(world, room, spare, around, self.taps[room], by_wall)
            args = {"type": mem.type, "wanted": v.wanted}
            if v.why:
                args["for"] = v.why
            if around and mem.type in (ROOM_CURSE, ROOM_SACRIFICE):
                args["around"] = around              # red health lying about, for the log
            if room != here:
                if self.trips["room", room] < ROOM_TRIPS.get(mem.type, 2):
                    out.append(self._errand(world, "room", room, first_hop, dist, args,
                                            cost=v.cost))
                continue
            spikes = world.grid.tiles_of_type(GRID_SPIKES)
            if spikes:
                use = self.rooms.conf["sacrifice"]["use"]
                out.append(Option("tap", {"errand": "room", "room": here, "dist": 0,
                                          "used": self.taps[here], **args}, {"health": use},
                                  plan=Goal("tap", tile=spikes[0], target_room=here,
                                            why="sacrifice")))
        return out

    def _ways_in(self, world: World, near, first_hop, dist, bombs: int, around: int,
                 ) -> list[Option]:
        """Bombs that open a way into a known room: the boards of a bedroom's door, or a wall
        between it and a secret room."""
        out, floor = [], world.floor
        for room in near:
            view, mem = self._view(world, room), floor.rooms[room]
            if view is None:
                continue
            todo = [("wall", to, wall.door, wall.stand, 1) for to, wall in walls_to(world, room)
                    if self.rooms.by_wall(world, to, around)]
            for d in view.doors:
                if d.target_type in BEDROOMS and d.slot in mem.locked:
                    row, col = divmod(d.idx, view.grid.w)
                    (dx, dy), had = d.direction, self.rocks[room, (col, row)]
                    # Once the first bomb is spent, the second isn't weighed again.
                    if had or self.rooms.bedroom_door(world, bombs):
                        todo.append(("bedroom", d.target_list, (col, row), (col - dx, row - dy),
                                     BOARDS))
            for why, to, door, stand, most in todo:
                if self.rocks[room, door] < most and self._can_bomb(view, stand):
                    out.append(self._errand(
                        world, why, room, first_hop, dist,
                        {"to": to, "type": floor.rooms[to].type}, stand, door, cost={"bombs": 1}))
        return out

    def _play(self, world: World, near, first_hop, dist, phase: str, around: int) -> list[Option]:
        """Machines and beggars worth giving something, and those in this room worth a bomb."""
        out, here, busy = [], world.room_id, set()
        for room in near:
            view = self._view(world, room)
            if view is None or not view.raw.get("slots"):
                continue
            given = {t: n for (r, t), n in self.given.items() if r == room and n}
            for m in self.machines.plays(view, world, phase, around, given):
                stand = self._beside(view, m.tile)
                if (stand is None or self.plays[room, m.tile] >= PLAYS
                        or room != here and self.trips["play", room] >= PLAY_TRIPS):
                    continue
                busy.add((room, m.tile))
                args = {"machine": m.var, "at": list(m.tile), "for": m.why}
                if room != here:
                    out.append(self._errand(world, "play", room, first_hop, dist, args,
                                            cost={m.what: m.spend}))
                    continue
                out.append(Option("play", {"errand": "play", "room": here, "dist": 0, **args},
                                  {m.what: m.spend}, plan=Goal(
                    "play", tile=m.tile, aim=stand, var=m.var, spend=m.spend, each=m.each,
                    pay=m.what, target_room=here, why="play")))
        if world.can_press and bombs_held(world.stats) > 0 and world.raw.get("slots"):
            cost = off_limits(world, room_cost(world))
            for var, tile in self.machines.wrecks(world):
                spot = (None if (here, tile) in busy or self.rocks[here, tile]
                        else bomb_spot(world, cost, tile))
                if spot is not None:
                    out.append(self._errand(world, "wreck", here, first_hop, dist,
                                            {"machine": var, "at": list(tile)}, spot, tile,
                                            cost={"bombs": 1}))
        return out

    @staticmethod
    def _beside(view: World, tile: tuple[int, int]) -> tuple[int, int] | None:
        """The nearest tile to walk into a machine from."""
        grid, p, (c, r) = view.grid, view.player, tile
        field = walk_field(view, off_limits(view, room_cost(view)), grid.tile_of(p.x, p.y))
        near = [(field[y, x], (x, y)) for x, y in ((c, r + 1), (c - 1, r), (c + 1, r), (c, r - 1))
                if grid.inside(x, y) and field[y, x] < INF]
        return min(near, key=lambda n: n[0])[1] if near else None

    @staticmethod
    def _can_bomb(view: World, stand: tuple[int, int]) -> bool:
        grid, p, cost = view.grid, view.player, room_cost(view)
        field = walk_field(view, cost, grid.tile_of(p.x, p.y))
        return (field[stand[1], stand[0]] < INF
                and retreat(view, cost, stand, grid.center(*stand)) is not None)

    def _hearts(self, world: World, near, first_hop, dist, phase: str) -> list[Option]:
        """Rooms with red hearts he can walk to. `wanted`: one is worth taking now."""
        missing, out = red_missing(world.stats), []
        for room in near if missing > 0 else ():
            if room == world.room_id or self.trips["hearts", room] >= HEART_TRIPS:
                continue
            hearts = self._red(world, room)
            if hearts:
                sizes = [RED_VALUE[pk.sub] for pk in hearts]
                out.append(self._errand(
                    world, "hearts", room, first_hop, dist,
                    {"sizes": sizes, "wanted": any(self.policy.wants(pk, world.stats, phase)
                                                   for pk in hearts)},
                    gain={"heal": min(missing, sum(sizes))}))
        return out

    def _red(self, world: World, room: int) -> list[Pickup]:
        """The free red hearts in that room that he can walk to."""
        view = self._view(world, room)
        hearts = [pk for pk in view.pickups if pk.var == PICKUP_HEART and pk.sub in RED_VALUE
                  and pk.price == 0] if view is not None else []
        if not hearts:
            return []
        grid, p = view.grid, view.player
        tiles = [(pk, grid.tile_of(pk.x, pk.y)) for pk in hearts]
        # A few ms per room, and asked for every remembered room each time his pockets change.
        key = ([(pk.sub, t) for pk, t in tiles], len(view.fires), len(view.slots),
               bool(view.stats.get("can_fly")), None if room != world.room_id
               else grid.tile_of(p.x, p.y))
        old = self._walks.get(room)
        if old is None or old[0] is not grid or old[1] != key:
            field = walk_field(view, room_cost(view), grid.tile_of(p.x, p.y))
            old = self._walks[room] = grid, key, [
                grid.inside(c, r) and field[r, c] < INF for _, (c, r) in tiles]
        return [pk for (pk, _), ok in zip(tiles, old[2], strict=True) if ok]

    def _shop_bombs(self, world: World, first_hop, dist) -> list[Option]:
        """Shopkeepers and a donation machine in this room that he can bomb: one try each."""
        machines, out = donation_machines(world), []
        wanted = bool(machines) and self.shopping.worth_the_machine(world.stats, world.pickups)
        cost = None
        for why, tiles, args in (("machine", machines, {"wanted": wanted}),
                                 ("keeper", keepers(world), {})):
            for tile in tiles:
                if self.rocks[(world.room_id, tile)]:
                    continue
                cost = off_limits(world, room_cost(world)) if cost is None else cost
                spot = bomb_spot(world, cost, tile)
                if spot is not None:
                    out.append(self._errand(world, why, world.room_id, first_hop, dist,
                                            {"at": list(tile), **args}, spot, tile,
                                            cost={"bombs": 1}))
        return out

    def _shops(self, world: World, near, first_hop, dist, phase: str) -> list[Option]:
        """Shops and deal rooms he can get to. `wanted`: worth going to now."""
        out = []
        for room in near:
            mem = world.floor.rooms.get(room)
            if (mem is None or room == world.room_id or mem.type not in OFFER_ROOMS
                    or self.trips["shop" if mem.type == ROOM_SHOP else "deal", room]
                    >= SHOP_TRIPS):
                continue
            locked = not mem.visited and is_locked(world, room)
            machine = (world.can_press and bombs_held(world.stats) > 0
                       and mem.view is not None and any(
                           not self.rocks[(room, t)] for t in donation_machines(mem.view)))
            out.append(self._errand(
                world, "shop" if mem.type == ROOM_SHOP else "deal", room, first_hop, dist,
                {"type": mem.type, "seen": mem.visited, "locked": locked,
                 "wanted": self.shopping.worth_a_trip(world, room, locked, phase, machine)},
                cost={"keys": 1} if locked else {}))
        return out

    # ------------------------------------------------------------------ search

    def _killers(self, world: World) -> set[int]:
        """Rooms that cost him a life and still hold what did it."""
        rooms = world.floor.rooms
        return {r for r in self.killers if r in rooms and not rooms[r].clear}

    def _bfs(self, world: World, failed: set[tuple[int, int]] | None = None,
             avoid: set[int] | None = None) -> tuple[dict[int, int], dict[int, int]]:
        """For every reachable room: the door slot to leave by from here, and its distance.

        Rooms are expanded only once visited (their doors are known); unvisited
        rooms are leaves. `failed`: doors to leave out (default: the blacklist).

        Special rooms are leaves too, unless they are the only way out of a deal or secret room:
        a red chest in a curse room can send him to the devil room, whose door leads back there,
        and a secret room may be open only towards a library.

        `avoid`: rooms not to enter (default: the ones that killed him).
        """
        avoid = self._killers(world) if avoid is None else avoid
        first_hop, dist = self._search(world, failed, SPECIAL, avoid)
        if (world.room_type in BEHIND and first_hop
                and all(world.floor.rooms[r].type in SPECIAL for r in first_hop)):
            return self._search(world, failed, frozenset(), avoid)
        return first_hop, dist

    def _search(self, world: World, failed: set[tuple[int, int]] | None, leaves: frozenset[int],
                avoid: set[int]) -> tuple[dict[int, int], dict[int, int]]:
        """`_bfs` with these room types as leaves."""
        failed, allowed = self.blacklist if failed is None else failed, self._allowed
        if self.policy is not None:
            allowed = allowed | OFFER_ROOMS          # only errands lead there (`_shops`)
        rooms, ways = world.floor.rooms, world.floor.ways
        start = world.room_id
        first_hop: dict[int, int] = {}
        dist = {start: 0}
        queue = deque([start])
        while queue:
            u = queue.popleft()
            mem = rooms.get(u)
            if mem is None or not mem.visited or mem.type in leaves and u != start:
                continue
            barred = (mem.type == ROOM_CURSE and self.rooms is not None
                      and self.rooms.door_barred(world, u, failed))
            for slot, (v, vtype) in sorted(mem.doors.items()):
                if barred and vtype not in SECRET_TYPES:
                    continue                         # out by the hole, or not at all
                if v in dist or vtype not in allowed or v in avoid:
                    continue
                if (u, slot) in failed or (slot in mem.locked
                                           and not can_pay_door(vtype, world.stats)):
                    continue
                if (vtype == ROOM_CURSE and (u, v) not in ways
                        and any(to == v for _, to in ways)):
                    continue                         # a wall is open: no need to pay at the door
                dist[v] = dist[u] + 1
                first_hop[v] = slot if u == start else first_hop[u]
                queue.append(v)
        return first_hop, dist

    def _back(self, world: World) -> set[int]:
        """The rooms he can come back here from. A door can have failed from one side only: past
        it the way on is cut off, he turns around, and the same errand calls him again."""
        rooms, here = world.floor.rooms, world.room_id
        into: dict[int, list[int]] = {}
        for u, mem in rooms.items():
            for slot, (v, vtype) in mem.doors.items() if mem.visited else ():
                if (u, slot) not in self.blacklist and (
                        slot not in mem.locked or can_pay_door(vtype, world.stats)):
                    into.setdefault(v, []).append(u)
        back, queue = {here}, deque([here])
        while queue:
            for u in into.get(queue.popleft(), ()):
                if u not in back:
                    back.add(u)
                    if rooms[u].type not in SPECIAL:     # nothing leads through those
                        queue.append(u)
        # The doors of rooms he hasn't been in are unknown: out by the way he came in.
        return back | {v for u in list(back) for v, _ in rooms[u].doors.values()
                       if not rooms[v].visited}
