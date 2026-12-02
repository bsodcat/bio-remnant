"""The screen stack and the reusable widgets every screen is built from.

App keeps a stack of State objects. Only the top one gets input; drawing starts at the highest
`opaque` state and goes up, so dialogs draw over the game. A `live` state lets ship time run
in real time while it's open (terminals, hacking, puzzles) - see App.update.

Widgets:
    MenuList  - a scrolling list: keys, mouse hover, click, wheel; disabled rows; right-hand values
    TextView  - wrapped, scrollable text with a scrollbar
    Button    - a clickable rectangle
    box()     - frame + title, using tcod's Console.draw_frame with a custom decoration string
"""
from __future__ import annotations

import re
import textwrap
from dataclasses import dataclass, field
from typing import Any, Callable

import tcod
import tcod.event
from tcod.event import KeySym, Modifier

from .. import colors as C
from .scroll import marquee

# ---------------------------------------------------------------------- keys

UP_KEYS = {KeySym.UP, KeySym.KP_8, KeySym.W}
DOWN_KEYS = {KeySym.DOWN, KeySym.KP_2, KeySym.S}
LEFT_KEYS = {KeySym.LEFT, KeySym.KP_4, KeySym.A}
RIGHT_KEYS = {KeySym.RIGHT, KeySym.KP_6, KeySym.D}
CONFIRM_KEYS = {KeySym.RETURN, KeySym.KP_ENTER, KeySym.SPACE, KeySym.E}
CANCEL_KEYS = {KeySym.ESCAPE}

MOVE_KEYS = {
    KeySym.UP: (0, -1), KeySym.DOWN: (0, 1), KeySym.LEFT: (-1, 0), KeySym.RIGHT: (1, 0),
    KeySym.W: (0, -1), KeySym.S: (0, 1), KeySym.A: (-1, 0), KeySym.D: (1, 0),
    KeySym.HOME: (-1, -1), KeySym.END: (-1, 1), KeySym.PAGEUP: (1, -1), KeySym.PAGEDOWN: (1, 1),
    KeySym.KP_1: (-1, 1), KeySym.KP_2: (0, 1), KeySym.KP_3: (1, 1), KeySym.KP_4: (-1, 0),
    KeySym.KP_6: (1, 0), KeySym.KP_7: (-1, -1), KeySym.KP_8: (0, -1), KeySym.KP_9: (1, -1),
}
WAIT_KEYS = {KeySym.KP_5, KeySym.PERIOD, KeySym.SPACE, KeySym.CLEAR}

DIGIT_KEYS = {getattr(KeySym, f"N{i}"): str(i) for i in range(10)}
DIGIT_KEYS.update({getattr(KeySym, f"KP_{i}"): str(i) for i in range(10)})


def shift(event) -> bool:
    return bool(event.mod & Modifier.SHIFT)


def wheel_lines(event: tcod.event.MouseWheel) -> int:
    """Wheel up = negative (scroll back), honouring 'natural scrolling'."""
    y = -event.y if event.flipped else event.y
    return -int(y)


def mouse_fpos(event) -> tuple[float, float] | None:
    """The mouse's exact (fractional) console position - for the textured map, whose cells don't
    line up with console cells."""
    pos = getattr(event, "position", None)
    if pos is None:
        return None
    return float(pos[0]), float(pos[1])


def mouse_pos(event) -> tuple[int, int] | None:
    pos = getattr(event, "integer_position", None)
    if pos is None:
        pos = getattr(event, "position", None)
    if pos is None:
        return None
    return int(pos[0]), int(pos[1])


# ---------------------------------------------------------------------- drawing helpers

FRAME = "╔═╗║ ║╚═╝"
THIN = "┌─┐│ │└─┘"
ROUND = "╭─╮│ │╰─╯"


def box(console: tcod.console.Console, x: int, y: int, w: int, h: int, title: str = "", *,
        fg=C.UI_FRAME, bg=C.UI_BG, title_fg=C.UI_TITLE, deco: str = FRAME, clear: bool = True) -> None:
    """tcod: draw_frame with a decoration string (any 9 glyphs), then the title inset."""
    console.draw_frame(x, y, w, h, clear=clear, fg=fg, bg=bg, decoration=deco)
    if title:
        t = f" {title} "
        console.print(x + 2, y, marquee(t, w - 4), fg=title_fg, bg=bg)


