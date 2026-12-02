"""Deck A's dorm wing: a named hall lined with crew cabins, every one reachable."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np
import tcod.path

from game import config, shipgen
from game import tiles as T

config.DIR_OVERRIDE = Path(tempfile.mkdtemp(prefix="bio-remnant-test-"))


class DormTests(unittest.TestCase):
    def test_cabins_on_many_ships(self):
        for seed in range(8):
            ship, info = shipgen.generate(seed, "Hardened")
            d = ship.decks["A"]
            with self.subTest(seed=seed):
                self.assertIn("Crew Dorms", d.area_names)
                cabins = [r for r in d.rooms if r.kind == "cabin"]
                self.assertGreaterEqual(len(cabins), 10)
                surnames = {n.split()[-1] for n in info["crew"].values()}
                for r in cabins:
                    self.assertTrue(r.doors, r.name)
                    self.assertTrue(r.name.endswith("Cabin") or r.name.startswith("Spare"), r.name)
                    if r.name.endswith("'s Cabin"):
                        self.assertIn(r.name[:-len("'s Cabin")], surnames)
                    self.assertTrue(any(d.tiles[c] == T.BUNK for c in r.cells()), r.name)
                # every cabin door opens onto floor reachable from the deck's lift
                cost = d.floor_cost(crouch_cost=3)
                for door in d.doors.values():
                    cost[door.x, door.y] = 1 if door.lock == "none" else 0
                dist = tcod.path.maxarray((d.w, d.h), np.int32)
                dist[d.arrive["B"]] = 0
                tcod.path.dijkstra2d(dist, cost, 2, 3, out=dist)
                for r in cabins:
                    self.assertTrue(any(dist[c] < np.iinfo(np.int32).max for c in r.cells()), r.name)


if __name__ == "__main__":
    unittest.main()
