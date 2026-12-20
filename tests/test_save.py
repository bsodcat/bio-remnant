"""Saves belong to a playthrough: dying offers to reload only a save this run wrote, never one
left by an earlier run (bug: a new game that hadn't saved yet could reload the old run's save)."""
from __future__ import annotations

import pickle
import tempfile
import unittest
import zlib
from pathlib import Path

import tcod.console

from game import config, save
from game.engine import Engine
from game.ui import menus
from game.ui.base import App

config.DIR_OVERRIDE = Path(tempfile.mkdtemp(prefix="bio-remnant-test-"))


class FakeContext:
    sdl_window = None

    def change_tileset(self, ts):
        pass


def death_rows(engine) -> list[str]:
    app = App(FakeContext(), config.Settings(), tcod.console.Console(150, 50, order="F"))
    app.engine = engine
    return [r.key for r in menus.DeathScreen(app).menu.rows]


class SaveOwnershipTests(unittest.TestCase):
    def setUp(self):
        save.delete()

    def tearDown(self):
        save.delete()

    def test_a_new_run_cannot_reload_an_old_runs_save(self):
        old = Engine(3, "Survivor")
        self.assertTrue(save.save(old))
        self.assertTrue(save.belongs_to(old))
        self.assertIn("load", death_rows(old))

        new = Engine(5, "Survivor")                         # new game, no save of its own yet
        self.assertTrue(save.exists())                       # the old one is still on disk...
        self.assertFalse(save.belongs_to(new))
        self.assertNotIn("load", death_rows(new))            # ...but dying doesn't offer it

        again = Engine(3, "Survivor")                        # restarting the same ship is a new run
        self.assertNotIn("load", death_rows(again))

        self.assertTrue(save.save(new))                      # once it saves, it's offered
        self.assertIn("load", death_rows(new))
        self.assertNotIn("load", death_rows(old))

    def test_a_loaded_run_keeps_its_id(self):
        e = Engine(3, "Survivor")
        save.save(e)
        back = save.load()
        self.assertEqual(back.run_id, e.run_id)
        self.assertTrue(save.belongs_to(back))
        self.assertIn("load", death_rows(back))

    def test_saves_from_before_run_ids_still_load(self):
        e = Engine(3, "Survivor")
        del e.run_id
        save.path().write_bytes(save.OLD_MAGIC + zlib.compress(pickle.dumps(e), 6))
        self.assertEqual(save.saved_run(), save.LEGACY)
        back = save.load()
        self.assertIsNotNone(back)
        self.assertEqual(back.run_id, save.LEGACY)
        self.assertIn("load", death_rows(back))              # continued from it: still its run
        self.assertNotIn("load", death_rows(Engine(5, "Survivor")))
        save.save(back)                                      # rewritten in the new format
        self.assertTrue(save.path().read_bytes().startswith(save.MAGIC))
        self.assertTrue(save.belongs_to(save.load()))


if __name__ == "__main__":
    unittest.main()
