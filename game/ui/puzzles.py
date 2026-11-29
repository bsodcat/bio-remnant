"""Engineering puzzles. All `live` - the ship doesn't wait for you.

CONDUIT     rotate pipe segments until power flows from the source (left) to the breaker
            (right). Click = rotate clockwise, right-click = anticlockwise, or arrows + Enter.
REWIRE      a deck's power junction: a small budget of power units shared between lights,
            door locks, vent seals, the cargo lift, the launch clamps. Dark is safer - and
            blinder. Lockdown doors give up when Door Locks lose power.
KEYPAD      four digits. Codes come from logs (and are copied to your datapad).
"""
from __future__ import annotations

import random
from collections import deque

import tcod
import tcod.event
from tcod.event import KeySym

from .. import hints
from .scroll import marquee
from .. import colors as C
from .. import render as R
from .base import (CANCEL_KEYS, CONFIRM_KEYS, DIGIT_KEYS, DOWN_KEYS, LEFT_KEYS, RIGHT_KEYS, UP_KEYS, Button,
                   MenuList, Row, State, bar, box, mouse_pos, shade, wrap)

N, E, S, W = 1, 2, 4, 8
OPP = {N: S, S: N, E: W, W: E}
STEP = {N: (0, -1), E: (1, 0), S: (0, 1), W: (-1, 0)}
PIPE = {N | S: "║", E | W: "═", N | E: "╚", N | W: "╝", S | E: "╔", S | W: "╗", N | E | S: "╠",
        N | W | S: "╣", E | W | N: "╩", E | W | S: "╦", N | E | S | W: "╬", N: "╨", S: "╥", E: "╞", W: "╡", 0: " "}


def rotate(mask: int, turns: int = 1) -> int:
    for _ in range(turns % 4):
        mask = ((mask << 1) | (mask >> 3)) & 15
    return mask


