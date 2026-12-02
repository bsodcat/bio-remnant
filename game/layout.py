"""Deck blueprints: the fixed skeleton of each deck, traced from the user's reference deck plans
of a CM-88B-class towing vehicle (Documents\\nostromo). Coordinates are map tiles; the plans were
scaled by ~0.128 tile/px (about one 2 m square per tile, the plans' own grid), with image y 125
at map row 0.

Every deck shares the hull (a stepped three-prong nose, a docking stub up top, a tall aft
section) and the big solid structures (tankage, the landing claw chamber, the hyperdrive
machinery space). Then each deck has its own octagonal junction hubs, corridors (with 45-degree
runs), and named landmark rooms. shipgen.py builds this, then fills the leftover space with
procedurally shaped side rooms and a few vent-only hidden compartments.

A deck may also have `dorms`: a 1-wide hall (x0, x1, y) named as an area, lined with cabins on
the given rows, each cabin a random width in `widths` with one bulkhead between neighbours.

Shapes (all bounds inclusive):
    ("rect",    x0, y0, x1, y1)
    ("chamfer", x0, y0, x1, y1, c)         corners cut by c
    ("nose",    x0, y0, x1, y1, cl, cr)    left corners cut by cl, right corners by cr
    ("oct",     cx, cy, r)                 octagon, 2r+1 across
    ("circle",  cx, cy, r)
"""
from __future__ import annotations

import random

import numpy as np

W, H = 144, 64

# the outline, clockwise from the docking stub; clipped to the map with a 1-tile margin
HULL = [(1, 14), (14, 14), (22, 6), (77, 6), (77, 1), (142, 1), (142, 62), (99, 62), (99, 61),
        (22, 61), (12, 51), (6, 49), (6, 43), (13, 40), (13, 37), (8, 37), (4, 31), (8, 27),
        (13, 26), (13, 22), (14, 19), (1, 19)]

SECTORS = [("Fore", 0, 45), ("Mid", 46, 100), ("Aft", 101, W - 1)]

# shared structures: (tile kind, x0, y0, x1, y1)
TANK_TOP = ("tank", 70, 9, 98, 15)
CLAW = ("machinery", 82, 24, 98, 40)
TANK_BOT = ("tank", 70, 49, 99, 55)
HYPERDRIVE = ("machinery", 127, 9, 141, 55)

ELEVATOR = [(64, 38), (64, 39)]          # A <-> B, beside the junction-2 shaft
ELEVATOR_OUT = (63, 38)
GROUND_LIFT = [(90, 41), (91, 41)]       # B <-> C, under the claw chamber
GROUND_LIFT_OUT = (90, 42)

