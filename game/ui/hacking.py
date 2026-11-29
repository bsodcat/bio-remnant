"""The splicer's two hacks. Both are `live`: ship time runs while you work, so hack in the dark.

SIGNAL LATTICE (doors under lockdown)
    A target sequence of glyphs sits above a grid of glyphs whose rows keep sliding sideways.
    Pick each target glyph in order (mouse click, or arrows + Enter) before the window closes.
    A wrong pick sparks (noise) and costs time. Run out of time and the panel alarms - loudly.

CIPHER (locked terminals)
    Mastermind: crack a 4-symbol code. After each guess: ● = right symbol, right place;
    ○ = right symbol, wrong place. Limited attempts; failing locks the terminal out for a
    while and trips an alarm.
"""
from __future__ import annotations

import random

import tcod
import tcod.event
from tcod.event import KeySym

from .. import hints
from .. import colors as C
from .. import render as R
from .base import (CANCEL_KEYS, CONFIRM_KEYS, DIGIT_KEYS, DOWN_KEYS, LEFT_KEYS, RIGHT_KEYS, UP_KEYS, Button,
                   State, bar, box, mouse_pos, shade)

GLYPHS = "ΣΦΨΩΘπδ∞≡±§¶¥¤♠♣♥♦"
TIME_LIMIT = {"Survivor": 16.0, "Hardened": 12.0, "Nightmare": 9.0}
SEQ_LEN = {"Survivor": 3, "Hardened": 4, "Nightmare": 5}