class ConduitPuzzle(State):
    opaque = False
    live = True
    COLS, ROWS = 8, 5
    CW, CH = 6, 3

    def __init__(self, app):
        super().__init__(app)
        e = self.engine
        self.rng = random.Random(e.seed * 3 + e.time)
        self.src_row = self.rng.randrange(self.ROWS)
        self.dst_row = self.rng.randrange(self.ROWS)
        self.cells = self.generate()
        self.cursor = [0, self.src_row]
        self.done = False
        self.end_t = 0.0
        self.moves = 0

    def generate(self) -> list[list[int]]:
        cols, rows = self.COLS, self.ROWS
        rng = self.rng
        # random self-avoiding path from the source to the sink (depth-first with backtracking)
        start, goal = (0, self.src_row), (cols - 1, self.dst_row)
        path = [start]
        seen = {start}

        def dfs(c):
            if c == goal:
                return True
            dirs = list(STEP.items())
            rng.shuffle(dirs)
            dirs.sort(key=lambda d: -d[1][0])          # lean rightwards so paths aren't absurd
            if rng.random() < 0.5:
                rng.shuffle(dirs)
            for _, (dx, dy) in dirs:
                n = (c[0] + dx, c[1] + dy)
                if 0 <= n[0] < cols and 0 <= n[1] < rows and n not in seen:
                    seen.add(n)
                    path.append(n)
                    if dfs(n):
                        return True
                    path.pop()
            return False

        dfs(start)
        grid = [[0] * cols for _ in range(rows)]
        for i, (x, y) in enumerate(path):
            m = 0
            for nb in ([path[i - 1]] if i > 0 else []) + ([path[i + 1]] if i + 1 < len(path) else []):
                dx, dy = nb[0] - x, nb[1] - y
                m |= next(k for k, v in STEP.items() if v == (dx, dy))
            if i == 0:
                m |= W
            if i == len(path) - 1:
                m |= E
            grid[y][x] = m
        shapes = [N | S, N | E, N | E | S, N | S, E | W]
        for y in range(rows):
            for x in range(cols):
                if grid[y][x] == 0:
                    grid[y][x] = rotate(rng.choice(shapes), rng.randrange(4))
                else:
                    grid[y][x] = rotate(grid[y][x], rng.randrange(1, 4) if rng.random() < 0.85 else 0)
        return grid

    def powered(self) -> set:
        """Flood from the source through matching connections."""
        start = (0, self.src_row)
        if not self.cells[start[1]][0] & W:
            return set()
        live = {start}
        q = deque([start])
        while q:
            x, y = q.popleft()
            m = self.cells[y][x]
            for d, (dx, dy) in STEP.items():
                nx, ny = x + dx, y + dy
                if m & d and 0 <= nx < self.COLS and 0 <= ny < self.ROWS and (nx, ny) not in live \
                        and self.cells[ny][nx] & OPP[d]:
                    live.add((nx, ny))
                    q.append((nx, ny))
        return live

    def solved(self) -> bool:
        live = self.powered()
        return (self.COLS - 1, self.dst_row) in live and self.cells[self.dst_row][self.COLS - 1] & E

    @property
    def rect(self):
        w = self.COLS * self.CW + 16
        h = self.ROWS * self.CH + 10
        return (R.VIEW_W - w) // 2, (R.SCREEN_H - h) // 2 - 2, w, h

    def cell_xy(self, c: int, r: int) -> tuple[int, int]:
        x, y, w, h = self.rect
        return x + 8 + c * self.CW, y + 4 + r * self.CH

    def cell_at(self, mx: int, my: int):
        for r in range(self.ROWS):
            for c in range(self.COLS):
                cx, cy = self.cell_xy(c, r)
                if cx <= mx < cx + self.CW and cy <= my < cy + self.CH:
                    return c, r
        return None

    def turn(self, c: int, r: int, by: int = 1) -> None:
        if self.done:
            return
        self.cells[r][c] = rotate(self.cells[r][c], by)
        self.moves += 1
        e = self.engine
        e.sfx("hack_tick")
        e.pass_time(3)
        if self.moves % 4 == 0:
            e.make_noise(e.player.x, e.player.y, 2, "you")
        if self.solved():
            self.done = True
            self.end_t = self.app.t
            d = e.deck
            d.breaker_ok = True
            e.flags["breaker"] = True
            e.sfx("breaker_on")
            e.say("The breaker slams home. Deck B's grid surges back to life.", C.MSG_GOOD)
            e.say("The cargo lift still needs power routed to it at the junction.", C.MSG_SYSTEM)
            e.make_noise(e.player.x, e.player.y, 9, "you")

    def on_event(self, event) -> None:
        if self.done:
            if isinstance(event, (tcod.event.KeyDown, tcod.event.MouseButtonDown)) and self.app.t - self.end_t > 0.4:
                self.close()
            return
        if isinstance(event, tcod.event.KeyDown):
            if event.sym in CANCEL_KEYS:
                self.close()
            elif event.sym in LEFT_KEYS:
                self.cursor[0] = max(0, self.cursor[0] - 1)
            elif event.sym in RIGHT_KEYS:
                self.cursor[0] = min(self.COLS - 1, self.cursor[0] + 1)
            elif event.sym in UP_KEYS:
                self.cursor[1] = max(0, self.cursor[1] - 1)
            elif event.sym in DOWN_KEYS:
                self.cursor[1] = min(self.ROWS - 1, self.cursor[1] + 1)
            elif event.sym in CONFIRM_KEYS or event.sym == KeySym.R:
                self.turn(*self.cursor, -1 if event.mod & tcod.event.Modifier.SHIFT else 1)
        elif isinstance(event, tcod.event.MouseMotion):
            pos = mouse_pos(event)
            c = self.cell_at(*pos) if pos else None
            if c:
                self.cursor = list(c)
        elif isinstance(event, tcod.event.MouseButtonDown):
            pos = mouse_pos(event)
            c = self.cell_at(*pos) if pos else None
            if c:
                self.cursor = list(c)
                self.turn(*c, 1 if event.button == tcod.event.MouseButton.LEFT else -1)

    def on_draw(self, console) -> None:
        shade(console, 0.5)
        x, y, w, h = self.rect
        box(console, x, y, w, h, "MAIN BREAKER — CONDUIT ROUTING", fg=(250, 140, 60))
        console.print(x + 3, y + 1, "Route the power from SOURCE to BREAKER.", fg=C.UI_TEXT)
        live = self.powered()
        hot = (255, 170, 60)
        cold = (90, 100, 110)
        sx, sy = self.cell_xy(0, self.src_row)
        console.print(x + 2, sy + 1, "SRC ═", fg=hot)
        dx, dy = self.cell_xy(self.COLS - 1, self.dst_row)
        console.print(dx + self.CW, dy + 1, "═ BRK", fg=hot if self.done else C.UI_DIM)
        for r in range(self.ROWS):
            for c in range(self.COLS):
                cx, cy = self.cell_xy(c, r)
                m = self.cells[r][c]
                on = (c, r) in live
                col = hot if on else cold
                sel = [c, r] == self.cursor
                bg = (40, 30, 20) if sel else (12, 12, 14)
                console.draw_rect(cx, cy, self.CW - 1, self.CH, ord(" "), bg=bg)
                mx, my = cx + 2, cy + 1
                console.print(mx, my, PIPE.get(m, "?"), fg=col, bg=bg)
                if m & N:
                    console.print(mx, my - 1, "║", fg=col, bg=bg)
                if m & S:
                    console.print(mx, my + 1, "║", fg=col, bg=bg)
                if m & E:
                    console.print(mx + 1, my, "═══", fg=col, bg=bg)
                if m & W:
                    console.print(mx - 2, my, "══", fg=col, bg=bg)
        if self.done:
            console.print(x + 3, y + h - 3, "  BREAKER RESTORED  ", fg=C.BLACK, bg=C.GOOD)
        console.print(x + 3, y + h - 2, hints.pick("click rotate · right-click back · arrows+Enter · Esc leave", "D-pad choose · A rotate · X back · B leave"), fg=C.UI_DIM)


