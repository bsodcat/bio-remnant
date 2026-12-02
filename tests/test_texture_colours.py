"""Options > Display > Texture colours: a pack's images can keep their own colours instead of
being tinted by the game's palette."""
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
from game.ui.base import App

config.DIR_OVERRIDE = Path(tempfile.mkdtemp(prefix="bio-remnant-test-"))

RED = (230, 20, 20)


class FakeContext:
    sdl_window = None

    def change_tileset(self, ts):
        pass


class TextureColourTests(unittest.TestCase):
    def setUp(self):
        folder = config.user_dir("textures") / "painted"
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        for thing, col in (("wall", (40, 90, 200)), ("floor", (60, 60, 60)), ("corridor", (90, 70, 40)),
                           ("player", RED)):
            img = np.zeros((16, 16, 4), np.uint8)
            img[..., :3] = col
            img[..., 3] = 255
            Image.fromarray(img, "RGBA").save(folder / f"{thing}.png")
        self.con = tcod.console.Console(150, 50, order="F")

    def frame(self, mode: str, crouch: bool = False):
        settings = config.Settings(font="Terminal 8x12", texture="painted", texture_colors=mode)
        app = App(FakeContext(), settings, self.con)
        app.fonts = display.load_fonts(settings)
        e = Engine(3, "Survivor")
        e.alien.arrive_at = 10 ** 9
        e.player.stance = "sneak" if crouch else "walk"
        app.engine = e
        app.push(G.GameScreen(app))
        R.begin_frame()
        self.con.clear()
        app.draw(self.con)
        lay = R.frame_layer()
        p = e.player
        cell = lay.console.rgb[p.x - lay.origin[0], p.y - lay.origin[1]]
        return lay, cell

    def tearDown(self):
        R.begin_frame()
        textures.current = None

    def test_game_tint_colours_the_image(self):
        lay, _ = self.frame("game")
        rgb = lay.console.rgb
        fg = rgb["fg"][rgb["ch"] >= textures.PUA].astype(int)
        tinted = (fg[:, 0] != fg[:, 1]) | (fg[:, 1] != fg[:, 2])
        self.assertTrue(tinted.any())                     # the palette still colours the map

    def test_own_colours_keep_the_images_hue(self):
        for mode in ("lit", "flat"):
            lay, cell = self.frame(mode)
            fg = cell["fg"]
            self.assertTrue(fg[0] == fg[1] == fg[2] > 0, (mode, fg))      # plain grey: no tint
            tile = lay.tileset.get_tile(int(cell["ch"]))
            self.assertEqual(tuple(tile[8, 8, :3]), RED)                   # the image's own red
        _, flat = self.frame("flat")
        self.assertEqual(int(flat["fg"][0]), 255)                          # full brightness

    def test_crouching_still_dims_you(self):
        _, up = self.frame("flat")
        _, low = self.frame("flat", crouch=True)
        self.assertLess(int(low["fg"][0]), int(up["fg"][0]))

    def test_remembered_cells_stay_dim(self):
        lay, _ = self.frame("flat")
        art = lay.console.rgb["ch"] >= textures.PUA
        fg = lay.console.rgb["fg"][..., 0][art]
        self.assertIn(255, fg)
        self.assertTrue(((fg == 255) | (fg <= int(255 * R.MEMORY_SHADE))).all())


if __name__ == "__main__":
    unittest.main()