# Each room: key -> (display name, kind, shape, extra) where extra may hold
#   doors: how many corridor doors it wants (default 1)
#   hidden: True for vent-only compartments
BLUEPRINTS = {
    "A": dict(
        solids=[TANK_TOP, ("tank", 70, 17, 98, 22), CLAW, ("tank", 70, 42, 99, 47), TANK_BOT,
                ("tank", 105, 9, 121, 55), HYPERDRIVE],
        hubs=[("Junction A-2", 62, 31, 3), ("Junction A-1", 38, 51, 3)],
        corridors=[
            [(27, 31), (62, 31)],                                  # bridge - galley - A-2
            [(24, 24), (29, 19)],                                  # bridge - comms (diagonal)
            [(38, 16), (41, 16)],                                  # comms - cryo
            [(47, 29), (47, 22)],                                  # main - cryo
            [(39, 29), (39, 51)],                                  # main - A-1
            [(24, 38), (31, 46), (38, 51)],                        # bridge - A-1 (diagonal)
            [(38, 51), (50, 51), (56, 47), (62, 41), (62, 31)],    # ring round the medlab
            [(62, 31), (62, 8), (80, 8), (80, 5)],                 # A-2 - up to the crew dorms
        ],
        # the dorm wing in the docking stub above the tankage: a narrow hall with a row of
        # small cabins either side (see Gen.dorms)
        dorms=dict(name="Crew Dorms", hall=(82, 140, 5), rows=((2, 3), (7, 8)), widths=(5, 7)),
        rooms={
            "bridge": ("Bridge", "bridge", ("nose", 8, 23, 27, 39, 6, 3), dict(doors=3)),
            "comms": ("Comms Room", "comms", ("rect", 29, 12, 36, 19), {}),
            "cryo": ("Hypersleep Vault", "cryo", ("oct", 46, 17, 4), dict(doors=2)),
            "galley": ("Galley", "mess", ("chamfer", 29, 23, 44, 28, 2), {}),
            "medlab": ("Medlab", "medbay", ("circle", 50, 40, 6), {}),
            "living": ("Living Area", "rec", ("chamfer", 66, 24, 80, 38, 2), {}),
        },
        lifts=[(ELEVATOR, "B", None, ELEVATOR_OUT)],
        hidden=2,
    ),
    "B": dict(
        solids=[TANK_TOP, CLAW, TANK_BOT, HYPERDRIVE,
                ("hull", 102, 3, 113, 8), ("hull", 102, 56, 113, 61)],     # docked shuttles
        hubs=[("EVA Suit Station", 39, 16, 4), ("Junction B-2", 62, 32, 4),
              ("Junction B-1", 39, 49, 4), ("Junction B-3", 107, 32, 4)],
        corridors=[
            [(8, 16), (62, 16)],                                   # docking tube - EVA
            [(62, 16), (62, 45), (58, 49), (39, 49)],              # down past the elevator
            [(45, 32), (62, 32)],                                  # air scrubbers - B-2
            [(39, 36), (39, 45)],                                  # scrubbers - B-1
            [(62, 32), (78, 32)],
            [(78, 20), (107, 20), (107, 43), (78, 43), (78, 20)],  # the claw ring
            [(107, 20), (113, 14), (118, 11)],                     # starboard arm
            [(107, 43), (113, 49), (118, 52)],                     # port arm
        ],
        rooms={
            "airlock1": ("Docking Airlock", "airlock", ("rect", 2, 15, 7, 18), {}),
            "armory": ("Armory", "armory", ("chamfer", 46, 19, 57, 24, 1), {}),
            "scrubbers": ("Air Scrubbers", "scrubbers", ("oct", 39, 31, 4), {}),
            "workshop1": ("Workshop B-1", "machine", ("oct", 32, 41, 3), {}),
            "workshop2": ("Workshop B-2", "machine", ("oct", 46, 41, 3), {}),
            "storage1": ("Storage B-1", "storage", ("rect", 27, 47, 33, 53), {}),
            "storage2": ("Storage B-2", "storage", ("oct", 69, 26, 4), {}),
            "airlock2": ("Airlock B-2", "airlock", ("rect", 84, 46, 97, 47), {}),
            "vest2": ("Starboard Vestibule", "airlock", ("oct", 120, 6, 4), {}),
            "vest1": ("Port Vestibule", "airlock", ("oct", 120, 57, 4), {}),
        },
        lifts=[(ELEVATOR, "A", None, ELEVATOR_OUT), (GROUND_LIFT, "C", "lift", GROUND_LIFT_OUT)],
        hidden=2,
    ),
    "C": dict(
        solids=[TANK_TOP, CLAW, TANK_BOT, HYPERDRIVE],
        hubs=[("Junction C-2", 62, 32, 4), ("Junction C-1", 39, 49, 4), ("Junction C-3", 111, 32, 4)],
        corridors=[
            [(57, 15), (62, 15), (62, 45), (58, 49), (39, 49)],
            [(45, 32), (62, 32)],
            [(39, 36), (39, 45)],
            [(62, 20), (111, 20)],                                 # top of the claw ring
            [(62, 43), (111, 43)],                                 # bottom of the claw ring
            [(111, 12), (111, 49)],                                # engineering spine
        ],
        rooms={
            "vparts": ("Vehicle Parts Storage", "storage", ("oct", 31, 20, 4), {}),
            "cargo2": ("Cargo Bay 2", "cargo", ("chamfer", 37, 10, 55, 24, 2), dict(doors=2)),
            "scrubbers": ("Air Scrubbers", "scrubbers", ("oct", 39, 31, 4), {}),
            "workshop1": ("Workshop C-1", "machine", ("oct", 32, 41, 3), {}),
            "workshop2": ("Workshop C-2", "machine", ("oct", 46, 41, 3), {}),
            "storage1": ("Storage C-1", "storage", ("rect", 27, 47, 33, 53), {}),
            "cargo1": ("Cargo Bay 1", "cargo", ("rect", 67, 23, 79, 40), dict(doors=2)),
            "relay": ("Reactor Relay Control", "server", ("oct", 111, 7, 4), {}),
            "coolant_a": ("Coolant Tank A", "pumps", ("oct", 117, 22, 3), {}),
            "reactor": ("Reactor Core", "reactor", ("oct", 119, 32, 5), {}),
            "coolant_b": ("Coolant Tank B", "pumps", ("oct", 117, 42, 3), {}),
            "bay": ("Shuttle Bay", "bay", ("chamfer", 101, 51, 125, 61, 3), {}),
            "blister": ("Science Blister", "blister", ("oct", 122, 5, 3), dict(hidden=True)),
        },
        lifts=[(GROUND_LIFT, "B", None, GROUND_LIFT_OUT)],
        hidden=1,
    ),
}


