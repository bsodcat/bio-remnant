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

    def test_terminal_logs_and_story_text_read_cleanly(self):
        """The fixed logs, ambient filler, intros and ending: no sentences run together."""
        rng = random.Random(3)
        c = lore.crew(rng)
        texts = []
        for title, body in (lore.manager_logs(rng, c, "1234", "Cold Storage") + lore.security_logs(rng, c)
                            + lore.comms_logs(rng, c, "5678") + lore.captain_logs(rng, c, "ABCD-1234")
                            + lore.engineer_logs(rng, c, "9012", "Coolant Room") + lore.bridge_logs(rng, c)
                            + lore.locked_room_transcript(rng)
                            + lore.ambient(rng, c, "Galley", len(lore.AMBIENT))):
            texts += [title, body]
        texts += [lore.intro(w) for w in lore.WAKE] + [p for _, p in lore.WAKE.values()]
        texts += [lore.VICTORY] + [line for s in lore.CUSTODIAN_SCRIPTS for line in s]
        for text in texts:
            with self.subTest(text=text[:40]):
                self.assertIsNone(RUN_TOGETHER.search(text), RUN_TOGETHER.search(text))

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