def shade(console: tcod.console.Console, k: float = 0.45) -> None:
    """Darken everything already drawn (dialogs over the game). tcod: console.rgb is numpy."""
    from .. import render
    keep = render.holes(console)              # the textured map shows through these: dim the
    rgb = console.rgb                         # map layer itself instead
    rgb["fg"] = (rgb["fg"] * k).astype("u1")
    rgb["bg"] = (rgb["bg"] * k).astype("u1")
    if keep.any():
        rgb["bg"][keep] = render.HOLE
        render.dim_layer(k)


def live_banner(console, t: float, clock: str) -> None:
    """Across the top of the screen while a live screen (hacking, terminals, puzzles) is open:
    the game is NOT paused. A pulsing red bar, a blinking dot and the ship clock ticking."""
    import math
    text = f"  ●  LIVE  ·  SHIP TIME {clock}  ·  THE SHIP DOESN'T WAIT  "
    pulse = 0.5 + 0.5 * math.sin(t * 4.0)
    bg = (int(80 + 80 * pulse), 8, 12)
    x = (console.width - len(text)) // 2
    console.print(x, 0, text, fg=(255, 232, 232), bg=bg)
    on = int(t * 2) % 2 == 0
    console.print(x + 2, 0, "●", fg=(255, 70, 70) if on else (120, 30, 30), bg=bg)


# colour tags for skim-reading text: "{k|E / Enter}" etc. (TextView(rich=True))
TAG_COLOURS = {
    "h": (235, 255, 245),     # headings
    "k": (255, 214, 120),     # keys and controls
    "d": (255, 100, 85),      # danger
    "g": (110, 230, 140),     # good: goals, what helps
    "i": (120, 200, 255),     # items, tools, devices
    "s": (200, 160, 255),     # meters and senses: NOISE, SEEN...
    "p": (90, 215, 215),      # places and things in the world
}
_TAG = re.compile(r"\{([a-z])\|([^{}]*)\}")


def parse_markup(text: str) -> tuple[str, list]:
    """'{k|E} opens' -> ('E opens', [colour per character, None = the default])."""
    plain, colours, pos = [], [], 0
    for m in _TAG.finditer(text):
        plain.append(text[pos:m.start()])
        colours += [None] * (m.start() - pos)
        plain.append(m.group(2))
        colours += [TAG_COLOURS.get(m.group(1))] * len(m.group(2))
        pos = m.end()
    plain.append(text[pos:])
    colours += [None] * (len(text) - pos)
    return "".join(plain), colours


def wrap_rich(text: str, width: int) -> list[list[tuple[str, tuple | None]]]:
    """Word-wrap marked-up text (continuation lines keep the paragraph's indent). Each line is
    a list of (text, colour) runs."""
    out = []
    for para in text.split("\n"):
        plain, colours = parse_markup(para)
        if not plain.strip():
            out.append([])
            continue
        indent = len(plain) - len(plain.lstrip(" "))
        words = [m.span() for m in re.finditer(r"\S+", plain)]
        lines, start, end = [], 0, 0               # char spans of `plain` per output line
        for ws, we in words:
            first = not lines and start == 0
            room = width - (0 if first else indent)
            if end and (we - start) > room and end > start:
                lines.append((start, end))
                start = ws
            elif not end:
                start = 0 if first else ws
            end = we
        lines.append((start, end))
        for n, (a, b) in enumerate(lines):
            chars = [(c, colours[i]) for i, c in zip(range(a, b), plain[a:b])]
            if n:
                chars = [(" ", None)] * indent + chars
            runs: list = []
            for c, col in chars:
                if runs and runs[-1][1] == col:
                    runs[-1] = (runs[-1][0] + c, col)
                else:
                    runs.append((c, col))
            out.append(runs)
    return out


def wrap(text: str, width: int) -> list[str]:
    out: list[str] = []
    for para in text.split("\n"):
        if not para.strip():
            out.append("")
            continue
        indent = len(para) - len(para.lstrip(" "))
        out += textwrap.wrap(para, width, subsequent_indent=" " * indent, replace_whitespace=False,
                             drop_whitespace=True) or [""]
    return out


def bar(console, x: int, y: int, w: int, frac: float, fg, bg=(30, 30, 30)) -> None:
    """A smooth bar with eighth-blocks (sharp thanks to procedural_block_elements)."""
    frac = max(0.0, min(1.0, frac))
    eighths = " ▏▎▍▌▋▊▉█"
    full = int(frac * w * 8)
    for i in range(w):
        n = max(0, min(8, full - i * 8))
        console.print(x + i, y, eighths[n], fg=fg, bg=bg)


