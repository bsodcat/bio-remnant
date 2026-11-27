"""Procedural decks.

Each deck is built the same way, then dressed for its role:

1.  HULL      a long capsule with a tapered nose (fore = left, aft = right)
2.  SPINE     a 3-wide main corridor along the middle, 2-wide cross corridors every ~27 tiles,
              and sometimes a 1-wide service corridor through a block (loops matter in a
              stealth game - you need ways around the thing hunting you)
3.  BLOCKS    the spaces between corridors are cut into rooms with tcod.bsp
4.  DOORS     every room gets one door to a corridor, or to a neighbour if it has none; rooms
              with exactly one door and nothing behind them can be locked "special" rooms,
              so a lock can never cut off the rest of the deck
5.  DRESSING  furniture by room kind, lights, vents + ducts, terminals, consoles, loot, drones

The objective chain (what's locked, and where the key for it lies) is in `plan_*` below:
keys for a lock are always placed somewhere reachable without that lock.

tcod features used here:
    tcod.bsp.BSP.split_recursive  - room partitioning
    tcod.random.Random            - seeded RNG handed to the BSP
    tcod.path.path2d              - checking every placement keeps the deck connected
"""
from __future__ import annotations

import random
from collections import deque

import numpy as np
import tcod
import tcod.bsp
import tcod.path
import tcod.random

from . import lore
from . import tiles as T
from .entities import Container, Drone, Item
from .items import LOOT
from .world import Deck, Door, Light, Room, Ship, System, Terminal

W, H = 144, 64
NOSE = 16
DECKS = {"A": "Command & Habitation", "B": "Research & Containment", "C": "Engineering"}
SECTOR_NAMES = ("Fore", "Mid", "Aft")
DIRS4 = ((1, 0), (-1, 0), (0, 1), (0, -1))
DIRS8 = DIRS4 + ((1, 1), (1, -1), (-1, 1), (-1, -1))

# room kinds per deck: (kind, display name, weight)
KINDS = {
    "A": [("quarters", "Crew Quarters", 5), ("mess", "Mess Hall", 2), ("office", "Officer's Office", 2),
          ("storage", "Storage", 3), ("hydro", "Hydroponics", 2), ("comms", "Comms Annex", 1),
          ("lockers", "Locker Room", 2), ("rec", "Recreation", 1), ("lav", "Washroom", 2)],
    "B": [("lab", "Research Lab", 5), ("containment", "Containment Cell", 3), ("storage", "Sample Storage", 3),
          ("morgue", "Morgue", 1), ("office", "Research Office", 2), ("server", "Server Room", 2),
          ("lockers", "Decon Lockers", 2), ("hydro", "Bio Garden", 1)],
    "C": [("machine", "Machine Shop", 4), ("storage", "Parts Store", 4), ("pumps", "Coolant Pumps", 3),
          ("server", "Control Relay", 2), ("lockers", "Crew Lockers", 2), ("office", "Shift Office", 1),
          ("generator", "Aux Generator", 2)],
}


