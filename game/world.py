"""The ship: decks, rooms, doors, lights, power, vents, and the pathing graphs built from them.

Coordinates are (x, y); every per-cell array is shape (width, height) and indexed [x, y],
which is the convention tcod's FOV and pathfinding functions use as well.

tcod features used here:
    tcod.map.compute_fov (FOV_SYMMETRIC_SHADOWCAST) - light propagation from every lamp
    tcod.path.CustomGraph + Pathfinder              - the Remnant's two-layer (floor + ducts) graph
    tcod.path.path2d                                - simple shortest paths (auto-walk, drones)
    tcod.path.dijkstra2d + maxarray                 - sound spreading through the deck
    tcod.noise.Noise                                - flickering lights
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import tcod
import tcod.constants
import tcod.noise
import tcod.path

from . import tiles as T

FOV_ALGO = tcod.constants.FOV_SYMMETRIC_SHADOWCAST   # tcod: symmetric = "if I see you, you see me"

# 2D movement edges: cardinal cost 2, diagonal cost 3 (≈ 2·√2), the usual tcod convention
CARDINAL, DIAGONAL = 2, 3


@dataclass
class Room:
    id: int
    x0: int
    y0: int
    x1: int                      # inclusive bounding box of the floor cells
    y1: int
    xs: np.ndarray               # floor cells (np.nonzero of the room mask)
    ys: np.ndarray
    sector: int = 0
    kind: str = "storage"
    name: str = "Storage"
    doors: list = field(default_factory=list)
    lock: str = "none"           # lock on its (single) door, if it's a special room
    tag: str = ""                # role in the objective chain ("captain", "security", ...)

    @property
    def area(self) -> int:
        return len(self.xs)

    @property
    def centre(self) -> tuple[int, int]:
        i = len(self.xs) // 2
        order = np.lexsort((self.xs, self.ys))
        return int(self.xs[order[i]]), int(self.ys[order[i]])

    def cells(self) -> list[tuple[int, int]]:
        return list(zip(self.xs.tolist(), self.ys.tolist()))


@dataclass
class Door:
    x: int
    y: int
    lock: str = "none"           # none | lockdown | amber | red | keypad
    code: str = ""               # keypad code
    is_open: bool = False
    released: bool = False       # lock defeated (hacked, carded, code entered)
    room: int = -1               # the room it guards
    label: str = "door"
    barred: bool = False         # you shut it: the Remnant has to batter through
    blows: int = 0               # how many it has landed
    broken: bool = False         # battered down: open for good

    @property
    def locked(self) -> bool:
        return self.lock != "none" and not self.released


@dataclass
class Light:
    x: int
    y: int
    radius: int
    sector: int
    strength: float = 1.0
    flicker: bool = False
    emergency: bool = False      # dim red lamps on their own battery: never lose power


@dataclass
class System:
    """A rewirable system on a deck's power junction."""
    key: str                     # "lights0", "doorlocks", "lift", "vents", "clamps"
    label: str
    cost: int
    on: bool
    note: str = ""


@dataclass
class Terminal:
    name: str
    entries: list                # [(title, body)]
    locked: bool = False         # needs the cipher hack
    commands: list = field(default_factory=list)   # [(label, action, arg)]
    lockout_until: int = 0       # after a failed cipher
    read: bool = False


