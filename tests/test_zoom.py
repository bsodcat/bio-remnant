"""Map zoom: the view shows fewer, bigger cells; mouse mapping, the indicator and reset."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import tcod.console
import tcod.event

from game import config, display
from game import render as R
from game import zoom
from game.engine import Engine
from game.ui import game as G
from game.ui.base import App

config.DIR_OVERRIDE = Path(tempfile.mkdtemp(prefix="bio-remnant-test-"))


class FakeContext:
    sdl_window = None

    def change_tileset(self, ts):
        pass


def wheel(app, up: bool, pos):
    """A wheel notch with the mouse at pos (the game falls back to the last mouse position)."""
    app.mouse = pos
    ev = tcod.event.MouseWheel(x=0, y=1 if up else -1, flipped=False)
    ev.position = tcod.event.Point(float(pos[0]), float(pos[1]))
    return ev


class ZoomTests(unittest.TestCase):
    def setUp(self):
        self.con = tcod.console.Console(150, 50, order="F")
        self.app = App(FakeContext(), config.Settings(), self.con)
        self.app.fonts = display.load_fonts(self.app.settings)
        self.e = Engine(3, "Survivor")
        self.e.alien.arrive_at = 10 ** 9
        self.app.engine = self.e
        self.screen = G.GameScreen(self.app)
        self.app.push(self.screen)

    def tearDown(self):
        R.ZOOM = 1

    def draw(self):
        self.con.clear()
        self.app.draw(self.con)

    def text_row(self, y):
        return "".join(chr(c) for c in self.con.rgb["ch"][:, y] if c < 0x10000)

    def test_wheel_zooms_and_mapping_follows(self):
        p = self.e.player
        mid = (R.VIEW_X + 40, R.VIEW_Y + 10)
        self.screen.on_event(wheel(self.app, True, mid))
        self.assertEqual(R.ZOOM, 2)
        self.assertEqual(self.app.settings.zoom, 2)
        s = R.map_to_screen(self.e, p.x, p.y)
        self.assertEqual(R.screen_to_map(self.e, *s), (p.x, p.y))
        self.assertEqual(R.screen_to_map(self.e, s[0] + 1, s[1] + 1), (p.x, p.y))   # same block
        for _ in range(5):
            self.screen.on_event(wheel(self.app, True, mid))
        self.assertEqual(R.ZOOM, 4)                                 # capped
        self.screen.on_event(wheel(self.app, False, mid))
        self.assertEqual(R.ZOOM, 3)

    def test_zoomed_map_draws_big_glyphs(self):
        self.screen.set_zoom(2)
        self.draw()
        p = self.e.player
        sx, sy = R.map_to_screen(self.e, p.x, p.y)
        block = self.con.rgb["ch"][sx:sx + 2, sy:sy + 2]
        self.assertTrue((block >= zoom.BASE).all())                 # the @, in four pieces
        tile = self.app.fonts.tileset.get_tile(int(block[0, 0]))
        self.assertEqual(tile.shape[:2], (16, 8))

    def test_indicator_and_reset_button(self):
        self.draw()
        bottom = R.VIEW_Y + R.VIEW_H - 1
        self.assertIn("ZOOM 1x", self.text_row(bottom))
        self.screen.set_zoom(3)
        self.draw()
        self.assertIn("ZOOM 3x", self.text_row(bottom))
        self.assertIn("RESET", self.text_row(bottom))
        x, y, w, h = self.screen.zoom_reset
        self.screen.click((x + 1, y), tcod.event.MouseButton.LEFT)
        self.assertEqual(R.ZOOM, 1)
        self.screen.set_zoom(2)
        key = tcod.event.KeyDown(scancode=tcod.event.Scancode.A, sym=tcod.event.KeySym.N0,
                                 mod=tcod.event.Modifier.NONE, pressed=True)
        self.screen.on_event(key)
        self.assertEqual(R.ZOOM, 1)

    def test_wheel_over_the_log_still_scrolls(self):
        self.screen.on_event(wheel(self.app, True, (5, R.LOG_Y + 3)))
        self.assertEqual(R.ZOOM, 1)


if __name__ == "__main__":
    unittest.main()
