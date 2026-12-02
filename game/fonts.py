"""Fonts as tcod tilesets (ported from tcod-paint's font manager).

Faces come from these places (see `faces()`), in the order the Options > Font list shows them:
    - Classic Console Neue (fonts/clacon2.ttf, MIT) - bundled, the default
    - BIOS / ROM fonts: IBM VGA 8x16 and 9x16, EGA, CGA, MDA, BIOS, Toshiba, ATI, Amstrad, Epson,
      Tandy - pixel-exact .FON bitmaps from VileR's Ultimate Oldschool PC Font Pack
      (fonts/oldschool, CC BY-SA 4.0, https://int10h.org/oldschool-pc-fonts/)
    - Dot Matrix: printer-style faces made here by redrawing a ROM font as round ink dots
    - Windows' own bitmap fonts, read from C:/Windows/Fonts: Fixedsys and Terminal
    - monospace TrueType fonts installed on Windows (Consolas, Lucida Console, Courier New, ...)
    - your own fonts, dropped into `fonts/` next to the game (or %APPDATA%/BIO-REMNANT/fonts):
        .ttf / .otf   TrueType fonts, any size        (Pillow, else tcod.tileset.load_truetype_font)
        .fon / .fnt   Windows bitmap fonts             (fonfile.read_fon)
        .bdf          bitmap fonts                     (tcod.tileset.load_bdf)
        .png          16x16 CP437 tile sheets, like roguelike / Dwarf Fortress fonts
                      (tcod.tileset.load_tilesheet)

TrueType faces render at any cell height in SIZES (cell width = height / 2). Classic Console at
16 renders at its native 16x32 and keeps every other pixel (lossless for that pixel font).
Bitmap faces come in their own pixel size and only zoom by whole numbers (SCALES). The game's
console is always 150 x 50 cells, so a bitmap font with near-square cells (CGA / BIOS 8x8) is
line-doubled to 8x16, the way a VGA card showed CGA text - otherwise the screen would be squashed.

Every glyph the game draws (CP437 + display.EXTRA_GLYPHS) is filled in: from the face, or
borrowed from Classic Console when the face lacks it. Block elements are always procedural
(tcod.tileset.procedural_block_elements) so bars, the radar and the title planet's half-block
pixels join exactly; box-drawing lines are procedural for TrueType faces, and bitmap faces keep
their own (filling in only the pieces they lack).
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import tcod
import tcod.tileset

from . import textures
from .fonfile import FntFont, dot_matrix, read_fon

DEFAULT_FACE = "Classic Console"
SIZES = [12, 14, 16, 18, 20, 24, 28, 32, 40]        # cell heights for TrueType faces
DEFAULT_SIZE = 16
SCALES = [1, 2, 3, 4]                               # whole-number zoom for bitmap faces
# settings.json from before the font picker: font name -> Classic Console size
LEGACY = {"8x16 pixel": 16, "16x32 pixel": 32, "10x20 smooth": 20, "12x24 smooth": 24}

SYSTEM_FONTS = {"consola.ttf": "Consolas", "lucon.ttf": "Lucida Console", "cour.ttf": "Courier New",
                "CascadiaMono.ttf": "Cascadia Mono", "CascadiaCode.ttf": "Cascadia Code",
                "DejaVuSansMono.ttf": "DejaVu Sans Mono", "LiberationMono-Regular.ttf": "Liberation Mono",
                "SourceCodePro-Regular.ttf": "Source Code Pro", "JetBrainsMono-Regular.ttf": "JetBrains Mono",
                "FiraCode-Regular.ttf": "Fira Code", "Inconsolata-Regular.ttf": "Inconsolata",
                "MiriamMonoCLM-Book.ttf": "Miriam Mono"}
WINDOWS_BITMAP = {"vgafix.fon": "Fixedsys", "8514fix.fon": "Fixedsys", "vgaoem.fon": "Terminal",
                  "8514oem.fon": "Terminal", "dosapp.fon": "Terminal"}
PIXEL_HINTS = ("437", "term", "pixel", "px", "vga", "dos", "bitmap", "fixed")   # draw without smoothing
MONO_HINTS = ("mono", "term", "437", "console", "consol", "vga", "dos", "code", "pixel", "px", "fixed", "ibm")
BITMAP_KINDS = ("fon", "dots", "bdf", "png")


def resource(*parts: str) -> Path:
    """A bundled file, also inside a PyInstaller one-file exe (sys._MEIPASS)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base.joinpath(*parts)