class LatticeHack(State):
    opaque = False
    live = True
    COLS, ROWS = 10, 4
    CW, CH = 5, 3                      # cell size on screen

    def __init__(self, app, door):
        super().__init__(app)
        self.door = door
        e = self.engine
        self.rng = random.Random(e.time * 31 + door.x * 7 + door.y)
        self.limit = TIME_LIMIT[e.difficulty]
        self.left = self.limit
        self.seq = [self.rng.choice(GLYPHS) for _ in range(SEQ_LEN[e.difficulty])]
        self.idx = 0
        self.cursor = [0, 0]
        self.shift_t = 0.0
        self.flash = 0.0
        self.flash_col = C.GOOD
        self.done = False
        self.outcome = ""
        self.grid = []
        self.offsets = [0] * self.ROWS
        self.new_grid()
        e.say("You clamp the splicer to the door panel...", C.MSG_SYSTEM)

    def new_grid(self) -> None:
        g = [[self.rng.choice(GLYPHS) for _ in range(self.COLS)] for _ in range(self.ROWS)]
        target = self.seq[min(self.idx, len(self.seq) - 1)]
        for row in g:                       # don't make it easy: drop target copies...
            for i, ch in enumerate(row):
                if ch == target:
                    row[i] = self.rng.choice(GLYPHS.replace(target, ""))
        for _ in range(self.rng.randint(1, 2)):   # ...then put back one or two
            g[self.rng.randrange(self.ROWS)][self.rng.randrange(self.COLS)] = target
        self.grid = g

    def glyph_at(self, col: int, row: int) -> str:
        return self.grid[row][(col - self.offsets[row]) % self.COLS]

    @property
    def rect(self):
        w = self.COLS * self.CW + 8
        h = self.ROWS * self.CH + 14
        return (R.VIEW_W - w) // 2, (R.SCREEN_H - h) // 2 - 2, w, h

    def cell_rect(self, col: int, row: int) -> tuple[int, int]:
        x, y, w, h = self.rect
        return x + 4 + col * self.CW, y + 8 + row * self.CH

    def cell_at(self, mx: int, my: int):
        for row in range(self.ROWS):
            for col in range(self.COLS):
                cx, cy = self.cell_rect(col, row)
                if cx <= mx < cx + self.CW and cy <= my < cy + self.CH:
                    return col, row
        return None

    def pick(self, col: int, row: int) -> None:
        if self.done:
            return
        e = self.engine
        if self.glyph_at(col, row) == self.seq[self.idx]:
            self.idx += 1
            e.sfx("hack_tick")
            self.flash, self.flash_col = 0.25, C.GOOD
            if self.idx >= len(self.seq):
                self.finish(True)
            else:
                self.new_grid()
        else:
            self.left -= 2.0
            self.flash, self.flash_col = 0.35, C.BAD
            e.make_noise(e.player.x, e.player.y, 4, "you")
            e.sfx("access_denied")
            e.say("*SPARK* - wrong signal.", C.WARN)

    def finish(self, ok: bool) -> None:
        e = self.engine
        self.done = True
        self.end_t = self.app.t
        if ok:
            self.outcome = "LOCK RELEASED"
            e.sfx("hack_success")
            e.stats["hacks"] += 1
            e.unlock(self.door, "the splicer chirps - lockdown released")
        else:
            self.outcome = "SIGNAL LOST - PANEL ALARM"
            e.sfx("hack_fail")
            e.make_noise(self.door.x, self.door.y, 13, "you")
            e.alert("The door panel BLARES an alarm!", C.MSG_ALERT)

    def on_event(self, event) -> None:
        if self.done:
            if isinstance(event, (tcod.event.KeyDown, tcod.event.MouseButtonDown)) and self.app.t - self.end_t > 0.4:
                self.close()
            return
        if isinstance(event, tcod.event.KeyDown):
            if event.sym in CANCEL_KEYS:
                self.engine.say("You pull the splicer off the panel.", C.MSG_SYSTEM)
                self.close()
            elif event.sym in LEFT_KEYS:
                self.cursor[0] = (self.cursor[0] - 1) % self.COLS
            elif event.sym in RIGHT_KEYS:
                self.cursor[0] = (self.cursor[0] + 1) % self.COLS
            elif event.sym in UP_KEYS:
                self.cursor[1] = (self.cursor[1] - 1) % self.ROWS
            elif event.sym in DOWN_KEYS:
                self.cursor[1] = (self.cursor[1] + 1) % self.ROWS
            elif event.sym in CONFIRM_KEYS:
                self.pick(*self.cursor)
        elif isinstance(event, tcod.event.MouseMotion):
            pos = mouse_pos(event)
            c = self.cell_at(*pos) if pos else None
            if c:
                self.cursor = list(c)
        elif isinstance(event, tcod.event.MouseButtonDown) and event.button == tcod.event.MouseButton.LEFT:
            pos = mouse_pos(event)
            c = self.cell_at(*pos) if pos else None
            if c:
                self.cursor = list(c)
                self.pick(*c)

    def update(self, dt: float) -> None:
        if self.done:
            if self.app.t - self.end_t > 1.6:
                self.close()
            return
        self.left -= dt
        self.flash = max(0.0, self.flash - dt)
        self.shift_t += dt
        speed = 0.9 if self.engine.difficulty == "Nightmare" else 1.2
        if self.shift_t >= speed:
            self.shift_t = 0.0
            for r in range(self.ROWS):
                self.offsets[r] += 1 if r % 2 == 0 else -1
        if self.left <= 0:
            self.finish(False)

    def on_draw(self, console) -> None:
        shade(console, 0.5)
        x, y, w, h = self.rect
        fg = self.flash_col if self.flash > 0 else C.CYAN
        box(console, x, y, w, h, f"SIGNAL LATTICE — {self.door.label.upper()}", fg=fg)
        console.print(x + 3, y + 2, "MATCH THE SEQUENCE:", fg=C.UI_DIM)
        for i, g in enumerate(self.seq):
            col = C.GOOD if i < self.idx else C.WHITE if i == self.idx else C.UI_DIM
            bg = (20, 60, 50) if i == self.idx else None
            console.print(x + 24 + i * 4, y + 2, f" {g} ", fg=col, bg=bg)
        bar(console, x + 3, y + 4, w - 6, self.left / self.limit,
            C.CYAN if self.left > self.limit * 0.3 else C.BAD)
        console.print(x + 3, y + 5, f"window {max(0, self.left):4.1f}s", fg=C.UI_DIM)
        for row in range(self.ROWS):
            for col in range(self.COLS):
                cx, cy = self.cell_rect(col, row)
                sel = [col, row] == self.cursor
                g = self.glyph_at(col, row)
                bg = (30, 80, 70) if sel else (10, 22, 24)
                console.draw_rect(cx, cy, self.CW - 1, self.CH - 1, ord(" "), bg=bg)
                console.print(cx + 1, cy, g, fg=C.WHITE if sel else (120, 200, 190), bg=bg)
        if self.done:
            col = C.GOOD if self.outcome.startswith("LOCK") else C.BAD
            msg = f"  {self.outcome}  "
            console.print(x + (w - len(msg)) // 2, y + h - 4, msg, fg=C.BLACK, bg=col)
        console.print(x + 3, y + h - 2, hints.pick("click / arrows+Enter · rows drift · Esc abort", "D-pad + A · rows drift · B abort"),
                      fg=C.UI_DIM)


class CipherHack(State):
    opaque = False
    live = True
    SYMBOLS = "012345"
    LENGTH = 4
    TRIES = {"Survivor": 10, "Hardened": 8, "Nightmare": 7}

    def __init__(self, app, term_screen):
        super().__init__(app)
        self.screen = term_screen
        e = self.engine
        rng = random.Random(e.time * 17 + e.seed)
        self.code = "".join(rng.choice(self.SYMBOLS) for _ in range(self.LENGTH))
        self.tries = self.TRIES[e.difficulty]
        self.history: list[tuple[str, int, int]] = []
        self.entry = ""
        self.done = False
        self.result = ""
        self.buttons = [Button(s, s) for s in self.SYMBOLS] + [Button("DEL", "del"), Button("SEND", "send")]
        self.hot = None

    @staticmethod
    def score(code: str, guess: str) -> tuple[int, int]:
        exact = sum(a == b for a, b in zip(code, guess))
        common = sum(min(code.count(s), guess.count(s)) for s in set(guess))
        return exact, common - exact

    def press(self, key: str) -> None:
        if self.done:
            self.close()
            return
        if key == "del":
            self.entry = self.entry[:-1]
        elif key == "send":
            if len(self.entry) == self.LENGTH:
                self.submit()
        elif len(self.entry) < self.LENGTH:
            self.entry += key

    def submit(self) -> None:
        e = self.engine
        exact, near = self.score(self.code, self.entry)
        self.history.append((self.entry, exact, near))
        e.sfx("cipher_peg")
        self.entry = ""
        e.pass_time(15)
        if exact == self.LENGTH:
            self.done, self.result = True, "ACCESS GRANTED"
            e.sfx("hack_success")
            self.screen.unlocked()
        elif len(self.history) >= self.tries:
            self.done, self.result = True, "LOCKOUT - INTRUSION ALARM"
            e.sfx("hack_fail")
            self.screen.term.lockout_until = e.time + 600
            e.make_noise(e.player.x, e.player.y, 10, "you")
            e.alert("The terminal howls an intrusion alarm!", C.MSG_ALERT)

    def on_event(self, event) -> None:
        if isinstance(event, tcod.event.KeyDown):
            if event.sym in CANCEL_KEYS:
                self.close()
            elif self.done:
                self.close()
            elif event.sym in DIGIT_KEYS and DIGIT_KEYS[event.sym] in self.SYMBOLS:
                self.press(DIGIT_KEYS[event.sym])
            elif event.sym == KeySym.BACKSPACE:
                self.press("del")
            elif event.sym in (KeySym.RETURN, KeySym.KP_ENTER):
                self.press("send")
        elif isinstance(event, tcod.event.MouseMotion):
            pos = mouse_pos(event)
            self.hot = next((b.key for b in self.buttons if pos and b.hit(*pos)), None)
        elif isinstance(event, tcod.event.MouseButtonDown):
            pos = mouse_pos(event)
            for b in self.buttons:
                if pos and b.hit(*pos):
                    self.press(b.key)
                    return
            if self.done:
                self.close()

    def on_draw(self, console) -> None:
        w, h = 52, 26
        x, y = (R.VIEW_W - w) // 2 + 2, (R.SCREEN_H - h) // 2
        box(console, x, y, w, h, "SPLICER // CIPHER BYPASS", fg=C.TERM_HI, bg=C.TERM_BG, title_fg=C.TERM_HI)
        console.print(x + 3, y + 2, f"Crack the {self.LENGTH}-digit handshake (digits 0-5).", fg=C.TERM_FG,
                      bg=C.TERM_BG)
        console.print(x + 3, y + 3, "● right digit, right place  ○ right digit only", fg=C.TERM_DIM,
                      bg=C.TERM_BG)
        for i, (guess, exact, near) in enumerate(self.history):
            console.print(x + 5, y + 5 + i, " ".join(guess), fg=C.TERM_HI, bg=C.TERM_BG)
            console.print(x + 16, y + 5 + i, "●" * exact + "○" * near + "·" * (self.LENGTH - exact - near),
                          fg=C.TERM_FG, bg=C.TERM_BG)
        left = self.tries - len(self.history)
        row = y + 5 + len(self.history)
        if not self.done:
            shown = " ".join(self.entry.ljust(self.LENGTH, "_"))
            console.print(x + 5, row, shown, fg=C.WHITE, bg=(60, 40, 10))
        console.print(x + 30, y + 5, f"attempts left: {left}", fg=C.TERM_FG if left > 2 else C.BAD, bg=C.TERM_BG)
        by = y + h - 6
        for i, b in enumerate(self.buttons):
            bx, bby = (x + 3 + i * 6, by) if i < 6 else (x + 3 + (i - 6) * 10, by + 1)
            b.draw(console, bx, bby, hot=self.hot == b.key, fg=C.TERM_FG, bg=(40, 26, 6), hot_bg=(120, 80, 20))
        if self.done:
            col = C.GOOD if self.result.startswith("ACCESS") else C.BAD
            console.print(x + 3, y + h - 3, f" {self.result} - {hints.pick('any key', 'press A')} ", fg=C.BLACK, bg=col)
        else:
            console.print(x + 3, y + h - 3, hints.pick("type digits · Backspace · Enter · Esc abort", "D-pad + A · X delete · Y send · B abort"), fg=C.TERM_DIM,
                          bg=C.TERM_BG)
