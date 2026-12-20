"""Procedural decks on a fixed ship.

The ship's skeleton is fixed (game/layout.py, traced from the reference deck plans); everything
hung on it is procedural. Each deck is built the same way:

1.  HULL      the traced outline: stepped three-prong nose, docking stub, tall aft section
2.  SOLIDS    tankage blocks, the landing claw chamber, the hyperdrive machinery space
3.  SKELETON  octagonal junction hubs and 3-wide corridors (with 45-degree runs), the lifts,
              then the deck's named landmark rooms (bridge, medlab, reactor...). A landmark that
              ends up walled off gets a 1-wide connector dug to the nearest corridor
4.  FILLER    tcod.bsp cuts the deck into leaves; in each leaf we try a uniquely shaped room
              (octagon, ellipse, L, T, U, cross, hex pod, pillared hall...) where it fits the
              free space AND sits one bulkhead away from a corridor or another side room, so
              rooms bud off the skeleton and off each other in suites
5.  HIDDEN    a few leftover pockets become sealed compartments with no door at all - only a
              vent grate tied into the duct network. They're missing from the deck schematic
6.  DOORS     every room gets one door to a corridor, or to a neighbor if it has none; rooms
              with exactly one door and nothing behind them can be locked "special" rooms,
              so a lock can never cut off the rest of the deck
7.  DRESSING  furniture by room kind, lights, vents + ducts, terminals, consoles, loot, drones

The objective chain (what's locked, and where the key for it lies) is in `plan_*` below:
keys for a lock are always placed somewhere reachable without that lock.

tcod features used here:
    tcod.bsp.BSP.split_recursive  - leaves for the side rooms
    tcod.random.Random            - seeded RNG handed to the BSP
    tcod.path.dijkstra2d          - checking every placement keeps the deck connected
"""
from __future__ import annotations

import random
from collections import deque

import numpy as np
import tcod
import tcod.bsp
import tcod.path
import tcod.random

from . import layout as L
from . import lore
from . import tiles as T
from .entities import Container, Drone, Item
from .items import LOOT
from .world import Deck, Door, Light, Room, Ship, System, Terminal

W, H = L.W, L.H
DECKS = {"A": "Command & Habitation", "B": "Research & Containment", "C": "Engineering"}
SECTOR_NAMES = tuple(s[0] for s in L.SECTORS)
DIRS4 = ((1, 0), (-1, 0), (0, 1), (0, -1))
DIRS8 = DIRS4 + ((1, 1), (1, -1), (-1, 1), (-1, -1))
SOLID_TILES = {"tank": T.TANKAGE, "machinery": T.MACHINERY, "hull": T.HULL}
EMPTY = (T.WALL, T.HULL, T.VOID, T.TANKAGE, T.MACHINERY)

# room kinds per deck for the procedural side rooms: (kind, display name, weight)
KINDS = {
    "A": [("quarters", "Crew Quarters", 5), ("mess", "Mess Hall", 1), ("office", "Officer's Office", 2),
          ("storage", "Storage", 3), ("hydro", "Hydroponics", 2), ("comms", "Comms Annex", 1),
          ("lockers", "Locker Room", 2), ("rec", "Recreation", 1), ("lav", "Washroom", 2)],
    "B": [("lab", "Research Lab", 5), ("containment", "Containment Cell", 3), ("storage", "Sample Storage", 3),
          ("morgue", "Morgue", 1), ("office", "Research Office", 2), ("server", "Server Room", 2),
          ("lockers", "Decon Lockers", 2), ("hydro", "Bio Garden", 1), ("cryo", "Cryogenics", 1)],
    "C": [("machine", "Machine Shop", 4), ("storage", "Parts Store", 4), ("pumps", "Coolant Pumps", 3),
          ("server", "Control Relay", 2), ("lockers", "Crew Lockers", 2), ("office", "Shift Office", 1),
          ("generator", "Aux Generator", 2)],
}
HIDDEN_NAMES = ["Sealed Compartment", "Crawlspace Cache", "Maintenance Void", "Stowaway's Nest",
                "Forgotten Locker Bay", "Ballast Pocket"]


def shift(a: np.ndarray, dx: int, dy: int) -> np.ndarray:
    """out[x, y] = a[x + dx, y + dy], False off the edge."""
    out = np.zeros_like(a)
    w, h = a.shape
    xs, xd = (slice(dx, w), slice(0, w - dx)) if dx >= 0 else (slice(0, w + dx), slice(-dx, w))
    ys, yd = (slice(dy, h), slice(0, h - dy)) if dy >= 0 else (slice(0, h + dy), slice(-dy, h))
    out[xd, yd] = a[xs, ys]
    return out


def dilate(a: np.ndarray, r: int = 1) -> np.ndarray:
    out = a.copy()
    for _ in range(r):
        grown = out.copy()
        for dx, dy in DIRS8:
            grown |= shift(out, dx, dy)
        out = grown
    return out


