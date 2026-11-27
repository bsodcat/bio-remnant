"""The title-screen backdrop: a gas giant looming over the top of the screen, and the NOSTROMO
pulling away from it into the dark until it's gone.

The planet is drawn into a "pixel" buffer at double vertical resolution and then folded into
console cells with the upper-half-block trick: each cell is '▀' with fg = the upper pixel and
bg = the lower pixel. With 8x16 tiles that gives square 8x8 pixels, so the planet is round.
We're close in: the disc is several screens wide and centred far above the top edge, so only a
thin slice of its lower limb shows. Every pixel on the disc becomes a point on a sphere (normal
= nx, ny, nz); latitude/longitude (longitude advancing with time = rotation) feed 3D tcod noise
as (cos lon, sin lon, lat) so the cloud bands wrap seamlessly. Lit from below and in front, so
the visible limb is the day side, with a glowing atmosphere rim along the horizon.

The ship is the hand-drawn NOSTROMO text art (ui/nostromo.py, from tcod-paint). For the first
few seconds it is stamped straight into the console cells, with blinking navigation lights.
Then it flies off, shrinking with perspective (scale = 1 / distance) towards a vanishing point
until it's gone. Shrinking smoothly can't be done in whole cells, so in flight the ship is a
GPU sprite drawn over the console (see `ShipSprite` and main.py's `present`):

    1. the art is rendered once at the font's real pixel size with tcod's Tileset.render -
       a colour image plus a coverage mask = an RGBA picture of exactly what the text art is
    2. Pillow box-filters it into a little mipmap chain (1, 1/2, 1/4 ...), uploaded as SDL
       textures; each frame the nearest larger level is drawn scaled with linear filtering
    3. the nav lights are drawn on top as small filled rects so they blink to the very end

At scale 1 the sprite is pixel-identical to the text art, so the hand-off is seamless.
"""
from __future__ import annotations

import math
import random

import numpy as np
import tcod
import tcod.noise

from .nostromo import NOSTROMO_BG, NOSTROMO_CHARS, NOSTROMO_FG, NOSTROMO_PALETTE

SHIP_X, SHIP_Y = 4, 27                               # top-left of the art on the 150x50 console
VANISH = (22.0, 10.0)                               # where it disappears (console cells)
HOLD = 8.0                                          # seconds parked before it pulls away
DEFAULT_FG = NOSTROMO_PALETTE["a"]

# blinking lights, art-relative: (col, row, glyph or None = keep the art's, colour, period s,
# phase, fraction of the period lit)
LIGHTS = [
    (6, 10, "•", (255, 40, 40), 1.1, 0.0, 0.4),       # nose tip, red
    (0, 19, "•", (255, 190, 70), 2.3, 0.6, 0.5),      # tip of the forward boom, amber
    (54, 0, "•", (255, 40, 40), 1.6, 0.0, 0.25),      # dorsal mast beacon, red
    (71, 5, "•", (255, 255, 255), 0.7, 0.1, 0.12),    # tail antenna strobe
    (77, 6, "•", (60, 255, 90), 1.1, 0.3, 0.4),       # stern, upper corner, green
    (77, 12, "•", (255, 255, 255), 0.7, 0.45, 0.12),  # stern, lower corner strobe
    (45, 18, None, (255, 190, 70), 1.9, 0.2, 0.3),    # ventral antenna, amber
]

OCEAN = np.array([[8, 34, 46], [16, 70, 78], [34, 112, 104], [70, 150, 128], [130, 196, 168],
                  [190, 228, 200]], np.float32)          # gas giant palette, dark -> pale


def lit(t: float, period: float, phase: float, duty: float) -> bool:
    return ((t / period + phase) % 1.0) < duty


def ship_scale(tau: float) -> float:
    """Apparent size after `tau` seconds of flight: 1 / distance, the ship accelerating away."""
    if tau <= 0:
        return 1.0
    return 1.0 / (1 + 0.05 * tau + 0.0002 * tau ** 3)


