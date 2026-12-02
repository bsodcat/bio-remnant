"""Draw the 32 x 32 sample map texture packs, one .png per thing:

    station32          greys with alpha, for Options > Display > Texture colours = Game tint
    station32-colour   the same drawings painted in their own colours (texture_pack.RAMP), for
                       Own + lighting / Own, unlit

    python tools/texture_pack32.py [outdir=textures] [--preview=some/where.png]

Square tiles with twice the room of "derelict": plated bulkheads, tread plate, slatted
grating, sliding doors with hazard bands, louvred vents, and the crew, the Remnant and the
drones drawn at full size. The game draws a pack's map on its own grid of the image size,
so these stay square whatever the font is.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import texture_pack as base  # noqa: E402

S = 32


def T() -> base.Tile:
    return base.Tile(S, S)


def noise(seed: int, amt: float) -> np.ndarray:
    return base.noise(seed, amt, S, S)


def rivets(t, pts, v=1.0):
    for x, y in pts:
        t.dot(x, y, v).dot(x + 1, y, v * 0.8).dot(x, y + 1, v * 0.8).dot(x + 1, y + 1, 0.35)
    return t


def bevel(t, x0, y0, x1, y1, hi=1.0, lo=0.4):
    """Light top/left edge, dark bottom/right edge."""
    t.rect(x0, y0, x1, y0 + 1, hi).rect(x0, y0, x0 + 1, y1, hi * 0.95)
    return t.rect(x0, y1 - 1, x1, y1, lo).rect(x1 - 1, y0, x1, y1, lo * 1.1)


# ---------------------------------------------------------------------- structure

def bulkhead(seed=1) -> base.Tile:
    """Wall: four riveted plates, lit from the top left."""
    t = T().rect(0, 0, S, S, 0.74)
    t.v += noise(seed, 0.05)
    for x0, y0 in ((0, 0), (16, 0), (0, 16), (16, 16)):
        bevel(t, x0, y0, x0 + 16, y0 + 16, 0.98, 0.42)
        rivets(t, ((x0 + 3, y0 + 3), (x0 + 11, y0 + 3), (x0 + 3, y0 + 11), (x0 + 11, y0 + 11)), 0.95)
    if seed == 1:
        t.rect(18, 6, 30, 8, 0.55).rect(18, 9, 26, 10, 0.55)          # a stencilled panel number
    return t


def hull() -> base.Tile:
    """Outer hull: long overlapping strakes with rivet rows."""
    t = T().rect(0, 0, S, S, 0.6)
    t.v += noise(2, 0.05)
    for y in range(0, S, 8):
        t.rect(0, y, S, y + 1, 0.95).rect(0, y + 7, S, y + 8, 0.35)
        rivets(t, [(x, y + 3) for x in range((y // 8) % 2 * 4 + 2, S, 8)], 0.9)
    return t


def shuttle_hull() -> base.Tile:
    """Shuttle skin: smooth panels with a sheen."""
    t = T().rect(0, 0, S, S, 0.82)
    t.rect(0, 15, S, 16, 0.5).rect(15, 0, 16, S, 0.5)
    for i in range(10):
        t.line(4 + i, 2, 2, 4 + i, 0.97)
    return t


def floor_plate(blood=False) -> base.Tile:
    """Deck plating: diamond tread over the background, bolts in the corners."""
    t = T()
    for y in range(2, S, 6):
        for x in range(2 + (y // 6) % 2 * 4, S, 8):
            t.line(x, y + 2, x + 3, y, 0.9, 0.4)
    t.frame(0, 0, S, S, 0.6, 0.25)
    rivets(t, ((2, 2), (28, 2), (2, 28), (28, 28)), 0.8)
    if blood:
        t.ellipse(14, 17, 8, 6, 0.55, 0.9).ellipse(22, 10, 3, 2.5, 0.55, 0.9)
        t.ellipse(7, 25, 2, 1.5, 0.55, 0.9).ellipse(25, 23, 1.5, 1.5, 0.55, 0.9)
        t.ellipse(12, 15, 3, 2, 0.8, 0.95)                             # wet sheen
    return t


def corridor_grate() -> base.Tile:
    """Corridor: slatted grating on a cross-member, rails down both sides."""
    t = T()
    for y in range(1, S, 4):
        t.rect(5, y, S - 5, y + 2, 0.8, 0.6).rect(5, y, S - 5, y + 1, 0.95, 0.6)
    t.rect(14, 0, 18, S, 0.5, 0.45)
    for x0 in (0, S - 4):
        t.rect(x0, 0, x0 + 4, S, 0.7, 0.75).rect(x0 + 1, 0, x0 + 2, S, 0.95, 0.75)
        rivets(t, ((x0 + 1, 6), (x0 + 1, 22)), 1.0)
    return t


def door_closed() -> base.Tile:
    """Door: two sliding leaves meeting in the middle, hazard bands top and bottom."""
    t = T().rect(0, 0, S, S, 0.66)
    t.frame(0, 0, S, S, 1.0, 1.0, 3)
    t.rect(15, 3, 17, S - 3, 0.2)                                       # the split
    for y0 in (4, 24):
        for x in range(3, S - 3):
            if ((x + y0) // 3) % 2 == 0:
                t.rect(x, y0, x + 1, y0 + 4, 1.0)
    t.rect(10, 13, 14, 19, 0.95).rect(18, 13, 22, 19, 0.95)             # handles
    t.rect(11, 14, 13, 18, 0.4).rect(19, 14, 21, 18, 0.4)
    t.rect(26, 10, 28, 13, 1.0)                                          # status lamp
    return t


def door_open() -> base.Tile:
    """Open door: the leaves are pulled into the frame, a track across the floor."""
    t = T()
    t.rect(0, 0, 5, S, 0.85).rect(S - 5, 0, S, S, 0.85)
    t.rect(4, 0, 5, S, 0.4).rect(S - 5, 0, S - 4, S, 1.0)
    t.rect(5, 0, S - 5, 3, 0.55, 0.85).rect(5, S - 3, S - 5, S, 0.45, 0.7)
    t.rect(5, 15, S - 5, 17, 0.6, 0.35)                                  # floor track
    return t


def door_wrecked() -> base.Tile:
    """Wrecked door: buckled leaves torn half off the frame."""
    t = T()
    t.rect(0, 0, 4, S, 0.85).rect(S - 4, 0, S, S, 0.85)
    for d in range(3):
        t.line(4, 4 + d, 12, 14 + d, 1.0 - d * 0.2).line(12, 14 + d, 7, 28 + d, 0.9 - d * 0.2)
        t.line(S - 5, 6 + d, 20, 17 + d, 1.0 - d * 0.2).line(20, 17 + d, 25, 29, 0.85 - d * 0.2)
    for x, y in ((14, 20), (16, 23), (18, 19), (15, 26)):
        t.dot(x, y, 0.8)                                                 # debris
    return t


def vent_grate() -> base.Tile:
    """Vent: a framed louvred grate held by four screws."""
    t = T().frame(3, 3, S - 3, S - 3, 1.0, 1.0, 3)
    t.rect(6, 6, S - 6, S - 6, 0.12, 0.92)
    for y in range(8, S - 7, 3):
        t.rect(7, y, S - 7, y + 1, 0.85)
    for x, y in ((4, 4), (S - 5, 4), (4, S - 5), (S - 5, S - 5)):
        t.dot(x, y, 0.3)
    return t


def duct(seen: bool) -> base.Tile:
    """Duct, from inside: corrugated walls; brighter once you've crawled it."""
    t = T()
    k = 0.9 if seen else 0.6
    for y in range(0, S, 4):
        t.rect(0, y, S, y + 1, k, 0.6 if seen else 0.45)
        t.rect(0, y + 1, S, y + 2, k * 0.6, 0.3)
    t.rect(0, 0, 2, S, k, 0.75).rect(S - 2, 0, S, S, k, 0.75)
    return t