class Gen:
    """Generation state for one deck."""

    def __init__(self, deck: Deck, rng: random.Random):
        self.d, self.rng = deck, rng
        self.bp = L.BLUEPRINTS[deck.letter]
        self.inside = np.zeros((W, H), bool)
        self.interior = np.zeros((W, H), bool)
        self.cy = H // 2
        self.hubs: list[tuple[int, int]] = []
        self.landmarks: dict[str, Room] = {}
        self.cabins: list[Room] = []               # the dorm wing's cabins (Gen.dorms)
        self.leaves: list = []
        self.parent: dict[int, int] = {}       # room -> room it was connected through (-1 = corridor)

    # ------------------------------------------------------------------ 1. hull, 2. solids
    def hull(self) -> None:
        self.inside = L.polygon(L.HULL)
        inner = self.inside.copy()
        for dx, dy in DIRS8:                    # erode by one: the shell is the outer hull
            inner &= shift(self.inside, dx, dy)
        self.interior = inner
        self.d.tiles[self.inside] = T.HULL
        self.d.tiles[inner] = T.WALL
        self.d.sectors = list(L.SECTORS)

    def solids(self) -> None:
        for kind, x0, y0, x1, y1 in self.bp["solids"]:
            m = np.zeros((W, H), bool)
            m[x0:x1 + 1, y0:y1 + 1] = True
            self.d.tiles[m & self.interior] = SOLID_TILES[kind]

    # ------------------------------------------------------------------ 3. skeleton
    def paint(self, mask: np.ndarray) -> np.ndarray:
        m = mask & self.interior & (self.d.tiles == T.WALL)
        self.d.tiles[m] = T.CORRIDOR
        return m

    def skeleton(self) -> None:
        d = self.d
        for name, cx, cy, r in self.bp["hubs"]:
            m = self.paint(L.shape_mask(("oct", cx, cy, r)))
            d.area_id[m] = len(d.area_names)
            d.area_names.append(name)
            self.hubs.append((cx, cy))
        for pts in self.bp["corridors"]:
            self.paint(L.thick_line(pts, 3))
        for cells, dest, needs, out in self.bp["lifts"]:
            for c in cells:
                d.tiles[c] = T.LIFT
                d.lifts[c] = {"to": dest, "needs": needs}
            d.tiles[out] = T.CORRIDOR
            d.arrive[dest] = out
        for key, (name, kind, spec, extra) in self.bp["rooms"].items():
            mask = L.shape_mask(spec) & self.free()
            if mask.sum() < 6:
                continue
            room = self.add_room(largest_component(mask), "hidden" if extra.get("hidden") else "fixed")
            room.kind, room.name = kind, name
            room.want = extra.get("doors", 1)            # type: ignore[attr-defined]
            if extra.get("hidden"):
                self.seal(room, name)
            self.landmarks[key] = room
        self.dorms()
        for room in list(self.landmarks.values()):
            if room.block == "fixed" and not self.door_spots(room, self.is_corridor):
                self.connector(room)

    def dorms(self) -> None:
        """The dorm wing (layout `dorms`): a narrow hall named as an area, and small cabins packed
        along both sides of it, one bulkhead apart. Each cabin is its own room ("cabin", block
        "dorm"); plan_a names them after the crew. A cabin squeezed out by something already
        there is simply left as bulkhead."""
        spec = self.bp.get("dorms")
        if not spec:
            return
        d, rng = self.d, self.rng
        x0, x1, hy = spec["hall"]
        hall = np.zeros((W, H), bool)
        hall[x0:x1 + 1, hy] = True
        m = self.paint(hall)
        d.area_id[m] = len(d.area_names)
        d.area_names.append(spec["name"])
        lo, hi = spec["widths"]
        for y0, y1 in spec["rows"]:
            x = x0 + 1
            while x + lo - 1 <= x1:
                w = min(rng.randint(lo, hi), x1 - x + 1)
                mask = np.zeros((W, H), bool)
                mask[x:x + w, y0:y1 + 1] = True
                if not (mask & ~self.free()).any():
                    room = self.add_room(mask, "dorm")
                    room.kind, room.name = "cabin", "Cabin"
                    self.cabins.append(room)
                x += w + 1

    def is_corridor(self, x: int, y: int) -> bool:
        return self.d.tiles[x, y] == T.CORRIDOR

    def occupied(self) -> np.ndarray:
        return ~np.isin(self.d.tiles, EMPTY)

    def free(self) -> np.ndarray:
        """Plain bulkhead with a bulkhead all round it: room floor can go here and still keep a
        wall between it and everything else."""
        return self.interior & (self.d.tiles == T.WALL) & ~dilate(self.occupied())

    def connector(self, room: Room) -> bool:
        """Dig a 1-wide passage from the room, straight out through its wall, to the nearest
        corridor. The first wall cell stays wall: doors() puts the door there."""
        t, rid = self.d.tiles, self.d.room_id
        near_other = dilate((rid >= 0) & (rid != room.id))
        ok = self.interior & (t == T.WALL) & ~near_other
        prev: dict = {}
        q: deque = deque()
        for x, y in room.cells():
            for dx, dy in DIRS4:
                s, o = (x + dx, y + dy), (x + 2 * dx, y + 2 * dy)
                if t[s] == T.WALL and 0 < o[0] < W - 1 and 0 < o[1] < H - 1 and ok[o] and o not in prev:
                    if T.WALKABLE[t[s[0] + dy, s[1] + dx]] or T.WALKABLE[t[s[0] - dy, s[1] - dx]]:
                        continue
                    prev[o] = None
                    q.append(o)
        while q:
            c = q.popleft()
            if any(t[c[0] + dx, c[1] + dy] == T.CORRIDOR for dx, dy in DIRS4):
                while c is not None:
                    t[c] = T.CORRIDOR
                    c = prev[c]
                return True
            for dx, dy in DIRS4:
                n = (c[0] + dx, c[1] + dy)
                if n not in prev and ok[n]:
                    prev[n] = c
                    q.append(n)
        return False

    def add_room(self, mask: np.ndarray, block: str) -> Room:
        xs, ys = np.nonzero(mask)
        room = Room(len(self.d.rooms), int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()), xs, ys)
        room.sector = self.d.sector_of(int(xs.mean()))
        room.block = block                         # type: ignore[attr-defined]
        room.want = 1                              # type: ignore[attr-defined]
        self.d.tiles[mask] = T.FLOOR
        self.d.room_id[mask] = room.id
        self.d.rooms.append(room)
        return room

    # ------------------------------------------------------------------ 4. filler
    def door_targets(self) -> np.ndarray:
        """Cells where room floor would be exactly one bulkhead from a corridor or a side room:
        a door can go between them."""
        t, rid = self.d.tiles, self.d.room_id
        side = np.zeros((W, H), bool)
        for room in self.d.rooms:
            if room.block == "filler":
                side[room.xs, room.ys] = True
        target = (t == T.CORRIDOR) | (side & (rid >= 0))
        wall = t == T.WALL
        out = np.zeros((W, H), bool)
        for dx, dy in DIRS4:
            out |= shift(wall, dx, dy) & shift(target, 2 * dx, 2 * dy)
        return out

    def leaves_bsp(self) -> None:
        # tcod: binary space partitioning of the whole deck; each leaf is a slot for one room
        bsp = tcod.bsp.BSP(x=2, y=2, width=W - 4, height=H - 4)
        bsp.split_recursive(depth=8, min_width=7, min_height=6, max_horizontal_ratio=2.2,
                            max_vertical_ratio=2.2, seed=tcod.random.Random(seed=self.rng.getrandbits(31)))
        self.leaves = [n for n in bsp.pre_order() if not n.children]
        self.rng.shuffle(self.leaves)

    def fit(self, leaf, attach: bool, tries: int = 6):
        """A random shape in (or a little over) the leaf that fits the free space; with attach
        it must touch a door target, without it must touch none (a sealed pocket)."""
        rng = self.rng
        free = self.free()
        x0l, y0l, wl, hl = leaf.x, leaf.y, leaf.width, leaf.height
        if not free[x0l:x0l + wl, y0l:y0l + hl].any():
            return None
        target = self.door_targets()
        if not attach:
            target = dilate(target | self.occupied(), 1)
        for _ in range(tries):
            if attach:
                w = rng.randint(5, max(5, min(wl + 2, 15)))
                h = rng.randint(4, max(4, min(hl + 2, 10)))
            else:
                w, h = rng.randint(4, 8), rng.randint(4, 6)
            kind, m = L.random_shape(rng, w, h)
            best = []
            for _ in range(45):
                x0 = rng.randint(x0l - 2, max(x0l - 2, x0l + wl - w + 2))
                y0 = rng.randint(y0l - 2, max(y0l - 2, y0l + hl - h + 2))
                if x0 < 1 or y0 < 1 or x0 + w >= W - 1 or y0 + h >= H - 1:
                    continue
                if (m & ~free[x0:x0 + w, y0:y0 + h]).any():
                    continue
                touch = int((m & target[x0:x0 + w, y0:y0 + h]).sum())
                if attach and touch >= 2:
                    best.append((touch + rng.random(), x0, y0))
                elif not attach and touch == 0:
                    best.append((rng.random(), x0, y0))
            if best:
                _, x0, y0 = max(best)
                return kind, L.stamp(m, x0, y0)
        return None

    def filler(self) -> None:
        used = set()
        for _ in range(3):                          # later passes bud off rooms placed earlier
            for i, leaf in enumerate(self.leaves):
                if i in used:
                    continue
                got = self.fit(leaf, attach=True)
                if got:
                    room = self.add_room(got[1], "filler")
                    room.shape = got[0]             # type: ignore[attr-defined]
                    used.add(i)
        self.leaves = [l for i, l in enumerate(self.leaves) if i not in used]

    # ------------------------------------------------------------------ 5. hidden rooms
    def seal(self, room: Room, name: str) -> None:
        room.tag, room.kind, room.name = "hidden", room.kind if room.kind != "storage" else "cache", name
        self.d.secret[room.xs, room.ys] = True
        cells = sorted(room.cells(), key=lambda c: (abs(c[0] - room.center[0]) + abs(c[1] - room.center[1])))
        x, y = cells[0]
        self.d.tiles[x, y] = T.VENT
        self.d.vents.append((x, y))

    def hidden(self, n: int) -> None:
        names = self.rng.sample(HIDDEN_NAMES, len(HIDDEN_NAMES))
        made = 0
        for leaf in self.leaves:
            if made >= n:
                break
            got = self.fit(leaf, attach=False, tries=8)
            if got:
                room = self.add_room(got[1], "hidden")
                room.kind = "cache"
                self.seal(room, names[made % len(names)])
                made += 1

    # ------------------------------------------------------------------ 6. doors
    def door_spots(self, room: Room, target) -> list[tuple[int, int]]:
        t = self.d.tiles
        out = set()
        for x, y in room.cells():
            for dx, dy in DIRS4:
                wx, wy, ox, oy = x + dx, y + dy, x + 2 * dx, y + 2 * dy
                if not (0 < ox < W - 1 and 0 < oy < H - 1) or t[wx, wy] != T.WALL:
                    continue
                if T.WALKABLE[t[wx + dy, wy + dx]] or T.WALKABLE[t[wx - dy, wy - dx]]:
                    continue                    # corner, or right next to an opening
                if (wx, wy) in self.d.doors or any((wx + a, wy + b) in self.d.doors for a, b in DIRS8):
                    continue
                if target(ox, oy):
                    out.add((wx, wy))
        return sorted(out)

    def make_door(self, x: int, y: int, room: Room) -> Door:
        door = Door(x, y, room=room.id, label=room.name)
        self.d.doors[(x, y)] = door
        self.d.tiles[x, y] = T.DOOR_CLOSED
        room.doors.append((x, y))
        return door

    def doors(self) -> None:
        rng, d = self.rng, self.d
        rooms = [r for r in d.rooms if r.block != "hidden"]
        connected: set[int] = set()
        for room in rooms:
            spots = self.door_spots(room, self.is_corridor)
            if spots:
                self.make_door(*rng.choice(spots), room)
                connected.add(room.id)
                self.parent[room.id] = -1
        # landmarks that want more than one way in (the bridge, the cargo bays)
        for room in rooms:
            while room.id in connected and len(room.doors) < room.want:
                spots = [s for s in self.door_spots(room, self.is_corridor)
                         if all(abs(s[0] - a) + abs(s[1] - b) > 6 for a, b in room.doors)]
                if not spots:
                    break
                self.make_door(*rng.choice(spots), room)
        # side rooms connect through side rooms; never through landmarks (they may be locked)
        via = lambda rid: rid in connected and d.rooms[rid].block == "filler"
        changed = True
        while changed:
            changed = False
            for room in rooms:
                if room.id in connected:
                    continue
                spots = self.door_spots(room, lambda x, y: via(int(d.room_id[x, y])))
                if spots:
                    x, y = rng.choice(spots)
                    self.make_door(x, y, room)
                    other = None
                    for dx, dy in DIRS4:
                        rid = int(d.room_id[x + dx, y + dy])
                        if via(rid):
                            other = rid
                    if other is not None:
                        d.rooms[other].doors.append((x, y))
                    self.parent[room.id] = other if other is not None else -1
                    connected.add(room.id)
                    changed = True
        # rooms that couldn't be reached at all are filled back in
        for room in rooms:
            if room.id not in connected:
                for x, y in room.cells():
                    d.tiles[x, y] = T.WALL
                    d.room_id[x, y] = -1
                room.kind = "void"

    def is_leaf(self, room: Room) -> bool:
        return len(room.doors) == 1 and room.kind != "void" and \
            room.id not in self.parent.values()

    def extra_doors(self) -> None:
        """Loops: second doors on ordinary side rooms (never on landmarks or special rooms)."""
        d, rng = self.d, self.rng
        for room in d.rooms:
            if room.kind == "void" or room.tag or room.block != "filler":
                continue
            if room.area > 40 and rng.random() < 0.45:
                spots = [s for s in self.door_spots(room, self.is_corridor)
                         if all(abs(s[0] - a) + abs(s[1] - b) > 5 for a, b in room.doors)]
                if spots:
                    self.make_door(*rng.choice(spots), room)
            if rng.random() < 0.3:
                ok = lambda x, y: (int(d.room_id[x, y]) >= 0 and not d.rooms[int(d.room_id[x, y])].tag
                                   and d.rooms[int(d.room_id[x, y])].block == "filler"
                                   and int(d.room_id[x, y]) != room.id)
                spots = self.door_spots(room, ok)
                if spots:
                    x, y = rng.choice(spots)
                    self.make_door(x, y, room)
                    for dx, dy in DIRS4:
                        rid = int(d.room_id[x + dx, y + dy])
                        if rid >= 0 and rid != room.id:
                            d.rooms[rid].doors.append((x, y))

    # ------------------------------------------------------------------ 5. dressing helpers
    def walk_ok(self, room: Room) -> bool:
        """Is every walkable cell of the room still reachable from its doors?"""
        t = self.d.tiles
        cells = {c for c in room.cells() if T.WALKABLE[t[c]] or T.CROUCH_ONLY[t[c]]}
        if not cells:
            return False
        starts = []
        for dx_, dy_ in room.doors:
            for dx, dy in DIRS4:
                c = (dx_ + dx, dy_ + dy)
                if c in cells:
                    starts.append(c)
        starts += [v for v in self.d.vents if v in cells]     # hidden rooms: in via the grate
        if not starts:
            return False
        # flood from ONE way in: furniture must never split a room so that its doors (or a door
        # and its grate) end up in separate pockets
        seen, q = set(starts[:1]), deque(starts[:1])
        while q:
            x, y = q.popleft()
            for dx, dy in DIRS4:
                c = (x + dx, y + dy)
                if c in cells and c not in seen:
                    seen.add(c)
                    q.append(c)
        # interactables must have a walkable neighbor that's reachable
        for c in room.cells():
            if T.INTERACTIVE[t[c]] and t[c] not in (T.DOOR_OPEN, T.DOOR_CLOSED):
                if not any((c[0] + dx, c[1] + dy) in seen for dx, dy in DIRS4):
                    return False
        return len(seen) == len(cells)

    def near_door(self, x: int, y: int, room: Room, r: int = 1) -> bool:
        return any(abs(x - a) <= r and abs(y - b) <= r for a, b in room.doors)

    def edge_cells(self, room: Room) -> list[tuple[int, int]]:
        t = self.d.tiles
        out = []
        for x, y in room.cells():
            if t[x, y] != T.FLOOR or self.near_door(x, y, room):
                continue
            if any(t[x + dx, y + dy] in (T.WALL, T.HULL) for dx, dy in DIRS4):
                out.append((x, y))
        self.rng.shuffle(out)
        return out

    def middle_cells(self, room: Room) -> list[tuple[int, int]]:
        t = self.d.tiles
        out = [(x, y) for x, y in room.cells() if t[x, y] == T.FLOOR and not self.near_door(x, y, room, 2)
               and all(T.WALKABLE[t[x + dx, y + dy]] for dx, dy in DIRS8)]
        self.rng.shuffle(out)
        return out

    def put(self, room: Room, x: int, y: int, tile: int) -> bool:
        old = self.d.tiles[x, y]
        self.d.tiles[x, y] = tile
        if self.walk_ok(room):
            return True
        self.d.tiles[x, y] = old
        return False

    def scatter(self, room: Room, tile: int, n: int, cells=None) -> list[tuple[int, int]]:
        placed = []
        for x, y in (cells if cells is not None else self.edge_cells(room)):
            if len(placed) >= n:
                break
            if self.d.tiles[x, y] == T.FLOOR and not self.d.item_at(x, y) \
                    and not self.d.container_at(x, y) and self.put(room, x, y, tile):
                placed.append((x, y))
        return placed

    def free_floor(self, room: Room) -> list[tuple[int, int]]:
        t = self.d.tiles
        cells = [c for c in room.cells() if t[c] in (T.FLOOR, T.BLOOD, T.RESIN)]
        self.rng.shuffle(cells)
        return cells

    # ------------------------------------------------------------------ furniture by kind
    def furnish(self, room: Room) -> None:
        rng, k, a = self.rng, room.kind, room.area
        n = max(1, a // 14)
        if k in ("mess", "rec") and rng.random() < 0.7:
            self.scatter(room, T.VENDING, 1)
        elif k in ("lockers", "office", "machine") and rng.random() < 0.12:
            self.scatter(room, T.VENDING, 1)
        if k == "bay":
            self.build_shuttle(room)
        if k == "quarters":
            self.scatter(room, T.BUNK, rng.randint(2, 2 + n))
            self.scatter(room, T.LOCKER, rng.randint(1, 3))
        elif k == "cabin":                       # a dorm cabin: one bunk, one locker, maybe a desk
            self.scatter(room, T.BUNK, 1)
            self.scatter(room, T.LOCKER, 1)
            if rng.random() < 0.4:
                self.scatter(room, T.DESK, 1)
        elif k in ("mess", "rec"):
            mids = [c for c in self.middle_cells(room) if (c[0] + c[1]) % 3 == 0]
            self.scatter(room, T.TABLE, 2 + n, mids)
            self.scatter(room, T.LOCKER, 1)
        elif k == "office":
            self.scatter(room, T.DESK, rng.randint(1, 2), self.middle_cells(room) or None)
            self.scatter(room, T.LOCKER, rng.randint(0, 2))
            self.scatter(room, T.CRATE, rng.randint(0, 1))
        elif k == "lab":
            self.scatter(room, T.DESK, 1 + n // 2, self.middle_cells(room) or None)
            self.scatter(room, T.TANK, rng.randint(1, 2))
            self.scatter(room, T.CONSOLE, rng.randint(1, 2))
            self.scatter(room, T.LOCKER, rng.randint(0, 2))
        elif k == "containment":
            self.scatter(room, T.TANK, 1 + n)
            for x, y in self.free_floor(room)[: a // 4]:
                self.d.tiles[x, y] = T.RESIN if rng.random() < 0.6 else T.BLOOD
        elif k == "storage":
            mids = self.middle_cells(room)
            self.scatter(room, T.CRATE, 2 + n, mids[: n * 2] + self.edge_cells(room))
            self.scatter(room, T.LOCKER, rng.randint(1, 2))
        elif k == "hydro":
            mids = [c for c in self.middle_cells(room) if c[1] % 2 == 0]
            self.scatter(room, T.PLANT, 2 + n * 2, mids)
        elif k == "comms" or k == "server":
            self.scatter(room, T.CONSOLE, 2 + n)
            self.scatter(room, T.DESK, 1, self.middle_cells(room) or None)
        elif k == "morgue":
            self.scatter(room, T.GURNEY, 2 + n)
            self.scatter(room, T.LOCKER, 2)
        elif k == "lockers" or k == "lav":
            self.scatter(room, T.LOCKER, 2 + n * 2)
        elif k == "machine":
            self.scatter(room, T.PIPES, 1 + n)
            self.scatter(room, T.CRATE, n, self.middle_cells(room) or None)
            self.scatter(room, T.LOCKER, rng.randint(1, 2))
        elif k == "pumps" or k == "generator":
            self.scatter(room, T.PIPES, 2 + n * 2)
            self.scatter(room, T.LOCKER, 1)
        elif k == "medbay":
            self.scatter(room, T.GURNEY, 2 + n // 2)
            self.scatter(room, T.MEDSTATION, 1)
            self.scatter(room, T.LOCKER, 2)
        elif k == "bridge":
            self.scatter(room, T.CONSOLE, 4 + n)
            self.scatter(room, T.DESK, 2, self.middle_cells(room) or None)
        elif k == "armory":
            self.scatter(room, T.LOCKER, 3 + n)
            self.scatter(room, T.CRATE, 1)
        elif k == "captain":
            self.scatter(room, T.BUNK, 1)
            self.scatter(room, T.DESK, 1, self.middle_cells(room) or None)
            self.scatter(room, T.LOCKER, 1)
        elif k == "observation":
            self.scatter(room, T.GURNEY, 1)
            self.scatter(room, T.CRYO, 2)
            self.scatter(room, T.LOCKER, 1)
        elif k == "security":
            self.scatter(room, T.DESK, 2, self.middle_cells(room) or None)
            self.scatter(room, T.LOCKER, 3)
            self.scatter(room, T.CONSOLE, 1)
        elif k == "interlock":
            self.scatter(room, T.PIPES, 2 + n)
        elif k == "cryo":
            self.scatter(room, T.CRYO, 3 + n)
            self.scatter(room, T.CONSOLE, 1)
            self.scatter(room, T.LOCKER, 1)
        elif k == "cargo":
            mids = self.middle_cells(room)
            self.scatter(room, T.CRATE, 3 + n * 2, mids[: n * 3] + self.edge_cells(room))
        elif k == "scrubbers":
            self.scatter(room, T.PIPES, 2 + n)
            self.scatter(room, T.CONSOLE, 1)
        elif k == "airlock":
            self.scatter(room, T.LOCKER, 1 + n)
        elif k == "cache":
            self.scatter(room, T.CRATE, rng.randint(1, 2))
            self.scatter(room, T.LOCKER, rng.randint(0, 1))
        elif k == "blister":
            self.scatter(room, T.CONSOLE, 2)
            self.scatter(room, T.DESK, 1, self.middle_cells(room) or None)
        elif k == "reactor":
            cx, cy = room.center
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if room.x0 < cx + dx < room.x1 and room.y0 < cy + dy < room.y1:
                        self.put(room, cx + dx, cy + dy, T.REACTOR)
            self.scatter(room, T.PIPES, 4 + n)

    # ------------------------------------------------------------------ lights
    def lights(self) -> None:
        d, rng = self.d, self.rng
        for room in d.rooms:
            if room.kind == "void":
                continue
            if room.tag == "hidden":
                d.lights.append(Light(*room.center, 3, room.sector, strength=0.3, flicker=True))
                continue
            r = int(max(4, min(9, room.area ** 0.5 + 1)))
            spots = [room.center]
            if room.area > 90:
                spots = [(room.x0 + (room.x1 - room.x0) // 4, room.center[1]),
                         (room.x1 - (room.x1 - room.x0) // 4, room.center[1])]
            for x, y in spots:
                d.lights.append(Light(x, y, r, room.sector, strength=rng.uniform(0.75, 1.0),
                                      flicker=rng.random() < 0.18))
        corridor = np.argwhere(d.tiles == T.CORRIDOR)
        taken: list[tuple[int, int]] = []
        for x, y in corridor[rng.sample(range(len(corridor)), len(corridor))]:
            x, y = int(x), int(y)
            if all(abs(x - a) + abs(y - b) >= 9 for a, b in taken):
                taken.append((x, y))
                d.lights.append(Light(x, y, 6, d.sector_of(x), strength=rng.uniform(0.6, 0.85),
                                      flicker=rng.random() < 0.15))
        for x, y in self.hubs:                              # battery-backed emergency lamps
            d.lights.append(Light(x, y, 4, d.sector_of(x), strength=0.28, emergency=True))

    # ------------------------------------------------------------------ vents & ducts
    def vents(self, n: int) -> None:
        d, rng = self.d, self.rng
        spots = list(d.vents)                  # hidden rooms' grates are already in
        d.vents = []
        open_rooms = [r for r in d.rooms if r.kind != "void" and r.lock == "none"
                      and r.tag not in ("start", "hidden")]
        rng.shuffle(open_rooms)
        for room in open_rooms[: n - 4]:
            cells = [c for c in self.edge_cells(room) if d.tiles[c] == T.FLOOR]
            if cells:
                spots.append(cells[0])
        corridor = [tuple(map(int, c)) for c in np.argwhere(d.tiles == T.CORRIDOR)]
        for c in rng.sample(corridor, 4):
            spots.append(c)
        for x, y in spots:
            d.tiles[x, y] = T.VENT
            d.vents.append((x, y))
        # Prim's spanning tree over the grates, ducts run L-shaped above everything
        joined, rest = [spots[0]], spots[1:]
        while rest:
            a, b = min(((a, b) for a in joined for b in rest),
                       key=lambda p: abs(p[0][0] - p[1][0]) + abs(p[0][1] - p[1][1]))
            self.duct_line(a, b)
            joined.append(b)
            rest.remove(b)
        for x, y in spots:
            d.duct[x, y] = True

    def duct_line(self, a, b) -> None:
        (ax, ay), (bx, by) = a, b
        for first_x in ((True, False) if self.rng.random() < 0.5 else (False, True)):
            pts = []
            if first_x:
                pts += [(x, ay) for x in range(min(ax, bx), max(ax, bx) + 1)]
                pts += [(bx, y) for y in range(min(ay, by), max(ay, by) + 1)]
            else:
                pts += [(ax, y) for y in range(min(ay, by), max(ay, by) + 1)]
                pts += [(x, by) for x in range(min(ax, bx), max(ax, bx) + 1)]
            if all(self.interior[p] for p in pts):
                break
        for p in pts:
            self.d.duct[p] = True

    # ------------------------------------------------------------------ wall fixtures
    def corridor_wall_spots(self) -> list[tuple[int, int]]:
        """Wall cells facing a corridor, in straight walls, away from doors."""
        t, d = self.d.tiles, self.d
        out = []
        for x in range(1, W - 1):
            for y in range(1, H - 1):
                if t[x, y] != T.WALL:
                    continue
                if any((x + a, y + b) in d.doors for a, b in DIRS8):
                    continue
                for dx, dy in DIRS4:
                    if t[x + dx, y + dy] == T.CORRIDOR and not T.WALKABLE[t[x - dx, y - dy]] \
                            and t[x + dy, y + dx] == T.WALL and t[x - dy, y - dx] == T.WALL:
                        out.append((x, y))
                        break
        return out

    def wall_fixture(self, tile: int, sector: int | None = None, near=None) -> tuple[int, int] | None:
        spots = [s for s in self.corridor_wall_spots()
                 if all(abs(s[0] - f[0]) + abs(s[1] - f[1]) > 6 for f in self.d.features)]
        if sector is not None:
            spots = [s for s in spots if self.d.sector_of(s[0]) == sector] or spots
        if not spots:
            return None
        if near is not None:
            spot = min(spots, key=lambda s: abs(s[0] - near[0]) + abs(s[1] - near[1]))
        else:
            spot = self.rng.choice(spots)
        self.d.tiles[spot] = tile
        return spot

    # the escape shuttle, nose to the bay doors: A = airlock, . = docking pad
    SHUTTLE_SHAPE = ("▄█████▄",
                     "███████",
                     "A██████",
                     "███████",
                     "▀█▒▒▒█▀",
                     ".▀███▀.")

    def build_shuttle(self, room: Room) -> tuple[int, int] | None:
        """Park NARROW MERCY in the bay: as far aft as it fits, nose against the outer hull
        (which becomes the bay doors), ringed by a docking pad. Returns the airlock cell."""
        t, shape = self.d.tiles, self.SHUTTLE_SHAPE
        glyph = {"▄": T.SHUTTLE_TOP, "█": T.SHUTTLE_HULL, "▀": T.SHUTTLE_LOW, "▒": T.SHUTTLE_GLASS,
                 "A": T.SHUTTLE}
        inside = set(room.cells())
        floorish = (T.FLOOR, T.BLOOD, T.RESIN)
        h, w = len(shape), len(shape[0])
        ax, ay = next((x, y) for y, row in enumerate(shape) for x, ch in enumerate(row) if ch == "A")

        def fits(x0, y0):
            for y, row in enumerate(shape):
                for x, ch in enumerate(row):
                    c = (x0 + x, y0 + y)
                    if c not in inside or t[c] not in floorish:
                        return False
            if (x0 + ax - 1, y0 + ay) not in inside or t[x0 + ax - 1, y0 + ay] not in floorish:
                return False                     # room to stand at the airlock
            below = [t[x0 + x, y0 + h] for x in range(1, w - 1)]
            return all(b in (T.HULL, T.WINDOW) for b in below)

        old = t.copy()
        for x0, y0 in ((x0, y0) for x0 in range(room.x1, room.x0 - 1, -1)
                       for y0 in range(room.y1, room.y0 - 1, -1)):
            if not fits(x0, y0):
                continue
            for y, row in enumerate(shape):
                for x, ch in enumerate(row):
                    if ch in glyph:
                        t[x0 + x, y0 + y] = glyph[ch]
            if self.walk_ok(room):
                break
            t[:] = old                           # it boxed something in: try the next spot
        else:
            return None
        for x in range(x0 - 1, x0 + w + 1):          # docking pad around it
            for y in range(y0 - 1, y0 + h):
                if (x, y) in inside and t[x, y] in floorish:
                    t[x, y] = T.DOCK_PAD
        for x in range(x0, x0 + w):                  # space doors in the hull under the nose
            if t[x, y0 + h] in (T.HULL, T.WINDOW):
                t[x, y0 + h] = T.BAY_DOOR
        return (x0 + ax, y0 + ay)

    def room_fixture(self, room: Room, tile: int) -> tuple[int, int] | None:
        placed = self.scatter(room, tile, 1)
        return placed[0] if placed else None

    # ------------------------------------------------------------------ choosing rooms
    def pick_room(self, *, tag: str, kind: str, name: str, lock: str = "none", min_area: int = 16,
                  far_from=None, near=None, sector=None) -> Room:
        cands = [r for r in self.d.rooms if not r.tag and r.kind != "void" and self.is_leaf(r)
                 and r.area >= min_area and r.block == "filler"]
        if sector is not None:
            cands = [r for r in cands if r.sector == sector] or cands
        if not cands:   # very unlikely: fall back to any untagged single-door room
            cands = [r for r in self.d.rooms if not r.tag and r.kind != "void" and len(r.doors) == 1
                     and r.block == "filler"]
        if far_from is not None:
            cands.sort(key=lambda r: -abs(r.center[0] - far_from[0]))
            cands = cands[: max(1, len(cands) // 3)]
        if near is not None:
            cands.sort(key=lambda r: abs(r.center[0] - near[0]) + abs(r.center[1] - near[1]))
            cands = cands[:3]
        return self.assign(self.rng.choice(cands), tag=tag, kind=kind, name=name, lock=lock)

    def assign(self, room: Room, *, tag: str, kind: str, name: str, lock: str = "none") -> Room | None:
        """Give a room its role in the objective chain. A locked room must be a dead end (one
        door, nothing behind it), or None comes back and the deck is rolled again."""
        if room is None or room.kind == "void" or (lock != "none" and not self.is_leaf(room)):
            return None
        room.tag, room.kind, room.name, room.lock = tag, kind, name, lock
        if lock != "none":
            for pos in room.doors:
                door = self.d.doors[pos]
                door.lock, door.label = lock, name
        else:
            for pos in room.doors:
                self.d.doors[pos].label = name
        return room

    def name_rooms(self) -> None:
        kinds = KINDS[self.d.letter]
        count: dict[str, int] = {}
        for room in self.d.rooms:
            if room.tag or room.kind == "void":
                continue
            if room.block != "filler":
                for pos in room.doors:
                    self.d.doors[pos].label = room.name
                continue
            kind, name, _ = self.rng.choices(kinds, weights=[k[2] for k in kinds])[0]
            if kind == "lav" and room.area > 40:
                kind, name = "storage", "Storage"
            count[name] = count.get(name, 0) + 1
            room.kind, room.name = kind, f"{name} {self.d.letter}-{room.id:02d}"
            for pos in room.doors:
                if self.d.doors[pos].label in ("door", ""):
                    self.d.doors[pos].label = room.name

    # ------------------------------------------------------------------ loot & decor
    def place_item(self, room: Room, kind: str, qty: int = 1) -> bool:
        cells = [c for c in self.free_floor(room) if not self.d.item_at(*c) and not self.d.container_at(*c)]
        if not cells:
            return False
        self.d.items.append(Item.make(kind, *cells[0], qty))
        return True

    def place_body(self, room: Room, contents: list, note=None, name="body") -> Container | None:
        cells = [c for c in self.free_floor(room) if not self.d.item_at(*c) and not self.d.container_at(*c)]
        if not cells:
            return None
        x, y = cells[0]
        body = Container(x, y, "%", (170, 60, 60), name, contents=list(contents), note=note, body=True)
        self.d.containers.append(body)
        self.d.tiles[x, y] = T.BLOOD
        for dx, dy in DIRS8:
            if self.rng.random() < 0.35 and self.d.tiles[x + dx, y + dy] == T.FLOOR:
                self.d.tiles[x + dx, y + dy] = T.BLOOD
        return body

    def loot(self, n: int) -> None:
        table = LOOT[self.d.letter]
        rooms = [r for r in self.d.rooms if r.kind != "void" and r.tag not in ("start", "hidden")]
        for _ in range(n):
            kind = self.rng.choices([k for k, _ in table], weights=[w for _, w in table])[0]
            self.place_item(self.rng.choice(rooms), kind)

    def blood_trails(self, n: int) -> None:
        floor = np.argwhere(np.isin(self.d.tiles, (T.FLOOR, T.CORRIDOR)))
        for i in self.rng.sample(range(len(floor)), n):
            x, y = map(int, floor[i])
            for _ in range(self.rng.randint(3, 9)):
                if not (0 <= x < self.d.w and 0 <= y < self.d.h):    # wandered off the map edge
                    break
                if self.d.tiles[x, y] in (T.FLOOR, T.CORRIDOR):
                    self.d.tiles[x, y] = T.BLOOD
                dx, dy = self.rng.choice(DIRS8)
                x, y = x + dx, y + dy

    def resin(self, around: tuple[int, int], r: int) -> None:
        x0, y0 = around
        for x in range(x0 - r, x0 + r + 1):
            for y in range(y0 - r, y0 + r + 1):
                if self.d.in_bounds(x, y) and self.d.tiles[x, y] in (T.FLOOR, T.CORRIDOR) \
                        and (x - x0) ** 2 + (y - y0) ** 2 <= r * r and self.rng.random() < 0.55:
                    self.d.tiles[x, y] = T.RESIN

    def drones(self, n: int, avoid: tuple[int, int] | None) -> None:
        d, rng = self.d, self.rng
        corridor = [tuple(map(int, c)) for c in np.argwhere(d.tiles == T.CORRIDOR)]
        open_floor = corridor + [c for r in d.rooms if r.lock == "none" and r.kind != "void"
                                 and r.tag not in ("start", "hidden") for c in r.cells() if d.tiles[c] == T.FLOOR]
        for i in range(n):
            for _ in range(50):
                x, y = rng.choice(corridor)
                if avoid is None or abs(x - avoid[0]) + abs(y - avoid[1]) > 30:
                    break
            wps = [(x, y)] + rng.sample(open_floor, 4)
            d.actors.append(Drone(x, y, "Ö", (200, 200, 255), f"custodian CU-{rng.randint(100, 999)}",
                                  hp=60, max_hp=60, waypoints=wps, next_act=rng.randint(0, 20)))

    def terminal(self, room: Room, name: str, entries, locked=False, commands=None) -> tuple | None:
        spot = self.room_fixture(room, T.TERMINAL)
        if spot is None:
            return None
        self.d.terminals[spot] = Terminal(name, list(entries), locked=locked, commands=commands or [])
        return spot

    def check(self) -> bool:
        """Everything that isn't behind a lock is reachable from the main corridor."""
        cost = self.d.floor_cost(crouch_cost=3)
        for door in self.d.doors.values():
            cost[door.x, door.y] = 0 if door.lock != "none" else 1
        start = self.hubs[0]
        dist = tcod.path.maxarray((W, H), np.int32)
        dist[start] = 0
        tcod.path.dijkstra2d(dist, cost, 2, 3, out=dist)
        unreach = (dist == np.iinfo(np.int32).max) & (cost > 0)
        for room in self.d.rooms:
            if room.lock != "none" or room.tag == "hidden":
                for x, y in room.cells():
                    unreach[x, y] = False
        return not unreach.any()


def largest_component(mask: np.ndarray) -> np.ndarray:
    pts = {tuple(map(int, p)) for p in np.argwhere(mask)}
    best: set = set()
    while pts:
        seed = pts.pop()
        comp, q = {seed}, deque([seed])
        while q:
            x, y = q.popleft()
            for dx, dy in DIRS4:
                c = (x + dx, y + dy)
                if c in pts:
                    pts.remove(c)
                    comp.add(c)
                    q.append(c)
        if len(comp) > len(best):
            best = comp
    out = np.zeros_like(mask)
    for c in best:
        out[c] = True
    return out


def code4(rng: random.Random) -> str:
    return "".join(str(rng.randint(0, 9)) for _ in range(4))


DRONES = {"Survivor": (1, 1, 2), "Hardened": (2, 2, 3), "Nightmare": (3, 3, 4)}
TRACKER_ELSEWHERE = 0.4      # chance the motion tracker lies in an open room on Deck B, not on the orderly


def base_deck(letter: str, rng: random.Random) -> Gen | None:
    """Skeleton, side rooms, hidden rooms, doors. None if a landmark didn't survive (the caller
    rolls again)."""
    deck = Deck(letter, DECKS[letter], W, H)
    deck.seed = rng.getrandbits(31)
    g = Gen(deck, rng)
    g.hull()
    g.solids()
    g.skeleton()
    g.leaves_bsp()
    g.filler()
    g.hidden(g.bp["hidden"])
    g.doors()
    if len(g.landmarks) != len(g.bp["rooms"]) or any(r.kind == "void" for r in g.landmarks.values()):
        return None
    return g


def finish(g: Gen, n_drones: int, avoid=None, vents: int = 14) -> None:
    g.name_rooms()
    g.extra_doors()
    for room in g.d.rooms:
        if room.kind != "void":
            g.furnish(room)
    g.d.systems = [System(f"lights{i}", f"Lights: {SECTOR_NAMES[i]}", 1, True) for i in range(3)] + \
        [System("doorlocks", "Door Locks", 1, True, "Unpowered, lockdown doors release."),
         System("vents", "Vent Seals", 2, False, "Seals the ducts. Nothing crawls - you included.")]
    g.wall_fixture(T.VENDING)
    g.lights()
    g.vents(vents)
    g.blood_trails(10)
    g.loot(16)
    g.drones(n_drones, avoid)
    # windows: hull cells between a room and space
    t = g.d.tiles
    for x in range(1, W - 1):
        for y in range(1, H - 1):
            if t[x, y] == T.HULL and g.rng.random() < 0.18:
                inner = any(t[x + dx, y + dy] == T.FLOOR for dx, dy in DIRS4)
                outer = any(t[x + dx, y + dy] == T.VOID for dx, dy in DIRS4)
                if inner and outer:
                    t[x, y] = T.WINDOW


def name_cabins(g: Gen, crew: dict) -> None:
    """Each dorm cabin belongs to someone aboard (not the captain - they have their own
    quarters): "Reyes's Cabin", on the door too. Spares are just numbered."""
    roles = [r for r in crew if r != "captain"]
    g.rng.shuffle(roles)
    cabins = [r for r in g.cabins if r.kind != "void"]
    for i, room in enumerate(sorted(cabins, key=lambda r: (r.y0, r.x0))):
        name = f"{lore.surname(crew[roles[i]])}'s Cabin" if i < len(roles) else f"Spare Cabin {i + 1}"
        room.name = name
        room.owner = roles[i] if i < len(roles) else None       # type: ignore[attr-defined]
        for pos in room.doors:
            g.d.doors[pos].label = name


def stock_hidden(g: Gen, crew: dict, role: str) -> None:
    """Sealed compartments: someone hid here, or stashed something. Worth the crawl."""
    rng = g.rng
    for room in g.d.rooms:
        if room.tag != "hidden" or room.kind == "void":
            continue
        stash = rng.sample(["medkit", "battery", "emp", "fuel", "flare", "noisemaker"], 2)
        if rng.random() < 0.5:
            g.place_body(room, [(k, 1) for k in stash],
                         note=lore.hideout_note(rng, crew, role),
                         name="body of a stowaway" if room.kind == "cache" else "body of a researcher")
        else:
            for k in stash:
                g.place_item(room, k, 2 if k in ("flare", "battery") else 1)
            g.place_item(room, "medkit")


def drop_tracker(g: Gen, trng: random.Random) -> None:
    """Leave the motion tracker on the floor of a random open room on Deck B: no lock, no role in
    the objective chain, not a vent-only hideout, so it's always reachable once you're out of
    quarantine. Picked with trng, never the ship's generator."""
    d = g.d
    rooms = [r for r in d.rooms if r.kind != "void" and r.lock == "none" and not r.tag]
    for room in trng.sample(rooms, len(rooms)):
        cells = [c for c in room.cells() if d.tiles[c] in (T.FLOOR, T.BLOOD, T.RESIN)
                 and not d.item_at(*c) and not d.container_at(*c)]
        if cells:
            d.items.append(Item.make("tracker", *trng.choice(cells), 1))
            return
    # nowhere free (never seen): it stays with the orderly
    next(c for c in d.containers if any(k == "splicer" for k, _ in c.contents)).contents.append(("tracker", 1))


# ---------------------------------------------------------------------- the three decks

def plan_b(rng, crew, diff, codes, pads) -> tuple[Deck, dict]:
    """Research deck: where you wake up. Splicer + tracker, amber card, red card (security, in
    the old armory), the cold store (keypad, starboard vestibule) and the tripped breaker for
    the cargo lift down to C (port vestibule)."""
    # you wake either in a cryo pod in Cryogenics, or on a gurney in Quarantine Observation
    wake = rng.choice(["cryo", "gurney"])
    kind, room_name = ("cryo", "Cryogenics") if wake == "cryo" else ("observation", "Quarantine Observation")
    while True:
        g = base_deck("B", rng)
        if g is None:
            continue
        d, lm = g.d, g.landmarks
        start = g.pick_room(tag="start", kind=kind, name=room_name,
                            lock="lockdown", min_area=20, sector=1)
        manager = g.pick_room(tag="manager", kind="office", name="Lab Director's Office", min_area=16,
                              far_from=start.center)
        security = g.assign(lm["armory"], tag="security", kind="security", name="Security Office",
                            lock="amber")
        cold = g.assign(lm["vest2"], tag="cold", kind="storage", name="Cold Storage", lock="keypad")
        breaker = g.assign(lm["vest1"], tag="breaker", kind="server", name="Breaker Room", lock="lockdown")
        if all((security, cold, breaker)) and g.check():
            break
    for pos in cold.doors:
        d.doors[pos].code = codes["cold"]
    finish(g, DRONES[diff][1], avoid=start.center)
    d.budget = 4
    d.systems.append(System("lift", "Cargo Lift", 2, False, "Powers the cargo lift down to Engineering."))
    d.breaker_ok = False

    # the start room: a dead orderly with the splicer (+ the tracker, unless it was dropped elsewhere).
    # The tracker's roll and spot use their own generator, so a seed still builds the same ship.
    trng = random.Random(f"tracker|{d.seed}")
    dropped = trng.random() < TRACKER_ELSEWHERE
    g.place_body(start, [("splicer", 1)] + ([] if dropped else [("tracker", 1)]) + [("battery", 1)],
                 note=lore.body_note(rng, crew, "tech1",
                                     "Got the splicer working. Hold it to a lockdown panel and match "
                                     "the signal glyphs before the window closes. If it's close, "
                                     "DON'T hack - hide first."),
                 name=f"body of {crew['tech1']}")
    g.terminal(start, "CRYO TERMINAL" if wake == "cryo" else "OBSERVATION TERMINAL", [("Patient file", (
        lore.WAKE[wake][1].format(manager=lore.surname(crew["manager"]))))])
    # manager: amber card on her body + logs with the cold store code
    g.place_body(manager, [("amber_card", 1), ("medkit", 1)],
                 note=lore.body_note(rng, crew, "manager", "I should have burned it while it slept."),
                 name=f"body of Dr. {crew['manager']}")
    g.terminal(manager, "DIRECTOR'S TERMINAL", lore.manager_logs(rng, crew, codes["cold"], "Cold Storage"))
    # security: red card, lockdown release
    g.place_item(security, "red_card")
    g.place_item(security, "battery")
    g.terminal(security, "SECURITY TERMINAL", lore.security_logs(rng, crew), commands=[
        ("Release lockdown doors (Deck B)", "release", "B"),
        ("Download deck schematic", "schematic", "B")])
    g.place_item(cold, "emp", 2)
    g.place_item(cold, "baton")
    g.place_item(cold, "medkit")
    conduit = g.room_fixture(breaker, T.CONDUIT)
    d.features[conduit] = {"kind": "conduit"}
    g.terminal(breaker, "BREAKER ROOM TERMINAL", lore.locked_room_transcript(rng))
    # infrastructure
    s1 = g.wall_fixture(T.SAVE, near=start.center)
    s2 = g.wall_fixture(T.SAVE, sector=2)
    j = g.wall_fixture(T.JUNCTION, sector=1)
    for s in (s1, s2):
        if s:
            d.features[s] = {"kind": "save"}
    if j:
        d.features[j] = {"kind": "junction"}
    for room in d.rooms:
        if room.kind in ("lab", "office", "server") and not room.tag and rng.random() < 0.45:
            g.terminal(room, f"TERMINAL {room.name.upper()}", lore.ambient(rng, crew, room.name, rng.randint(1, 2)))
        if room.kind == "containment" and rng.random() < 0.6:
            g.resin(room.center, 3)
    who = {"scientist1": "a researcher", "scientist2": "a researcher", "security": "a security officer",
           "tech2": "a technician"}
    roles = rng.sample(list(who), len(who))          # one body each, so nobody dies twice
    for room, role in zip(rng.sample([r for r in d.rooms if r.kind != "void" and not r.tag], 4), roles):
        g.place_body(room, [(rng.choice(["noisemaker", "flare", "battery", "medkit"]), 1)],
                     note=pads.note(role, room.name), name=f"body of {who[role]}")
    stock_hidden(g, crew, "scientist2")
    if dropped:
        drop_tracker(g, trng)
    # stand up right beside the pod / gurney you woke in
    bed = T.CRYO if wake == "cryo" else T.GURNEY
    free = [c for c in g.free_floor(start) if not d.container_at(*c)]
    beside = [c for c in free if any(d.tiles[c[0] + dx, c[1] + dy] == bed for dx, dy in DIRS4)]
    start_cell = (beside or free)[0]
    return d, {"start": start_cell, "start_room": start.id, "wake": wake, "start_name": room_name}


def plan_a(rng, crew, diff, codes, pads) -> Deck:
    """Command deck: bridge in the nose, captain's quarters (red), armory (keypad), medlab,
    comms room."""
    while True:
        g = base_deck("A", rng)
        if g is None:
            continue
        d, lm = g.d, g.landmarks
        bridge = g.assign(lm["bridge"], tag="bridge", kind="bridge", name="Bridge")
        captain = g.pick_room(tag="captain", kind="captain", name="Captain's Quarters", lock="red",
                              min_area=16)
        armory = g.pick_room(tag="armory", kind="armory", name="Armory", lock="keypad", min_area=12)
        medbay = g.assign(lm["medlab"], tag="medbay", kind="medbay", name="Medlab")
        comms = g.assign(lm["comms"], tag="comms", kind="comms", name="Comms Room")
        if all((bridge, medbay, comms)) and g.check():
            break
    for pos in armory.doors:
        d.doors[pos].code = codes["armory"]
    fore = d.arrive["B"]
    finish(g, DRONES[diff][0])
    name_cabins(g, crew)
    g.terminal(captain, "CAPTAIN'S TERMINAL", lore.captain_logs(rng, crew, codes["override"]), locked=True)
    g.place_item(captain, "medkit")
    g.place_item(armory, "flamer")
    g.place_item(armory, "fuel", 2)
    g.place_item(armory, "flare", 2)
    g.place_item(medbay, "medkit", 2)
    g.terminal(comms, "COMMS TERMINAL", lore.comms_logs(rng, crew, codes["armory"]))
    g.terminal(bridge, "BRIDGE TERMINAL", lore.bridge_logs(rng, crew),
               commands=[("Download deck schematic", "schematic", "A"),
                         ("Release lockdown doors (Deck A)", "release", "A")])
    for f, sec in ((T.SAVE, 0), (T.SAVE, 1), (T.JUNCTION, 1)):
        spot = g.wall_fixture(f, sector=sec, near=fore if f == T.SAVE and sec == 1 else None)
        if spot:
            d.features[spot] = {"kind": "save" if f == T.SAVE else "junction"}
    for room in d.rooms:
        if room.kind in ("office", "comms") and not room.tag and rng.random() < 0.5:
            g.terminal(room, f"TERMINAL {room.name.upper()}", lore.ambient(rng, crew, room.name, rng.randint(1, 2)))
    who = {"cook": "a cook", "comms": "a comms officer", "medic": "a medic"}
    roles = rng.sample(list(who), len(who))
    for room, role in zip(rng.sample([r for r in d.rooms if r.kind != "void" and not r.tag], 3), roles):
        g.place_body(room, [(rng.choice(["noisemaker", "flare", "battery", "medkit"]), 1)],
                     note=pads.note(role, room.name), name=f"body of {who[role]}")
    # the officer who barricaded the armory, too late
    g.place_body(armory, [("battery", 1)], note=pads.note("officer", armory.name),
                 name=f"body of Officer {crew['officer']}")
    stock_hidden(g, crew, "cook")
    return d


def plan_c(rng, crew, diff, codes, pads) -> Deck:
    """Engineering: reactor core, reactor relay control (red), three interlocks (Gamma is in
    coolant tank A), the parts cage with the fuse (lockdown), the shuttle bay aft."""
    while True:
        g = base_deck("C", rng)
        if g is None:
            continue
        d, lm = g.d, g.landmarks
        bay = g.assign(lm["bay"], tag="bay", kind="bay", name="Shuttle Bay")
        core = g.assign(lm["reactor"], tag="core", kind="reactor", name="Reactor Core")
        control = g.assign(lm["relay"], tag="control", kind="server", name="Reactor Control", lock="red")
        i3 = g.assign(lm["coolant_a"], tag="il3", kind="interlock", name="Interlock Gamma", lock="amber")
        i1 = g.pick_room(tag="il1", kind="interlock", name="Interlock Alpha", min_area=10, sector=0)
        i2 = g.pick_room(tag="il2", kind="interlock", name="Interlock Beta", lock="keypad", min_area=10, sector=1)
        cage = g.pick_room(tag="cage", kind="storage", name="Parts Cage", lock="lockdown", min_area=10)
        eng = g.pick_room(tag="engineer", kind="office", name="Chief Engineer's Office", min_area=12)
        if all((bay, core, control, i3)) and g.check():
            break
    for pos in i2.doors:
        d.doors[pos].code = codes["interlock"]
    aft = d.arrive["B"]
    finish(g, DRONES[diff][2])
    d.systems.append(System("clamps", "Launch Clamps", 2, False, "Powers the shuttle's launch clamps."))
    rc = g.room_fixture(control, T.REACTOR_CONSOLE)
    d.features[rc] = {"kind": "reactor"}
    for i, room in enumerate((i1, i2, i3)):
        spot = g.room_fixture(room, T.INTERLOCK)
        d.features[spot] = {"kind": "interlock", "id": i, "open": False}
    # the shuttle: airlock on the aft-most wall of the bay, clamp panel beside it
    lock = next((c for c in bay.cells() if d.tiles[c] == T.SHUTTLE), None)
    if lock is None:     # no room to park the shuttle: just an airlock on the aft wall
        cells = sorted(bay.cells(), key=lambda c: (-c[0], abs(c[1] - (bay.y0 + bay.y1) // 2)))
        lock = next(c for c in cells if g.put(bay, c[0], c[1], T.SHUTTLE))
    d.features[lock] = {"kind": "shuttle"}
    clamp = g.room_fixture(bay, T.CLAMP_PANEL)
    d.features[clamp] = {"kind": "clamps", "fuse": False}
    g.scatter(bay, T.CRATE, 6, g.middle_cells(bay))
    g.place_item(cage, "fuse")
    g.place_item(cage, "fuel")
    g.terminal(eng, "ENGINEERING TERMINAL", lore.engineer_logs(rng, crew, codes["interlock"], "Interlock Beta"),
               commands=[("Download deck schematic", "schematic", "C"),
                         ("Release lockdown doors (Deck C)", "release", "C")])
    g.place_body(eng, [("fuel", 1), ("battery", 1)],
                 note=lore.body_note(rng, crew, "engineer", "Interlocks, code, run. In that order. "
                                     "Beta's keypad code is in my terminal."),
                 name=f"body of {crew['engineer']}")
    for f, sec in ((T.SAVE, 2), (T.SAVE, 0), (T.JUNCTION, 1)):
        spot = g.wall_fixture(f, sector=sec, near=aft if sec == 1 else None)
        if spot:
            d.features[spot] = {"kind": "save" if f == T.SAVE else "junction"}
    roles = rng.sample(["mech1", "mech2", "mech3"], 3)
    for room, role in zip(rng.sample([r for r in d.rooms if r.kind != "void" and not r.tag], 3), roles):
        g.place_body(room, [(rng.choice(["fuel", "flare", "battery", "medkit"]), 1)],
                     note=pads.note(role, room.name), name="body of an engineer")
    for room in rng.sample([r for r in d.rooms if r.kind != "void" and not r.tag], 2):
        g.resin(room.center, 4)
    # the science blister: someone's private observatory, reachable only through the ducts
    blister = lm.get("blister")
    if blister is not None:
        g.terminal(blister, "BLISTER TERMINAL", [("Observation log", (
            "Specimen behavior: it does not hunt the crew so much as herd them. It learned the "
            "duct network in under a day. I have sealed this blister's hatch and told no one. "
            "Retrieval of the organism comes first. The crew have been told nothing."))])
    stock_hidden(g, crew, "tech2")
    return d


def generate(seed: int, difficulty: str = "Hardened") -> tuple[Ship, dict]:
    rng = random.Random(seed)
    crew = lore.crew(rng)
    codes = {"cold": code4(rng), "armory": code4(rng), "interlock": code4(rng), "override": code4(rng)}
    pads = lore.Pads(rng, crew)
    b, info = plan_b(rng, crew, difficulty, codes, pads)
    a = plan_a(rng, crew, difficulty, codes, pads)
    c = plan_c(rng, crew, difficulty, codes, pads)
    ship = Ship({"A": a, "B": b, "C": c}, seed=seed)
    info.update(crew=crew, codes=codes)
    return ship, info
