"""Every lore entry fills in and reads cleanly: known placeholders, short titles, no words run
together where two string pieces were joined."""
from __future__ import annotations

import random
import re
import unittest

from game import lore

RUN_TOGETHER = re.compile(r"[a-z][.!?,;][A-Za-z]")       # "rooms.Anyways", "something,only"


def full_fill(c):
    fill = {r: lore.surname(n) for r, n in c.items()}
    fill.update(me="Me", surname="Col", a="A", b="B", room="Galley", n=123, d=45,
                custodian="CU-417", first="Ada")
    return fill


class LoreTests(unittest.TestCase):
    def entries(self):
        for role, pool in lore.PERSONAL.items():
            for entry in pool:
                yield role, entry
        for text in lore.HIDEOUT_NOTES:
            yield "hideout", text

    def test_every_entry_formats(self):
        c = lore.crew(random.Random(1))
        fill = full_fill(c)
        for role, entry in self.entries():
            kind, text = entry if isinstance(entry, tuple) else ("personal datapad", entry)
            with self.subTest(role=role, text=text[:40]):
                self.assertIsInstance(text, str)
                body = text.format(**fill)
                self.assertLess(len(kind), 40, "a (kind, text) title this long is probably two texts")
                self.assertNotIn("{", body)
                self.assertFalse(body.endswith("\n"))
                self.assertNotIn("\n ", body)
                self.assertIsNone(RUN_TOGETHER.search(body), RUN_TOGETHER.search(body))

    def test_hideout_notes_name_someone_else(self):
        c = lore.crew(random.Random(2))
        for seed in range(30):
            title, body = lore.hideout_note(random.Random(seed), c, "tech1")
            self.assertNotIn("{", body)
            self.assertIn(c["tech1"], title)

    def test_every_pad_on_many_ships(self):
        for seed in range(20):
            rng = random.Random(seed)
            c = lore.crew(rng)
            pads = lore.Pads(rng, c)
            for role in lore.PERSONAL:
                for _ in range(12):
                    title, body = pads.note(role, "Galley")
                    self.assertNotIn("{", body)


if __name__ == "__main__":
    unittest.main()