class RewirePanel(State):
    opaque = False
    live = True

    def __init__(self, app):
        super().__init__(app)
        self.msg = ""
        self.build()

    def build(self) -> None:
        d = self.engine.deck
        rows = []
        for s in d.systems:
            blocks = "■" * s.cost
            state = "ON " if s.on else "off"
            locked = s.key == "lift" and not d.breaker_ok
            rows.append(Row(f"{s.label:<16} {blocks:<3}", s.key, right=("NO BREAKER" if locked else state),
                            fg=C.GOOD if s.on else C.UI_TEXT))
        rows.append(Row("Close panel", None))
        cur = getattr(self, "menu", None)
        self.menu = MenuList(rows)
        if cur:
            self.menu.cursor = cur.cursor

    def toggle(self, key: str) -> None:
        e = self.engine
        d = e.deck
        s = d.system(key)
        if s is None:
            return
        if not s.on:
            if key == "lift" and not d.breaker_ok:
                self.msg = "The cargo lift's breaker is tripped - fix the conduit first."
                return
            if d.power_used() + s.cost > d.budget:
                self.msg = f"Not enough power: {d.budget - d.power_used()} free, {s.label} needs {s.cost}."
                return
        s.on = not s.on
        e.sfx("toggle_on" if s.on else "power_down")
        d.dirty()
        e.pass_time(5)
        e.make_noise(e.player.x, e.player.y, 3, "you")
        self.msg = f"{s.label}: {'ONLINE' if s.on else 'offline'}."
        e.say(f"Junction: {s.label} {'powered' if s.on else 'cut'}.", C.MSG_SYSTEM)
        if key == "doorlocks" and not s.on:
            e.say("Lockdown doors on this deck release their bolts.", C.MSG_GOOD)
        if key.startswith("lights") and not s.on:
            e.say(f"The {s.label[8:]} section goes dark.", C.MSG_SYSTEM)
        e.update_fov()
        self.build()

    def on_event(self, event) -> None:
        if isinstance(event, tcod.event.KeyDown) and event.sym in CANCEL_KEYS:
            self.close()
            return
        key = self.menu.handle(event)
        if key is None and self.menu.current and self.menu.current.key is None and (
                isinstance(event, tcod.event.KeyDown) and event.sym in CONFIRM_KEYS
                or isinstance(event, tcod.event.MouseButtonDown) and self.menu.row_at(*mouse_pos(event)) is not None):
            self.close()
            return
        if key:
            self.toggle(key)

    def on_draw(self, console) -> None:
        shade(console, 0.55)
        e = self.engine
        d = e.deck
        w, h = 64, 14 + len(d.systems)
        x, y = (R.VIEW_W - w) // 2, (R.SCREEN_H - h) // 2
        box(console, x, y, w, h, f"POWER JUNCTION — DECK {d.letter}", fg=(240, 220, 80))
        used = d.power_used()
        console.print(x + 3, y + 2, f"POWER {used}/{d.budget}", fg=C.WARN)
        for i in range(d.budget):
            console.print(x + 16 + i * 2, y + 2, "■" if i < used else "□", fg=C.WARN if i < used else C.UI_DIM)
        if not d.breaker_ok:
            console.print(x + 30, y + 2, "MAIN BREAKER TRIPPED", fg=C.BAD)
        self.menu.draw(console, x + 3, y + 4, w - 6, len(d.systems) + 1)
        cur = self.menu.current
        s = d.system(cur.key) if cur and cur.key else None
        note = s.note if s and s.note else ("Cuts the lights in that section: darker means harder to see - "
                                            "for everyone." if s and s.key.startswith("lights") else "")
        for i, line in enumerate(wrap(note, w - 6)):
            console.print(x + 3, y + 6 + len(d.systems) + i, line, fg=C.UI_DIM)
        if self.msg:
            console.print(x + 3, y + h - 4, marquee(self.msg, w - 6), fg=C.WARN)
        console.print(x + 3, y + h - 2, hints.pick("Enter/click toggle · Esc close · ship time is running", "A toggle · B close · ship time is running"), fg=C.UI_DIM)


