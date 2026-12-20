"""The motion tracker is either on the orderly in the start room or on the floor of an open room
on Deck B. Never both, never behind a lock, never in a vent-only hideout."""
from __future__ import annotations

import unittest

from game.shipgen import generate


class TrackerPlacementTests(unittest.TestCase):
    def test_one_reachable_tracker_per_ship(self):
        on_body = on_floor = 0
        for seed in range(30):
            ship, _ = generate(seed)
            trackers = sum(k == "tracker" for d in ship.decks.values() for c in d.containers for k, _ in c.contents)
            trackers += sum(i.kind == "tracker" for d in ship.decks.values() for i in d.items)
            self.assertEqual(trackers, 1, f"seed {seed}")
            b = ship.decks["B"]
            body = next(c for c in b.containers if any(k == "splicer" for k, _ in c.contents))
            if any(k == "tracker" for k, _ in body.contents):
                on_body += 1
                continue
            item = next(i for i in b.items if i.kind == "tracker")
            room = next(r for r in b.rooms if (item.x, item.y) in set(r.cells()))
            self.assertEqual((room.lock, room.tag), ("none", ""), f"seed {seed}: {room.name}")
            on_floor += 1
        self.assertTrue(on_body and on_floor, (on_body, on_floor))     # both outcomes happen


if __name__ == "__main__":
    unittest.main()