def _ship_arrays():
    """The art as [x, y] arrays: glyph codes, fg, bg, and which cells set a glyph / a bg."""
    rows, cols = len(NOSTROMO_CHARS), len(NOSTROMO_CHARS[0])
    ch = np.zeros((cols, rows), np.int32)
    fg = np.zeros((cols, rows, 3), np.uint8)
    bg = np.zeros((cols, rows, 3), np.uint8)
    has_ch = np.zeros((cols, rows), bool)
    has_bg = np.zeros((cols, rows), bool)
    for y, (line, frow, brow) in enumerate(zip(NOSTROMO_CHARS, NOSTROMO_FG, NOSTROMO_BG)):
        for x, (c, f, b) in enumerate(zip(line, frow, brow)):
            ch[x, y] = ord(c)
            fg[x, y] = NOSTROMO_PALETTE.get(f, DEFAULT_FG)
            if b != " ":
                bg[x, y] = NOSTROMO_PALETTE[b]
                has_bg[x, y] = True
            has_ch[x, y] = c != " " or has_bg[x, y]
    return ch, fg, bg, has_ch, has_bg


SHIP_CH, SHIP_FG, SHIP_BG, SHIP_HAS_CH, SHIP_HAS_BG = _ship_arrays()
ART_W, ART_H = SHIP_CH.shape