# ---------------------------------------------------------------------- shape rasterising

def _grid(w: int = W, h: int = H):
    return np.mgrid[0:w, 0:h]


def polygon(pts, w: int = W, h: int = H) -> np.ndarray:
    """Even-odd fill of a polygon, sampled at cell centres."""
    gx, gy = _grid(w, h)
    px, py = gx + 0.5, gy + 0.5
    out = np.zeros((w, h), bool)
    n = len(pts)
    for i in range(n):
        (x0, y0), (x1, y1) = pts[i], pts[(i + 1) % n]
        x0, y0, x1, y1 = x0 + 0.5, y0 + 0.5, x1 + 0.5, y1 + 0.5
        if y0 == y1:
            continue
        cross = ((y0 > py) != (y1 > py)) & (px < (x1 - x0) * (py - y0) / (y1 - y0) + x0)
        out ^= cross
    # the edges themselves count as inside (the even-odd rule drops some of them)
    for i in range(n):
        (x0, y0), (x1, y1) = pts[i], pts[(i + 1) % n]
        steps = max(abs(x1 - x0), abs(y1 - y0), 1)
        for t in range(steps + 1):
            x = round(x0 + (x1 - x0) * t / steps)
            y = round(y0 + (y1 - y0) * t / steps)
            if 0 <= x < w and 0 <= y < h:
                out[x, y] = True
    return out


