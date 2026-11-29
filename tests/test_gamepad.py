"""Controller input becomes the right key presses."""
from __future__ import annotations

import unittest
from types import SimpleNamespace

import tcod.event
from tcod.event import KeySym, Modifier
from tcod.sdl.joystick import ControllerAxis as Axis
from tcod.sdl.joystick import ControllerButton as Btn

from game import hints
from game.config import Settings
from game.gamepad import REPEAT_DELAY, SETTLE, Gamepad, bindings, key, rebind
from game.ui.base import Button
from game.ui.game import GameScreen


def screen(name: str, **attrs):
    return type(name, (), attrs)()


def button(b, pressed=True):
    return tcod.event.ControllerButton(which=0, button=b, pressed=pressed)


def axis(a, value):
    return tcod.event.ControllerAxis(which=0, axis=a, value=int(value * 32767))


def syms(events):
    return [e.sym for e in events]


class GamepadTests(unittest.TestCase):
    def setUp(self):
        self.pad = Gamepad()
        self.pad.ok = True
        self.pad.release()

    def test_buttons_depend_on_the_screen(self):
        game, menu, title = screen("GameScreen"), screen("PauseMenu"), screen("TitleScreen")
        self.assertEqual(syms(self.pad.translate(button(Btn.A), game)), [KeySym.E])
        self.assertEqual(syms(self.pad.translate(button(Btn.A), menu)), [KeySym.RETURN])
        self.assertEqual(syms(self.pad.translate(button(Btn.B), menu)), [KeySym.ESCAPE])
        self.assertEqual(self.pad.translate(button(Btn.B), title), [])      # B never quits the game
        self.assertEqual(self.pad.translate(button(Btn.A, False), game), [])

    def test_tap_moves_once_and_holding_repeats(self):
        game = screen("GameScreen")
        self.assertEqual(self.pad.translate(button(Btn.DPAD_UP), game), [])
        self.assertEqual(syms(self.pad.translate(button(Btn.DPAD_UP, False), game)), [KeySym.UP])
        self.pad.translate(button(Btn.DPAD_UP), game)
        self.assertEqual(syms(self.pad.update(SETTLE + 0.01, game)), [KeySym.UP])
        self.assertEqual(self.pad.update(REPEAT_DELAY / 2, game), [])
        self.assertEqual(syms(self.pad.update(REPEAT_DELAY, game)), [KeySym.UP])
        self.assertEqual(self.pad.translate(button(Btn.DPAD_UP, False), game), [])

    def test_diagonals_and_running(self):
        game = screen("GameScreen")
        self.pad.translate(button(Btn.DPAD_UP), game)
        self.pad.translate(button(Btn.DPAD_RIGHT), game)
        self.assertEqual(syms(self.pad.update(SETTLE + 0.01, game)), [KeySym.KP_9])
        self.pad.translate(button(Btn.DPAD_UP, False), game)          # releasing half: no new step
        self.assertEqual(self.pad.update(0.01, game), [])
        self.pad.release()
        self.pad.translate(axis(Axis.TRIGGERRIGHT, 1.0), game)
        self.pad.translate(axis(Axis.LEFTX, -1.0), game)
        out = self.pad.update(SETTLE + 0.01, game)
        self.assertEqual(syms(out), [KeySym.LEFT])
        self.assertTrue(out[0].mod & Modifier.SHIFT)

    def test_keypad_cursor(self):
        pressed = []
        keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "CLR", "0", "ENT"]
        keypad = screen("KeypadScreen", buttons=[Button(k, k) for k in keys], hot=None, done=False,
                        press=lambda self, k: pressed.append(k))
        self.pad.pads = [object()]
        self.pad.update(0.01, keypad)
        self.assertEqual(keypad.hot, "1")
        for b in (Btn.DPAD_DOWN, Btn.DPAD_RIGHT):
            self.pad.translate(button(b), keypad)
            self.pad.translate(button(b, False), keypad)
        self.assertEqual(keypad.hot, "5")
        self.pad.translate(button(Btn.A), keypad)
        self.assertEqual(pressed, ["5"])

    def test_rebinding_swaps_and_survives_bad_settings(self):
        s = Settings()
        rebind(s, "interact", "Y")
        self.assertEqual((bindings(s)["interact"], bindings(s)["flashlight"]), ("Y", "A"))
        rebind(s, "inventory", "LB")                      # was unbound: the tracker loses its button
        self.assertEqual((bindings(s)["inventory"], bindings(s)["tracker"]), ("LB", ""))
        s.pad_binds = {"interact": "NOPE", "gone": "A"}
        self.assertEqual(bindings(s)["interact"], "A")
        self.assertNotIn("gone", bindings(s))
        self.pad.settings = s
        s.pad_binds = {"interact": "X", "crouch": "A"}
        self.assertEqual(syms(self.pad.translate(button(Btn.X), screen("GameScreen"))), [KeySym.E])

    def test_skip_stops_on_an_alert(self):
        waits = []
        engine = SimpleNamespace(alerts=0, requests=[], player=SimpleNamespace(hp=100), say=lambda *a: None)

        def wait():
            waits.append(1)
            if len(waits) == 3:
                engine.alerts += 1

        engine.wait = wait
        game = GameScreen(SimpleNamespace(engine=engine))
        game.threat_visible = lambda: False
        game.start_skip()
        while game.skip_left:
            game.skip_step()
        self.assertEqual(len(waits), 3)
        game.threat_visible = lambda: True
        game.start_skip()
        self.assertEqual(game.skip_left, 0)

    def test_hints_follow_the_device_and_the_mapping(self):
        self.pad.settings = s = Settings()
        self.addCleanup(setattr, hints, "PAD", None)
        hints.PAD = self.pad
        text = "Press ⟨interact⟩, then ⟨datapads⟩."
        self.assertEqual(hints.fill(text), "Press E, then L.")
        menu = screen("PauseMenu")
        self.pad.translate(button(Btn.A), menu)
        self.assertEqual(hints.fill(text), "Press A, then LT menu.")
        rebind(s, "interact", "Y")
        self.assertEqual(hints.fill("⟨interact⟩"), "Y")
        self.pad.translate(key(KeySym.E), menu)               # a synthetic key doesn't count...
        self.assertTrue(self.pad.active)
        real = tcod.event.KeyDown(scancode=tcod.event.Scancode.E, sym=KeySym.E, mod=Modifier.NONE)
        self.pad.translate(real, menu)                        # ...a real one does
        self.assertEqual(hints.fill("⟨interact⟩"), "E")
        self.assertIn("Controller buttons", hints.help_section(s))


if __name__ == "__main__":
    unittest.main()