def art_mipmaps(tileset) -> list[np.ndarray]:
    """The art rendered at the font's pixel size, as straight-alpha RGBA [y, x] images: full
    size, then halved (box filter) down to a few pixels wide."""
    from PIL import Image
    con = tcod.console.Console(ART_W, ART_H, order="F")
    con.rgb["ch"] = np.where(SHIP_HAS_CH, SHIP_CH, 0x20)
    con.rgb["fg"] = SHIP_FG
    con.rgb["bg"] = SHIP_BG                                 # black where the art has no bg
    colour = tileset.render(con)[..., :3]                   # tcod: console -> pixels (premultiplied)
    con.rgb["fg"] = (255, 255, 255)
    con.rgb["bg"] = np.where(SHIP_HAS_BG[..., None], 255, 0).astype(np.uint8)
    alpha = tileset.render(con)[..., 0]                     # coverage
    levels = []
    rgb, a = Image.fromarray(colour), Image.fromarray(alpha)
    while True:
        ra = np.asarray(a, np.float32)
        straight = np.asarray(rgb, np.float32) * 255 / np.maximum(ra, 1)[..., None]
        levels.append(np.dstack([np.clip(straight, 0, 255), ra]).astype(np.uint8))
        w, h = rgb.size
        if w < 8 or h < 4:
            return levels
        size = (max(1, w // 2), max(1, h // 2))
        rgb, a = rgb.resize(size, Image.BOX), a.resize(size, Image.BOX)


class ShipSprite:
    """One frame of the departing ship, drawn straight onto the SDL renderer over the console
    (main.py calls draw). Coordinates are console pixels (cells x tile size)."""

    def __init__(self, backdrop: "Backdrop", tileset, t: float, k: float, snapshot: np.ndarray):
        self.backdrop, self.tileset, self.t, self.k = backdrop, tileset, t, k
        self.snapshot = snapshot         # the console as the backdrop left it, before any UI

    def textures(self, renderer):
        import tcod.sdl.render as R
        bd = self.backdrop
        key = (id(renderer), id(self.tileset))
        if bd.tex_key != key:
            bd.textures = []
            for img in art_mipmaps(self.tileset):
                tex = renderer.upload_texture(np.ascontiguousarray(img))
                tex.blend_mode = R.BlendMode.BLEND
                tex.scale_mode = R.ScaleMode.LINEAR
                bd.textures.append((tex, img.shape[1], img.shape[0]))
            bd.tex_key = key
        return bd.textures

    def draw(self, renderer, console_tex, console) -> None:
        """Draw over `console_tex` (the rendered `console`), then put back every cell the UI drew
        on top of the backdrop, so the ship passes behind the logo, menus and dialogs."""
        tw, th = self.tileset.tile_width, self.tileset.tile_height
        k, t = self.k, self.t
        sw, sh = ART_W * tw * k, ART_H * th * k
        # the ship's centre slides from where it was parked to the vanishing point
        cx0, cy0 = SHIP_X + ART_W / 2, SHIP_Y + ART_H / 2
        cx = (cx0 + (VANISH[0] - cx0) * (1 - k)) * tw
        cy = (cy0 + (VANISH[1] - cy0) * (1 - k)) * th
        x, y = cx - sw / 2, cy - sh / 2
        if k >= 0.999:                                       # pixel-exact at the hand-off
            x, y = round(x), round(y)
        fade = min(1.0, max(0.0, (sw - 3) / 9))              # the last few pixels dissolve
        levels = self.textures(renderer)
        tex, _, _ = next((lv for lv in reversed(levels) if lv[1] >= sw - 0.5), levels[0])
        tex.alpha_mod = int(255 * fade)
        renderer.copy(tex, dest=(x, y, sw, sh))
        dot = max(1.0, tw * k * 0.6)
        light_k = max(fade, 0.6)                             # the lights are the last thing you see
        for col, row, _glyph, colour, period, phase, duty in LIGHTS:
            if lit(t, period, phase, duty):
                lx, ly = x + (col + 0.5) * tw * k, y + (row + 0.5) * th * k
                renderer.draw_color = (*colour, int(70 * light_k))
                renderer.fill_rect((lx - dot * 1.5, ly - dot * 1.5, dot * 3, dot * 3))   # halo
                renderer.draw_color = (*colour, int(255 * light_k))
                renderer.fill_rect((lx - dot / 2, ly - dot / 2, dot, dot))
        # UI cells inside the ship's box: copy them back from the console texture, in runs
        pad = dot * 1.5
        c0, r0 = max(0, int((x - pad) // tw)), max(0, int((y - pad) // th))
        c1 = min(console.width, int(-(-(x + sw + pad) // tw)))
        r1 = min(console.height, int(-(-(y + sh + pad) // th)))
        if c0 >= c1 or r0 >= r1 or self.snapshot.shape != console.rgb.shape:
            return
        ui = console.rgb[c0:c1, r0:r1] != self.snapshot[c0:c1, r0:r1]      # [x, y]
        for j in range(r1 - r0):
            row = ui[:, j]
            i = 0
            while i < len(row):
                if not row[i]:
                    i += 1
                    continue
                start = i
                while i < len(row) and row[i]:
                    i += 1
                rect = ((c0 + start) * tw, (r0 + j) * th, (i - start) * tw, th)
                renderer.copy(console_tex, source=rect, dest=rect)


class Backdrop:
    """Stars + planet + the departing NOSTROMO; shared by the title, new game and options screens.
    The ship leaves once per Backdrop (the clock starts on the first draw)."""

    def __init__(self):
        rng = random.Random(7)
        self.stars = [(rng.uniform(0, 150), rng.randrange(50), rng.choice((1, 2, 4))) for _ in range(220)]
        # tcod: fractal (FBM) simplex noise for the cloud bands and storms
        self.bands = tcod.noise.Noise(3, algorithm=tcod.noise.Algorithm.SIMPLEX,
                                      implementation=tcod.noise.Implementation.FBM, octaves=5, seed=21)
        self.cache_key = None
        self.cache = None
        self.t0: float | None = None
        self.tex_key = None              # (renderer, tileset) the ship textures were made for
        self.textures: list = []

    # ---------------------------------------------------------------- planet
    def planet(self, w: int, h: int, t: float):
        """(rgb, mask) pixel arrays [x, y] of the planet and its atmosphere glow."""
        cx, cy, r = w * 0.62, -h * 3.0, h * 3.1           # huge and close, centred off the top
        key = (w, h, round(t * 8))                        # re-render 8 times a second
        if self.cache_key == key:
            return self.cache
        gx, gy = np.mgrid[0:w, 0:h].astype(np.float32)
        nx, ny = (gx + 0.5 - cx) / r, (gy + 0.5 - cy) / r
        d2 = nx * nx + ny * ny
        disc = d2 < 1.0
        nz = np.sqrt(np.clip(1.0 - d2, 0.0, 1.0))

        # tilt the spin axis a little so the bands slope across the limb
        tilt = 0.22
        ty = ny * math.cos(tilt) - nx * math.sin(tilt)
        tx = nx * math.cos(tilt) + ny * math.sin(tilt)
        lat = np.arcsin(np.clip(ty, -1, 1))
        lon = np.arctan2(tx, nz) + t * 0.02              # the planet turns (slowly - we're close)
        sel = disc
        la, lo = lat[sel], lon[sel]
        turb = self.bands[np.cos(lo) * 1.3, np.sin(lo) * 1.3, la * 6.0]
        v = np.sin(la * 11.0 + turb * 1.3) * 0.75 + np.sin(la * 29.0 + turb) * 0.18 + turb * 0.3

        # a great storm, carried round with the rotation, near the visible limb
        sl, so = 0.98, 0.55 + t * 0.02
        dlon = np.angle(np.exp(1j * (lo - so)))
        storm = np.exp(-((la - sl) ** 2 / 0.002 + dlon ** 2 / 0.02))
        v = v * (1 - storm) + storm * (1.3 + 0.3 * np.sin(dlon * 60 + la * 80))
        idx = np.clip((v + 1.2) / 2.6 * (len(OCEAN) - 1), 0, len(OCEAN) - 1.001)
        i0 = idx.astype(int)
        frac = (idx - i0)[:, None]
        base = OCEAN[i0] * (1 - frac) + OCEAN[i0 + 1] * frac

        # light from below-left and in front, so the limb we see is the day side
        sun = np.array([-0.45, 0.55, 0.70], np.float32)
        sun /= np.linalg.norm(sun)
        lam = np.clip(nx[sel] * sun[0] + ny[sel] * sun[1] + nz[sel] * sun[2], 0, 1)
        shade = 0.05 + 0.95 * lam ** 0.85 * (0.30 + 0.70 * nz[sel] ** 0.4)
        rgb = np.zeros((w, h, 3), np.float32)
        rgb[sel] = base * shade[:, None]

        # atmosphere: a glowing rim along the horizon, brightest towards the sun
        dist = np.sqrt(d2)
        rim = (dist >= 0.99) & (dist < 1.012)
        sunward = np.clip((nx * sun[0] + ny * sun[1]) / np.maximum(dist, 1e-3), 0, 1)
        glow = np.clip(1 - np.abs(dist - 1.0) / 0.012, 0, 1) * (0.15 + 0.85 * sunward)
        rgb[rim] = np.maximum(rgb[rim], np.array([90, 220, 200], np.float32) * glow[rim, None])
        mask = disc | (rim & (glow > 0.06))
        self.cache_key, self.cache = key, (np.clip(rgb, 0, 255).astype(np.uint8), mask, (cx, cy, r))
        return self.cache

    # ---------------------------------------------------------------- ship: parked (text)
    def draw_ship_cells(self, console, t: float) -> None:
        """Stamp the NOSTROMO into the console, then light up whichever nav lights are on."""
        x0, y0 = SHIP_X, SHIP_Y
        x1, y1 = min(console.width, x0 + ART_W), min(console.height, y0 + ART_H)
        if x1 <= x0 or y1 <= y0:
            return
        sw, sh = x1 - x0, y1 - y0
        out = console.rgb[x0:x1, y0:y1]                   # tcod: a view, writes go to the console
        has_ch, has_bg = SHIP_HAS_CH[:sw, :sh], SHIP_HAS_BG[:sw, :sh]
        out["ch"][has_ch] = SHIP_CH[:sw, :sh][has_ch]
        out["fg"][has_ch] = SHIP_FG[:sw, :sh][has_ch]
        out["bg"][has_bg] = SHIP_BG[:sw, :sh][has_bg]  # ' ' bg keeps the stars / planet behind
        for col, row, glyph, colour, period, phase, duty in LIGHTS:
            if not lit(t, period, phase, duty) or col >= sw or row >= sh:
                continue
            cell = console.rgb[x0 + col, y0 + row]
            if glyph:
                cell["ch"] = ord(glyph)
            cell["fg"] = colour
            # a faint halo: tint the cell's background towards the light
            cell["bg"] = (cell["bg"].astype(np.float32) * 0.6 + np.array(colour, np.float32) * 0.25).astype(np.uint8)

    # ---------------------------------------------------------------- frame
    def draw(self, console, t: float, tileset=None, sprites: list | None = None) -> None:
        """Draw into `console`. Once the ship is in flight it's a sprite: a ShipSprite is added
        to `sprites` for main.py to draw over the console (no tileset / no list: it just leaves)."""
        if self.t0 is None:
            self.t0 = t
        console.clear()
        w, h = console.width, console.height
        for x, y, speed in self.stars:
            sx = int((x + t * speed * 0.12) % w)          # the ship flies left, so stars drift right (slowly)
            b = 60 + speed * 40
            console.print(sx, y, "·" if speed < 4 else "•", fg=(b, b, b + 30))

        ph = h * 2                                        # pixel rows
        prgb, pmask, _ = self.planet(w, ph, t)
        # fold pixel pairs into half-block cells (only where something was drawn)
        top, bot = prgb[:, 0::2], prgb[:, 1::2]
        cell = pmask[:, 0::2] | pmask[:, 1::2]
        out = console.rgb[0:w, 0:h]
        out["ch"][cell] = ord("▀")
        out["fg"][cell] = top[cell]
        out["bg"][cell] = bot[cell]

        tau = t - self.t0 - HOLD
        k = ship_scale(tau)
        if tau <= 0:
            self.draw_ship_cells(console, t)
        elif tileset is not None and sprites is not None and ART_W * tileset.tile_width * k >= 3:
            sprites.append(ShipSprite(self, tileset, t, k, console.rgb.copy()))
        # else: it's gone