def resin() -> base.Tile:
    """Resin: glistening organic growth."""
    t = T()
    rng = np.random.default_rng(9)
    for _ in range(14):
        cx, cy = rng.uniform(2, S - 2, 2)
        r = rng.uniform(2, 6)
        t.ellipse(cx, cy, r, r * rng.uniform(0.6, 1.2), rng.uniform(0.45, 0.8), 0.85)
    for _ in range(8):
        cx, cy = rng.uniform(3, S - 3, 2)
        t.dot(int(cx), int(cy), 1.0)
    return t


def window() -> base.Tile:
    """Viewport: thick glass in a heavy frame, stars beyond, a glint."""
    t = T().rect(0, 0, S, S, 0.25, 0.55)
    for x, y in ((8, 9), (22, 6), (13, 22), (26, 24), (5, 27)):
        t.dot(x, y, 1.0, 0.9)
    t.line(6, 25, 22, 7, 0.9, 0.7).line(10, 27, 24, 12, 0.7, 0.5)
    return t.frame(0, 0, S, S, 0.9, 1.0, 2)


def machinery() -> base.Tile:
    """Heavy machinery: a housing with a big cog and cooling slots."""
    t = T().rect(0, 0, S, S, 0.52)
    t.v += noise(5, 0.04)
    bevel(t, 0, 0, S, S, 0.85, 0.3)
    t.ellipse(16, 13, 10, 10, 0.92).ellipse(16, 13, 6, 6, 0.35).ellipse(16, 13, 2.5, 2.5, 0.95)
    for i in range(10):
        a = i / 10 * math.tau
        x, y = 16 + math.cos(a) * 11, 13 + math.sin(a) * 11
        t.rect(int(x) - 1, int(y) - 1, int(x) + 1, int(y) + 1, 0.92)
    for y in range(26, 31, 2):
        t.rect(4, y, S - 4, y + 1, 0.2)
    return t


