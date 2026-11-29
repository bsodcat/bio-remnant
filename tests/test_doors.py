"""A door you shut holds the Remnant for a while, then it's wrecked for good."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from game import ai, config
from game import tiles as T
from game.engine import Engine
from game.entities import HUNT

config.DIR_OVERRIDE = Path(tempfile.mkdtemp(prefix="bio-remnant-test-"))


def setup_door(difficulty="Hardened"):
    """An unlocked door with the player on one side and the Remnant on the other."""
    e = Engine(4242, difficulty)
    d = e.deck
    for door in d.doors.values():
        for dx, dy in ((1, 0), (0, 1)):
            a, b = (door.x - dx, door.y - dy), (door.x + dx, door.y + dy)
            if door.lock == "none" and all(d.walkable(*c) and not d.door_at(*c) for c in (a, b)):
                d.set_door(door, True)
                e.player.x, e.player.y = a
                e.player.in_vent, e.player.facing = False, (dx, dy)
                al = e.alien
                al.deck, al.layer, al.state = e.deck_letter, 0, HUNT
                al.x, al.y = b
                al.target, al.path = (0, door.x - dx, door.y - dy), []
                return e, door
    raise AssertionError("no suitable door")


class DoorTests(unittest.TestCase):
    def batter_down(self, difficulty):
        e, door = setup_door(difficulty)
        e.deck.set_door(door, False)
        door.barred = True
        al, turns, start = e.alien, 0, e.time
        while not door.broken:
            al.target, al.path = (0, e.player.x, e.player.y), []
            self.assertTrue(ai.step_along(e, al))
            self.assertNotEqual((al.x, al.y), (door.x, door.y))       # held on the far side
            turns += 1
            self.assertLess(turns, 30)
        return e, door, turns

    def test_easier_difficulties_hold_longer(self):
        turns = {name: self.batter_down(name)[2] for name in ai.DOOR_BLOWS}
        self.assertEqual(turns, {n: b + 1 for n, b in ai.DOOR_BLOWS.items()})
        self.assertGreater(turns["Survivor"], turns["Hardened"])
        self.assertGreater(turns["Hardened"], turns["Nightmare"])

    def test_a_wrecked_door_never_closes(self):
        e, door, _ = self.batter_down("Hardened")
        self.assertEqual(e.deck.tiles[door.x, door.y], T.DOOR_BROKEN)
        self.assertTrue(e.deck.walkable(door.x, door.y))
        self.assertFalse(e.close_door())
        self.assertIn("wrecked", e.messages[-1].text)
        self.assertFalse(e.interact((door.x, door.y)))
        e.deck.set_door(door, False)
        self.assertTrue(door.is_open)
        self.assertEqual(e.deck.tiles[door.x, door.y], T.DOOR_BROKEN)

    def test_closing_bars_it_and_the_blows_take_time(self):
        e, door = setup_door()
        e.alien.state, e.alien.next_act = "roam", e.time + 10_000     # keep it out of the way
        self.assertTrue(e.close_door())
        self.assertTrue(door.barred)
        al = e.alien
        al.state, al.target, al.path, al.linger = HUNT, (0, e.player.x, e.player.y), [], 0
        al.until = e.time + 60
        ai.alien_act(e, al)
        self.assertEqual(door.blows, 1)
        self.assertEqual(al.next_act, e.time + ai.BLOW_TICKS)

    def test_other_closed_doors_just_open(self):
        e, door = setup_door()
        e.deck.set_door(door, False)                                  # not by the player
        self.assertTrue(ai.step_along(e, e.alien))
        self.assertTrue(door.is_open)
        self.assertFalse(door.broken)


if __name__ == "__main__":
    unittest.main()