class Deck:
    """One floor of the ship."""

    def __init__(self, letter: str, name: str, w: int, h: int):
        self.letter, self.name, self.w, self.h = letter, name, w, h
        self.tiles = np.full((w, h), T.VOID, np.uint8)
        self.explored = np.zeros((w, h), bool)
        self.room_id = np.full((w, h), -1, np.int16)
        self.duct = np.zeros((w, h), bool)          # the crawlspace network above the deck
        self.area_id = np.full((w, h), -1, np.int16)   # named corridor spaces (junction hubs)
        self.area_names: list[str] = []
        self.secret = np.zeros((w, h), bool)        # hidden rooms: left off the schematic
        self.rooms: list[Room] = []
        self.doors: dict[tuple[int, int], Door] = {}
        self.vents: list[tuple[int, int]] = []
        self.lights: list[Light] = []
        self.sectors: list[tuple[str, int, int]] = []    # (name, x0, x1)
        self.systems: list[System] = []
        self.budget = 4
        self.breaker_ok = True                      # Deck B's tripped breaker (conduit puzzle)
        self.terminals: dict[tuple[int, int], Terminal] = {}
        self.features: dict[tuple[int, int], dict] = {}   # interactables keyed by position
        self.lifts: dict[tuple[int, int], dict] = {}
        self.arrive: dict[str, tuple[int, int]] = {}     # where you step out of the lift from deck X
        self.items: list = []                       # entities.Item lying around
        self.containers: list = []                  # entities.Container (bodies, crates)
        self.actors: list = []                      # custodian drones
        self.decals: dict[tuple[int, int], tuple] = {}   # scorch marks, flares etc (ch, fg)
        self.seed = 0
        self._caches()

    # ------------------------------------------------------------------ pickling
    def _caches(self) -> None:
        self._graph = None
        self._light = None
        self._flicker: list[tuple[Light, np.ndarray]] = []
        self._noise = None

    def __getstate__(self):
        state = self.__dict__.copy()
        for k in ("_graph", "_light", "_flicker", "_noise"):
            state.pop(k, None)
        return state

    def __setstate__(self, state):
        self.__dict__.update(state)
        w, h = self.w, self.h                       # saves from before named areas / hidden rooms
        if "area_id" not in state:
            self.area_id = np.full((w, h), -1, np.int16)
            self.area_names = []
        if "secret" not in state:
            self.secret = np.zeros((w, h), bool)
        self._caches()

    def dirty(self) -> None:
        """Doors, power or vents changed: rebuild lighting and the AI graph on next use."""
        self._graph = None
        self._light = None

    # ------------------------------------------------------------------ queries
    def in_bounds(self, x: int, y: int) -> bool:
        return 0 <= x < self.w and 0 <= y < self.h

    def sector_of(self, x: int) -> int:
        for i, (_, x0, x1) in enumerate(self.sectors):
            if x0 <= x <= x1:
                return i
        return 0 if x < self.w // 2 else len(self.sectors) - 1

    def place_name(self, x: int, y: int) -> str:
        rid = int(self.room_id[x, y]) if self.in_bounds(x, y) else -1
        if rid >= 0:
            return self.rooms[rid].name
        aid = int(self.area_id[x, y]) if self.in_bounds(x, y) else -1
        if aid >= 0:
            return self.area_names[aid]
        return f"{self.sectors[self.sector_of(x)][0]} corridor" if self.sectors else "corridor"

    def system(self, key: str) -> System | None:
        return next((s for s in self.systems if s.key == key), None)

    def powered(self, key: str) -> bool:
        s = self.system(key)
        return s is None or s.on      # systems a deck doesn't have count as always on

    def power_used(self) -> int:
        return sum(s.cost for s in self.systems if s.on)

    def vents_sealed(self) -> bool:
        s = self.system("vents")
        return bool(s and s.on)

    def door_at(self, x: int, y: int) -> Door | None:
        return self.doors.get((x, y))

    def item_at(self, x: int, y: int) -> list:
        return [i for i in self.items if i.x == x and i.y == y]

    def container_at(self, x: int, y: int):
        return next((c for c in self.containers if c.x == x and c.y == y), None)

    def actor_at(self, x: int, y: int):
        return next((a for a in self.actors if a.x == x and a.y == y and a.alive), None)

    def transparency(self) -> np.ndarray:
        return T.TRANSPARENT[self.tiles]

    def walkable(self, x: int, y: int, crouched: bool = True) -> bool:
        if not self.in_bounds(x, y):
            return False
        t = self.tiles[x, y]
        if T.CROUCH_ONLY[t]:
            return crouched
        return bool(T.WALKABLE[t])

    # ------------------------------------------------------------------ doors
    def break_door(self, door: Door) -> None:
        door.is_open, door.broken, door.barred = True, True, False
        self.tiles[door.x, door.y] = T.DOOR_BROKEN
        self.dirty()

    def set_door(self, door: Door, is_open: bool) -> None:
        if door.broken:
            return                                      # nothing left to move
        door.barred, door.blows = False, 0
        door.is_open = is_open
        self.tiles[door.x, door.y] = T.DOOR_OPEN if is_open else T.DOOR_CLOSED
        self.dirty()

    def door_locks_on(self) -> bool:
        return self.powered("doorlocks")

    def door_blocked(self, door: Door) -> bool:
        """Locked for real right now? Lockdown doors give up when Door Locks lose power."""
        if not door.locked:
            return False
        if door.lock == "lockdown" and not self.door_locks_on():
            return False
        return True

    # ------------------------------------------------------------------ lighting
    def light_powered(self, light: Light) -> bool:
        if light.emergency:
            return True
        return self.powered(f"lights{light.sector}")

    def _build_light(self) -> None:
        """Bake every powered lamp into one light map; flickering lamps are kept apart so the
        renderer (and the stealth check) can scale them by a noise value each frame."""
        trans = self.transparency()
        static = np.zeros((self.w, self.h), np.float32)
        self._flicker = []
        gx, gy = np.mgrid[0:self.w, 0:self.h]
        for light in self.lights:
            if not self.light_powered(light):
                continue
            r = light.radius
            # tcod: the lit area is exactly what the lamp can "see"
            fov = tcod.map.compute_fov(trans, (light.x, light.y), r, light_walls=True, algorithm=FOV_ALGO)
            x0, x1 = max(0, light.x - r), min(self.w, light.x + r + 1)
            y0, y1 = max(0, light.y - r), min(self.h, light.y + r + 1)
            dist = np.hypot(gx[x0:x1, y0:y1] - light.x, gy[x0:x1, y0:y1] - light.y)
            fall = np.clip(1.0 - dist / (r + 0.5), 0.0, 1.0) ** 0.8 * light.strength
            patch = np.where(fov[x0:x1, y0:y1], fall, 0.0).astype(np.float32)
            if light.flicker:
                full = np.zeros_like(static)
                full[x0:x1, y0:y1] = patch
                self._flicker.append((light, full))
            else:
                static[x0:x1, y0:y1] = np.maximum(static[x0:x1, y0:y1], patch) + patch * 0.25
        self._light = np.clip(static, 0.0, 1.2)

    def light_map(self, t: float = 0.0, flicker: bool = True) -> np.ndarray:
        """Light level per cell (0 dark .. ~1 bright) at real time t (seconds)."""
        if self._light is None:
            self._build_light()
        if not self._flicker:
            return self._light
        if self._noise is None:
            # tcod: 1D simplex noise gives a smooth but nervous flicker per lamp
            self._noise = tcod.noise.Noise(1, algorithm=tcod.noise.Algorithm.SIMPLEX, seed=self.seed)
        out = self._light.copy()
        for i, (light, patch) in enumerate(self._flicker):
            if flicker:
                v = self._noise.get_point(t * 3.0 + i * 37.1)
                k = 0.0 if v < -0.35 else min(1.0, 0.55 + v)
            else:
                k = 0.7
            np.maximum(out, patch * k, out=out)
        return out

    def light_at(self, x: int, y: int, t: float = 0.0) -> float:
        return float(self.light_map(t)[x, y])

    # ------------------------------------------------------------------ movement costs
    def floor_cost(self, *, doors_cost: int = 3, crouch_cost: int = 3) -> np.ndarray:
        """Cost array for walking: 0 = impassable. Closed doors cost extra (opening them);
        locked doors are walls."""
        cost = np.where(T.WALKABLE[self.tiles], 1, 0).astype(np.int32)
        cost[T.CROUCH_ONLY[self.tiles]] = crouch_cost
        for (x, y), door in self.doors.items():
            cost[x, y] = 0 if self.door_blocked(door) else (1 if door.is_open else doors_cost)
        return cost

    def alien_graph(self) -> tcod.path.CustomGraph:
        """tcod: a 3D CustomGraph - layer 0 is the deck, layer 1 the ducts above it. Vent grates
        are the only edges between layers, so the Remnant can drop out of the ceiling anywhere
        there's a grate and the pathfinder decides by itself when crawling is quicker."""
        if self._graph is not None:
            return self._graph
        floor = self.floor_cost(doors_cost=4, crouch_cost=2)
        duct = np.where(self.duct & (not self.vents_sealed()), 1, 0).astype(np.int32)
        cost = np.stack([floor, duct])
        graph = tcod.path.CustomGraph(cost.shape)
        zero = np.zeros((3, 3), np.int8)
        flat = np.array([[0, CARDINAL, 0], [CARDINAL, 0, CARDINAL], [0, CARDINAL, 0]], np.int8)
        diag = np.array([[DIAGONAL, 0, DIAGONAL], [0, 0, 0], [DIAGONAL, 0, DIAGONAL]], np.int8)
        graph.add_edges(edge_map=np.stack([zero, flat, zero]), cost=cost)       # both layers
        on_floor = np.stack([np.ones_like(self.duct), np.zeros_like(self.duct)])
        graph.add_edges(edge_map=np.stack([zero, diag, zero]), cost=cost, condition=on_floor)
        grate = np.zeros_like(self.duct)
        for x, y in self.vents:
            grate[x, y] = True
        none = np.zeros_like(grate)
        graph.add_edge((1, 0, 0), 6, cost=cost, condition=np.stack([grate, none]))   # climb in
        graph.add_edge((-1, 0, 0), 6, cost=cost, condition=np.stack([none, grate]))  # drop out
        self._graph = graph
        return graph

    def alien_path(self, start: tuple[int, int, int], goal: tuple[int, int, int]) -> list:
        """[(layer, x, y), ...] excluding the start, or [] if there's no way."""
        pf = tcod.path.Pathfinder(self.alien_graph())     # tcod: on-demand Dijkstra/A*
        pf.add_root(start)
        try:
            path = pf.path_to(goal).tolist()
        except Exception:
            return []
        return [tuple(p) for p in path[1:]]

    def floor_path(self, start, goal, *, crouched: bool = True, avoid=None) -> list[tuple[int, int]]:
        """tcod: path2d is a one-call shortest path on a cost array."""
        cost = self.floor_cost(crouch_cost=3 if crouched else 0)
        if not self.in_bounds(*goal):
            return []
        if cost[goal] == 0:
            # aim for a door or interactable you'd bump into: allow the goal itself
            cost[goal] = 1
        if avoid is not None:
            cost[avoid] = 0
        cost[start] = max(cost[start], 1)
        path = tcod.path.path2d(cost, start_points=[start], end_points=[goal],
                                cardinal=CARDINAL, diagonal=DIAGONAL)
        return [tuple(p) for p in path.tolist()[1:]]

    def sound_distance(self, source: tuple[int, int], limit: int) -> np.ndarray:
        """How far (in tiles, roughly) a sound at source has to travel to every cell.
        tcod: dijkstra2d floods the cost array; maxarray is "unreached"."""
        cost = T.SOUND_COST[self.tiles].copy()
        for (x, y), door in self.doors.items():
            cost[x, y] = 1 if door.is_open else 4
        dist = tcod.path.maxarray((self.w, self.h), np.int32)
        dist[source] = 0
        tcod.path.dijkstra2d(dist, cost, CARDINAL, DIAGONAL, out=dist)
        return dist // CARDINAL


@dataclass
class Ship:
    decks: dict
    order: tuple = ("A", "B", "C")
    seed: int = 0
    name: str = "DSV CALDERA VANE"

    def deck(self, letter: str) -> Deck:
        return self.decks[letter]
