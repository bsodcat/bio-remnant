"""Map zoom (mouse wheel over the map; 0 or the on-screen button resets it), and wide map cells.

The console stays 150 x 50, so this is done in console space: each map cell is drawn as a
block of bw x bh console cells. bh is the zoom level; bw is the zoom times the texture pack's
span (2 for square images in 8x16 cells, so they stay square). Every glyph the map can show
gets bw*bh pieces added to the font's tileset (Unicode private use plane 16): textures are cut
from their full-size art, font glyphs are scaled up whole and centered (block and box-drawing
glyphs stretch to fill, so walls and pipes still join). All of it nearest neighbor.

Because the result is ordinary console cells, everything drawn over it - tooltips, the
context menu, aiming, the CRT shader, headless screenshots - works unchanged, and
render.screen_to_map just divides by the block size.

tcod features used here:
    Tileset.get_tile / Tileset.__setitem__   - reading glyphs and adding the enlarged pieces
"""
from __future__ import annotations

import numpy as np
import tcod.tileset

LEVELS = (1, 2, 3, 4)
BASE = 0x100000                      # Supplementary Private Use Area-B
LIMIT = 0x10FFFD


def fills_cell(cp: int) -> bool:
    """Glyphs that must reach the cell edges (walls, pipes, shading) - stretched, not centered."""
    from .fonts import BOX
    return 0x2580 <= cp <= 0x259F or chr(cp) in BOX


class Pieces:
    """The enlarged glyph pieces for one tileset, built a block shape at a time on first use."""

    def __init__(self, tileset: tcod.tileset.Tileset, glyphs):
        self.tileset = tileset
        self.cps = np.array(sorted(set(int(c) for c in glyphs) | {0x20}), np.int64)
        self.base: dict[tuple[int, int], int] = {}          # block shape -> first codepoint
        self.next = BASE

    def ensure(self, bw: int, bh: int) -> None:
        if (bw, bh) == (1, 1) or (bw, bh) in self.base:
            return
        if self.next + len(self.cps) * bw * bh > LIMIT:      # out of codepoints: start over
            self.base.clear()
            self.next = BASE
        from . import textures
        self.base[(bw, bh)] = self.next
        self.next += len(self.cps) * bw * bh
        ts = self.tileset
        h, w = ts.tile_height, ts.tile_width
        for i, cp in enumerate(self.cps.tolist()):
            src = textures.sources.get(cp)
            if src is not None:          # a texture: cut from the full-size art
                big = textures.nearest(src, w * bw, h * bh)
            elif fills_cell(cp):         # walls, pipes, shading: stretch to the block
                big = ts.get_tile(cp).repeat(bh, 0).repeat(bw, 1)
            else:                        # a letter or symbol: scaled up whole, centered
                s = min(bw, bh)
                g = ts.get_tile(cp).repeat(s, 0).repeat(s, 1)
                big = np.zeros((h * bh, w * bw, 4), np.uint8)
                ox, oy = (w * bw - g.shape[1]) // 2, (h * bh - g.shape[0]) // 2
                big[oy:oy + g.shape[0], ox:ox + g.shape[1]] = g
            for bx in range(bw):
                for by in range(bh):
                    ts[self.code(i, bw, bh, bx, by)] = np.ascontiguousarray(
                        big[by * h:(by + 1) * h, bx * w:(bx + 1) * w])

    def code(self, index: int, bw: int, bh: int, bx: int, by: int) -> int:
        return self.base[(bw, bh)] + index * bw * bh + by * bw + bx

    def expand(self, src: np.ndarray, dst: np.ndarray, bw: int, bh: int) -> None:
        """Write the small map `src` (a console.rgb slice, [x, y]) into `dst`, each cell as a
        bw x bh block."""
        self.ensure(bw, bh)
        ch = src["ch"].astype(np.int64)
        idx = np.searchsorted(self.cps, ch)
        idx = np.clip(idx, 0, len(self.cps) - 1)
        known = self.cps[idx] == ch
        space = int(np.searchsorted(self.cps, 0x20))
        idx = np.where(known, idx, space)                          # anything unexpected: blank
        first = self.base[(bw, bh)]
        for bx in range(bw):
            for by in range(bh):
                part = dst[bx::bw, by::bh]
                w, h = part.shape
                part["ch"] = first + idx[:w, :h] * bw * bh + by * bw + bx
                part["fg"] = src["fg"][:w, :h]
                part["bg"] = src["bg"][:w, :h]


_pieces: Pieces | None = None


def pieces(tileset: tcod.tileset.Tileset) -> Pieces:
    """The Pieces for this tileset (rebuilt when the font or the texture pack changes)."""
    global _pieces
    if _pieces is None or _pieces.tileset is not tileset:
        from . import textures
        from .fonts import game_glyphs
        glyphs = set(game_glyphs())
        if textures.current is not None:
            glyphs |= set(textures.current.codes.values())
        _pieces = Pieces(tileset, glyphs)
    return _pieces


def step(z: int, by: int) -> int:
    i = LEVELS.index(z) if z in LEVELS else 0
    return LEVELS[max(0, min(len(LEVELS) - 1, i + by))]
