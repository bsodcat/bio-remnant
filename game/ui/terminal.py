"""Crew terminals: an amber-phosphor CRT with logs and system commands.

Ship time keeps running while you read (`live = True`) - stand somewhere dark before you
start reading long logs. Locked terminals need the cipher hack (ui/hacking.CipherHack).
Every log you open is copied to your datapad; door codes in it are noted automatically.
"""
from __future__ import annotations

import random

import numpy as np
import tcod
import tcod.event
from tcod.event import KeySym

from .. import hints
from .. import colors as C
from .. import render as R
from .base import CANCEL_KEYS, MenuList, Row, State, TextView, box, mouse_pos, shade

W, H = 112, 40


class TerminalScreen(State):
    opaque = False
    live = True

    def __init__(self, app, pos):
        super().__init__(app)
        self.pos = pos
        self.term = self.engine.deck.terminals[pos]
        self.view = TextView()
        self.shown = None
        self.t_open = app.t
        self.t_shown = app.t
        self.output = ""
        self.build()
        self.engine.sfx("terminal_on")

    def build(self) -> None:
        term, e = self.term, self.engine
        rows = []
        if term.locked:
            rows.append(Row("[ PASSWORD REQUIRED ]", ("locked",), enabled=False))
            if e.player.has("splicer"):
                if e.time < term.lockout_until:
                    secs = (term.lockout_until - e.time) // 10
                    rows.append(Row(f"Splicer bypass (locked out {secs}s)", ("wait",), enabled=False))
                else:
                    rows.append(Row("> Splicer bypass", ("hack",)))
            else:
                rows.append(Row("(you need a splicer to bypass)", ("none",), enabled=False))
        else:
            for i, (title, _) in enumerate(term.entries):
                rows.append(Row(title, ("entry", i)))
            for i, (label, _, _) in enumerate(term.commands):
                rows.append(Row("> " + label, ("cmd", i), fg=C.TERM_HI))
        rows.append(Row("Log off", ("exit",)))
        cur = getattr(self, "menu", None)
        self.menu = MenuList(rows, wrap_around=False)
        if cur:
            self.menu.cursor = min(cur.cursor, len(rows) - 1)

    @property
    def rect(self):
        return (R.VIEW_W - W) // 2 + 2, (R.SCREEN_H - H) // 2, W, H

    def on_event(self, event) -> None:
        if isinstance(event, tcod.event.KeyDown) and event.sym in CANCEL_KEYS:
            self.close()
            return
        if isinstance(event, tcod.event.MouseWheel):
            pos = mouse_pos(event)
            vx, vy, vw, vh = self.view.rect
            if pos and pos[0] >= vx - 1:
                self.view.handle(event)
                return
        if isinstance(event, tcod.event.KeyDown) and event.sym in (KeySym.PAGEUP, KeySym.PAGEDOWN):
            self.view.handle(event)
            return
        key = self.menu.handle(event)
        if key is None:
            return
        e = self.engine
        if key[0] == "exit":
            self.close()
        elif key[0] == "hack":
            from .hacking import CipherHack
            self.app.push(CipherHack(self.app, self))
        elif key[0] == "cmd":
            label, action, arg = self.term.commands[key[1]]
            e.sfx("terminal_beep")
            e.sfx("terminal_type")
            self.output = f"> {label}\n\n" + e.apply_terminal(action, arg)
            self.shown = None
            e.pass_time(20)
        elif key[0] == "entry":
            self.output = ""

    def close(self) -> None:
        if self.app.top is self:
            self.engine.sfx("terminal_off")
        super().close()

    def unlocked(self) -> None:
        self.term.locked = False
        self.engine.stats["hacks"] += 1
        self.engine.say(f"{self.term.name}: access granted.", C.MSG_GOOD)
        self.build()

    def update(self, dt: float) -> None:
        if self.term.locked:
            self.build()

    def text(self) -> str:
        cur = self.menu.current
        if self.output:
            return self.output
        if cur is None:
            return ""
        key = cur.key
        if key[0] == "entry":
            title, body = self.term.entries[key[1]]
            if self.engine.note(title, body):
                self.engine.say(f"Datapad: copied \"{title}\".", C.MSG_ITEM)
            return f"{title}\n\n{body}"
        if key[0] in ("locked", "hack", "none", "wait"):
            return ("HALVORSEN-OKAFOR SYSNET\nUSER AUTHENTICATION REQUIRED\n\n"
                    "This terminal is password protected. A signal splicer can brute-force the "
                    "handshake - four symbols, a few attempts, and a lockout if you botch it.")
        if key[0] == "cmd":
            return hints.pick("Press Enter to run this command.", "Press A to run this command.")
        return "Log off and step away from the terminal."

    def on_draw(self, console) -> None:
        shade(console, 0.35)
        x, y, w, h = self.rect
        box(console, x, y, w, h, f"{self.term.name}", fg=C.TERM_FG, bg=C.TERM_BG, title_fg=C.TERM_HI)
        console.print(x + 2, y + 1, "HALVORSEN-OKAFOR SYSNET v4.11 // DSV CALDERA VANE", fg=C.TERM_DIM, bg=C.TERM_BG)
        console.print(x + w - 22, y + 1, f"T+{self.engine.clock()}", fg=C.TERM_DIM, bg=C.TERM_BG)
        self.menu.draw(console, x + 2, y + 3, 46, h - 6, fg=C.TERM_FG, sel_fg=C.TERM_BG, sel_bg=C.TERM_FG,
                       dim=C.TERM_DIM, marker=">")
        for i in range(h - 4):
            console.print(x + 50, y + 2 + i, "│", fg=C.TERM_DIM, bg=C.TERM_BG)
        cur = self.menu.current.key if self.menu.current else None
        key = (cur, self.output, hints.pad_active())
        if key != self.shown:
            self.view.set(self.text(), w - 56)
            self.shown = key
            self.t_shown = self.app.t
        chars = int((self.app.t - self.t_shown) * 400)
        self.view.draw(console, x + 52, y + 3, w - 56, h - 6, fg=C.TERM_FG, chars=chars)
        end = self.view.end                              # just after the last character typed
        if end and int(self.app.t * 2) % 2:
            console.print(*end, "█", fg=C.TERM_FG, bg=C.TERM_BG)
        console.print(x + 2, y + h - 2, hints.pick("↑↓/mouse select · Enter open · wheel scroll · Esc log off · ",
                                              "D-pad select · A open · right stick scroll · B log off · ")
                                   + "ship time is running", fg=C.TERM_DIM, bg=C.TERM_BG)
        # CRT scanlines + a faint roll bar, straight onto the console's colour arrays
        if self.app.settings.flicker:
            rgb = console.rgb[x + 1:x + w - 1, y + 1:y + h - 1]
            rows = np.arange(rgb.shape[1])
            roll = (rows - (self.app.t * 8) % (h * 2)) % (h * 2)
            k = np.where(rows % 2 == 0, 1.0, 0.86) * np.where(roll < 3, 1.18, 1.0)
            rgb["fg"] = np.clip(rgb["fg"] * k[None, :, None], 0, 255).astype("u1")