def centred(console, y: int, text: str, fg=C.UI_TEXT, bg=None, x0: int = 0, w: int | None = None) -> None:
    w = console.width if w is None else w
    console.print(x0 + (w - len(text)) // 2, y, text, fg=fg, bg=bg)


# ---------------------------------------------------------------------- widgets

@dataclass
class Row:
    label: str
    key: Any = None
    enabled: bool = True
    right: str = ""
    fg: tuple | None = None
    hint: str = ""


@dataclass
class MenuList:
    sound = None                        # App sets this: callable(effect name)
    rows: list
    cursor: int = 0
    scroll: int = 0
    rect: tuple = (0, 0, 0, 0)          # set when drawn: x, y, w, h
    wrap_around: bool = True

    def __post_init__(self):
        self.cursor = self.first_enabled(self.cursor)

    def first_enabled(self, start: int) -> int:
        for i in range(start, len(self.rows)):
            if self.rows[i].enabled:
                return i
        return 0

    @property
    def current(self) -> Row | None:
        return self.rows[self.cursor] if self.rows else None

    def move(self, by: int) -> None:
        if not self.rows:
            return
        i = self.cursor
        for _ in range(len(self.rows)):
            i += by
            if self.wrap_around:
                i %= len(self.rows)
            else:
                i = max(0, min(len(self.rows) - 1, i))
            if self.rows[i].enabled:
                self.cursor = i
                break
        self.keep_visible()

    def keep_visible(self) -> None:
        h = max(1, self.rect[3])
        if self.cursor < self.scroll:
            self.scroll = self.cursor
        elif self.cursor >= self.scroll + h:
            self.scroll = self.cursor - h + 1

    def row_at(self, mx: int, my: int) -> int | None:
        x, y, w, h = self.rect
        if x <= mx < x + w and y <= my < y + h:
            i = self.scroll + my - y
            if 0 <= i < len(self.rows):
                return i
        return None

    def arrow_at(self, event) -> tuple[Any, int] | None:
        """A left click on a row's '◄' / '►' value arrows: (row key, -1 or +1), else None.
        Each arrow's hot zone is the arrow and the space beside it."""
        if not (isinstance(event, tcod.event.MouseButtonDown) and event.button == tcod.event.MouseButton.LEFT):
            return None
        pos = mouse_pos(event)
        i = self.row_at(*pos) if pos else None
        if i is None or not self.rows[i].enabled:
            return None
        row = self.rows[i]
        if not (row.right.startswith("◄") and row.right.endswith("►")):
            return None
        x, _, w, _ = self.rect
        left = x + w - len(self.fit_right(row.right, w))     # where '◄' is drawn
        self.cursor = i
        if left <= pos[0] <= left + 1:
            return row.key, -1
        if x + w - 2 <= pos[0] <= x + w - 1:
            return row.key, 1
        return None

    def handle(self, event) -> Any:
        """Returns the chosen row's key on Enter/click, else None. Plays the menu sounds."""
        before = self.cursor
        key = self._handle(event)
        if MenuList.sound is not None:
            if key is not None:
                MenuList.sound("ui_select")
            elif self.cursor != before:
                MenuList.sound("ui_move")
        return key

    def _handle(self, event) -> Any:
        if isinstance(event, tcod.event.KeyDown):
            if event.sym in UP_KEYS:
                self.move(-1)
            elif event.sym in DOWN_KEYS:
                self.move(1)
            elif event.sym == KeySym.PAGEUP:
                self.move(-max(1, self.rect[3] - 1))
            elif event.sym == KeySym.PAGEDOWN:
                self.move(max(1, self.rect[3] - 1))
            elif event.sym in CONFIRM_KEYS and self.current and self.current.enabled:
                return self.current.key
        elif isinstance(event, tcod.event.MouseMotion):
            pos = mouse_pos(event)
            i = self.row_at(*pos) if pos else None
            if i is not None and self.rows[i].enabled:
                self.cursor = i
        elif isinstance(event, tcod.event.MouseButtonDown) and event.button == tcod.event.MouseButton.LEFT:
            pos = mouse_pos(event)
            i = self.row_at(*pos) if pos else None
            if i is not None and self.rows[i].enabled:
                self.cursor = i
                return self.rows[i].key
        elif isinstance(event, tcod.event.MouseWheel):
            pos = mouse_pos(event)
            if pos is None or self.row_at(*pos) is not None or True:
                self.scroll = max(0, min(max(0, len(self.rows) - self.rect[3]), self.scroll + wheel_lines(event)))
        return None

    @staticmethod
    def fit_right(right: str, w: int) -> str:
        """A row's value, at most 3/5 of the row; arrows stay put while the middle scrolls."""
        room = max(8, w * 3 // 5)
        if len(right) <= room:
            return right
        if right.startswith("◄") and right.endswith("►"):
            return "◄ " + marquee(right[1:-1].strip(), room - 4) + " ►"
        return marquee(right, room)

    def draw(self, console, x: int, y: int, w: int, h: int, *, fg=C.UI_TEXT, sel_fg=C.UI_SELECT_FG,
             sel_bg=C.UI_SELECT_BG, dim=C.UI_DISABLED, marker: str = "►") -> None:
        self.rect = (x, y, w, h)
        self.keep_visible()
        for row_i in range(h):
            i = self.scroll + row_i
            if i >= len(self.rows):
                break
            row = self.rows[i]
            sel = i == self.cursor
            col = row.fg or fg
            if not row.enabled:
                col = row.fg or dim             # a caption can choose its own colour
            bg = sel_bg if sel and row.enabled else None
            if bg:
                console.draw_rect(x, y + row_i, w, 1, ord(" "), bg=bg)
            right = self.fit_right(row.right, w)
            room = w - len(right) - 1 - 2                       # 2: the marker column
            label = (marker + " " if sel and row.enabled else "  ") + marquee(row.label, room)
            console.print(x, y + row_i, label, fg=sel_fg if sel and row.enabled else col, bg=bg)
            if right:
                console.print(x + w - len(right), y + row_i, right,
                              fg=sel_fg if sel and row.enabled else col, bg=bg)
        if len(self.rows) > h:
            scrollbar(console, x + w, y, h, self.scroll, len(self.rows))


def scrollbar(console, x: int, y: int, h: int, top: int, total: int, fg=C.UI_FRAME_HI) -> None:
    if total <= h:
        return
    for i in range(h):
        console.print(x, y + i, "│", fg=C.UI_DIM)
    size = max(1, h * h // total)
    pos = (h - size) * top // max(1, total - h)
    for i in range(size):
        console.print(x, y + pos + i, "█", fg=fg)


@dataclass
class TextView:
    text: str = ""
    width: int = 40
    scroll: int = 0
    lines: list = field(default_factory=list)
    rect: tuple = (0, 0, 0, 0)
    rich: bool = False                  # text has {tag|colour} markup (see TAG_COLOURS)
    end: tuple | None = None            # set by draw: the cell after the last character drawn

    def set(self, text: str, width: int) -> None:
        self.text, self.width = text, width
        self.lines = wrap_rich(text, width) if self.rich else wrap(text, width)
        self.scroll = 0

    def handle(self, event) -> bool:
        h = max(1, self.rect[3])
        top = max(0, len(self.lines) - h)
        before = self.scroll
        if isinstance(event, tcod.event.KeyDown):
            if event.sym in (KeySym.UP, KeySym.KP_8):
                self.scroll -= 1
            elif event.sym in (KeySym.DOWN, KeySym.KP_2):
                self.scroll += 1
            elif event.sym == KeySym.PAGEUP:
                self.scroll -= h - 1
            elif event.sym == KeySym.PAGEDOWN:
                self.scroll += h - 1
            elif event.sym == KeySym.HOME:
                self.scroll = 0
            elif event.sym == KeySym.END:
                self.scroll = top
        elif isinstance(event, tcod.event.MouseWheel):
            self.scroll += wheel_lines(event) * 2
        self.scroll = max(0, min(top, self.scroll))
        return self.scroll != before

    def draw(self, console, x: int, y: int, w: int, h: int, fg=C.UI_TEXT, chars: int | None = None) -> None:
        """Draw the visible lines; with `chars`, only that many characters (typing out). Leaves
        `end` at the cell just after the last character drawn - where a terminal's cursor sits -
        or None when that spot is scrolled out of view."""
        if w != self.width:
            keep = self.scroll
            self.set(self.text, w)
            self.scroll = keep
        self.rect = (x, y, w, h)
        self.end = None
        shown = 0
        typing = False                                   # stopped part way through the text
        for i in range(h):
            j = self.scroll + i
            if j >= len(self.lines):
                break
            line = self.lines[j]
            if self.rich:
                cx = x
                for run, colour in line:
                    console.print(cx, y + i, run, fg=colour or fg)
                    cx += len(run)
                self.end = (cx, y + i)
                continue
            if chars is not None:
                if shown >= chars:
                    typing = True
                    if i > 0:                            # the newline is typed: next line's start
                        self.end = (x, y + i)
                    break
                full = len(line)
                line = line[: max(0, chars - shown)]
                shown += full + 1
                typing = len(line) < full
            console.print(x, y + i, line, fg=fg)
            self.end = (x + len(line), y + i)
            if typing:
                break
        if self.end is not None:
            last = self.scroll + (self.end[1] - y)
            if not typing and last < len(self.lines) - 1:
                self.end = None                          # the text runs on below the window
            elif self.end[0] >= x + w:                   # a full line: the cursor wraps
                self.end = (x, self.end[1] + 1) if self.end[1] + 1 < y + h else None
        if len(self.lines) > h:
            scrollbar(console, x + w, y, h, self.scroll, len(self.lines))


@dataclass
class Button:
    label: str
    key: Any
    rect: tuple = (0, 0, 0, 0)
    enabled: bool = True

    def draw(self, console, x: int, y: int, *, hot: bool = False, fg=C.UI_TEXT, bg=(20, 40, 36),
             hot_bg=C.UI_SELECT_BG) -> None:
        text = f"[ {self.label} ]"
        self.rect = (x, y, len(text), 1)
        col = fg if self.enabled else C.UI_DISABLED
        console.print(x, y, text, fg=C.UI_SELECT_FG if hot and self.enabled else col,
                      bg=hot_bg if hot and self.enabled else bg)

    def hit(self, mx: int, my: int) -> bool:
        x, y, w, h = self.rect
        return self.enabled and x <= mx < x + w and y <= my < y + h


# ---------------------------------------------------------------------- the stack

class State:
    opaque = True          # draws over everything beneath it
    live = False           # ship time keeps running while this is open
    endgame = False        # death / victory screens (never interrupted)

    def __init__(self, app: "App"):
        self.app = app

    @property
    def engine(self):
        return self.app.engine

    def on_event(self, event) -> None:
        pass

    def update(self, dt: float) -> None:
        pass

    def on_draw(self, console) -> None:
        pass

    def close(self) -> None:
        if self.app.top is self:
            self.app.pop()


class App:
    def __init__(self, context, settings, console):
        self.context, self.settings, self.console = context, settings, console
        self.stack: list[State] = []
        self.running = True
        self.engine = None
        self.pad = None                     # gamepad.Gamepad (main.py)
        self.mouse: tuple[int, int] = (-1, -1)
        self.t = 0.0
        self.shake = 0.0
        self.live_clock = 0.0
        self.fonts = None                   # fonts.FontManager for the current tileset (main.py)
        from ..audio import NullAudio
        self.audio = NullAudio()            # main.py swaps in audio.Audio
        MenuList.sound = lambda name: self.audio.play(name)
        self.sprites: list = []             # drawn over the console this frame (ui/backdrop.ShipSprite)

    @property
    def top(self) -> State | None:
        return self.stack[-1] if self.stack else None

    def push(self, state: State) -> State:
        self.stack.append(state)
        return state

    def pop(self) -> None:
        if self.stack:
            self.stack.pop()

    def replace(self, state: State) -> None:
        self.pop()
        self.push(state)

    def reset(self, state: State) -> None:
        self.stack = [state]

    def back_to(self, cls) -> State | None:
        while self.stack and not isinstance(self.stack[-1], cls):
            self.stack.pop()
        return self.top

    def draw(self, console) -> None:
        start = 0
        for i, s in enumerate(self.stack):
            if s.opaque:
                start = i
        for s in self.stack[start:]:
            s.on_draw(console)
        top, eng = self.top, self.engine
        if top is not None and top.live and eng is not None and not eng.dead and not eng.ending:
            live_banner(console, self.t, eng.clock())

    def update(self, dt: float) -> None:
        self.t += dt
        top = self.top
        if top is None:
            self.running = False
            return
        top.update(dt)
        self.audio.update(dt, self)
        eng = self.engine
        if eng is not None and top.live and not eng.dead and not eng.ending:
            self.live_clock += dt
            ticks = int(self.live_clock * 10)               # 10 ticks = 1 real second
            if ticks:
                self.live_clock -= ticks / 10
                eng.pass_time(ticks)
        else:
            self.live_clock = 0.0
        if eng is not None and (eng.dead or eng.ending) and eng.requests and self.top is not None                 and not self.top.endgame:
            from .game import GameScreen                      # whatever's open gets interrupted
            if not isinstance(self.top, GameScreen):
                self.back_to(GameScreen)
