"""TextView.end: where a terminal's blinking cursor goes - right after the last character typed."""
from __future__ import annotations

import unittest

import tcod.console

from game.ui.base import TextView


def view(text, w=20):
    v = TextView()
    v.set(text, w)
    return v


class CursorTests(unittest.TestCase):
    def setUp(self):
        self.con = tcod.console.Console(40, 20, order="F")

    def test_follows_the_typing(self):
        v = view("hello world\nsecond line")
        v.draw(self.con, 2, 3, 20, 10, chars=3)
        self.assertEqual(v.end, (5, 3))                 # after "hel"
        v.draw(self.con, 2, 3, 20, 10, chars=15)
        self.assertEqual(v.end, (5, 4))                 # "hello world\nsec"

    def test_sits_after_the_last_line_when_done(self):
        v = view("hello world\nlast")
        v.draw(self.con, 2, 3, 20, 10, chars=10 ** 6)
        self.assertEqual(v.end, (6, 4))
        v.draw(self.con, 2, 3, 20, 10)                  # no typing at all
        self.assertEqual(v.end, (6, 4))

    def test_blank_line_while_typing(self):
        v = view("title\n\nbody")
        v.draw(self.con, 0, 0, 20, 10, chars=7)         # "title\n" + the blank line's newline
        self.assertEqual(v.end, (0, 2))

    def test_hidden_when_the_end_is_scrolled_off(self):
        v = view("\n".join(f"line {i}" for i in range(30)))
        v.draw(self.con, 0, 0, 20, 5)
        self.assertIsNone(v.end)
        v.scroll = 25
        v.draw(self.con, 0, 0, 20, 5)
        self.assertEqual(v.end, (7, 4))

    def test_a_full_line_wraps_the_cursor(self):
        v = view("x" * 10, w=10)
        v.draw(self.con, 0, 0, 10, 5)
        self.assertEqual(v.end, (0, 1))


if __name__ == "__main__":
    unittest.main()