FONT_PATH = resource("fonts", "clacon2.ttf")
OLDSCHOOL_DIR = resource("fonts", "oldschool")
HOME = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent


def user_font_dirs() -> list[Path]:
    """fonts/ next to the game (config.user_dir), plus the old spot in the data folder."""
    from .config import data_dir, user_dir
    dirs = [user_dir("fonts"), data_dir() / "fonts"]
    return list(dict.fromkeys(d for d in dirs if d.is_dir()))


def game_glyphs() -> set[int]:
    from .display import EXTRA_GLYPHS
    return set(tcod.tileset.CHARMAP_CP437) | set(range(0x20, 0x7F)) | {ord(c) for c in EXTRA_GLYPHS}


# box-drawing glyphs: (left, right, up, down) arm weights, 0 none / 1 single / 2 double
BOX = {"─": (1, 1, 0, 0), "│": (0, 0, 1, 1), "┌": (0, 1, 0, 1), "┐": (1, 0, 0, 1), "└": (0, 1, 1, 0),
       "┘": (1, 0, 1, 0), "├": (0, 1, 1, 1), "┤": (1, 0, 1, 1), "┬": (1, 1, 0, 1), "┴": (1, 1, 1, 0),
       "┼": (1, 1, 1, 1), "╭": (0, 1, 0, 1), "╮": (1, 0, 0, 1), "╰": (0, 1, 1, 0), "╯": (1, 0, 1, 0),
       "═": (2, 2, 0, 0), "║": (0, 0, 2, 2), "╔": (0, 2, 0, 2), "╗": (2, 0, 0, 2), "╚": (0, 2, 2, 0),
       "╝": (2, 0, 2, 0), "╠": (0, 2, 2, 2), "╣": (2, 0, 2, 2), "╦": (2, 2, 0, 2), "╩": (2, 2, 2, 0),
       "╬": (2, 2, 2, 2), "╞": (0, 2, 1, 1), "╡": (2, 0, 1, 1), "╥": (1, 1, 0, 2), "╨": (1, 1, 2, 0),
       "╤": (2, 2, 0, 1), "╧": (2, 2, 1, 0),
       "╒": (0, 2, 0, 1), "╕": (2, 0, 0, 1), "╘": (0, 2, 1, 0), "╛": (2, 0, 1, 0),
       "╓": (0, 1, 0, 2), "╖": (1, 0, 0, 2), "╙": (0, 1, 2, 0), "╜": (1, 0, 2, 0),
       "╟": (0, 1, 2, 2), "╢": (1, 0, 2, 2), "╪": (2, 2, 1, 1), "╫": (1, 1, 2, 2)}


