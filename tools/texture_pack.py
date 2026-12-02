"""Draw the sample map texture packs, one .png per thing: "derelict" (greys, for Texture
colours = Game tint) and "derelict-colour" (the same drawings painted in their own colours,
for Own + lighting / Own, unlit) - textures/derelict/ and textures/derelict-colour/.

    python tools/texture_pack.py [outdir=textures] [--preview=some/where.png]
    python tools/texture_pack.py --list          every file name a pack can use

Every image is 16 x 32 pixels (2x the default 8x16 cell) in greys with alpha. The game tints
tiles by its own colours and lighting (tcod multiplies tile RGB by the cell's foreground), so
a bulkhead stays steel-blue, the terminal amber, the Remnant sickly green; the art only adds
shape: panel seams, rivets, grates, pipes. Things left out fall back to the font. (It's made
for Options > Display > Texture colours = Game tint; a pack painted in its own colours is meant
for "Own + lighting" or "Own, unlit".)

--preview also writes a contact sheet: every image tinted with its in-game colours.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from game import textures  # noqa: E402

TW, TH = 16, 32


class Tile:
    """A canvas (16x32 unless told otherwise): v = brightness 0..1, a = coverage 0..1."""

    def __init__(self, w: int = TW, h: int = TH):
        self.w, self.h = w, h
        self.v = np.zeros((h, w), np.float32)
        self.a = np.zeros((h, w), np.float32)

    def rect(self, x0, y0, x1, y1, v=1.0, a=1.0):
        """Fill [x0, x1) x [y0, y1)."""
        self.v[y0:y1, x0:x1] = v
        self.a[y0:y1, x0:x1] = a
        return self

    def frame(self, x0, y0, x1, y1, v=1.0, a=1.0, t=1):
        self.rect(x0, y0, x1, y0 + t, v, a).rect(x0, y1 - t, x1, y1, v, a)
        return self.rect(x0, y0, x0 + t, y1, v, a).rect(x1 - t, y0, x1, y1, v, a)

    def dot(self, x, y, v=1.0, a=1.0):
        if 0 <= x < self.w and 0 <= y < self.h:
            self.v[y, x], self.a[y, x] = v, a
        return self

    def line(self, x0, y0, x1, y1, v=1.0, a=1.0):
        n = max(abs(x1 - x0), abs(y1 - y0), 1)
        for i in range(n + 1):
            self.dot(round(x0 + (x1 - x0) * i / n), round(y0 + (y1 - y0) * i / n), v, a)
        return self

    def ellipse(self, cx, cy, rx, ry, v=1.0, a=1.0, ring=None):
        yy, xx = np.mgrid[0:self.h, 0:self.w]
        d = ((xx + 0.5 - cx) / rx) ** 2 + ((yy + 0.5 - cy) / ry) ** 2
        m = d <= 1 if ring is None else (d <= 1) & (d >= (1 - ring) ** 2)
        self.v[m], self.a[m] = v, a
        return self

    def rgba(self) -> np.ndarray:
        out = np.zeros((self.h, self.w, 4), np.uint8)
        out[..., :3] = (np.clip(self.v, 0, 1) * 255).astype(np.uint8)[..., None]
        out[..., 3] = (np.clip(self.a, 0, 1) * 255).astype(np.uint8)
        return out


def noise(seed: int, amt: float, w: int = TW, h: int = TH) -> np.ndarray:
    return np.random.default_rng(seed).uniform(-amt, amt, (h, w)).astype(np.float32)


# ---------------------------------------------------------------------- structure

def bulkhead(seed=1) -> Tile:
    """█ walls and hull: a riveted plate with a seam, lit from above."""
    t = Tile().rect(0, 0, TW, TH, 0.78)
    t.v += noise(seed, 0.05)
    t.rect(0, 0, TW, 1, 1.0).rect(0, TH - 1, TW, TH, 0.45)          # top lip / bottom shadow
    t.rect(0, 0, 1, TH, 0.95).rect(TW - 1, 0, TW, TH, 0.55)
    t.rect(1, 15, TW - 1, 16, 0.42).rect(1, 16, TW - 1, 17, 0.95)   # seam
    for x, y in ((3, 3), (12, 3), (3, 12), (12, 12), (3, 20), (12, 20), (3, 28), (12, 28)):
        t.dot(x, y, 1.0).dot(x + 1, y + 1, 0.4)
    return t


def floor_plate() -> Tile:
    """· deck plating: faint diamond tread, mostly the tile's background showing through."""
    t = Tile()
    for y in range(1, TH, 4):
        for x in range(1 + (y // 4) % 2 * 4, TW, 8):
            t.line(x, y + 1, x + 2, y - 1, 0.9, 0.35)
    t.frame(0, 0, TW, TH, 0.6, 0.22)
    return t


def corridor_grate() -> Tile:
    """∙ corridor grating: slotted walkway with side rails."""
    t = Tile()
    for y in range(2, TH, 4):
        t.rect(3, y, TW - 3, y + 2, 0.85, 0.55)
    t.rect(0, 0, 2, TH, 0.7, 0.6).rect(TW - 2, 0, TW, TH, 0.7, 0.6)
    return t


def door_closed() -> Tile:
    """+ door: two sliding leaves meeting in the middle, hazard chevrons on the edge."""
    t = Tile().rect(0, 0, TW, TH, 0.7)
    t.frame(0, 0, TW, TH, 1.0, 1.0, 2)
    t.rect(7, 2, 9, TH - 2, 0.25)                                  # the split
    for y in range(4, TH - 4, 6):
        t.line(2, y + 3, 5, y, 1.0).line(10, y, 13, y + 3, 1.0)
    t.rect(5, 14, 7, 18, 1.0).rect(9, 14, 11, 18, 1.0)             # handles
    return t


def door_open() -> Tile:
    """' open door: the leaves are pulled into the frame."""
    t = Tile()
    t.rect(0, 0, 3, TH, 0.9).rect(TW - 3, 0, TW, TH, 0.9)
    t.rect(3, 0, TW - 3, 2, 0.6, 0.8)
    t.rect(3, TH - 2, TW - 3, TH, 0.5, 0.6)
    return t


def door_wrecked() -> Tile:
    """; wrecked door: buckled leaves hanging off the frame."""
    t = Tile()
    t.rect(0, 0, 2, TH, 0.9).rect(TW - 2, 0, TW, TH, 0.9)
    t.line(2, 3, 7, 12, 1.0).line(2, 4, 7, 13, 0.7).line(3, 4, 6, 20, 0.8)
    t.line(13, 6, 9, 18, 1.0).line(13, 7, 9, 19, 0.7).line(12, 20, 10, 29, 0.8)
    return t


def vent_grate() -> Tile:
    """≡ vent: a framed louvred grate."""
    t = Tile().frame(1, 6, TW - 1, TH - 6, 1.0, 1.0, 2)
    t.rect(3, 8, TW - 3, TH - 8, 0.15, 0.9)
    for y in range(9, TH - 8, 3):
        t.rect(3, y, TW - 3, y + 1, 0.85)
    for x, y in ((2, 7), (13, 7), (2, 24), (13, 24)):
        t.dot(x, y, 0.4)
    return t


def duct(seen: bool) -> Tile:
    """░ / ▒ ducts (and resin, glass): corrugated tube; brighter once you've crawled it."""
    t = Tile()
    k = 0.9 if seen else 0.6
    for y in range(0, TH, 3):
        t.rect(0, y, TW, y + 1, k, 0.55 if seen else 0.4)
    t.rect(0, 0, 1, TH, k, 0.7).rect(TW - 1, 0, TW, TH, k, 0.7)
    return t


def machinery() -> Tile:
    """▓ heavy machinery: a housing with a cog and vents."""
    t = Tile().rect(0, 0, TW, TH, 0.55)
    t.v += noise(5, 0.04)
    t.ellipse(8, 12, 6, 6, 0.95).ellipse(8, 12, 3, 3, 0.35).ellipse(8, 12, 1.2, 1.2, 0.9)
    for i in range(8):
        a = i / 8 * math.tau
        t.dot(round(8 + math.cos(a) * 6.5 - 0.5), round(12 + math.sin(a) * 6.5 - 0.5), 0.95)
    for y in range(22, 30, 2):
        t.rect(2, y, TW - 2, y + 1, 0.25)
    return t


def pipes() -> Tile:
    """╬ pipework: crossing pipes with flanges."""
    t = Tile()
    t.rect(5, 0, 11, TH, 0.8).rect(5, 0, 6, TH, 1.0).rect(10, 0, 11, TH, 0.45)
    t.rect(0, 13, TW, 19, 0.75).rect(0, 13, TW, 14, 1.0).rect(0, 18, TW, 19, 0.4)
    for y in (4, 26):
        t.rect(4, y, 12, y + 2, 1.0)
    t.ellipse(8, 16, 3, 3, 0.95).ellipse(8, 16, 1.2, 1.2, 0.3)   # valve
    return t


def window() -> Tile:
    """▒ viewport: thick glass with a glint (shares ▒ with seen ducts)."""
    t = Tile().rect(0, 0, TW, TH, 0.35, 0.5)
    t.line(3, 22, 11, 6, 1.0, 0.8).line(6, 24, 12, 12, 0.8, 0.6)
    t.frame(0, 0, TW, TH, 0.9, 1.0, 1)
    return t


# ---------------------------------------------------------------------- furniture & devices

def locker() -> Tile:
    """▥ locker: tall cabinet with vent slits and a handle."""
    t = Tile().rect(1, 1, TW - 1, TH - 1, 0.7).frame(1, 1, TW - 1, TH - 1, 1.0)
    for y in range(4, 11, 2):
        t.rect(4, y, 12, y + 1, 0.2)
    t.rect(11, 15, 13, 20, 1.0)
    t.rect(1, TH - 3, TW - 1, TH - 1, 0.4)
    return t


def terminal() -> Tile:
    """▣ terminal: CRT screen with text lines on a base."""
    t = Tile().rect(1, 4, TW - 1, 22, 0.55).frame(1, 4, TW - 1, 22, 0.9)
    t.rect(3, 6, TW - 3, 19, 0.15)
    for y, w in ((8, 9), (11, 6), (14, 8), (17, 4)):
        t.rect(4, y, 4 + w, y + 1, 1.0)
    t.rect(6, 22, 10, 25, 0.6).rect(2, 25, 14, 28, 0.8)
    return t


def control_console() -> Tile:
    """▤ control console: sloped desk of buttons and a screen."""
    t = Tile().rect(0, 10, TW, 26, 0.6).frame(0, 10, TW, 26, 0.9)
    t.rect(2, 12, 14, 17, 0.15).rect(3, 14, 10, 15, 1.0)
    for x in range(2, 14, 3):
        t.rect(x, 20, x + 2, 22, 1.0)
    t.rect(2, 26, 4, 31, 0.5).rect(12, 26, 14, 31, 0.5)
    return t


def tankage() -> Tile:
    """▦ tankage: banded storage tanks."""
    t = Tile().rect(0, 0, TW, TH, 0.45)
    t.ellipse(8, 16, 7.5, 15.5, 0.75)
    t.rect(1, 0, 3, TH, 0.9).rect(1, 7, TW - 1, 9, 0.95).rect(1, 23, TW - 1, 25, 0.95)
    return t


def vending() -> Tile:
    """▮ vending machine: lit front, product rows, slot."""
    t = Tile().rect(1, 1, TW - 1, TH - 1, 0.6).frame(1, 1, TW - 1, TH - 1, 0.95)
    t.rect(3, 3, 10, 21, 0.95)
    for y in range(5, 21, 4):
        t.rect(3, y, 10, y + 1, 0.3)
    t.rect(11, 5, 13, 9, 1.0).rect(3, 24, 13, 27, 0.2)
    return t


def bay_door() -> Tile:
    """▨ bay doors: heavy shutter with hazard stripes."""
    t = Tile().rect(0, 0, TW, TH, 0.4)
    yy, xx = np.mgrid[0:TH, 0:TW]
    stripe = ((xx + yy) // 4) % 2 == 0
    t.v[stripe] = 1.0
    t.rect(0, 0, TW, 2, 0.8).rect(0, TH - 2, TW, TH, 0.8)
    return t


def dock_pad() -> Tile:
    """▫ docking pad: deck markings."""
    t = Tile().rect(0, 0, TW, TH, 0.5, 0.3)
    t.frame(1, 1, TW - 1, TH - 1, 1.0, 0.8)
    t.line(3, 3, 12, 28, 0.9, 0.5)
    return t


def clamp_panel() -> Tile:
    """¤ launch clamp panel: lever box."""
    t = Tile().rect(2, 6, 14, 26, 0.55).frame(2, 6, 14, 26, 0.95)
    t.line(5, 22, 11, 10, 1.0).ellipse(11.5, 10, 2, 2, 1.0)
    t.rect(4, 22, 12, 24, 0.85)
    return t


def airlock() -> Tile:
    """Δ shuttle airlock: round hatch with a wheel."""
    t = Tile().ellipse(8, 16, 7.5, 12, 0.85).ellipse(8, 16, 5.5, 9, 0.35)
    t.ellipse(8, 16, 4, 6, 1.0, ring=0.35)
    t.line(4, 16, 12, 16, 1.0).line(8, 10, 8, 22, 1.0)
    return t


def conduit() -> Tile:
    """Ψ breaker conduit (and the flamethrower item): a box with three heavy cables."""
    t = Tile()
    for x in (3, 7, 11):
        t.rect(x, 0, x + 2, 12, 0.8)
    t.rect(1, 12, 15, 28, 0.6).frame(1, 12, 15, 28, 1.0)
    t.line(9, 14, 6, 20, 1.0).line(6, 20, 10, 20, 1.0).line(10, 20, 7, 26, 1.0)   # bolt
    return t


def keycard() -> Tile:
    """▪ keycard: card with a stripe."""
    return Tile().rect(3, 11, 13, 21, 0.85).rect(3, 13, 13, 15, 0.3).rect(4, 17, 7, 19, 1.0)


def emp() -> Tile:
    """∆ EMP charge: puck with prongs."""
    t = Tile().ellipse(8, 19, 6, 4, 0.8).ellipse(8, 18, 3, 2, 1.0)
    t.line(4, 15, 2, 9, 0.9).line(12, 15, 14, 9, 0.9).line(8, 14, 8, 8, 0.9)
    return t


def bunk() -> Tile:
    """≈ bunk: mattress with a pillow and blanket folds."""
    t = Tile().rect(1, 4, TW - 1, TH - 4, 0.55).frame(1, 4, TW - 1, TH - 4, 0.9)
    t.rect(3, 6, 13, 10, 1.0)
    for y in (14, 19, 24):
        t.line(2, y, 14, y + 1, 0.8)
    return t


def table(desk: bool) -> Tile:
    """╤ table / ╥ desk: a top seen from above, legs below."""
    t = Tile().rect(0, 8, TW, 18, 0.75).rect(0, 8, TW, 9, 1.0).rect(0, 17, TW, 18, 0.4)
    if desk:
        t.rect(2, 10, 7, 14, 0.25)                  # a datapad left behind
        t.rect(5, 18, 11, 30, 0.5)                  # drawers
    else:
        t.rect(1, 18, 3, 30, 0.6).rect(13, 18, 15, 30, 0.6)
    return t


def gurney() -> Tile:
    """═ gurney: padded bed on wheels."""
    t = Tile().rect(0, 10, TW, 17, 0.85).rect(0, 10, TW, 11, 1.0)
    t.rect(2, 17, 4, 24, 0.5).rect(12, 17, 14, 24, 0.5)
    t.ellipse(3, 26, 2, 2, 0.8).ellipse(13, 26, 2, 2, 0.8)
    return t


def crate() -> Tile:
    """■ cargo crate (and power cells): braced box."""
    t = Tile().rect(1, 6, 15, 28, 0.6).frame(1, 6, 15, 28, 1.0)
    t.line(2, 7, 13, 26, 0.85).line(13, 7, 2, 26, 0.85)
    t.rect(1, 16, 15, 18, 0.95)
    return t


def plant() -> Tile:
    """♣ hydroponic rack: shelves of leaves."""
    t = Tile().rect(0, 9, TW, 10, 0.7).rect(0, 21, TW, 22, 0.7).rect(0, 30, TW, 31, 0.7)
    for cx, cy in ((3, 6), (8, 5), (13, 6), (4, 18), (10, 17), (6, 27), (12, 27)):
        t.ellipse(cx, cy, 2.4, 3.2, 0.9).dot(cx, cy - 1, 1.0)
    return t


def cryo_pod() -> Tile:
    """○ cryo pod: frosted capsule with a window."""
    t = Tile().ellipse(8, 16, 7.5, 15, 0.8).ellipse(8, 13, 4.5, 8, 0.3)
    t.line(5, 10, 7, 7, 1.0).rect(4, 25, 12, 27, 1.0)
    return t


def specimen_tank() -> Tile:
    """◘ specimen tank (and the tracker): a lit cylinder with something curled inside."""
    t = Tile().rect(2, 2, 14, 30, 0.45).frame(2, 2, 14, 30, 1.0)
    t.rect(2, 2, 14, 5, 0.9).rect(2, 27, 14, 30, 0.9)
    t.ellipse(8, 16, 3.5, 5, 0.95).ellipse(7, 15, 1.5, 2, 0.4)
    return t


def reactor_core() -> Tile:
    """◙ reactor core: glowing rings."""
    t = Tile().ellipse(8, 16, 7.5, 15, 0.5)
    t.ellipse(8, 16, 6, 11, 1.0, ring=0.25).ellipse(8, 16, 2.5, 4, 1.0)
    return t


def valve(kind: str) -> Tile:
    """Θ coolant interlock / Ω reactor control: a pressure wheel on a panel."""
    t = Tile().rect(1, 4, 15, 28, 0.45).frame(1, 4, 15, 28, 0.9)
    t.ellipse(8, 16, 5.5, 7, 1.0, ring=0.3)
    if kind == "interlock":
        t.line(3, 16, 13, 16, 1.0)
    else:
        t.line(8, 10, 8, 22, 1.0).rect(6, 24, 10, 26, 1.0)
    return t


def lift() -> Tile:
    """⌂ lift: platform plate with up/down chevrons."""
    t = Tile().rect(0, 0, TW, TH, 0.45, 0.8).frame(0, 0, TW, TH, 1.0, 1.0, 2)
    t.line(4, 11, 8, 7, 1.0).line(8, 7, 12, 11, 1.0)
    t.line(4, 21, 8, 25, 1.0).line(8, 25, 12, 21, 1.0)
    return t


def comm_station() -> Tile:
    """☼ emergency comm station (save): radio with a beacon."""
    t = Tile().rect(2, 12, 14, 28, 0.6).frame(2, 12, 14, 28, 1.0)
    t.ellipse(6, 20, 2.5, 3.5, 0.2).rect(10, 16, 12, 18, 1.0).rect(10, 21, 12, 23, 1.0)
    t.ellipse(8, 7, 2.5, 3.5, 1.0).line(8, 10, 8, 12, 0.9)
    return t


def junction() -> Tile:
    """Φ power junction: breaker panel with a switch."""
    t = Tile().rect(2, 3, 14, 29, 0.5).frame(2, 3, 14, 29, 1.0)
    for y in (7, 12, 17, 22):
        t.rect(5, y, 11, y + 3, 0.95).rect(7, y + 1, 9, y + 2, 0.2)
    return t


# ---------------------------------------------------------------------- who and what

def player() -> Tile:
    """@ you: a crew member in an environment suit."""
    t = Tile().ellipse(8, 7, 3.5, 4.5, 0.85).rect(6, 6, 11, 8, 0.25)   # helmet + visor
    t.rect(4, 12, 12, 22, 0.75).rect(4, 12, 12, 13, 1.0)
    t.rect(2, 13, 4, 21, 0.7).rect(12, 13, 14, 21, 0.7)                # arms
    t.rect(5, 22, 7, 30, 0.7).rect(9, 22, 11, 30, 0.7)                 # legs
    t.rect(6, 15, 10, 17, 1.0)                                         # chest light
    return t


def remnant() -> Tile:
    """& the Remnant: a long-skulled thing, hunched, all spines and limbs."""
    t = Tile()
    t.ellipse(10, 5, 5, 3, 0.85).dot(13, 5, 1.0).dot(14, 6, 0.3)       # elongated head
    t.ellipse(7, 14, 4, 6, 0.75)                                       # ribcage
    for y in (11, 14, 17):
        t.line(4, y, 10, y + 1, 1.0)
    for x in (4, 6, 8):
        t.line(x, 7, x - 1, 3, 0.9)                                    # dorsal spines
    t.line(3, 12, 0, 22, 0.8).line(11, 13, 15, 21, 0.8)               # arms
    t.line(5, 20, 3, 31, 0.8).line(9, 20, 11, 31, 0.8)                 # legs
    t.line(7, 20, 12, 27, 0.6).line(12, 27, 15, 24, 0.6)               # tail
    return t


def drone() -> Tile:
    """Ö custodian drone: a squat robot with two sensor eyes."""
    t = Tile().rect(2, 9, 14, 24, 0.7).frame(2, 9, 14, 24, 0.95)
    t.ellipse(5.5, 6, 1.8, 1.8, 1.0).ellipse(10.5, 6, 1.8, 1.8, 1.0)
    t.rect(4, 13, 12, 16, 0.2).rect(5, 14, 7, 15, 1.0).rect(9, 14, 11, 15, 1.0)
    t.ellipse(5, 27, 2.5, 2.5, 0.8).ellipse(11, 27, 2.5, 2.5, 0.8)
    return t


def body() -> Tile:
    """% a body (and dead drones): slumped figure in a pool."""
    t = Tile().ellipse(8, 24, 7.5, 4, 0.35, 0.8)
    t.ellipse(4, 18, 2.8, 2.8, 0.8).rect(6, 17, 14, 22, 0.75)
    t.line(8, 22, 5, 28, 0.7).line(11, 22, 14, 27, 0.7)
    return t


def fire(alt: bool) -> Tile:
    """▲ / ♠ flames, two frames."""
    t = Tile()
    for cx, h in ((5, 17), (8, 24), (11, 15)) if not alt else ((4, 14), (8, 20), (12, 19)):
        for y in range(TH - h, TH):
            w = (y - (TH - h)) / h * 3.2
            t.rect(int(cx - w), y, int(cx + w) + 1, y + 1, 0.6 + 0.4 * (y > TH - h * 0.6))
    return t


def noisemaker() -> Tile:
    """♪ noisemaker: a beeping puck with sound waves."""
    t = Tile().ellipse(6, 20, 3.5, 3, 0.9).rect(8, 8, 9, 20, 0.9)
    t.ellipse(12, 12, 3, 4, 1.0, ring=0.3)
    return t


def fuel() -> Tile:
    """♦ fuel canister."""
    return Tile().rect(4, 9, 12, 27, 0.75).rect(4, 9, 12, 10, 1.0).rect(6, 5, 10, 9, 0.9).rect(5, 15, 11, 19, 0.35)


def flare() -> Tile:
    """¡ flare: a stick with a bright head."""
    return Tile().rect(7, 10, 9, 28, 0.7).ellipse(8, 8, 2.5, 3, 1.0)


def medstation() -> Tile:
    """med station: a wall cabinet with a cross, now that it has its own image (not the door's)."""
    t = Tile().rect(2, 5, 14, 27, 0.6).frame(2, 5, 14, 27, 1.0)
    t.rect(7, 9, 9, 21, 1.0).rect(4, 14, 12, 16, 1.0)
    t.rect(4, 23, 12, 25, 0.3)
    return t


def medkit() -> Tile:
    """trauma kit: a case with a cross."""
    t = Tile().rect(2, 12, 14, 26, 0.85).frame(2, 12, 14, 26, 1.0)
    t.rect(6, 9, 10, 12, 0.7)                                  # handle
    t.rect(7, 15, 9, 24, 0.25).rect(4, 18, 12, 20, 0.25)
    return t


def power_cell() -> Tile:
    """power cell: a battery with a charge stripe (crates keep the crate image)."""
    t = Tile().rect(4, 10, 12, 28, 0.75).rect(6, 7, 10, 10, 0.9)
    for y in (13, 17, 21):
        t.rect(6, y, 10, y + 2, 1.0)
    return t


# ---------------------------------------------------------------------- the pack

# file name (see game/textures.THINGS) -> drawing
ART = {
    # structure
    "wall": bulkhead, "hull": lambda: bulkhead(2), "shuttle_hull": lambda: bulkhead(3),
    "floor": floor_plate, "blood": floor_plate, "corridor": corridor_grate,
    "door_closed": door_closed, "door_open": door_open, "door_broken": door_wrecked,
    "vent": vent_grate, "duct": lambda: duct(False), "duct_seen": lambda: duct(True),
    "resin": lambda: duct(False), "window": window, "shuttle_glass": window,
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
    "player": player, "remnant": remnant, "drone": drone, "drone_dead": body, "body": body,
    "fire": lambda: fire(False), "fire2": lambda: fire(True),
    "noisemaker": noisemaker, "fuel": fuel, "flare": flare, "amber_card": keycard, "red_card": keycard,
    "emp": emp, "flamer": conduit, "medkit": medkit, "battery": power_cell, "tracker": specimen_tank,
}


def build() -> dict[str, np.ndarray]:
    names = {n for n, _ in textures.THINGS}
    bad = set(ART) - names
    assert not bad, f"not things the game knows: {bad}"
    return {name: make().rgba() for name, make in ART.items()}


# ---------------------------------------------------------------------- the painted pack

# "derelict-colour": the same drawings in their own colours, for Texture colours = Own + lighting
# / Own, unlit. Each image's greys run along a ramp from a dark colour to a light one, so shading
# stays; things in BASE are flattened onto a solid colour (no transparency) - the game's
# backgrounds don't show through them.
RAMP = {
    "wall": ((60, 28, 18), (205, 110, 60)), "hull": ((40, 40, 48), (150, 150, 170)),
    "shuttle_hull": ((30, 50, 70), (200, 225, 240)),
    "floor": ((60, 110, 110), (120, 200, 190)), "blood": ((90, 10, 10), (200, 30, 30)),
    "corridor": ((90, 80, 20), (220, 190, 60)),
    "door_closed": ((80, 60, 0), (255, 210, 40)), "door_open": ((60, 50, 10), (200, 170, 60)),
    "door_broken": ((60, 20, 10), (200, 90, 40)),
    "vent": ((20, 30, 30), (140, 220, 200)), "duct": ((20, 20, 40), (90, 90, 160)),
    "duct_seen": ((30, 30, 60), (160, 160, 230)), "resin": ((20, 40, 10), (120, 200, 60)),
    "window": ((10, 30, 60), (140, 220, 255)), "shuttle_glass": ((10, 30, 60), (140, 220, 255)),
    "machinery": ((40, 40, 30), (190, 180, 120)), "pipes": ((40, 25, 10), (220, 140, 60)),
    "tankage": ((20, 40, 30), (110, 190, 150)), "bay_door": ((30, 30, 30), (255, 200, 0)),
    "dock_pad": ((20, 30, 40), (120, 200, 255)),
    "bunk": ((40, 30, 50), (180, 150, 220)), "table": ((50, 35, 20), (190, 140, 90)),
    "desk": ((50, 35, 20), (190, 140, 90)), "gurney": ((40, 50, 50), (220, 235, 235)),
    "crate": ((50, 40, 10), (210, 170, 80)), "plant": ((10, 40, 10), (90, 230, 90)),
    "cryo": ((20, 40, 60), (190, 240, 255)), "tank": ((10, 50, 40), (120, 255, 200)),
    "reactor": ((60, 10, 0), (255, 180, 60)), "interlock": ((40, 20, 40), (230, 120, 230)),
    "reactor_console": ((60, 10, 10), (255, 90, 90)), "lift": ((20, 40, 20), (140, 255, 140)),
    "save": ((40, 30, 0), (255, 230, 120)), "junction": ((10, 30, 50), (100, 190, 255)),
    "terminal": ((10, 40, 20), (120, 255, 150)), "console": ((20, 30, 50), (140, 190, 255)),
    "locker": ((30, 40, 50), (150, 180, 210)), "vending": ((50, 10, 40), (255, 120, 220)),
    "clamp_panel": ((50, 40, 0), (255, 220, 80)), "shuttle": ((30, 40, 50), (220, 230, 240)),
    "conduit": ((40, 40, 0), (240, 240, 80)), "medstation": ((100, 10, 10), (255, 240, 240)),
    "player": ((10, 50, 70), (90, 230, 255)), "remnant": ((10, 20, 5), (170, 255, 90)),
    "drone": ((40, 40, 60), (230, 230, 255)), "drone_dead": ((30, 30, 40), (120, 120, 140)),
    "body": ((50, 5, 5), (200, 70, 60)), "fire": ((150, 30, 0), (255, 240, 80)),
    "fire2": ((140, 20, 0), (255, 200, 60)), "noisemaker": ((50, 40, 0), (255, 220, 60)),
    "fuel": ((60, 20, 0), (255, 130, 40)), "flare": ((80, 0, 0), (255, 90, 60)),
    "amber_card": ((60, 40, 0), (255, 190, 40)), "red_card": ((60, 0, 0), (255, 60, 60)),
    "emp": ((10, 20, 60), (120, 170, 255)), "flamer": ((60, 30, 0), (255, 150, 40)),
    "medkit": ((100, 10, 10), (255, 240, 240)), "battery": ((10, 40, 10), (130, 255, 120)),
    "tracker": ((10, 40, 30), (100, 255, 190)),
}
BASE = {"floor": (30, 36, 38), "blood": (30, 36, 38), "corridor": (26, 26, 20)}


def paint(name: str, rgba: np.ndarray) -> np.ndarray:
    """A grey image from build() in its own colours (RAMP), solid if it has a BASE."""
    dark, light = (np.array(c, np.float32) for c in RAMP.get(name, ((40, 40, 40), (220, 220, 220))))
    v = rgba[..., :1].astype(np.float32) / 255
    a = rgba[..., 3:4].astype(np.float32) / 255
    rgb = dark + (light - dark) * v
    out = np.empty_like(rgba)
    if name in BASE:
        rgb = rgb * a + np.array(BASE[name], np.float32) * (1 - a)
        a = np.ones_like(a)
    out[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    out[..., 3] = (a[..., 0] * 255).astype(np.uint8)
    return out


def build_painted() -> dict[str, np.ndarray]:
    return {name: paint(name, rgba) for name, rgba in build().items()}


def preview(art: dict[str, np.ndarray], out: Path) -> None:
    """Each image on its in-game background, tinted by its in-game colour, 3x size."""
    from game import tiles as T
    from game.items import ITEMS
    colours = {name: (T._TABLE[tid]["fg"], T._TABLE[tid]["bg"]) for name, _, tid in textures.TILE_THINGS}
    colours.update({k: (d.fg, (14, 16, 18)) for k, d in ITEMS.items()})
    colours.update({"player": ((120, 200, 255), (14, 16, 18)), "remnant": ((150, 220, 110), (20, 40, 10)),
                    "drone": ((200, 200, 255), (14, 16, 18)), "body": ((170, 60, 60), (40, 6, 6)),
                    "fire": ((255, 200, 30), (90, 20, 0)), "fire2": ((255, 160, 30), (90, 20, 0))})
    cols = 12
    rows = math.ceil(len(art) / cols)
    img = np.zeros((rows * TH, cols * TW, 3), np.uint8)
    for n, (name, rgba) in enumerate(art.items()):
        fg, bg = colours.get(name, ((200, 200, 200), (20, 20, 24)))
        t = rgba.astype(np.float32) / 255
        rgb = t[..., :3] * np.array(fg) * t[..., 3:4] + np.array(bg) * (1 - t[..., 3:4])
        gx, gy = n % cols, n // cols
        img[gy * TH:(gy + 1) * TH, gx * TW:(gx + 1) * TW] = rgb.astype(np.uint8)
    Image.fromarray(img).resize((cols * TW * 3, rows * TH * 3), Image.NEAREST).save(out)


def main() -> None:
    if "--list" in sys.argv:
        for name, desc in textures.THINGS:
            print(f"{name + '.png':24} {desc}")
        return
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    base = Path(args[0]) if args else ROOT / "textures"
    art = build()
    for pack, images in (("derelict", art), ("derelict-colour", build_painted())):
        out = base / pack
        out.mkdir(parents=True, exist_ok=True)
        for name, rgba in images.items():
            Image.fromarray(rgba, "RGBA").save(out / f"{name}.png")
        print(f"wrote {len(images)} images to {out}")
    for a in sys.argv[1:]:
        if a.startswith("--preview="):            # not in textures/, or it'd be read as art
            preview(art, Path(a.split("=", 1)[1]))
            print("wrote", a.split("=", 1)[1])


if __name__ == "__main__":
    main()
