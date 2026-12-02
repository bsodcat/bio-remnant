"""Map texture packs: your own image for each thing on the map; menus and text keep the font.

A pack is a folder in the `textures` folder next to the game, holding one .png per thing,
named after it - `wall.png`, `door_closed.png`, `locker.png`, `remnant.png`, `medkit.png`...
(THINGS below lists every name; `python tools/texture_pack.py --list` prints them). Anything
without an image keeps its font glyph. Choose a pack in Options > Display > Map textures.

    size           any size and shape - 16x16, 24x24, 16x32... - but every image in a pack
                   should be the same size (odd ones out are scaled to the most common). The
                   map is drawn on its own grid of that size, never the font's cell shape, so
                   nothing is stretched: each texture pixel is a whole number of screen pixels
                   (1x-4x, the zoom), always nearest neighbour
    transparency   the image's alpha channel; or magenta (255, 0, 255) as the key colour;
                   or, for a plain black-and-white (grey) image, brightness. A solid image in
                   colour is drawn as it is, filling its cell
    colour         Options > Display > Texture colours (config.TEXTURE_COLORS). "Game tint":
                   images are tinted by the game's colours and lighting (tcod multiplies tile
                   RGB by the cell's foreground), so draw them white / grey. "Own + lighting"
                   and "Own, unlit": the images keep their own colours - the foreground is set
                   to a plain grey (render.own_colours), only darkening them by the light, or
                   not at all where you can see. Remembered cells are dimmed in every mode.

How it's drawn: with a pack on, the map is a layer of its own (render.draw_map): a small
console, one cell per map cell, drawn with map_tileset() - a tileset whose tiles are the
pack's image size, holding every image at its own codepoint (PUA + its index in THINGS) plus
the font's glyphs fitted into that shape for things without art. present.Presenter scales it
into the map area by whole numbers and draws the ordinary text console over it, transparent
where the map shows through.

tcod features used here:
    tcod.tileset.Tileset         - the map layer's own tileset, at the pack's tile size
    Tileset.get_tile / __setitem__
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import tcod.tileset

PUA = 0xF0000
EXTS = (".png",)


def _tile_things() -> list[tuple[str, str, int]]:
    """(file name, description, tile id) for every map tile type, named after its constant."""
    from . import tiles as T
    seen: dict[int, str] = {}
    for k, v in vars(T).items():
        if k.isupper() and isinstance(v, int) and not isinstance(v, bool) and v in T.NAMES:
            seen.setdefault(v, k.lower())
    return [(name, T.NAMES[tid], tid) for tid, name in sorted(seen.items()) if name != "void"]


def _other_things() -> list[tuple[str, str]]:
    from .items import ITEMS
    return ([("duct", "crawlspace duct, from inside"), ("duct_seen", "a duct you've crawled through"),
             ("player", "you"), ("remnant", "the Remnant"), ("drone", "custodian drone"),
             ("drone_dead", "a wrecked drone"), ("body", "a body"), ("fire", "flames"),
             ("fire2", "flames, second frame")]
            + [(kind, f"item: {d.name}") for kind, d in ITEMS.items()])


TILE_THINGS = _tile_things()
THINGS: list[tuple[str, str]] = [(n, d) for n, d, _ in TILE_THINGS] + _other_things()
INDEX = {name: i for i, (name, _) in enumerate(THINGS)}


def code(name: str) -> int:
    return PUA + INDEX[name]


@dataclass
class Pack:
    name: str
    size: tuple[int, int]                     # the pack's image size (w, h)
    codes: dict[str, int] = field(default_factory=dict)        # thing -> codepoint, if it has art
    tile_codes: np.ndarray | None = None      # by tile id: codepoint, or 0 for the font glyph
    unknown: list[str] = field(default_factory=list)            # files that name nothing


# the pack in use (set by display.load_fonts / title.apply_font), and its full-size art by
# codepoint, so zoom (game/zoom.py) cuts its enlarged pieces from the original pixels
current: Pack | None = None
sources: dict[int, np.ndarray] = {}


def seed_samples() -> None:
    """Copy the packs bundled with the game (tools/texture_pack.py's "derelict") into the
    player's textures folder when they're missing, so an exe has one to pick from the start."""
    import shutil
    import sys
    bundled = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "textures"
    dest = folders()[0]
    if not bundled.is_dir() or bundled.resolve() == dest.resolve():
        return
    for pack in bundled.iterdir():
        try:
            if pack.is_dir() and not (dest / pack.name).exists():
                shutil.copytree(pack, dest / pack.name)
        except OSError:
            pass


def folders() -> list[Path]:
    from .config import user_dir
    return [user_dir("textures")]


def packs() -> dict[str, Path]:
    """Pack name (folder name) -> folder, for folders holding at least one image; rescanned on
    every call."""
    found: dict[str, Path] = {}
    for folder in folders():
        try:
            subs = sorted(folder.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for p in subs:
            if p.is_dir() and any(f.suffix.lower() in EXTS for f in p.iterdir()):
                found.setdefault(p.name, p)
    return found


def _rgba(path: Path) -> np.ndarray:
    """The image as RGBA, with transparency worked out (see the module notes)."""
    from PIL import Image
    with Image.open(path) as im:
        has_alpha = im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info
        a = np.array(im.convert("RGBA"))
    if has_alpha and (a[..., 3] < 255).any():
        return a
    rgb = a[..., :3].astype(np.int32)
    key = (rgb[..., 0] == 255) & (rgb[..., 1] == 0) & (rgb[..., 2] == 255)
    if key.any():
        a[key] = 0
        return a
    if not ((rgb[..., 0] == rgb[..., 1]) & (rgb[..., 1] == rgb[..., 2])).all():
        return a                                # coloured and solid: drawn as it is
    # no alpha, no key colour, no colour: a white-on-black image, so brightness is coverage
    lum =(rgb[..., 0] * 299 + rgb[..., 1] * 587 + rgb[..., 2] * 114) // 1000
    out = np.zeros_like(a)
    out[..., :3] = 255
    out[..., 3] = lum.astype(np.uint8)
    return out


def nearest(tile: np.ndarray, w: int, h: int) -> np.ndarray:
    """Scale an RGBA tile to w x h by nearest neighbour - every output pixel is one source pixel,
    never a blend, so tiles stay crisp at any size (no bilinear smearing)."""
    th, tw = tile.shape[:2]
    if (tw, th) == (w, h):
        return np.ascontiguousarray(tile)
    rows = (np.arange(h) * th) // h                 # the source pixel under each output pixel's
    cols = (np.arange(w) * tw) // w                 # top-left; whole-number zooms repeat exactly
    return np.ascontiguousarray(tile[rows][:, cols])


def load(folder: Path) -> tuple[dict[str, np.ndarray], tuple[int, int], list[str]]:
    """({thing: RGBA image}, the pack's image size, unknown file names). Images that differ
    from the most common size are scaled to it."""
    art: dict[str, np.ndarray] = {}
    unknown = []
    for f in sorted(folder.iterdir()):
        if f.suffix.lower() not in EXTS:
            continue
        name = f.stem.lower()
        if name not in INDEX:
            unknown.append(f.name)
            continue
        img = _rgba(f)
        if img.shape[0] < 2 or img.shape[1] < 2:
            raise ValueError(f"{f.name} is too small")
        art[name] = img
    if not art:
        raise ValueError("no images named after anything on the map")
    size = Counter((a.shape[1], a.shape[0]) for a in art.values()).most_common(1)[0][0]
    art = {k: nearest(a, *size) for k, a in art.items()}
    return art, size, unknown


def apply(ts: tcod.tileset.Tileset, name: str) -> tuple[Pack | None, str]:
    """Load pack `name` for the font tileset `ts`. Returns (the Pack, or None; an error)."""
    sources.clear()
    if not name:
        return None, ""
    path = packs().get(name)
    if path is None:
        return None, f"Texture pack '{name}' not found."
    try:
        art, size, unknown = load(path)
    except Exception as e:                  # a broken pack just means no textures
        return None, f"Couldn't load textures '{name}': {e}"
    from . import tiles as T
    pack = Pack(name, size, unknown=unknown)
    for thing, img in art.items():
        cp = code(thing)
        sources[cp] = img
        pack.codes[thing] = cp
    pack.tile_codes = np.zeros(len(T.NAMES), np.int32)
    for thing, _, tid in TILE_THINGS:
        pack.tile_codes[tid] = pack.codes.get(thing, 0)
    return pack, ""


# ---------------------------------------------------------------------- drawing helpers

def glyph(thing: str, ch: str) -> str:
    """The character to draw for `thing`: its texture if the pack has one, else `ch`."""
    if current is None:
        return ch
    cp = current.codes.get(thing)
    return chr(cp) if cp else ch


def tile_glyphs(tiles: np.ndarray, ch: np.ndarray) -> np.ndarray:
    """Map glyphs for an array of tile ids: textures where the pack has them."""
    if current is None:
        return ch
    codes = current.tile_codes[tiles]
    return np.where(codes > 0, codes, ch)


_map_ts: tuple | None = None


def map_tileset(font: tcod.tileset.Tileset) -> tcod.tileset.Tileset:
    """The map layer's tileset: tiles the size of the pack's images, holding each image as drawn
    and every font glyph fitted to that shape - letters and symbols scaled up by whole numbers
    and centred, walls / pipes / shading stretched to the edges so they still join. Built once
    per font and pack."""
    global _map_ts
    from .fonts import game_glyphs
    from .zoom import fills_cell
    key = (id(font), id(current))
    if _map_ts is not None and _map_ts[0] == key:
        return _map_ts[1]
    tw, th = current.size
    cw, ch = font.tile_width, font.tile_height
    ts = tcod.tileset.Tileset(tw, th)
    s = min(tw // cw, th // ch)
    for cp in sorted(set(game_glyphs()) | {0x20}):
        g = font.get_tile(cp)
        if fills_cell(cp):
            ts[cp] = nearest(g, tw, th)
            continue
        if s >= 1:
            g = g.repeat(s, 0).repeat(s, 1)
        else:                                            # tiles smaller than the font: shrink
            f = min(tw / cw, th / ch)
            g = nearest(g, max(1, int(cw * f)), max(1, int(ch * f)))
        tile = np.zeros((th, tw, 4), np.uint8)
        oy, ox = (th - g.shape[0]) // 2, (tw - g.shape[1]) // 2
        tile[oy:oy + g.shape[0], ox:ox + g.shape[1]] = g
        ts[cp] = tile
    for cp, img in sources.items():
        ts[cp] = img
    _map_ts = (key, ts)
    return ts