def box_glyph(w: int, h: int, left: int, right: int, up: int, down: int) -> np.ndarray:
    """One box-drawing glyph drawn to meet the tile edges exactly at any tile size, so frames
    and pipes join up even after the 16x32 font is halved (its double lines don't survive)."""
    a = np.zeros((h, w), np.uint8)
    cx, cy = w // 2, h // 2
    tv, th = max(1, w // 8), max(1, h // 16)          # line thickness (vertical, horizontal)
    dv, dh = max(1, round(w / 6)), max(1, round(h / 8))   # half-gap of double lines
    vx = [cx] if max(up, down) < 2 else [cx - dv, cx + dv]
    hy = [cy] if max(left, right) < 2 else [cy - dh, cy + dh]
    x_in, x_out = min(vx), max(vx) + tv                # how far horizontal arms reach inward
    y_in, y_out = min(hy), max(hy) + th
    for weight, horiz, start in ((left, True, True), (right, True, False), (up, False, True), (down, False, False)):
        if not weight:
            continue
        lines = [cy] if weight == 1 else [cy - dh, cy + dh]
        cols = [cx] if weight == 1 else [cx - dv, cx + dv]
        if horiz:
            x0, x1 = (0, x_out if (up or down) else cx + tv) if start else (x_in if (up or down) else cx, w)
            for y in lines:
                a[y:y + th, x0:x1] = 255
        else:
            y0, y1 = (0, y_out if (left or right) else cy + th) if start else (y_in if (left or right) else cy, h)
            for x in cols:
                a[y0:y1, x:x + tv] = 255
    return a


def _box_tile(w: int, h: int, arms) -> np.ndarray:
    tile = np.zeros((h, w, 4), np.uint8)
    tile[..., :3] = 255
    tile[..., 3] = box_glyph(w, h, *arms)
    return tile


# ---------------------------------------------------------------------- the face registry

@dataclass
class Face:
    name: str
    kind: str              # "clacon" | "ttf" | "fon" | "dots" | "bdf" | "png"
    path: Path
    index: int = 0         # which font inside a multi-size .FON (dots: which style)
    group: str = ""        # heading in the font list

    @property
    def bitmap(self) -> bool:
        return self.kind in BITMAP_KINDS


_FACES: dict[str, Face] | None = None
_FON_CACHE: dict = {}


def fon_fonts(path: Path) -> list[FntFont]:
    key = str(path)
    if key not in _FON_CACHE:
        try:
            _FON_CACHE[key] = read_fon(path)
        except Exception:                    # a broken file just isn't listed
            _FON_CACHE[key] = []
    return _FON_CACHE[key]


def _fon_label(f: FntFont, alias: str | None = None) -> str:
    name = (alias or f.face).removeprefix("Bm437 ")
    for a, b in (("EpsonMGA", "Epson MGA"), ("ToshibaSat", "Toshiba Sat"), ("CGAthin", "CGA thin")):
        name = name.replace(a, b)
    size = f"{f.width}x{f.height}"
    return name if name.endswith(size) else f"{name} {size}"


def nice_name(p: Path) -> str:
    name = p.stem.replace("_", " ").replace("-", " ")
    for tail in (" Regular", " regular"):
        name = name.removesuffix(tail)
    kind = {".png": " (tiles)", ".bdf": " (bitmap)"}.get(p.suffix.lower(), "")
    return name[:26] + kind


def faces(refresh: bool = False) -> dict[str, Face]:
    """Face name -> Face, in the order the font list shows them."""
    global _FACES
    if _FACES is not None and not refresh:
        return _FACES
    found: dict[str, Face] = {DEFAULT_FACE: Face(DEFAULT_FACE, "clacon", FONT_PATH, group="Classic")}

    def add(face: Face) -> None:
        found.setdefault(face.name, face)

    order = ("VGA_8x16", "VGA_9x16", "VGA_8x14", "VGA_9x14", "VGA_9x8", "EGA_8x14", "EGA_9x14", "MDA",
             "CGA.", "CGAthin", "BIOS")
    if OLDSCHOOL_DIR.is_dir():
        files = sorted(OLDSCHOOL_DIR.glob("*.FON"),
                       key=lambda p: (next((i for i, k in enumerate(order) if k in p.stem + "."), 99), p.name))
        for p in files:
            for i, f in enumerate(fon_fonts(p)):
                add(Face(_fon_label(f), "fon", p, i, "BIOS / ROM"))
        cga = OLDSCHOOL_DIR / "Bm437_IBM_CGAthin.FON"
        vga = OLDSCHOOL_DIR / "Bm437_IBM_VGA_8x14.FON"
        if cga.exists():
            add(Face("Dot Matrix FX-80 style", "dots", cga, 0, "Dot matrix printer"))
        if vga.exists():
            add(Face("Dot Matrix NLQ style", "dots", vga, 1, "Dot matrix printer"))
    win = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts"
    for fname, alias in WINDOWS_BITMAP.items():
        p = win / fname
        if p.exists():
            for i, f in enumerate(fon_fonts(p)):
                if f.charset in (0, 255):            # Western ANSI or OEM (code page 437)
                    add(Face(_fon_label(f, alias), "fon", p, i, "Windows bitmap"))
    for folder in (win, local):
        for fname, face in SYSTEM_FONTS.items():
            p = folder / fname
            if p.exists():
                add(Face(face, "ttf", p, group="TrueType"))
    scan = ([local] if str(local) and local.is_dir() else []) + user_font_dirs()
    for folder in scan:
        for p in sorted(folder.iterdir()):
            if not p.is_file():
                continue
            ext, stem = p.suffix.lower(), p.stem.lower()
            if folder == local and not any(h in stem for h in MONO_HINTS):
                continue
            if p.resolve() == FONT_PATH.resolve():
                continue
            group = "Installed" if folder == local else "Yours (fonts folder)"
            if ext in (".ttf", ".otf"):
                add(Face(nice_name(p), "ttf", p, group=group))
            elif ext in (".fon", ".fnt"):
                for i, f in enumerate(fon_fonts(p)):
                    if f.charset in (0, 255):
                        add(Face(_fon_label(f), "fon", p, i, group))
            elif ext in (".bdf", ".png"):
                add(Face(nice_name(p), ext[1:], p, group=group))
    _FACES = found
    return found


# printer dots: an alpha stamp drawn for every pixel of the source ROM font
FX80_DOT = np.array([[70, 190, 70], [190, 255, 190], [70, 190, 70]], np.uint8)
NLQ_DOT = np.array([[255, 150], [150, 60]], np.uint8)


def bitmap_font(face: Face) -> FntFont:
    fonts = fon_fonts(face.path)
    if face.kind == "dots":
        if face.index == 0:            # 9-pin draft look: single-dot CGA strokes, round dots
            return dot_matrix(fonts[0], 3, 4, 4, FX80_DOT, face.name)
        return dot_matrix(fonts[0], 2, 2, 4, NLQ_DOT, face.name)
    return fonts[face.index]


class PilFace:
    """Rasterise one TrueType / OpenType font into w x h cells with Pillow."""

    def __init__(self, path: Path, w: int, h: int, sharp: bool):
        from PIL import ImageFont
        self.w, self.h, self.sharp = w, h, sharp
        probe = ImageFont.truetype(str(path), 100)
        asc, desc = probe.getmetrics()
        scale = min(h / (asc + desc), w / max(1.0, probe.getlength("M")))
        self.font = ImageFont.truetype(str(path), max(4, int(100 * scale)))
        asc, desc = self.font.getmetrics()
        self.top = (h - (asc + desc)) // 2
        self.notdef = self.mask(0x10FFFD)          # what this font draws for a missing glyph

    def mask(self, cp: int) -> np.ndarray:
        from PIL import Image, ImageDraw
        img = Image.new("L", (self.w, self.h), 0)
        draw = ImageDraw.Draw(img)
        if self.sharp:
            draw.fontmode = "1"
        ch = chr(cp)
        x = (self.w - self.font.getlength(ch)) / 2
        draw.text((x, self.top), ch, font=self.font, fill=255)
        return np.asarray(img)

    def tile(self, cp: int) -> np.ndarray | None:
        """RGBA tile, or None when the font doesn't have the glyph."""
        a = self.mask(cp)
        if not a.any() or (self.notdef.any() and np.array_equal(a, self.notdef)):
            return None
        t = np.zeros((self.h, self.w, 4), np.uint8)
        t[..., :3] = 255
        t[..., 3] = a
        return t


# ---------------------------------------------------------------------- tileset builder

class FontManager:
    """Builds the tileset for one face at one size (TrueType) or zoom (bitmap). A face that
    fails to load falls back to Classic Console 16 and leaves the reason in `error`."""

    def __init__(self, face: str = DEFAULT_FACE, size: int | None = None, scale: int = 1, texture: str = ""):
        if face in LEGACY:
            face, size = DEFAULT_FACE, LEGACY[face]
        self.face = face if face in faces() else DEFAULT_FACE
        self.size = int(size or DEFAULT_SIZE)
        if self.size not in SIZES:
            self.size = min(SIZES, key=lambda s: abs(s - self.size))
        self.scale = max(1, min(SCALES[-1], int(scale or 1)))
        self.error = "" if face == self.face or face in LEGACY else f"Font '{face}' not found."
        try:
            self.tileset = self.build()
        except Exception as e:       # broken / unsupported font file -> Classic Console
            self.error = f"Couldn't load '{self.face}': {e}"
            self.face, self.size, self.scale = DEFAULT_FACE, DEFAULT_SIZE, 1
            self.tileset = self.build()
        # map textures ride along on the font's tileset (game/textures.py)
        self.pack, terr = textures.apply(self.tileset, texture)
        self.texture = texture if self.pack is not None else ""
        self.error = self.error or terr

    @property
    def info(self) -> Face:
        return faces()[self.face]

    @property
    def cell(self) -> tuple[int, int]:
        return self.tileset.tile_width, self.tileset.tile_height

    def size_label(self) -> str:
        w, h = self.cell
        if self.info.bitmap:
            return f"{self.scale}x  ({w}x{h})"
        return f"{self.size}  ({w}x{h})"

    def build(self) -> tcod.tileset.Tileset:
        f = self.info
        big = pil = bits = fallback = None
        ydouble = 1
        if f.kind == "png":
            src = tcod.tileset.load_tilesheet(f.path, 16, 16, tcod.tileset.CHARMAP_CP437)   # tcod
        elif f.kind == "bdf":
            src = tcod.tileset.load_bdf(f.path)                                              # tcod
        else:
            src = None
        if f.bitmap:
            bits = bitmap_font(f) if src is None else None
            bw, bh = (bits.width, bits.height) if bits else (src.tile_width, src.tile_height)
            ydouble = 2 if bh / bw < 1.5 else 1        # line-double square-celled fonts
            w, h = bw * self.scale, bh * self.scale * ydouble
        else:
            h = self.size
            w = max(4, h // 2)
        ts = tcod.tileset.Tileset(w, h)
        if f.kind == "clacon":
            if h == 16:
                big = tcod.tileset.load_truetype_font(f.path, 16, 32)   # halved below, lossless
            else:
                src = tcod.tileset.load_truetype_font(f.path, w, h)     # tcod: TrueType loader
        elif f.kind == "ttf":
            try:
                pil = PilFace(f.path, w, h, any(k in f.path.stem.lower() for k in PIXEL_HINTS))
            except ImportError:                                         # no Pillow: tcod's loader
                src = tcod.tileset.load_truetype_font(f.path, w, h)
        if f.kind != "clacon":
            # Classic Console for whatever the face lacks; at 8x16 borrow from the halved 16x32
            half = (w, h) == (8, 16)
            fallback = (tcod.tileset.load_truetype_font(FONT_PATH, *((16, 32) if half else (w, h))), half)

        def put(cp: int, alpha: np.ndarray) -> None:
            tile = np.zeros((h, w, 4), np.uint8)
            tile[..., :3] = 255
            tile[..., 3] = alpha
            ts[cp] = tile

        def zoom(a: np.ndarray) -> np.ndarray:
            s = self.scale
            return a.repeat(s * ydouble, 0).repeat(s, 1)

        for cp in game_glyphs():
            if bits is not None:
                g = bits.glyphs.get(cp)
                if g is not None:
                    put(cp, zoom(g.astype(np.uint8) * 255 if g.dtype == bool else g))
                    continue
            elif src is not None:
                a = src.get_tile(cp)[..., 3]
                if a.any():
                    put(cp, zoom(a) if f.bitmap else a)
                    continue
            elif big is not None:
                a = big.get_tile(cp)[..., 3]
                if a.any():
                    put(cp, a[::2, ::2])
                    continue
            elif pil is not None:
                tile = pil.tile(cp)
                if tile is not None:
                    ts[cp] = tile
                    continue
            if fallback is not None:
                fb, half = fallback
                a = fb.get_tile(cp)[..., 3]
                if a.any():
                    put(cp, a[::2, ::2] if half else a)

        # tcod: exact block elements, so bars, the radar and half-block pixels always join
        tcod.tileset.procedural_block_elements(tileset=ts)
        for ch, arms in BOX.items():
            cp = ord(ch)
            own = f.bitmap and ((bits is not None and cp in bits.glyphs)
                                or (src is not None and src.get_tile(cp)[..., 3].any()))
            if not own:                  # TrueType: always procedural; bitmap: only what's missing
                ts[cp] = _box_tile(w, h, arms)
        return ts