def pipes() -> base.Tile:
    """Pipework: crossing pipes with flanges and a valve wheel."""
    t = T()
    t.rect(11, 0, 21, S, 0.75).rect(12, 0, 14, S, 1.0).rect(19, 0, 21, S, 0.4)
    t.rect(0, 11, S, 21, 0.7).rect(0, 12, S, 14, 0.95).rect(0, 19, S, 21, 0.35)
    for y in (3, 27):
        t.rect(9, y, 23, y + 3, 1.0).rect(9, y + 2, 23, y + 3, 0.5)
    for x in (3, 27):
        t.rect(x, 9, x + 3, 23, 1.0).rect(x + 2, 9, x + 3, 23, 0.5)
    t.ellipse(16, 16, 6, 6, 0.95, ring=0.3).line(11, 16, 21, 16, 0.95).line(16, 11, 16, 21, 0.95)
    return t


def tankage() -> base.Tile:
    """Tankage: a banded storage tank seen from above."""
    t = T().rect(0, 0, S, S, 0.4)
    t.ellipse(16, 16, 15, 15, 0.7).ellipse(16, 16, 15, 15, 0.95, ring=0.08)
    t.ellipse(16, 16, 10, 10, 0.85, ring=0.12).ellipse(16, 16, 4, 4, 0.55).ellipse(16, 16, 2, 2, 1.0)
    t.ellipse(11, 10, 3, 2, 1.0)                                         # highlight
    return t


