"""EXPERIMENTAL controller screens: the radial menu and button remapping."""
from __future__ import annotations

import math

import tcod.event
from tcod.event import KeySym

from .. import colors as C
from .. import render as R
from ..gamepad import ACTIONS, BUTTONS, bindings, key, rebind
from ..items import ITEMS, QUICK_SLOTS
from .base import CANCEL_KEYS, MenuList, Row, State, box, shade
from .scroll import marquee

PAGES = ["ACTIONS", "ITEMS"]
ACTION_WHEEL = [("Inventory", KeySym.I), ("Objectives", KeySym.O), ("Map", KeySym.M), ("Datapads", KeySym.L),
                ("Skip 10 s", KeySym.Z), ("Close door", KeySym.X), ("Help", KeySym.F1), ("Pause", KeySym.ESCAPE)]


def sector(x: float, y: float, count: int) -> int:
    """Which of `count` entries a direction points at: 0 is up, then clockwise."""
    return round(math.atan2(x, -y) / (2 * math.pi / count)) % count


class RadialMenu(State):
    """Hold the radial button, point a stick or the d-pad, let go. Or tap it, point, press A.
    No ship time passes while it's open."""
    opaque = False

    def __init__(self, app, pad, game):
        super().__init__(app)
        self.pad, self.game = pad, game
        self.page = 0
        self.sel: int | None = None

    def entries(self) -> list[tuple[str, KeySym, bool]]:
        """(label, key sent to the game screen, usable)."""
        if self.page == 0:
            return [(label, sym, True) for label, sym in ACTION_WHEEL]
        p = self.engine.player
        out = []
        for slot, kind in sorted(QUICK_SLOTS.items()):
            have = p.has(kind)
            count = p.inventory.get(kind, 0)
            label = ITEMS[kind].name + (f" x{count}" if have and count > 1 else "")
            out.append((label, getattr(KeySym, f"N{slot}"), bool(have)))
        return out

    def finish(self, run: bool) -> None:
        entry = self.entries()[self.sel] if run and self.sel is not None else None
        self.pad.hold_off()
        self.close()
        if entry and entry[2]:
            self.game.key(key(entry[1]))

    def on_pad(self, name: str, pressed: bool) -> bool:
        if name == bindings(self.app.settings)["wheel"]:
            if pressed:
                self.finish(False)                  # tapped again: put it away
            elif self.sel is not None:
                self.finish(True)                   # released while pointing at something
        elif pressed:
            if name == "A":
                self.finish(True)
            elif name in ("B", "START"):
                self.finish(False)
            elif name in ("LB", "RB"):
                self.page = (self.page + (1 if name == "RB" else -1)) % len(PAGES)
                self.sel = None
        return True

    def on_dpad(self, direction) -> None:
        if direction != (0, 0):
            self.sel = sector(*direction, len(self.entries()))

    def update(self, dt: float) -> None:
        x, y = self.pad.aim()
        if x or y:                                  # a centred stick keeps the last choice
            self.sel = sector(x, y, len(self.entries()))
        if self.engine.dead or self.engine.ending:
            self.close()

    def on_event(self, event) -> None:
        if isinstance(event, tcod.event.KeyDown) and event.sym in CANCEL_KEYS \
                or isinstance(event, tcod.event.MouseButtonDown):
            self.finish(False)

    def on_draw(self, console) -> None:
        shade(console, 0.45)
        cx, cy = R.VIEW_W // 2, R.SCREEN_H // 2
        entries = self.entries()
        for i, (label, _, usable) in enumerate(entries):
            angle = 2 * math.pi * i / len(entries)
            x = cx + round(math.sin(angle) * 28) - 9
            y = cy - round(math.cos(angle) * 11) - 1
            hot = i == self.sel
            bg = C.UI_SELECT_BG if hot else C.UI_BG
            box(console, x, y, 18, 3, deco="╭─╮│ │╰─╯", fg=C.UI_FRAME_HI if hot else C.UI_FRAME, bg=bg)
            fg = C.UI_SELECT_FG if hot else C.UI_TEXT if usable else C.UI_DISABLED
            console.print(x + 1, y + 1, marquee(label, 16).center(16), fg=fg, bg=bg)
        title = f" {PAGES[self.page]} "
        console.print(cx - len(title) // 2, cy - 1, title, fg=C.BLACK, bg=C.WARN)
        for n, text in enumerate((" LB / RB: page ", " A or release: pick ", " B: close ")):
            console.print(cx - len(text) // 2, cy + n, text, fg=C.UI_DIM, bg=C.UI_BG)


class BindingsScreen(State):
    """Options > Controller buttons: pick an action, then press the button you want for it."""
    TIMEOUT = 6.0

    def __init__(self, app):
        super().__init__(app)
        self.listening: str | None = None
        self.left = 0.0
        self.note = ""
        self.build()

    def build(self) -> None:
        binds = bindings(self.app.settings)
        rows = [Row(label, action, right=binds[action] or "-") for action, (label, _, _) in ACTIONS.items()]
        rows += [Row("Reset to defaults", "reset"), Row("Back", "back")]
        cur = getattr(self, "menu", None)
        self.menu = MenuList(rows)
        if cur:
            self.menu.cursor = cur.cursor

    def connected(self) -> bool:
        return bool(self.app.pad and self.app.pad.names())

    def on_pad(self, name: str, pressed: bool) -> bool:
        if self.listening is None:
            return False                            # normal menu controls
        if pressed:
            if name in BUTTONS:
                rebind(self.app.settings, self.listening, name)
                self.app.settings.save()
                self.app.audio.play("ui_select")
                self.note = f"{ACTIONS[self.listening][0]} is now on {name}."
                self.listening = None
                self.build()
            elif name == "START":
                self.listening, self.note = None, "Cancelled."
        return True

    def on_event(self, event) -> None:
        if self.listening is not None:
            if isinstance(event, tcod.event.KeyDown) and event.sym in CANCEL_KEYS \
                    or isinstance(event, tcod.event.MouseButtonDown) and event.button == tcod.event.MouseButton.RIGHT:
                self.listening, self.note = None, "Cancelled."
            return
        if isinstance(event, tcod.event.KeyDown) and event.sym in CANCEL_KEYS:
            self.close()
            return
        chosen = self.menu.handle(event)
        if chosen == "back":
            self.close()
        elif chosen == "reset":
            self.app.settings.pad_binds = {}
            self.app.settings.save()
            self.note = "Buttons reset."
            self.build()
        elif chosen:
            if self.connected():
                self.listening, self.left, self.note = chosen, self.TIMEOUT, ""
            else:
                self.note = "Plug in a controller to change its buttons."

    def update(self, dt: float) -> None:
        if self.listening is not None:
            self.left -= dt
            if self.left <= 0:
                self.listening, self.note = None, "Timed out, nothing changed."

    def on_draw(self, console) -> None:
        console.clear()
        w, h = 64, len(self.menu.rows) + 9
        x, y = (console.width - w) // 2, (console.height - h) // 2
        box(console, x, y, w, h, "CONTROLLER BUTTONS", bg=(4, 8, 10))
        names = self.app.pad.names() if self.app.pad else []
        console.print(x + 3, y + 1, marquee(names[0] if names else "No controller detected", w - 6),
                      fg=C.GOOD if names else C.UI_DIM)
        self.menu.draw(console, x + 3, y + 3, w - 6, len(self.menu.rows))
        if self.listening:
            msg = f" Press a button for {ACTIONS[self.listening][0]} ({math.ceil(self.left)}) "
            console.print(x + (w - len(msg)) // 2, y + h - 5, msg, fg=C.BLACK, bg=C.WARN)
        elif self.note:
            console.print(x + 3, y + h - 5, marquee(self.note, w - 6), fg=C.WARN)
        console.print(x + 3, y + h - 3, "D-pad and Start are fixed. Menus always use A / B.", fg=C.UI_DIM)
        console.print(x + 3, y + h - 2, "Xbox names, by position · Start cancels · Esc / B back", fg=C.UI_DIM)