class KeypadScreen(State):
    opaque = False
    live = True
    KEYS = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "CLR", "0", "ENT"]

    def __init__(self, app, target):
        super().__init__(app)
        self.target = target              # a Door, or "reactor"
        self.entry = ""
        self.status = ""
        self.status_t = 0.0
        self.buttons = [Button(k.center(3), k) for k in self.KEYS]
        self.hot = None
        self.done = False

    @property
    def code(self) -> str:
        e = self.engine
        return e.codes["override"] if self.target == "reactor" else self.target.code

    @property
    def label(self) -> str:
        return "REACTOR OVERRIDE" if self.target == "reactor" else self.target.label.upper()

    def press(self, k: str) -> None:
        e = self.engine
        if self.done:
            return
        if k == "CLR":
            self.entry = ""
        elif k == "ENT":
            self.submit()
        elif len(self.entry) < 4:
            self.entry += k
            e.sfx("keypad_press")
            e.pass_time(2)
            if len(self.entry) == 4:
                self.submit()

    def submit(self) -> None:
        e = self.engine
        if self.entry == self.code:
            self.done = True
            self.status, self.status_t = "ACCEPTED", self.app.t
            e.sfx("keypad_ok")
            if self.target == "reactor":
                e.flags["override"] = True
                e.arm()
            else:
                e.unlock(self.target, "keypad accepts the code")
        else:
            self.status, self.status_t = "DENIED", self.app.t
            e.sfx("access_denied")
            e.make_noise(e.player.x, e.player.y, 4, "you")
            e.say("BZZT. Wrong code.", C.WARN)
            self.entry = ""

    def update(self, dt: float) -> None:
        if self.done and self.app.t - self.status_t > 0.8:
            self.close()

    def on_event(self, event) -> None:
        if isinstance(event, tcod.event.KeyDown):
            if event.sym in CANCEL_KEYS:
                self.close()
            elif event.sym in DIGIT_KEYS:
                self.press(DIGIT_KEYS[event.sym])
            elif event.sym == KeySym.BACKSPACE:
                self.entry = self.entry[:-1]
            elif event.sym in (KeySym.RETURN, KeySym.KP_ENTER):
                self.press("ENT")
        elif isinstance(event, tcod.event.MouseMotion):
            pos = mouse_pos(event)
            self.hot = next((b.key for b in self.buttons if pos and b.hit(*pos)), None)
        elif isinstance(event, tcod.event.MouseButtonDown):
            pos = mouse_pos(event)
            for b in self.buttons:
                if pos and b.hit(*pos):
                    self.press(b.key)

    def on_draw(self, console) -> None:
        shade(console, 0.5)
        w, h = 34, 22
        x, y = (R.VIEW_W - w) // 2, (R.SCREEN_H - h) // 2
        red = self.target == "reactor"
        box(console, x, y, w, h, "KEYPAD" if not red else "REACTOR CONTROL", fg=C.RED if red else C.VIOLET)
        console.print(x + 3, y + 2, marquee(self.label, w - 6), fg=C.UI_TEXT)
        shown = " ".join(self.entry.ljust(4, "_"))
        col = C.GOOD if self.status == "ACCEPTED" else C.BAD if self.status == "DENIED" and \
            self.app.t - self.status_t < 0.8 else (120, 255, 160)
        console.draw_rect(x + 8, y + 4, 17, 3, ord(" "), bg=(8, 20, 10))
        console.print(x + 12, y + 5, shown, fg=col, bg=(8, 20, 10))
        for i, b in enumerate(self.buttons):
            bx = x + 5 + (i % 3) * 9
            by = y + 8 + (i // 3) * 2
            b.draw(console, bx, by, hot=self.hot == b.key)
        known = self.engine.known_codes
        hint = known.get("Reactor override" if red else self.target.label)
        if hint:
            console.print(x + 3, y + h - 3, f"datapad: {hint}", fg=C.UI_DIM)
        console.print(x + 3, y + h - 2, hints.pick("digits · Enter · Esc", "A press · X del · B exit"), fg=C.UI_DIM)
