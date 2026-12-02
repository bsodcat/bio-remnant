"""Texture mode: the map is its own layer under a see-through console - images keep their own
shape, text drawn over the map stays visible, dialogs dim the map, the mouse finds the right cell."""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
import tcod.console
from PIL import Image

from game import config, display, textures
from game import render as R
from game.engine import Engine
from game.ui import game as G
from game.ui.base import App, shade

config.DIR_OVERRIDE = Path(tempfile.mkdtemp(prefix="bio-remnant-test-"))


class FakeContext:
    sdl_window = None

    def change_tileset(self, ts):
        pass


class LayerTests(unittest.TestCase):
    def setUp(self):
        folder = config.user_dir("textures") / "tall"
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        for thing, v in (("wall", 200), ("floor", 60), ("corridor", 90), ("player", 255)):
            img = np.full((32, 16, 4), v, np.uint8)
            img[0, :, :3] = 10                                  # a dark top row, to find edges
            Image.fromarray(img, "RGBA").save(folder / f"{thing}.png")
        self.con = tcod.console.Console(150, 50, order="F")
        self.app = App(FakeContext(), config.Settings(font="Terminal 8x12", texture="tall"), self.con)
        self.app.fonts = display.load_fonts(self.app.settings)
        self.e = Engine(3, "Survivor")
        self.e.alien.arrive_at = 10 ** 9
        self.app.engine = self.e
        self.screen = G.GameScreen(self.app)
        self.app.push(self.screen)

    def tearDown(self):
        R.ZOOM = 1
        R.begin_frame()
        textures.current = None

    def draw(self):
        R.begin_frame()
        self.con.clear()
        self.app.draw(self.con)

    def test_the_map_is_a_layer_in_the_images_shape(self):
        self.screen.set_zoom(2)
        self.draw()
        lay = R.frame_layer()
        self.assertIsNotNone(lay)
        self.assertEqual(lay.cell, (16, 32))
        self.assertEqual((lay.tileset.tile_width, lay.tileset.tile_height), (16, 32))
        img = R.compose(self.con, self.app.fonts.tileset)
        # each map cell is 32x64 screen pixels: the dark top rows repeat every 64 pixels
        cw, ch = self.app.fonts.cell
        col = img[R.VIEW_Y * ch:R.VIEW_Y * ch + 64 * 3, 5].astype(int).sum(-1)
        p = self.e.player
        self.assertEqual(lay.console.rgb["ch"][p.x - lay.origin[0], p.y - lay.origin[1]],
                         self.app.fonts.pack.codes["player"])
        self.assertGreater(len(col), 0)

    def test_text_over_the_map_stays_visible(self):
        self.draw()
        bottom = R.VIEW_Y + R.VIEW_H - 1
        see = R.holes(self.con)
        row = "".join(chr(c) for c in self.con.rgb["ch"][:, bottom] if c < 0x10000)
        self.assertIn("ZOOM 1x", row)
        x = row.index("ZOOM")
        self.assertFalse(see[x, bottom])                         # the label is opaque
        self.assertTrue(see[2, R.VIEW_Y + 2])                    # the map shows through here
        R.finish_frame(self.con)
        self.assertEqual(int(self.con.rgba["bg"][2, R.VIEW_Y + 2][3]), 0)
        self.assertEqual(int(self.con.rgba["bg"][x, bottom][3]), 255)

    def test_dialogs_dim_the_map(self):
        self.draw()
        shade(self.con, 0.4)
        self.assertAlmostEqual(R.frame_layer().veil, 0.4)
        self.assertTrue(R.holes(self.con)[2, R.VIEW_Y + 2])      # still see-through, just darker

    def test_the_mouse_finds_the_cell_under_it(self):
        self.screen.set_zoom(2)
        self.draw()
        p = self.e.player
        cw, ch = self.app.fonts.cell
        x0, y0 = R.camera(self.e)
        # the middle of the player's cell, in fractional console cells
        fx = R.VIEW_X + ((p.x - x0) * 32 + 16) / cw
        fy = R.VIEW_Y + ((p.y - y0) * 64 + 32) / ch
        self.assertEqual(R.screen_to_map(self.e, fx, fy), (p.x, p.y))
        self.assertEqual(R.screen_to_map(self.e, fx + 32 / cw, fy), (p.x + 1, p.y))
        # map_to_screen: the console cell holding the map cell's top-left pixel
        s = R.map_to_screen(self.e, p.x, p.y)
        top = R.VIEW_Y + (p.y - y0) * 64 / ch
        self.assertEqual(s[1], int(top))
        self.assertEqual(R.screen_to_map(self.e, s[0] + 0.99, top + 0.01), (p.x, p.y))


if __name__ == "__main__":
    unittest.main()