class Gen:
    """Generation state for one deck."""

    def __init__(self, deck: Deck, rng: random.Random):
        self.d, self.rng = deck, rng
        self.inside = np.zeros((W, H), bool)
        self.interior = np.zeros((W, H), bool)
        self.cy = H // 2
        self.full = (H - 8) // 2
        self.xs: list[int] = []
        self.parent: dict[int, int] = {}       # room -> room it was connected through (-1 = corridor)

    # ------------------------------------------------------------------ 1. hull
    def hull(self) -> None:
        cy, full = self.cy, self.full
        for x in range(2, W - 2):
            if x < 2 + NOSE:
                k = 0.33 + 0.67 * ((x - 2) / NOSE) ** 0.5
            elif x > W - 9:
                k = 0.86
            else:
                k = 1.0
            hh = int(round(full * k))
            self.inside[x, cy - hh: cy + hh + 1] = True
        inner = self.inside.copy()
        for dx, dy in DIRS8:                    # erode by one: the shell is the outer hull
            inner &= np.roll(np.roll(self.inside, dx, 0), dy, 1)
        self.interior = inner
        self.d.tiles[self.inside] = T.HULL
        self.d.tiles[inner] = T.WALL

    # ------------------------------------------------------------------ 2. corridors
    def corridors(self) -> None:
        rng, cy = self.rng, self.cy
        seg = (W - 16 - (NOSE + 2)) // 4
        self.xs = [NOSE + 2 + i * seg + (rng.randint(-2, 2) if 0 < i < 4 else 0) for i in range(5)]
        for xc in self.xs:
            for x in (xc, xc + 1):
                col = self.interior[x]
                self.d.tiles[x, col] = T.CORRIDOR
        x0, x1 = self.xs[0], self.xs[-1] + 1
        self.d.tiles[x0:x1 + 1, cy - 1:cy + 2] = T.CORRIDOR
        xs = self.xs
        self.d.sectors = [(SECTOR_NAMES[0], 0, xs[1] + 1), (SECTOR_NAMES[1], xs[1] + 2, xs[3] + 1),
                          (SECTOR_NAMES[2], xs[3] + 2, W - 1)]

    def blocks(self, whole: set[str]) -> list[tuple]:
        """(name, x0, y0, x1, y1) wall-inclusive rectangles between corridors; splits some by a
        service corridor."""
        cy, full, xs, rng = self.cy, self.full, self.xs, self.rng
        out = [("nose", 2, cy - full, xs[0] - 1, cy + full)]
        for i in range(len(xs) - 1):
            xa, xb = xs[i] + 2, xs[i + 1] - 1
            for side, (y0, y1) in (("top", (cy - full, cy - 2)), ("bot", (cy + 2, cy + full))):
                name = f"{side}{i}"
                if name not in whole and y1 - y0 >= 16 and rng.random() < 0.55:
                    yr = (y0 + y1) // 2 + rng.randint(-2, 2)
                    self.d.tiles[xa:xb + 1, yr] = np.where(self.interior[xa:xb + 1, yr], T.CORRIDOR,
                                                           self.d.tiles[xa:xb + 1, yr])
                    out.append((name + "a", xa, y0, xb, yr - 1))
                    out.append((name + "b", xa, yr + 1, xb, y1))
                else:
                    out.append((name, xa, y0, xb, y1))
        out.append(("aft", xs[-1] + 2, cy - full, W - 3, cy + full))
        return out

    # ------------------------------------------------------------------ 3. rooms
    def carve(self, x0, y0, x1, y1) -> np.ndarray | None:
        mask = np.zeros((W, H), bool)
        mask[x0:x1, y0:y1] = True
        mask &= self.interior & (self.d.tiles == T.WALL)
        if mask.sum() < 9:
            return None
        mask = largest_component(mask)
        xs, ys = np.nonzero(mask)
        if xs.max() - xs.min() < 2 or ys.max() - ys.min() < 2:
            return None
        return mask

    def add_room(self, mask: np.ndarray, block: str) -> Room:
        xs, ys = np.nonzero(mask)
        room = Room(len(self.d.rooms), int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()), xs, ys)
        room.sector = self.d.sector_of(int(xs.mean()))
        room.block = block                         # type: ignore[attr-defined]
        self.d.tiles[mask] = T.FLOOR
        self.d.room_id[mask] = room.id
        self.d.rooms.append(room)
        return room

    def rooms(self, whole: set[str]) -> None:
        seed = self.rng.getrandbits(31)
        for name, x0, y0, x1, y1 in self.blocks(whole):
            if any(name.startswith(w) for w in whole):
                mask = self.carve(x0 + 1, y0 + 1, x1, y1)
                if mask is not None:
                    self.add_room(mask, name)
                continue
            # tcod: binary space partitioning of the block into rooms
            bsp = tcod.bsp.BSP(x=x0, y=y0, width=x1 - x0, height=y1 - y0)
            bsp.split_recursive(depth=3, min_width=7, min_height=6, max_horizontal_ratio=1.7,
                                max_vertical_ratio=1.7, seed=tcod.random.Random(seed=seed))
            seed += 1
            for node in bsp.pre_order():
                if node.children:
                    continue
                mask = self.carve(node.x + 1, node.y + 1, node.x + node.width, node.y + node.height)
                if mask is not None:
                    self.add_room(mask, name)

    # ------------------------------------------------------------------ 4. doors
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
        to_corridor = lambda x, y: d.tiles[x, y] == T.CORRIDOR
        connected: set[int] = set()
        for room in d.rooms:
            spots = self.door_spots(room, to_corridor)
            if spots:
                self.make_door(*rng.choice(spots), room)
                connected.add(room.id)
                self.parent[room.id] = -1
        changed = True
        while changed:
            changed = False
            for room in d.rooms:
                if room.id in connected:
                    continue
                spots = self.door_spots(room, lambda x, y: int(d.room_id[x, y]) in connected)
                if spots:
                    x, y = rng.choice(spots)
                    self.make_door(x, y, room)
                    other = None
                    for dx, dy in DIRS4:
                        rid = int(d.room_id[x + dx, y + dy])
                        if rid in connected:
                            other = rid
                    if other is not None:
                        d.rooms[other].doors.append((x, y))
                    self.parent[room.id] = other if other is not None else -1
                    connected.add(room.id)
                    changed = True
        # rooms that couldn't be reached at all are filled back in
        for room in d.rooms:
            if room.id not in connected:
                for x, y in room.cells():
                    d.tiles[x, y] = T.WALL
                    d.room_id[x, y] = -1
                room.kind = "void"

    def is_leaf(self, room: Room) -> bool:
        return len(room.doors) == 1 and room.kind != "void" and \
            room.id not in self.parent.values()

    def extra_doors(self) -> None:
        """Loops: second doors on ordinary rooms (never on special/locked ones)."""
        d, rng = self.d, self.rng
        for room in d.rooms:
            if room.kind == "void" or room.tag:
                continue
            if room.area > 40 and rng.random() < 0.45:
                spots = [s for s in self.door_spots(room, lambda x, y: d.tiles[x, y] == T.CORRIDOR)
                         if all(abs(s[0] - a) + abs(s[1] - b) > 5 for a, b in room.doors)]
                if spots:
                    self.make_door(*rng.choice(spots), room)
            if rng.random() < 0.3:
                ok = lambda x, y: (int(d.room_id[x, y]) >= 0 and not d.rooms[int(d.room_id[x, y])].tag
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
        if not starts:
            return False
        seen, q = set(starts), deque(starts)
        while q:
            x, y = q.popleft()
            for dx, dy in DIRS4:
                c = (x + dx, y + dy)
                if c in cells and c not in seen:
                    seen.add(c)
                    q.append(c)
        # interactables must have a walkable neighbour that's reachable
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
            if self.d.tiles[x, y] == T.FLOOR and self.put(room, x, y, tile):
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
        if k == "quarters":
            self.scatter(room, T.BUNK, rng.randint(2, 2 + n))
            self.scatter(room, T.LOCKER, rng.randint(1, 3))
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
        elif k == "reactor":
            cx, cy = room.centre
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
            r = int(max(4, min(9, room.area ** 0.5 + 1)))
            spots = [room.centre]
            if room.area > 90:
                spots = [(room.x0 + (room.x1 - room.x0) // 4, room.centre[1]),
                         (room.x1 - (room.x1 - room.x0) // 4, room.centre[1])]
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
        cy = self.cy
        for x in range(self.xs[0] + 4, self.xs[-1], 16):     # battery-backed emergency lamps
            d.lights.append(Light(x, cy, 4, d.sector_of(x), strength=0.28, emergency=True))

    # ------------------------------------------------------------------ vents & ducts
    def vents(self, n: int) -> None:
        d, rng = self.d, self.rng
        spots = []
        open_rooms = [r for r in d.rooms if r.kind != "void" and r.lock == "none" and r.tag != "start"]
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

    def room_fixture(self, room: Room, tile: int) -> tuple[int, int] | None:
        placed = self.scatter(room, tile, 1)
        return placed[0] if placed else None

    def lift(self, xc: int, top: bool, dest: str, needs: str | None) -> tuple[int, int]:
        col = np.nonzero(self.d.tiles[xc] == T.CORRIDOR)[0]
        y = int(col.min()) if top else int(col.max())
        for x in (xc, xc + 1):
            self.d.tiles[x, y] = T.LIFT
            self.d.lifts[(x, y)] = {"to": dest, "needs": needs}
        return xc, y + (1 if top else -1)          # where you step out

    # ------------------------------------------------------------------ choosing rooms
    def pick_room(self, *, tag: str, kind: str, name: str, lock: str = "none", min_area: int = 16,
                  far_from=None, near=None, sector=None) -> Room:
        cands = [r for r in self.d.rooms if not r.tag and r.kind == "void" + "x"] or \
            [r for r in self.d.rooms if not r.tag and r.kind != "void" and self.is_leaf(r)
             and r.area >= min_area and getattr(r, "block", "") not in ("nose", "aft")]
        if sector is not None:
            cands = [r for r in cands if r.sector == sector] or cands
        if not cands:   # very unlikely: fall back to any untagged single-door room
            cands = [r for r in self.d.rooms if not r.tag and r.kind != "void" and len(r.doors) == 1]
        if far_from is not None:
            cands.sort(key=lambda r: -abs(r.centre[0] - far_from[0]))
            cands = cands[: max(1, len(cands) // 3)]
        if near is not None:
            cands.sort(key=lambda r: abs(r.centre[0] - near[0]) + abs(r.centre[1] - near[1]))
            cands = cands[:3]
        room = self.rng.choice(cands)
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
        rooms = [r for r in self.d.rooms if r.kind != "void" and r.tag not in ("start",)]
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
                                 and r.tag != "start" for c in r.cells() if d.tiles[c] == T.FLOOR]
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
        start = (self.xs[0], self.cy)
        dist = tcod.path.maxarray((W, H), np.int32)
        dist[start] = 0
        tcod.path.dijkstra2d(dist, cost, 2, 3, out=dist)
        unreach = (dist == np.iinfo(np.int32).max) & (cost > 0)
        for room in self.d.rooms:
            if room.lock != "none":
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


def base_deck(letter: str, rng: random.Random, whole: set[str]) -> Gen:
    deck = Deck(letter, DECKS[letter], W, H)
    deck.seed = rng.getrandbits(31)
    g = Gen(deck, rng)
    g.hull()
    g.corridors()
    g.rooms(whole)
    g.doors()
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


# ---------------------------------------------------------------------- the three decks

def plan_b(rng, crew, diff, codes) -> tuple[Deck, dict]:
    """Research deck: where you wake up. Splicer + tracker, amber card, red card (security),
    the cold store (keypad), and the tripped breaker for the cargo lift down to C."""
    while True:
        g = base_deck("B", rng, set())
        d = g.d
        start = g.pick_room(tag="start", kind="observation", name="Quarantine Observation",
                            lock="lockdown", min_area=20, sector=1)
        manager = g.pick_room(tag="manager", kind="office", name="Lab Director's Office", min_area=16,
                              far_from=start.centre)
        security = g.pick_room(tag="security", kind="security", name="Security Office", lock="amber",
                               min_area=20)
        cold = g.pick_room(tag="cold", kind="storage", name="Cold Storage", lock="keypad", min_area=14)
        breaker = g.pick_room(tag="breaker", kind="server", name="Breaker Room", lock="lockdown",
                              min_area=14, sector=2)
        if g.check():
            break
    for pos in cold.doors:
        d.doors[pos].code = codes["cold"]
    fore = g.lift(g.xs[1], True, "A", None)
    aft = g.lift(g.xs[-1], False, "C", "lift")
    d.arrive = {"A": fore, "C": aft}
    finish(g, DRONES[diff][1], avoid=start.centre)
    d.budget = 4
    d.systems.append(System("lift", "Cargo Lift", 2, False, "Powers the cargo lift down to Engineering."))
    d.breaker_ok = False

    # the start room: a dead orderly with the splicer + tracker
    g.place_body(start, [("splicer", 1), ("tracker", 1), ("battery", 1)],
                 note=lore.body_note(rng, crew, "tech1",
                                     "Got the splicer working. Hold it to a lockdown panel and match "
                                     "the signal glyphs before the window closes. If it's close, "
                                     "DON'T hack - hide first."),
                 name=f"body of {crew['tech1']}")
    g.terminal(start, "OBSERVATION TERMINAL", [("Patient file", (
        "Patient: systems technician, sedated for observation after suit breach on the "
        "Kessra surface run. Vitals normal. Sedation cycle: 72h. Do not wake without "
        "Dr. " + lore.surname(crew["manager"]) + "'s approval."))])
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
    # infrastructure
    s1 = g.wall_fixture(T.SAVE, near=start.centre)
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
            g.resin(room.centre, 3)
    for room in rng.sample([r for r in d.rooms if r.kind != "void" and not r.tag], 4):
        g.place_body(room, [(rng.choice(["noisemaker", "flare", "battery", "medkit"]), 1)],
                     note=lore.body_note(rng, crew, rng.choice(["scientist1", "scientist2", "tech2"]),
                                         lore.ambient(rng, crew, room.name, 1)[0][1]),
                     name="body of a researcher")
    start_cell = next(c for c in g.free_floor(start) if not d.container_at(*c))
    return d, {"start": start_cell, "start_room": start.id}


def plan_a(rng, crew, diff, codes) -> Deck:
    """Command deck: bridge in the nose, captain's quarters (red), armory (keypad), medbay."""
    while True:
        g = base_deck("A", rng, {"nose"})
        d = g.d
        bridge = next((r for r in d.rooms if getattr(r, "block", "") == "nose" and r.kind != "void"), None)
        if bridge is None:
            continue
        bridge.tag, bridge.kind, bridge.name = "bridge", "bridge", "Bridge"
        for pos in bridge.doors:
            d.doors[pos].label = "Bridge"
        captain = g.pick_room(tag="captain", kind="captain", name="Captain's Quarters", lock="red",
                              min_area=16)
        armory = g.pick_room(tag="armory", kind="armory", name="Armory", lock="keypad", min_area=12)
        medbay = g.pick_room(tag="medbay", kind="medbay", name="Medbay", min_area=24)
        comms = g.pick_room(tag="comms", kind="comms", name="Comms Room", min_area=14)
        if g.check():
            break
    for pos in armory.doors:
        d.doors[pos].code = codes["armory"]
    fore = g.lift(g.xs[1], True, "B", None)
    d.arrive = {"B": fore}
    finish(g, DRONES[diff][0])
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
    for f, sec in ((T.SAVE, 0), (T.SAVE, 2), (T.JUNCTION, 1)):
        spot = g.wall_fixture(f, sector=sec, near=fore if sec == 0 else None)
        if spot:
            d.features[spot] = {"kind": "save" if f == T.SAVE else "junction"}
    for room in d.rooms:
        if room.kind in ("office", "comms") and not room.tag and rng.random() < 0.5:
            g.terminal(room, f"TERMINAL {room.name.upper()}", lore.ambient(rng, crew, room.name, rng.randint(1, 2)))
    for room in rng.sample([r for r in d.rooms if r.kind != "void" and not r.tag], 3):
        g.place_body(room, [(rng.choice(["noisemaker", "flare", "battery", "medkit"]), 1)],
                     note=lore.body_note(rng, crew, rng.choice(["cook", "comms", "medic"]),
                                         lore.ambient(rng, crew, room.name, 1)[0][1]),
                     name="body of a crewman")
    return d


def plan_c(rng, crew, diff, codes) -> Deck:
    """Engineering: reactor core (big room), reactor control (red), three interlocks, the parts
    cage with the fuse (lockdown), the shuttle bay in the aft block."""
    while True:
        g = base_deck("C", rng, {"aft", "top1"})
        d = g.d
        bay = next((r for r in d.rooms if getattr(r, "block", "") == "aft" and r.kind != "void"), None)
        core = next((r for r in d.rooms if getattr(r, "block", "") == "top1" and r.kind != "void"), None)
        if bay is None or core is None:
            continue
        bay.tag, bay.kind, bay.name = "bay", "bay", "Shuttle Bay"
        core.tag, core.kind, core.name = "core", "reactor", "Reactor Core"
        for room in (bay, core):
            for pos in room.doors:
                d.doors[pos].label = room.name
        control = g.pick_room(tag="control", kind="server", name="Reactor Control", lock="red",
                              min_area=14, near=core.centre)
        i1 = g.pick_room(tag="il1", kind="interlock", name="Interlock Alpha", min_area=10, sector=0)
        i2 = g.pick_room(tag="il2", kind="interlock", name="Interlock Beta", lock="keypad", min_area=10, sector=1)
        i3 = g.pick_room(tag="il3", kind="interlock", name="Interlock Gamma", lock="amber", min_area=10, sector=2)
        cage = g.pick_room(tag="cage", kind="storage", name="Parts Cage", lock="lockdown", min_area=10)
        eng = g.pick_room(tag="engineer", kind="office", name="Chief Engineer's Office", min_area=12)
        if g.check():
            break
    for pos in i2.doors:
        d.doors[pos].code = codes["interlock"]
    aft = g.lift(g.xs[-1], False, "B", None)
    d.arrive = {"B": aft}
    finish(g, DRONES[diff][2])
    d.systems.append(System("clamps", "Launch Clamps", 2, False, "Powers the shuttle's launch clamps."))
    rc = g.room_fixture(control, T.REACTOR_CONSOLE)
    d.features[rc] = {"kind": "reactor"}
    for i, room in enumerate((i1, i2, i3)):
        spot = g.room_fixture(room, T.INTERLOCK)
        d.features[spot] = {"kind": "interlock", "id": i, "open": False}
    # the shuttle: airlock on the aft-most wall of the bay, clamp panel beside it
    cells = sorted(bay.cells(), key=lambda c: (-c[0], abs(c[1] - g.cy)))
    sx, sy = next(c for c in cells if g.put(bay, c[0], c[1], T.SHUTTLE))
    d.features[(sx, sy)] = {"kind": "shuttle"}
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
        spot = g.wall_fixture(f, sector=sec, near=aft if sec == 2 else None)
        if spot:
            d.features[spot] = {"kind": "save" if f == T.SAVE else "junction"}
    for room in rng.sample([r for r in d.rooms if r.kind != "void" and not r.tag], 3):
        g.place_body(room, [(rng.choice(["fuel", "flare", "battery", "medkit"]), 1)],
                     note=lore.body_note(rng, crew, "tech2", lore.ambient(rng, crew, room.name, 1)[0][1]),
                     name="body of an engineer")
    for room in rng.sample([r for r in d.rooms if r.kind != "void" and not r.tag], 2):
        g.resin(room.centre, 4)
    return d


def generate(seed: int, difficulty: str = "Hardened") -> tuple[Ship, dict]:
    rng = random.Random(seed)
    crew = lore.crew(rng)
    codes = {"cold": code4(rng), "armory": code4(rng), "interlock": code4(rng), "override": code4(rng)}
    b, info = plan_b(rng, crew, difficulty, codes)
    a = plan_a(rng, crew, difficulty, codes)
    c = plan_c(rng, crew, difficulty, codes)
    ship = Ship({"A": a, "B": b, "C": c}, seed=seed)
    info.update(crew=crew, codes=codes)
    return ship, info