def bay_door() -> base.Tile:
    """Bay doors: a heavy shutter with hazard stripes."""
    t = T().rect(0, 0, S, S, 0.38)
    yy, xx = np.mgrid[0:S, 0:S]
    t.v[((xx + yy) // 6) % 2 == 0] = 1.0
    t.rect(0, 0, S, 3, 0.8).rect(0, S - 3, S, S, 0.8).rect(0, 15, S, 17, 0.25)
    return t


def dock_pad() -> base.Tile:
    """Docking pad: a landing ring and deck markings."""
    t = T().rect(0, 0, S, S, 0.45, 0.35)
    t.frame(1, 1, S - 1, S - 1, 1.0, 0.85)
    t.ellipse(16, 16, 11, 11, 1.0, 0.85, ring=0.15)
    t.rect(15, 8, 17, 24, 0.95, 0.8).rect(8, 15, 24, 17, 0.95, 0.8)
    return t


# ---------------------------------------------------------------------- furniture & devices

def bunk() -> base.Tile:
    """Bunk: a mattress with a pillow and a rumpled blanket."""
    t = T().rect(3, 2, S - 3, S - 2, 0.5).frame(3, 2, S - 3, S - 2, 0.9, 1.0, 2)
    t.rect(6, 5, S - 6, 11, 1.0).rect(6, 10, S - 6, 11, 0.7)
    t.rect(5, 13, S - 5, S - 4, 0.75)
    for y in (16, 21, 26):
        t.line(5, y, S - 6, y + 2, 0.5)
    return t


def table(desk: bool) -> base.Tile:
    """Table / desk from above: a top with an edge; the desk has a terminal, papers and a chair."""
    t = T().rect(2, 4, S - 2, 22, 0.72)
    bevel(t, 2, 4, S - 2, 22, 1.0, 0.4)
    if desk:
        t.rect(5, 7, 14, 14, 0.25).rect(6, 8, 13, 13, 0.6)              # a screen
        t.rect(17, 8, 24, 16, 0.95).rect(19, 11, 26, 18, 0.85)           # papers
        t.ellipse(16, 27, 5, 4, 0.55).rect(11, 23, 21, 24, 0.8)          # chair
    else:
        t.rect(3, 22, 6, 30, 0.6).rect(S - 6, 22, S - 3, 30, 0.6)
        t.ellipse(10, 12, 2.5, 2, 0.95).ellipse(22, 14, 2, 2, 0.95)      # cups
    return t


def gurney() -> base.Tile:
    """Gurney: a padded bed on a frame, wheels at the corners."""
    t = T().rect(2, 8, S - 2, 22, 0.85).frame(2, 8, S - 2, 22, 1.0)
    t.rect(4, 10, 10, 20, 0.95)                                          # pillow end
    for x in (14, 20, 26):
        t.rect(x, 9, x + 1, 21, 0.6)
    t.rect(1, 14, 2, 17, 0.7).rect(S - 2, 14, S - 1, 17, 0.7)
    for x in (4, S - 6):
        t.ellipse(x + 1, 25, 2, 2, 0.8).ellipse(x + 1, 25, 0.8, 0.8, 0.3)
    return t


def crate() -> base.Tile:
    """Cargo crate: braced boards with a stencil band."""
    t = T().rect(2, 2, S - 2, S - 2, 0.58).frame(2, 2, S - 2, S - 2, 1.0, 1.0, 2)
    for y in range(6, S - 4, 5):
        t.rect(4, y, S - 4, y + 1, 0.45)
    t.line(4, 4, S - 5, S - 5, 0.9).line(S - 5, 4, 4, S - 5, 0.9)
    t.rect(4, 14, S - 4, 18, 0.95).rect(8, 15, 24, 17, 0.35)
    return t


def plant() -> base.Tile:
    """Hydroponic tray: leaves sprouting from a planter."""
    t = T().rect(3, 3, S - 3, S - 3, 0.35, 0.8).frame(3, 3, S - 3, S - 3, 0.85)
    rng = np.random.default_rng(4)
    for cx, cy in ((9, 9), (16, 7), (23, 10), (8, 17), (16, 16), (24, 18), (10, 24), (20, 25)):
        a = rng.uniform(0, math.pi)
        t.ellipse(cx, cy, 3.2, 2.2, 0.85)
        t.line(cx - int(2 * math.cos(a)), cy - int(2 * math.sin(a)), cx + int(2 * math.cos(a)),
               cy + int(2 * math.sin(a)), 1.0)
    return t


def cryo_pod() -> base.Tile:
    """Cryo pod: a frosted capsule with a window and a status strip."""
    t = T().ellipse(16, 16, 11, 15, 0.78).ellipse(16, 16, 11, 15, 1.0, ring=0.1)
    t.ellipse(16, 13, 7, 9, 0.3)
    for x, y in ((12, 9), (18, 11), (14, 17), (20, 15), (11, 14)):
        t.dot(x, y, 0.9)                                                 # frost
    t.line(11, 8, 14, 5, 1.0)
    t.rect(11, 25, 21, 27, 1.0)
    return t


def specimen_tank() -> base.Tile:
    """Specimen tank: a lit cylinder with something curled inside."""
    t = T().rect(6, 2, 26, 30, 0.42).frame(6, 2, 26, 30, 1.0)
    t.rect(6, 2, 26, 6, 0.9).rect(6, 26, 26, 30, 0.9)
    t.ellipse(16, 16, 6, 8, 0.92).ellipse(14, 14, 2.5, 3, 0.35).line(18, 20, 21, 23, 0.9)
    for y in (9, 15, 21):
        t.dot(9, y, 1.0)                                                 # bubbles
    return t


def reactor_core() -> base.Tile:
    """Reactor core: glowing rings around a white-hot centre."""
    t = T().ellipse(16, 16, 15, 15, 0.45)
    t.ellipse(16, 16, 12, 12, 1.0, ring=0.15).ellipse(16, 16, 7, 7, 0.85, ring=0.25)
    t.ellipse(16, 16, 3.5, 3.5, 1.0)
    for i in range(4):
        a = i / 4 * math.tau + math.pi / 4
        t.line(16 + int(math.cos(a) * 8), 16 + int(math.sin(a) * 8),
               16 + int(math.cos(a) * 14), 16 + int(math.sin(a) * 14), 0.7)
    return t


def valve(kind: str) -> base.Tile:
    """Coolant interlock / reactor control: a pressure wheel on a panel."""
    t = T().rect(3, 3, S - 3, S - 3, 0.42).frame(3, 3, S - 3, S - 3, 0.9, 1.0, 2)
    t.ellipse(16, 15, 9, 9, 1.0, ring=0.2)
    if kind == "interlock":
        t.line(7, 15, 25, 15, 1.0).line(16, 6, 16, 24, 1.0)
    else:
        t.ellipse(16, 15, 3, 3, 1.0).rect(10, 26, 22, 28, 1.0)
        t.line(16, 15, 22, 9, 1.0)                                       # a needle
    return t


def lift() -> base.Tile:
    """Lift: a platform with a hazard border and up/down chevrons."""
    t = T().rect(0, 0, S, S, 0.42, 0.85)
    for i in range(0, S, 4):
        t.rect(i, 0, i + 2, 2, 1.0).rect(i + 2, S - 2, i + 4, S, 1.0)
        t.rect(0, i + 2, 2, i + 4, 1.0).rect(S - 2, i, S, i + 2, 1.0)
    for d in range(2):
        t.line(9, 13 - d, 16, 6 - d, 1.0).line(16, 6 - d, 23, 13 - d, 1.0)
        t.line(9, 19 + d, 16, 26 + d, 1.0).line(16, 26 + d, 23, 19 + d, 1.0)
    return t


def comm_station() -> base.Tile:
    """Emergency comm station (save): a radio with a speaker grille and a beacon."""
    t = T().rect(4, 12, S - 4, S - 2, 0.58).frame(4, 12, S - 4, S - 2, 1.0)
    for y in range(16, 27, 2):
        t.rect(7, y, 16, y + 1, 0.25)
    t.rect(19, 16, 25, 19, 1.0).rect(19, 22, 21, 24, 0.9).rect(23, 22, 25, 24, 0.9)
    t.ellipse(16, 6, 4, 4.5, 1.0).ellipse(16, 6, 2, 2, 0.6).rect(15, 10, 17, 12, 0.9)
    return t


def junction() -> base.Tile:
    """Power junction: a breaker panel with switches."""
    t = T().rect(4, 2, S - 4, S - 2, 0.48).frame(4, 2, S - 4, S - 2, 1.0)
    for i, y in enumerate((5, 11, 17, 23)):
        for x in (7, 17):
            t.rect(x, y, x + 8, y + 4, 0.92).rect(x + (5 if (i + x) % 2 else 1), y + 1, x + (7 if (i + x) % 2 else 3), y + 3, 0.2)
    return t


def terminal() -> base.Tile:
    """Terminal: a CRT with lines of text, on a stand."""
    t = T().rect(3, 3, S - 3, 22, 0.55).frame(3, 3, S - 3, 22, 0.9)
    t.rect(6, 6, S - 6, 19, 0.12)
    for y, w in ((8, 14), (11, 9), (14, 12), (17, 5)):
        t.rect(8, y, 8 + w, y + 1, 1.0)
    t.rect(13, 22, 19, 25, 0.6).rect(5, 25, S - 5, 29, 0.8).rect(5, 28, S - 5, 29, 0.45)
    return t


def control_console() -> base.Tile:
    """Control console: a sloped desk with a screen and rows of buttons."""
    t = T().rect(1, 6, S - 1, 26, 0.58).frame(1, 6, S - 1, 26, 0.9)
    t.rect(4, 8, S - 4, 15, 0.12).rect(6, 10, 20, 11, 1.0).rect(6, 12, 14, 13, 0.8)
    for y in (18, 22):
        for x in range(4, S - 4, 4):
            t.rect(x, y, x + 2, y + 2, 1.0 if (x // 4 + y) % 3 else 0.5)
    t.rect(4, 26, 7, 31, 0.5).rect(S - 7, 26, S - 4, 31, 0.5)
    return t


def locker() -> base.Tile:
    """Locker: a tall double cabinet with vent slits and handles."""
    t = T().rect(3, 1, S - 3, S - 1, 0.68).frame(3, 1, S - 3, S - 1, 1.0)
    t.rect(15, 2, 17, S - 2, 0.3)
    for x0 in (5, 18):
        for y in range(4, 12, 2):
            t.rect(x0 + 1, y, x0 + 8, y + 1, 0.2)
        t.rect(x0 + (8 if x0 == 5 else 0), 15, x0 + (9 if x0 == 5 else 1), 21, 1.0)
    t.rect(3, S - 4, S - 3, S - 1, 0.4)
    return t


def vending() -> base.Tile:
    """Vending machine: a lit front of product rows, a keypad and a slot."""
    t = T().rect(2, 1, S - 2, S - 1, 0.58).frame(2, 1, S - 2, S - 1, 0.95)
    t.rect(5, 4, 21, 23, 0.95)
    for y in range(8, 23, 5):
        t.rect(5, y, 21, y + 1, 0.3)
        for x in range(7, 20, 4):
            t.rect(x, y - 3, x + 2, y, 0.6)
    for y in range(5, 15, 3):
        t.rect(24, y, 26, y + 2, 1.0).rect(27, y, 29, y + 2, 1.0)
    t.rect(6, 25, S - 6, 28, 0.15)
    return t


def clamp_panel() -> base.Tile:
    """Launch clamp panel: a lever box with a warning light."""
    t = T().rect(4, 6, S - 4, S - 2, 0.52).frame(4, 6, S - 4, S - 2, 0.95)
    for d in range(2):
        t.line(10 + d, 26, 21 + d, 12, 1.0)
    t.ellipse(22, 11, 3, 3, 1.0).rect(8, 25, 24, 28, 0.85)
    t.ellipse(16, 3, 3, 2.5, 1.0)
    return t


def airlock() -> base.Tile:
    """Shuttle airlock: a round hatch with a locking wheel."""
    t = T().ellipse(16, 16, 15, 15, 0.82).ellipse(16, 16, 12, 12, 0.35)
    t.ellipse(16, 16, 8, 8, 1.0, ring=0.25)
    t.line(6, 16, 26, 16, 1.0).line(16, 6, 16, 26, 1.0).line(9, 9, 23, 23, 0.8).line(23, 9, 9, 23, 0.8)
    for i in range(8):
        a = i / 8 * math.tau
        t.dot(16 + int(math.cos(a) * 13.5), 16 + int(math.sin(a) * 13.5), 0.4)
    return t


def conduit() -> base.Tile:
    """Breaker conduit: a box with three heavy cables and a lightning bolt."""
    t = T()
    for x in (7, 14, 21):
        t.rect(x, 0, x + 4, 10, 0.8).rect(x, 0, x + 1, 10, 1.0)
    t.rect(3, 10, S - 3, S - 2, 0.58).frame(3, 10, S - 3, S - 2, 1.0, 1.0, 2)
    for d in range(2):
        t.line(19 + d, 13, 12 + d, 21, 1.0).line(12, 21 + d, 20, 21 + d, 1.0).line(20 + d, 21, 13 + d, 28, 1.0)
    return t


def medstation() -> base.Tile:
    """Med station: a wall cabinet with a big cross."""
    t = T().rect(3, 3, S - 3, S - 3, 0.58).frame(3, 3, S - 3, S - 3, 1.0, 1.0, 2)
    t.rect(13, 7, 19, 23, 1.0).rect(8, 12, 24, 18, 1.0)
    t.rect(7, 25, S - 7, 27, 0.3)
    return t


# ---------------------------------------------------------------------- who and what

def player() -> base.Tile:
    """You: a crew member in an environment suit, helmet lamp on."""
    t = T()
    t.ellipse(16, 7, 5.5, 5.5, 0.85).rect(12, 5, 21, 9, 0.22).rect(13, 6, 15, 7, 0.9)   # helmet + visor
    t.rect(10, 12, 22, 23, 0.72).rect(10, 12, 22, 13, 1.0)                               # torso
    t.rect(13, 15, 19, 18, 1.0).rect(14, 16, 18, 17, 0.5)                                # chest light
    t.rect(6, 13, 10, 22, 0.66).rect(22, 13, 26, 22, 0.66)                               # arms
    t.rect(6, 22, 10, 24, 0.9).rect(22, 22, 26, 24, 0.9)                                 # gloves
    t.rect(11, 23, 15, 30, 0.66).rect(17, 23, 21, 30, 0.66)                              # legs
    t.rect(10, 30, 15, 32, 0.9).rect(17, 30, 22, 32, 0.9)                                # boots
    t.rect(22, 9, 25, 12, 0.6)                                                            # air tank
    return t


def remnant() -> base.Tile:
    """The Remnant: long-skulled, hunched, all spines, limbs and tail."""
    t = T()
    t.ellipse(21, 6, 8, 4, 0.85).ellipse(27, 7, 2, 2, 0.7)                  # elongated head
    t.dot(24, 6, 1.0).dot(25, 6, 1.0)
    t.line(26, 9, 29, 11, 0.9).line(25, 10, 28, 12, 0.9)                     # jaws
    t.ellipse(14, 16, 7, 8, 0.72)                                            # ribcage
    for y in (12, 15, 18, 21):
        t.line(8, y, 20, y + 1, 1.0)
    for x in (9, 12, 15):
        t.line(x, 10, x - 2, 3, 0.95).line(x + 1, 10, x - 1, 3, 0.7)          # dorsal spines
    t.line(8, 15, 2, 24, 0.85).line(2, 24, 4, 30, 0.85)                      # arms
    t.line(20, 17, 27, 23, 0.85).line(27, 23, 29, 30, 0.85)
    t.line(11, 23, 8, 31, 0.85).line(17, 23, 20, 31, 0.85)                   # legs
    t.line(14, 24, 22, 28, 0.6).line(22, 28, 30, 25, 0.6).line(30, 25, 31, 20, 0.5)   # tail
    return t


def drone(dead: bool = False) -> base.Tile:
    """Custodian drone: a squat robot with sensor eyes on treads; or its wreck."""
    t = T()
    if dead:
        t.rect(4, 18, 20, 28, 0.55).frame(4, 18, 20, 28, 0.85).rect(8, 21, 16, 24, 0.2)
        t.ellipse(24, 26, 3, 3, 0.6).line(20, 18, 28, 12, 0.7).line(21, 19, 29, 14, 0.5)
        t.dot(25, 20, 0.9).dot(14, 15, 0.7).dot(9, 30, 0.6)
        return t
    t.rect(6, 9, 26, 24, 0.7).frame(6, 9, 26, 24, 0.95)
    t.line(11, 9, 9, 3, 0.85).line(21, 9, 23, 3, 0.85)                       # antennae
    t.ellipse(11.5, 14, 3, 3, 1.0).ellipse(20.5, 14, 3, 3, 1.0)
    t.ellipse(11.5, 14, 1.2, 1.2, 0.2).ellipse(20.5, 14, 1.2, 1.2, 0.2)
    t.rect(10, 19, 22, 21, 0.25)                                              # speaker
    for x in (12, 15, 18):
        t.rect(x, 19, x + 2, 21, 0.8)
    t.rect(4, 24, 28, 30, 0.55)
    for x in range(5, 28, 4):
        t.rect(x, 25, x + 2, 29, 0.85)                                       # treads
    return t


def body() -> base.Tile:
    """A body: a slumped figure in a dark pool."""
    t = T().ellipse(16, 22, 15, 8, 0.3, 0.85)
    t.ellipse(7, 15, 4.5, 4.5, 0.8).rect(10, 13, 24, 21, 0.72)
    t.line(14, 21, 9, 28, 0.7).line(15, 21, 10, 28, 0.7)
    t.line(22, 21, 28, 27, 0.7).line(23, 21, 29, 27, 0.7)
    t.line(12, 13, 18, 7, 0.65).line(13, 13, 19, 7, 0.65)
    return t


def fire(alt: bool) -> base.Tile:
    """Flames, two frames."""
    t = T()
    tongues = ((7, 18), (16, 28), (24, 20), (12, 12)) if not alt else ((6, 15), (15, 24), (23, 26), (19, 11))
    for cx, h in tongues:
        for y in range(S - h, S):
            w = (y - (S - h)) / h * 5.5
            t.rect(int(cx - w), y, int(cx + w) + 1, y + 1, 0.55 + 0.45 * (y > S - h * 0.55))
    return t


# items: smaller, centred, so the floor shows round them

def noisemaker() -> base.Tile:
    t = T().ellipse(12, 21, 6, 5, 0.9).ellipse(12, 20, 3, 2, 0.4).rect(16, 8, 18, 20, 0.9)
    return t.ellipse(22, 11, 5, 6, 1.0, ring=0.22).ellipse(23, 11, 8, 9, 0.7, ring=0.12)


def fuel() -> base.Tile:
    t = T().rect(9, 9, 23, 29, 0.75).frame(9, 9, 23, 29, 1.0).rect(12, 5, 20, 9, 0.9)
    return t.rect(11, 15, 21, 21, 0.3).line(12, 16, 20, 20, 0.9)


def flare() -> base.Tile:
    t = T().rect(14, 12, 18, 29, 0.7).rect(14, 12, 15, 29, 1.0)
    return t.ellipse(16, 9, 5, 5, 0.6, 0.6).ellipse(16, 9, 3, 3.5, 1.0)


def keycard() -> base.Tile:
    t = T().rect(6, 10, 26, 24, 0.85).frame(6, 10, 26, 24, 1.0)
    return t.rect(6, 13, 26, 16, 0.25).rect(9, 18, 15, 21, 1.0).rect(17, 19, 23, 20, 0.6)


def emp() -> base.Tile:
    t = T().ellipse(16, 21, 10, 6, 0.75).ellipse(16, 20, 5, 3, 1.0)
    return t.line(9, 17, 5, 7, 0.9).line(23, 17, 27, 7, 0.9).line(16, 15, 16, 5, 0.9).dot(16, 4, 1.0)


def flamer() -> base.Tile:
    t = T().rect(4, 13, 24, 19, 0.75).rect(4, 13, 24, 14, 1.0).rect(24, 14, 30, 18, 0.9)
    return t.ellipse(10, 23, 4, 5, 0.65).rect(14, 19, 17, 25, 0.6).dot(30, 16, 1.0)


def medkit() -> base.Tile:
    t = T().rect(5, 11, 27, 28, 0.85).frame(5, 11, 27, 28, 1.0).rect(12, 7, 20, 11, 0.6)
    return t.rect(14, 14, 18, 26, 0.2).rect(10, 18, 22, 22, 0.2)


def power_cell() -> base.Tile:
    t = T().rect(10, 9, 22, 30, 0.72).frame(10, 9, 22, 30, 1.0).rect(13, 5, 19, 9, 0.9)
    for y in (13, 18, 23):
        t.rect(13, y, 19, y + 3, 1.0)
    return t


def tracker() -> base.Tile:
    t = T().rect(7, 5, 25, 29, 0.6).frame(7, 5, 25, 29, 1.0)
    t.rect(9, 7, 23, 20, 0.12).ellipse(16, 20, 6, 6, 0.85, ring=0.15)
    t.dot(18, 12, 1.0).dot(13, 15, 1.0).rect(11, 23, 21, 26, 0.85)
    return t


ART = {
    # structure
    "wall": bulkhead, "hull": hull, "shuttle_hull": shuttle_hull,
    "floor": floor_plate, "blood": lambda: floor_plate(True), "corridor": corridor_grate,
    "door_closed": door_closed, "door_open": door_open, "door_broken": door_wrecked,
    "vent": vent_grate, "duct": lambda: duct(False), "duct_seen": lambda: duct(True),
    "resin": resin, "window": window, "shuttle_glass": window,
    "machinery": machinery, "pipes": pipes, "tankage": tankage, "bay_door": bay_door,
    "dock_pad": dock_pad,
    # furniture & devices
    "bunk": bunk, "table": lambda: table(False), "desk": lambda: table(True), "gurney": gurney,
    "crate": crate, "plant": plant, "cryo": cryo_pod, "tank": specimen_tank, "reactor": reactor_core,
    "interlock": lambda: valve("interlock"), "reactor_console": lambda: valve("control"),
    "lift": lift, "save": comm_station, "junction": junction, "terminal": terminal,
    "console": control_console, "locker": locker, "vending": vending, "clamp_panel": clamp_panel,
    "shuttle": airlock, "conduit": conduit, "medstation": medstation,
    # who and what
    "player": player, "remnant": remnant, "drone": drone, "drone_dead": lambda: drone(True), "body": body,
    "fire": lambda: fire(False), "fire2": lambda: fire(True),
    "noisemaker": noisemaker, "fuel": fuel, "flare": flare, "amber_card": keycard, "red_card": keycard,
    "emp": emp, "flamer": flamer, "medkit": medkit, "battery": power_cell, "tracker": tracker,
}


def build() -> dict[str, np.ndarray]:
    names = {n for n, _ in base.textures.THINGS}
    bad = set(ART) - names
    assert not bad, f"not things the game knows: {bad}"
    return {name: make().rgba() for name, make in ART.items()}


def contact_sheet(art: dict[str, np.ndarray], out: Path, painted: bool) -> None:
    """Every image on a dark ground, 3x size (painted ones as they are, greys as greys)."""
    cols = 10
    rows = math.ceil(len(art) / cols)
    img = np.zeros((rows * S, cols * S, 3), np.uint8)
    for n, rgba in enumerate(art.values()):
        t = rgba.astype(np.float32) / 255
        rgb = t[..., :3] * 255 * t[..., 3:4] + np.array((18, 20, 24)) * (1 - t[..., 3:4])
        gx, gy = n % cols, n // cols
        img[gy * S:(gy + 1) * S, gx * S:(gx + 1) * S] = rgb.astype(np.uint8)
    Image.fromarray(img).resize((cols * S * 3, rows * S * 3), Image.NEAREST).save(out)


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    where = Path(args[0]) if args else base.ROOT / "textures"
    grey = build()
    painted = {name: base.paint(name, rgba) for name, rgba in grey.items()}
    for pack, images in (("station32", grey), ("station32-colour", painted)):
        out = where / pack
        out.mkdir(parents=True, exist_ok=True)
        for name, rgba in images.items():
            Image.fromarray(rgba, "RGBA").save(out / f"{name}.png")
        print(f"wrote {len(images)} images to {out}")
    for a in sys.argv[1:]:
        if a.startswith("--preview="):            # not in textures/, or it'd be read as art
            p = Path(a.split("=", 1)[1])
            contact_sheet(painted, p, True)
            contact_sheet(grey, p.with_name(p.stem + "-grey" + p.suffix), False)
            print("wrote", p, "and", p.with_name(p.stem + "-grey" + p.suffix))


if __name__ == "__main__":
    main()
