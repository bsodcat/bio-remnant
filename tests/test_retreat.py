"""A flamethrower burst drives the Remnant off for a good while, and it keeps its distance."""
from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

from game import ai, config
from game.engine import Engine
from game.entities import RETREAT, ROAM

config.DIR_OVERRIDE = Path(tempfile.mkdtemp(prefix="bio-remnant-test-"))


def burned():
    e = Engine(4242, "Hardened")
    a = e.alien
    a.deck, a.layer, a.state = e.deck_letter, 0, ROAM
    a.x, a.y = e.player.x, e.player.y
    ai.scare(e)
    return e, a


class RetreatTests(unittest.TestCase):
    def test_it_stays_away_long(self):
        e, a = burned()
        self.assertEqual(a.state, RETREAT)
        self.assertGreaterEqual(a.until - e.time, ai.RETREAT_TIME[0])

    def test_it_moves_off_when_you_follow(self):
        e, a = burned()
        p = e.player
        ai._alien_turn(e, a)
        first = a.target
        self.assertEqual(first[0], 1)
        # walk the player right up to its hiding vent
        p.x, p.y = first[1], first[2]
        a.next_act = e.time
        ai._alien_turn(e, a)
        self.assertNotEqual(a.target, first)
        self.assertGreaterEqual(math.hypot(a.target[1] - p.x, a.target[2] - p.y), ai.RETREAT_KEEP)


if __name__ == "__main__":
    unittest.main()
