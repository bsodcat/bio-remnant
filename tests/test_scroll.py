"""Text too long for its box scrolls instead of being cut off."""
from __future__ import annotations

import unittest

from game.ui import scroll
from game.ui.base import MenuList


class ScrollTests(unittest.TestCase):
    def setUp(self):
        real = scroll.clock
        self.addCleanup(setattr, scroll, "clock", real)

    def seen(self, text, width):
        out = []
        for tick in range(400):
            scroll.clock = lambda t=tick * 0.1: t
            out.append(scroll.marquee(text, width))
        return out

    def test_short_text_is_left_alone(self):
        self.assertEqual(scroll.marquee("airlock", 20), "airlock")

    def test_both_ends_are_shown_and_the_timestamp_stays(self):
        text = "2291.219 23:55 Captain Lindqvist - all hands"
        frames = self.seen(text, 30)
        self.assertTrue(all(len(f) == 30 and f.startswith("2291.219 23:55 ") for f in frames))
        self.assertTrue(any(f.endswith("Captain Lindqvi") for f in frames))
        self.assertTrue(any(f.endswith("- all hands") for f in frames))

    def test_lines_roll_to_the_last_one(self):
        shown = set()
        for tick in range(200):
            scroll.clock = lambda t=tick * 0.2: t
            shown.update(scroll.window(list("abcdef"), 2))
        self.assertEqual(shown, set("abcdef"))

    def test_long_value_keeps_its_arrows(self):
        value = MenuList.fit_right("◄ A Font With A Very Long Name Indeed ►", 40)
        self.assertEqual(len(value), 24)
        self.assertTrue(value.startswith("◄ ") and value.endswith(" ►"))


if __name__ == "__main__":
    unittest.main()