def local_shape(kind: str, w: int, h: int, *, c: int = 0, cl: int = 0, cr: int = 0) -> np.ndarray:
    """A w x h boolean mask of a basic shape."""
    x, y = np.mgrid[0:w, 0:h]
    if kind == "rect":
        return np.ones((w, h), bool)
    if kind == "chamfer":
        cl = cr = c
    if kind in ("chamfer", "nose"):
        dy = np.minimum(y, h - 1 - y)
        left = x + dy >= cl
        right = (w - 1 - x) + dy >= cr
        return left & right
    if kind == "oct":
        c = c or max(1, min(w, h) // 3)
        dx, dy = np.minimum(x, w - 1 - x), np.minimum(y, h - 1 - y)
        return dx + dy >= c
    if kind == "ellipse":
        rx, ry = (w - 1) / 2, (h - 1) / 2
        return ((x - rx) / (rx + 0.5)) ** 2 + ((y - ry) / (ry + 0.5)) ** 2 <= 1.0
    raise ValueError(kind)


def stamp(local: np.ndarray, x0: int, y0: int, w: int = W, h: int = H) -> np.ndarray:
    out = np.zeros((w, h), bool)
    lw, lh = local.shape
    ax0, ay0 = max(0, x0), max(0, y0)
    ax1, ay1 = min(w, x0 + lw), min(h, y0 + lh)
    if ax0 < ax1 and ay0 < ay1:
        out[ax0:ax1, ay0:ay1] = local[ax0 - x0:ax1 - x0, ay0 - y0:ay1 - y0]
    return out


def shape_mask(spec) -> np.ndarray:
    kind = spec[0]
    if kind in ("oct", "circle"):
        _, cx, cy, r = spec
        local = local_shape("oct" if kind == "oct" else "ellipse", 2 * r + 1, 2 * r + 1,
                            c=r - r // 3 if kind == "oct" else 0)
        return stamp(local, cx - r, cy - r)
    x0, y0, x1, y1 = spec[1:5]
    w, h = x1 - x0 + 1, y1 - y0 + 1
    if kind == "rect":
        return stamp(local_shape("rect", w, h), x0, y0)
    if kind == "chamfer":
        return stamp(local_shape("chamfer", w, h, c=spec[5]), x0, y0)
    if kind == "nose":
        return stamp(local_shape("nose", w, h, cl=spec[5], cr=spec[6]), x0, y0)
    raise ValueError(kind)


def thick_line(pts, width: int = 3) -> np.ndarray:
    """A polyline stamped with a width x width square at every step (45-degree runs come out
    as stepped diagonals, like the plans)."""
    out = np.zeros((W, H), bool)
    lo, hi = -(width // 2), width - width // 2
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        steps = max(abs(x1 - x0), abs(y1 - y0), 1)
        for t in range(steps + 1):
            x = round(x0 + (x1 - x0) * t / steps)
            y = round(y0 + (y1 - y0) * t / steps)
            out[max(0, x + lo):x + hi, max(0, y + lo):y + hi] = True
    return out


# ---------------------------------------------------------------------- procedural side rooms

ROOM_SHAPES = [("rect", 2), ("chamfer", 4), ("oct", 3), ("ellipse", 2), ("L", 3), ("T", 2),
               ("U", 2), ("cross", 2), ("hex", 2), ("pillars", 2), ("diamond", 1)]


def random_shape(rng: random.Random, w: int, h: int) -> tuple[str, np.ndarray]:
    """A uniquely shaped room mask, at most w x h, always one 4-connected piece."""
    kind = rng.choices([k for k, _ in ROOM_SHAPES], weights=[wt for _, wt in ROOM_SHAPES])[0]
    x, y = np.mgrid[0:w, 0:h]
    if kind == "rect":
        m = np.ones((w, h), bool)
    elif kind == "chamfer":
        m = local_shape("chamfer", w, h, c=rng.randint(1, max(1, min(w, h) // 3)))
    elif kind == "oct":
        m = local_shape("oct", w, h)
    elif kind == "ellipse":
        m = local_shape("ellipse", w, h)
    elif kind == "L":
        m = np.ones((w, h), bool)
        cw, ch = rng.randint(w // 3, w // 2 + 1), rng.randint(h // 3, h // 2 + 1)
        sx, sy = rng.choice((0, w - cw)), rng.choice((0, h - ch))
        m[sx:sx + cw, sy:sy + ch] = False
    elif kind == "T":
        m = np.ones((w, h), bool)
        bar = max(2, h // 3)
        stem = max(3, w // 3)
        s0 = (w - stem) // 2
        top = rng.random() < 0.5
        rows = slice(bar, h) if top else slice(0, h - bar)
        m[:s0, rows] = False
        m[s0 + stem:, rows] = False
    elif kind == "U":
        m = np.ones((w, h), bool)
        nw, nh = max(1, w // 3), max(1, h // 2)
        n0 = (w - nw) // 2
        if rng.random() < 0.5:
            m[n0:n0 + nw, :nh] = False
        else:
            m[n0:n0 + nw, h - nh:] = False
    elif kind == "cross":
        aw, ah = max(3, w // 2), max(3, h // 2)
        ax, ay = (w - aw) // 2, (h - ah) // 2
        m = np.zeros((w, h), bool)
        m[ax:ax + aw, :] = True
        m[:, ay:ay + ah] = True
    elif kind == "hex":           # pointed at both ends, like a pod
        cy = (h - 1) / 2
        k = max(1, min(w // 3, h // 2))
        dx = np.minimum(x, w - 1 - x)
        m = np.abs(y - cy) <= dx * (cy / k) + 0.5
    elif kind == "pillars":
        m = np.ones((w, h), bool)
        if w >= 7 and h >= 7:
            m[2:w - 2:3, 2:h - 2:3] = False
        else:
            kind = "rect"
    else:                         # diamond
        cx, cy = (w - 1) / 2, (h - 1) / 2
        m = np.abs(x - cx) / (cx + 0.5) + np.abs(y - cy) / (cy + 0.5) <= 1.05
    return kind, m
