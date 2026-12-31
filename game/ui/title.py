"""Title, new game, options and help.

The backdrop (ui/backdrop.py) is a looming gas giant and the departing NOSTROMO, under a glitching
block-letter logo.
"""
from __future__ import annotations

import functools
import math
import random

import numpy as np
import tcod
import tcod.event
import tcod.noise
from tcod.event import KeySym

from .. import hints
from .scroll import marquee
from .. import NAME, __version__
from .. import colors as C
from .. import display, save, textures
from .. import tiles as T
from .. import fonts as F
from ..config import DIFFICULTIES, DIFFICULTY_LABELS, TEXTURE_COLORS

TEXTURE_COLOR_NOTES = {
    "game": "the game colors your images: draw them white / gray",
    "lit": "your images' own colors, darkened by the ship's lighting",
    "flat": "your images' own colors at full brightness where you can see",
}
from ..crash import ISSUES_URL, ITCH_URL
from . import drift
from .backdrop import Backdrop
from .base import (CANCEL_KEYS, CONFIRM_KEYS, DIGIT_KEYS, LEFT_KEYS, RIGHT_KEYS, MenuList, Row, State, TextView,
                   box, centered, mouse_pos, shade)

LOGO_FONT = {
    "B": ["█████ ", "██  ██", "█████ ", "██  ██", "█████ "],
    "I": ["██", "██", "██", "██", "██"],
    "O": [" ████ ", "██  ██", "██  ██", "██  ██", " ████ "],
    "-": ["     ", "     ", "████ ", "     ", "     "],
    "R": ["█████ ", "██  ██", "█████ ", "██ ██ ", "██  ██"],
    "E": ["██████", "██    ", "█████ ", "██    ", "██████"],
    "M": ["██   ██", "███ ███", "██ █ ██", "██   ██", "██   ██"],
    "N": ["██   ██", "███  ██", "██ █ ██", "██  ███", "██   ██"],
    "A": [" ████ ", "██  ██", "██████", "██  ██", "██  ██"],
    "T": ["██████", "  ██  ", "  ██  ", "  ██  ", "  ██  "],
}

DIFF_TEXT = {
    "Survivor": "The Remnant is slower to notice you and slower to follow. Hacks are forgiving. "
                "One custodian per deck. Recommended for a first run.",
    "Hardened": "The intended experience. It hears well, it hunts fast, it never stays away for long.",
    "Nightmare": "It hears everything. Short hack windows, more custodians, a shorter fuse. "
                 "You will die. A lot.",
}

HELP = """{h|BIO-REMNANT — HOW TO SURVIVE}

You are the last living crew member aboard the {p|DSV CALDERA VANE}. Something the company pulled out of a ruin on Kessra IV is loose on the ship. {d|You cannot kill it.} You can {g|hide} from it, {g|fool} it, and - if you are very lucky - {g|blow the ship up underneath it}.

{g|Playing with a controller? See CONTROLLER below.}

{h|GOAL}
  1. Get out of {p|quarantine (Deck B)}. Find the {i|splicer} and the {i|motion tracker}.
  2. Find keycards: {i|amber}, then {i|red} (command level).
  3. {p|Deck A}: the {i|captain's terminal} holds the {g|self-destruct override code}.
  4. Restore {p|Deck B}'s {i|breaker} and power the {i|cargo lift} down to {p|Engineering (Deck C)}.
  5. Crank open the {g|three coolant interlocks}. Enter the override at {i|reactor control}.
  6. Seat a {i|launch fuse}, power the clamps, and {g|get to the shuttle} {d|before the reactor goes}.
  (You can prep the shuttle before arming the reactor - {d|the clock is short}.)

{h|MOVING}
  {k|Arrows / WASD / numpad}    move (numpad, {k|Home/End/PgUp/PgDn} for diagonals)
  {k|Shift} + move              run: fast, {d|LOUD}, uses {s|stamina}
  {k|C}                         crouch / stand. Crouched you're {g|quieter} and {g|harder to see},
                            and you can crawl under desks
  {k|Space . numpad-5}          wait a second and {g|listen}
  {k|Z}                         skip 10 seconds (stops if anything happens)
  {k|Mouse left-click}          walk there (or use the thing if you're next to it)
  {k|Mouse right-click}         context menu: sneak there, throw here, examine...
  {k|Mouse wheel / + -}         zoom the map in and out (1x-4x); {k|0} or {k|[ RESET ]} goes back to 1x

{h|DOING}
  {k|E / Enter}    interact: doors, terminals, lockers, vents, lifts, bodies, consoles
  {k|X}            close an adjacent door (doors {g|stop sight} and {g|muffle sound}).
                 {g|A door you shut holds the Remnant} while it batters it - then {d|it's wrecked}
  {k|F}            {i|flashlight} - you see more, and {d|you are SEEN more}
  {k|T}            raise / lower the {i|motion tracker}
  {k|H}            {g|hold your breath} while hiding in a locker
  {k|1-6}          quick items: {i|noisemaker}, {i|flare}, {i|EMP}, {i|trauma kit}, {i|flamethrower}, {i|stun baton}
  {k|I L M O}      inventory, datapad (logs + codes), deck map, objectives
  {k|Esc}          pause menu       {k|F11 / Alt+Enter}   fullscreen

{h|STEALTH}
  {s|NOISE}: every action makes noise (see the {s|NOISE} meter, and the ripple on the map). Sound
  travels along corridors and through open doors - {g|closed doors and bulkheads muffle it}. If
  {d|the Remnant hears you, it comes to look}.
  {s|SIGHT}: the {s|SEEN} meter is how visible you are - {d|lamps, flares and your own flashlight} light
  you up; {g|crouching, cover and darkness hide you}. Cut a section's lights at a {i|power junction}
  to make it darker (for both of you).
  {s|HIDING}: {g|lockers make you invisible} - {d|unless it watched you get in}. If it sniffs at your
  locker, {k|HOLD YOUR BREATH (H)} and {d|don't let the meter run out}.
  {s|VENTS}: stand on a grate ({i|≡}) and press {k|E} to crawl in. {d|The Remnant uses the ducts too.}
  {s|TRACKER}: shows movement within {g|18 m}, {g|through walls}, including in the ducts (hollow rings).
  It chirps when something is close - {d|and the chirp can be heard}.

{h|THE REMNANT}
  It roams. It investigates sounds. {d|If it sees you, it hunts}: {g|break line of sight and hide}.
  {d|If it's next to you while hunting, you're dead.} {g|Fire} is the only thing that drives it off:
  a {i|flamethrower} burst sends it fleeing into the ducts for a while.
  After you take a lift, {d|it will follow you} - eventually.

{h|CUSTODIANS}
  Maintenance drones turned enforcers. They {d|hit hard} and they {d|TALK} - loudly - which {d|brings}
  {d|the Remnant}. A {i|stun baton} or an {i|EMP charge} shuts them down for a while.

{h|HACKING & PUZZLES} ({d|ship time keeps running while you work!})
  {p|Lockdown doors}: splicer {i|SIGNAL LATTICE} - pick the target glyphs in order {d|before time runs out}.
  {p|Locked terminals}: splicer {i|CIPHER} - Mastermind: {g|●} right digit right place, {s|○} right digit wrong place.
  {p|Keypads}: codes are in logs; your {i|datapad} records any code you read.
  {p|Breaker conduit}: rotate pipes so power flows from source to breaker.
  {p|Power junction} ({i|Φ}): share a small power budget between lights, door locks, vents and lifts.
  {g|Unpowered Door Locks release every lockdown door on that deck.}

{h|SAVING}
  {d|Only} at {i|emergency comm stations} ({i|☼}). Die, and you wake at the last one you used.
"""


GITHUB_URL = "https://github.com/bsodcat/bio-remnant"

ABOUT = f"""{{h|BIO-REMNANT}}  v{__version__}

A survival-horror stealth roguelike. You are the last living crew member of the deep-salvage ship {{p|DSV CALDERA VANE}}, and the thing they brought back from Kessra IV is loose in the ducts. {{d|You can't kill it.}} Hack your way through a locked-down ship, {{g|arm the reactor's self-destruct}}, and reach the shuttle before it goes up. Every run builds a new ship around the same three decks.

{{h|FROM THE DEV}}
Made by {{k|bsodcat}} with {{i|python-tcod}}. The music and the electronic sounds are synthesized from scratch; the physical sound effects are edited from public domain (CC0) clips. The game is still growing: new lore, rooms and systems arrive with each release.

{{h|QUESTIONS, COMMENTS, BUG REPORTS}}
I'd love to hear from you about anything in the game: what scared you, what broke, what you wish it did. Leave a comment on the {{p|itch.io page}}, or open an issue on {{p|GitHub}}. For a bug, please say what you were doing and attach {{i|crash.log}} if there is one (it's in {{i|%APPDATA%\\BIO-REMNANT}} on Windows, {{i|~/.bio-remnant}} on Mac and Linux).

  {{k|itch.io}}   {ITCH_URL}
  {{k|GitHub}}    {GITHUB_URL}
  {{k|Bugs}}      {ISSUES_URL}

{{h|CREDITS}}
  Font: Classic Console Neue (c) DeeJayy, MIT license.
  BIOS / ROM fonts: The Ultimate Oldschool PC Font Pack by VileR (int10h.org), CC BY-SA 4.0.
"""


def open_link(url: str) -> bool:
    import webbrowser
    try:
        return webbrowser.open(url)
    except Exception:                                  # no browser: the URL is printed on screen
        return False


def start_game(app, seed: int, difficulty: str, intro: bool = True) -> None:
    from ..engine import Engine
    from .game import GameScreen
    from .menus import IntroScreen
    app.engine = Engine(seed, difficulty)
    app.reset(IntroScreen(app) if intro else GameScreen(app))


LOGO_TEXT = "BIO-REMNANT"
SUBTITLE = "a survival horror roguelike"
SUBTITLE_FG = (90, 140, 120)


def logo_width() -> int:
    return sum(len(LOGO_FONT[c][0]) + 1 for c in LOGO_TEXT) - 1


def draw_logo(console, y: int, t: float) -> None:
    """The block-letter logo, centered, with the subtitle under it."""
    draw_logo_letters(console, (console.width - logo_width()) // 2, y, t)
    centered(console, y + 6, SUBTITLE, fg=SUBTITLE_FG)


def draw_logo_letters(console, x0: int, y: int, t: float, wave_x0: int | None = None) -> None:
    """The whole block-letter logo with its top-left at (x0, y). `wave_x0` = the screen column the
    shimmer is phased from (its home), so it looks the same wherever it's drawn."""
    text = LOGO_TEXT
    widths = [len(LOGO_FONT[c][0]) + 1 for c in text]
    shift = 0 if wave_x0 is None else wave_x0 - x0
    rng = random.Random(int(t * 10))
    glitch = rng.random() < 0.08
    for row in range(5):
        dx = rng.randint(-2, 2) if glitch and rng.random() < 0.5 else 0
        x = x0 + dx
        for c, wdt in zip(text, widths):
            line = LOGO_FONT[c][row]
            for i, ch in enumerate(line):
                if ch != " ":
                    k = 0.75 + 0.25 * math.sin(t * 2 + (x + i + shift) * 0.12 + row * 0.5)
                    g = int(220 * k)
                    console.print(x + i, y + row, "█", fg=(int(g * 0.55), g, int(g * 0.7)))
                    if glitch and rng.random() < 0.05:
                        console.print(x + i + 1, y + row, "▓", fg=(255, 60, 60))
            x += wdt


def draw_logo_glyph(console, x: int, y: int, t: float, *, ch: str, wave_x: int, seed: int) -> None:
    """One block letter of the logo, broken off: same shimmer (phased from its home column
    `wave_x`) and its own occasional glitch."""
    rng = random.Random(int(t * 10) * 97 + seed)
    glitch = rng.random() < 0.08
    for row in range(5):
        dx = rng.randint(-1, 1) if glitch and rng.random() < 0.5 else 0
        for i, c in enumerate(LOGO_FONT[ch][row]):
            if c != " ":
                k = 0.75 + 0.25 * math.sin(t * 2 + (wave_x + i) * 0.12 + row * 0.5)
                g = int(220 * k)
                console.print(x + dx + i, y + row, "█", fg=(int(g * 0.55), g, int(g * 0.7)))
                if glitch and rng.random() < 0.05:
                    console.print(x + dx + i + 1, y + row, "▓", fg=(255, 60, 60))


def logo_parts(x0: int) -> tuple:
    """The logo breaks into its block letters (drift.Part tuples, relative to the logo)."""
    parts, x = [], 0
    for i, c in enumerate(LOGO_TEXT):
        w = len(LOGO_FONT[c][0])
        parts.append((f"logo:{i}{c}", x, 0, w, 5,
                      functools.partial(draw_logo_glyph, ch=c, wave_x=x0 + x, seed=i), ()))
        x += w + 1
    return tuple(parts)


FOOTER_LEFT = f"{NAME} v{__version__}  ·  python-tcod {tcod.__version__}"
FOOTER_RIGHT = "mouse or arrows · Enter select · Esc quit"
FOOTER_PAD = "D-pad or left stick · A select"
MENU_W, MENU_Y = 40, 16
RESET_AFTER = 300.0     # seconds with no clicks before a knocked-about title tidies itself up
RESET_FADE = 1.5        # seconds to fade out, and again to fade back in


class TitleScreen(State):
    def __init__(self, app):
        super().__init__(app)
        self.backdrop = Backdrop()
        self.build()
        self.field = self.make_field()
        self.idle = 0.0                 # seconds since the last push, while anything is out of place
        self.fading: float | None = None   # seconds into the fade-out / reset / fade-in

    @property
    def brightness(self) -> float:
        if self.fading is None:
            return 1.0
        if self.fading < RESET_FADE:
            return 1.0 - self.fading / RESET_FADE
        return min(1.0, (self.fading - RESET_FADE) / RESET_FADE)

    def reset_title(self) -> None:
        """Everything back where it started: logo, subtitle, footer - and the ship parked again."""
        self.backdrop = Backdrop()
        self.field = self.make_field()
        self.idle = 0.0

    def build(self) -> None:
        rows = []
        if save.exists():
            rows.append(Row("Continue (last comm station)", "continue"))
            when = save.saved_label()
            if when:                                      # a caption: the cursor skips it
                rows.append(Row(f"  saved {when}", "saved_at", enabled=False, fg=(140, 170, 162)))
        rows += [Row("New game", "new"), Row("Options", "options"), Row("How to play", "help"),
                 Row("About", "about"), Row("Quit", "quit")]
        self.menu = MenuList(rows)

    def menu_box(self) -> tuple[int, int, int, int]:
        return (display.SCREEN_W - MENU_W) // 2, MENU_Y, MENU_W, len(self.menu.rows) + 4

    def make_field(self) -> drift.Field:
        """The logo, subtitle and footer lines, as things you can shove into space."""
        self.footer_pad = hints.pad_active()
        W, H = display.SCREEN_W, display.SCREEN_H
        lw = logo_width()
        lx = (W - lw) // 2
        bodies = [
            drift.Body("logo", lx, 6, lw, 5,
                       lambda con, x, y, t: draw_logo_letters(con, x, y, t, wave_x0=lx), logo_parts(lx)),
            drift.text_body("subtitle", (W - len(SUBTITLE)) // 2, 12, SUBTITLE, SUBTITLE_FG),
            drift.text_body("footer-left", 2, H - 2, FOOTER_LEFT, C.UI_DIM),
            drift.text_body("footer-right", W - 44, H - 2, hints.pick(FOOTER_RIGHT, FOOTER_PAD), C.UI_DIM),
        ]
        return drift.Field(bodies, W, H, avoid=self.menu_box(),
                           sound=lambda *a, **k: self.app.audio.play(*a, **k))

    def update(self, dt: float) -> None:
        if hints.pad_active() != self.footer_pad and not self.field.touched:
            self.field = self.make_field()            # the footer names the other device
        self.field.avoid = self.menu_box()            # a Continue row can come and go
        self.field.step(dt)
        # left knocked about for ~5 minutes: fade out, put it all back, fade in
        if self.fading is None:
            self.idle = self.idle + dt if self.field.touched else 0.0
            if self.idle >= RESET_AFTER:
                self.fading = 0.0
        else:
            before = self.fading
            self.fading += dt
            if before < RESET_FADE <= self.fading:
                self.reset_title()
            if self.fading >= 2 * RESET_FADE:
                self.fading = None
        self.field.fade = self.brightness

    def on_event(self, event) -> None:
        if isinstance(event, tcod.event.KeyDown) and event.sym in CANCEL_KEYS:
            self.app.running = False
            return
        if isinstance(event, tcod.event.MouseButtonDown) and event.button == tcod.event.MouseButton.LEFT:
            pos = getattr(event, "position", None)
            if self.fading is None and pos is not None and self.field.push(float(pos[0]), float(pos[1])):
                self.idle = 0.0
                return                                 # shoved something into space
        key = self.menu.handle(event)
        if key == "continue":
            eng = save.load()
            if eng is None:
                self.build()
                return
            from .game import GameScreen
            self.app.engine = eng
            self.app.reset(GameScreen(self.app))
            eng.say("Comm station log restored.", C.MSG_SYSTEM)
        elif key == "new":
            self.app.push(NewGameScreen(self.app, self.backdrop))
        elif key == "options":
            self.app.push(OptionsScreen(self.app, backdrop=self.backdrop))
        elif key == "help":
            self.app.push(HelpScreen(self.app))
        elif key == "about":
            self.app.push(AboutScreen(self.app, self.backdrop))
        elif key == "quit":
            self.app.running = False

    def on_draw(self, console) -> None:
        t = self.app.t
        tileset = current_fonts(self.app).tileset
        self.backdrop.draw(console, t, tileset, self.app.sprites)
        # logo, subtitle, footer: in place until pushed, then sprites flying off (GPU only)
        gpu = getattr(self.app.context, "sdl_renderer", None) is not None
        self.field.draw(console, t, self.app.sprites, tileset if gpu else None)
        x, y, w, h = self.menu_box()
        box(console, x, y, w, h, fg=C.UI_FRAME, bg=(4, 8, 10))
        self.menu.draw(console, x + 4, y + 2, w - 8, len(self.menu.rows))
        k = self.brightness
        if k < 1.0:                                    # the tidy-up fade (sprites dim via field.fade)
            for ch in ("fg", "bg"):
                console.rgb[ch] = (console.rgb[ch] * k).astype(np.uint8)


class NewGameScreen(State):
    def __init__(self, app, backdrop):
        super().__init__(app)
        self.backdrop = backdrop
        self.diff = DIFFICULTIES.index(app.settings.difficulty)
        self.seed = str(random.randrange(10000, 99999))
        self.build()

    def build(self) -> None:
        rows = [Row("Difficulty", "diff", right=f"◄ {DIFFICULTY_LABELS[DIFFICULTIES[self.diff]]:^21} ►"),
                Row("Ship seed", "seed", right=self.seed + ("_" if int(self.app.t * 2) % 2 else " ")),
                Row("Random seed", "random"),
                Row("BEGIN", "begin", fg=C.GOOD),
                Row("Back", "back")]
        cur = getattr(self, "menu", None)
        self.menu = MenuList(rows)
        if cur:
            self.menu.cursor = cur.cursor

    def on_event(self, event) -> None:
        if isinstance(event, tcod.event.KeyDown):
            row = self.menu.current.key if self.menu.current else None
            if event.sym in CANCEL_KEYS:
                self.close()
                return
            if row == "diff" and event.sym in LEFT_KEYS | RIGHT_KEYS:
                self.diff = (self.diff + (1 if event.sym in RIGHT_KEYS else -1)) % len(DIFFICULTIES)
                self.build()
                return
            if row == "seed":
                if event.sym in DIGIT_KEYS and len(self.seed) < 9:
                    self.seed = (self.seed if self.seed != "0" else "") + DIGIT_KEYS[event.sym]
                    return
                if event.sym == KeySym.BACKSPACE:
                    self.seed = self.seed[:-1]
                    return
        arrow = self.menu.arrow_at(event)
        if arrow and arrow[0] == "diff":
            self.diff = (self.diff + arrow[1]) % len(DIFFICULTIES)
            self.build()
            return
        key = self.menu.handle(event)
        if key == "diff":
            self.diff = (self.diff + 1) % len(DIFFICULTIES)
        elif key == "random":
            self.seed = str(random.randrange(10000, 99999))
        elif key == "begin":
            self.app.settings.difficulty = DIFFICULTIES[self.diff]
            self.app.settings.save()
            start_game(self.app, int(self.seed or "0"), DIFFICULTIES[self.diff])
            return
        elif key == "back":
            self.close()
            return
        self.build()

    def update(self, dt: float) -> None:
        self.build()

    def on_draw(self, console) -> None:
        t = self.app.t
        self.backdrop.draw(console, t, current_fonts(self.app).tileset, self.app.sprites)
        draw_logo(console, 6, t)
        w = 64
        x = (console.width - w) // 2
        box(console, x, 15, w, 20, "NEW GAME", bg=(4, 8, 10))
        self.menu.draw(console, x + 4, 17, w - 8, 5)
        diff = DIFFICULTIES[self.diff]
        from .base import wrap
        for i, line in enumerate(wrap(DIFF_TEXT[diff], w - 8)):
            console.print(x + 4, 24 + i, line, fg=C.UI_DIM)
        console.print(x + 4, 31, "The seed decides the ship's layout, crew, and codes.", fg=C.UI_DIM)
        console.print(x + 4, 32, hints.pick("←→ / ◄ ► difficulty · type digits on the seed row", "D-pad ←→ difficulty · A on random for a new seed"), fg=C.UI_DIM)


class OptionsScreen(State):
    """A list of categories; choosing one shows its settings, Esc goes back to the list."""
    CATEGORIES = {"display": "Display", "effects": "Effects", "audio": "Audio",
                  "gameplay": "Gameplay", "controller": "Controller"}

    def __init__(self, app, overlay: bool = False, backdrop=None, category: str | None = None):
        super().__init__(app)
        self.overlay = overlay
        self.opaque = not overlay
        self.backdrop = backdrop
        self.category = category
        self.build()

    def rows(self) -> list[Row]:
        s = self.app.settings
        onoff = lambda v: "◄  ON ►" if v else "◄ off ►"     # same width, so the arrows line up
        name = self.pad_name()
        self._pad_hints = hints.pad_active()
        if self.category is None:
            return [Row(label, "cat:" + key, right=name if key == "controller" else "►")
                    for key, label in self.CATEGORIES.items()] + [Row("Back", "back")]
        if self.category == "display":
            rows = [Row(hints.pick("Fullscreen  (F11)", "Fullscreen"), "fullscreen", right=onoff(s.fullscreen)),
                    Row(hints.pick("Font  (Enter: list)", "Font  (A: list)"), "font", right=f"◄ {s.font} ►"),
                    Row("Font size" if not self.fonts.info.bitmap else "Font zoom", "font_size",
                        right=f"◄ {self.fonts.size_label()} ►"),
                    Row("Map textures", "texture", right=f"◄ {marquee(s.texture or 'none (font)', 20)} ►"),
                    Row("Texture colors", "texture_colors",
                        right=f"◄ {TEXTURE_COLORS.get(s.texture_colors, TEXTURE_COLORS['game']):^14} ►"),
                    Row("Pixel-perfect scaling", "pixel_perfect", right=onoff(s.pixel_perfect)),
                    Row("Smooth scaling (bilinear)", "smooth_scaling", right=onoff(s.smooth_scaling)),
                    Row("CRT shader (Royale-style)", "crt", right=onoff(s.crt)),
                    Row("Start maximized", "maximized", right=onoff(s.maximized))]
        elif self.category == "effects":
            rows = [Row("Light flicker & CRT effects", "flicker", right=onoff(s.flicker)),
                    Row("Screen shake", "screen_shake", right=onoff(s.screen_shake)),
                    Row("Self-destruct flashing", "alarm_flash", right=onoff(s.alarm_flash))]
        elif self.category == "audio":
            rows = [Row("Music volume", "music_volume", right=f"◄ {s.music_volume:>3}% ►"),
                    Row("Sound effects volume", "sfx_volume", right=f"◄ {s.sfx_volume:>3}% ►")]
        elif self.category == "gameplay":
            rows = [Row("Map tooltips", "tooltips", right=onoff(s.tooltips)),
                    Row("Auto-walk stops on danger", "autowalk_stop", right=onoff(s.autowalk_stop))]
        else:
            rows = [Row("Controller", "pad_name", enabled=False, right=name),
                    Row("Controller buttons...", "pad_binds")]
        return rows + [Row("Back", "back")]

    def build(self) -> None:
        cur = getattr(self, "menu", None)
        self.menu = MenuList(self.rows())
        if cur:
            self.menu.cursor = cur.cursor

    def open(self, category: str | None) -> None:
        """Show a category, or (None) the list of them with the one just left highlighted."""
        left, self.category = self.category, category
        self.menu = MenuList(self.rows())
        if category is None and left:
            self.menu.cursor = list(self.CATEGORIES).index(left)

    def back(self) -> None:
        if self.category is None:
            self.close()
        else:
            self.app.audio.play("ui_back")
            self.open(None)

    def pad_name(self) -> str:
        names = self.app.pad.names() if self.app.pad else []
        self._pads_seen = names
        if not names:
            return "none detected"
        more = f"  +{len(names) - 1}" if len(names) > 1 else ""
        return names[0] + more

    @property
    def fonts(self) -> F.FontManager:
        return current_fonts(self.app)

    def change(self, key: str, by: int = 1, enter: bool = False) -> None:
        s = self.app.settings
        if key.startswith("cat:"):
            if enter:
                self.open(key[4:])
            return
        if key == "pad_binds":
            if enter:
                from .padscreens import BindingsScreen
                self.app.push(BindingsScreen(self.app))
            return
        if key == "font" and enter:
            self.app.push(FontPickerScreen(self.app))
            return
        if key == "texture_colors":
            modes = list(TEXTURE_COLORS)
            i = modes.index(s.texture_colors) if s.texture_colors in modes else 0
            s.texture_colors = modes[(i + by) % len(modes)]
            self.app.audio.play("ui_select")
        elif key == "texture":
            names = [""] + list(textures.packs())          # rescanned each time: drop one in, press ►
            i = names.index(s.texture) if s.texture in names else 0
            apply_texture(self.app, names[(i + by) % len(names)])
            self.app.audio.play("ui_select")
        elif key == "font":
            names = list(F.faces())
            i = names.index(s.font) if s.font in names else 0
            apply_font(self.app, names[(i + by) % len(names)])
        elif key == "font_size":
            if self.fonts.info.bitmap:
                steps, cur = F.SCALES, s.font_scale
            else:
                steps, cur = F.SIZES, s.font_size
            i = steps.index(cur) if cur in steps else 0
            nxt = steps[(i + by) % len(steps)]
            if self.fonts.info.bitmap:
                apply_font(self.app, s.font, scale=nxt)
            else:
                apply_font(self.app, s.font, size=nxt)
        elif key in ("music_volume", "sfx_volume"):
            cur = getattr(s, key)
            nxt = (cur + 10) % 110 if enter else max(0, min(100, cur + 10 * by))
            setattr(s, key, nxt)
            self.app.audio.play("ui_select")            # hear the new level
        elif key == "fullscreen":
            s.fullscreen = not s.fullscreen
            display.set_fullscreen(self.app.context, s.fullscreen)
            self.app.audio.play("toggle_on" if s.fullscreen else "toggle_off")
        else:
            setattr(s, key, not getattr(s, key))
            self.app.audio.play("toggle_on" if getattr(s, key) else "toggle_off")
        s.save()
        self.build()

    def on_event(self, event) -> None:
        if isinstance(event, tcod.event.KeyDown):
            if event.sym in CANCEL_KEYS:
                self.back()
                return
            cur = self.menu.current.key if self.menu.current else None
            if cur and cur != "back" and event.sym in LEFT_KEYS | RIGHT_KEYS:
                self.change(cur, 1 if event.sym in RIGHT_KEYS else -1)
                return
        arrow = self.menu.arrow_at(event)            # clicking ◄ steps back, ► steps forward
        if arrow:
            self.change(arrow[0], arrow[1])
            return
        key = self.menu.handle(event)
        if key == "back":
            self.back()
        elif key:
            self.change(key, enter=True)

    def update(self, dt: float) -> None:
        if getattr(self, "_font_seen", None) is not self.app.fonts:   # changed in the font list
            self._font_seen = self.app.fonts
            self.build()
        if self.app.pad and self.app.pad.names() != self._pads_seen \
                or hints.pad_active() != self._pad_hints:              # (un)plugged, or other device
            self.build()

    def on_draw(self, console) -> None:
        if self.overlay:
            shade(console, 0.4)
        elif self.backdrop:
            self.backdrop.draw(console, self.app.t, current_fonts(self.app).tileset, self.app.sprites)
        else:
            console.clear()
        w, h = 64, 15                                       # the same for every category
        x, y = (console.width - w) // 2, (console.height - h) // 2
        heading = f"OPTIONS — {self.CATEGORIES[self.category].upper()}" if self.category else "OPTIONS"
        box(console, x, y, w, h, heading, bg=(4, 8, 10))
        self.menu.draw(console, x + 3, y + 2, w - 6, len(self.menu.rows))
        err = self.fonts.error
        if err:
            console.print(x + 3, y + h - 3, marquee(err, w - 6), fg=C.WARN)
        elif self.menu.current and self.menu.current.key == "texture":
            where = textures.folders()[0]
            pack = self.fonts.pack
            note = (f"{pack.size[0]}x{pack.size[1]} images, {len(pack.codes)} things"
                    + (f" - ignored: {', '.join(pack.unknown)}" if pack.unknown else "")) if pack else \
                f"a folder of .png images per pack, in {where}"
            console.print(x + 3, y + h - 3, marquee(note, w - 6), fg=C.UI_DIM)
        elif self.menu.current and self.menu.current.key == "texture_colors":
            note = TEXTURE_COLOR_NOTES[self.app.settings.texture_colors
                                       if self.app.settings.texture_colors in TEXTURE_COLORS else "game"]
            console.print(x + 3, y + h - 3, marquee(note, w - 6), fg=C.UI_DIM)
        console.print(x + 3, y + h - 2, hints.pick("Enter/click choose · ←→ or ◄ ► change · Esc back", "A choose · D-pad ←→ change · B back"), fg=C.UI_DIM)


def current_fonts(app) -> F.FontManager:
    """The FontManager behind the window's tileset (built on demand, e.g. in tests)."""
    if app.fonts is None:
        app.fonts = display.load_fonts(app.settings)
    return app.fonts


def apply_font(app, face: str, size: int | None = None, scale: int | None = None) -> F.FontManager:
    """Switch the whole window to another font, live, and remember it."""
    s = app.settings
    fm = F.FontManager(face, s.font_size if size is None else size, s.font_scale if scale is None else scale,
                       s.texture)
    try:
        app.context.change_tileset(fm.tileset)          # tcod: hot-swap the font
    except Exception as e:
        fm.error = f"Couldn't switch font: {e}"
    app.fonts = fm
    textures.current = fm.pack                          # the map draws with the pack's images
    s.font, s.font_size, s.font_scale = fm.face, fm.size, fm.scale
    s.save()
    return fm


def apply_texture(app, name: str) -> F.FontManager:
    """Switch map textures (rebuilds the tileset with the pack added); "" = none."""
    app.settings.texture = name
    s = app.settings
    return apply_font(app, s.font, s.font_size, s.font_scale)


FONT_SAMPLE = ("The Remnant is in the vents.  0123456789",
               "░▒▓█ ▀▄▌▐ ╔═╦═╗ ┌─┬─┐ ≡ Φ ☼ ☢ ● ○ ◄ ► ♪")


class FontPickerScreen(State):
    """Every font, grouped. Moving the cursor previews it on the whole screen after a moment;
    Enter keeps it, Esc puts the old one back."""
    opaque = False
    PREVIEW_DELAY = 0.3

    def __init__(self, app):
        super().__init__(app)
        s = app.settings
        self.original = (s.font, s.font_size, s.font_scale)
        groups: dict[str, list[str]] = {}
        for name, face in F.faces().items():
            groups.setdefault(face.group, []).append(name)
        rows = []
        for group, names in groups.items():
            if rows:
                rows.append(Row("", None, enabled=False))
            rows.append(Row(f"─ {group} ─", None, enabled=False))
            rows += [Row(name, name) for name in names]
        self.menu = MenuList(rows, wrap_around=False)
        cur = next((i for i, r in enumerate(rows) if r.key == s.font), self.menu.cursor)
        self.menu.cursor = cur
        self.shown = s.font
        self.wait = 0.0

    def on_event(self, event) -> None:
        if isinstance(event, tcod.event.KeyDown) and event.sym in CANCEL_KEYS:
            face, size, scale = self.original
            if self.app.settings.font != face:
                apply_font(self.app, face, size, scale)
            self.close()
            return
        key = self.menu.handle(event)
        if key:
            if key != self.app.settings.font:
                apply_font(self.app, key)
            self.close()
            return
        if self.menu.current and self.menu.current.key != self.shown:
            self.wait = self.PREVIEW_DELAY              # preview once the cursor settles

    def update(self, dt: float) -> None:
        cur = self.menu.current.key if self.menu.current else None
        if cur and cur != self.shown:
            self.wait -= dt
            if self.wait <= 0:
                self.shown = cur
                apply_font(self.app, cur)

    def on_draw(self, console) -> None:
        shade(console, 0.35)
        w, h = 56, 44
        x, y = (console.width - w) // 2, (console.height - h) // 2
        box(console, x, y, w, h, "FONT", bg=(4, 8, 10))
        self.menu.draw(console, x + 3, y + 2, w - 7, h - 10)
        fm = current_fonts(self.app)
        cw, ch = fm.cell
        console.print(x + 3, y + h - 7, marquee(f"{fm.face}  ·  {cw}x{ch} cells", w - 6), fg=C.UI_TITLE)
        for i, line in enumerate(FONT_SAMPLE):
            console.print(x + 3, y + h - 6 + i, line[: w - 6], fg=C.UI_TEXT)
        if fm.error:
            console.print(x + 3, y + h - 4, marquee(fm.error, w - 6), fg=C.WARN)
        console.print(x + 3, y + h - 3, marquee("Drop .ttf .fon .bdf .png fonts in the fonts folder", w - 6),
                      fg=C.UI_DIM)
        console.print(x + 3, y + h - 2, hints.pick("↑↓ preview · Enter keep · Esc cancel", "D-pad preview · A keep · B cancel"), fg=C.UI_DIM)


class AboutScreen(State):
    """A short description, notes from the dev, and links (opened in the browser)."""
    W, H = 100, 38

    def __init__(self, app, backdrop=None):
        super().__init__(app)
        self.backdrop = backdrop
        self.view = TextView(rich=True)
        self.view.set(ABOUT, self.W - 7)
        self.menu = MenuList([Row("Open the itch.io page", ITCH_URL), Row("Open the GitHub page", GITHUB_URL),
                              Row("Report a bug (GitHub Issues)", ISSUES_URL), Row("Back", "back")])
        self.status = ""

    def on_event(self, event) -> None:
        if isinstance(event, tcod.event.KeyDown) and event.sym in CANCEL_KEYS:
            self.close()
            return
        if isinstance(event, tcod.event.MouseButtonDown) and event.button == tcod.event.MouseButton.RIGHT:
            self.close()
            return
        if isinstance(event, tcod.event.MouseWheel):
            self.view.handle(event)
            return
        key = self.menu.handle(event)
        if key == "back":
            self.close()
        elif key:
            self.status = "Opened in your browser." if open_link(key) else f"Couldn't open a browser - visit {key}"

    def on_draw(self, console) -> None:
        if self.backdrop:
            self.backdrop.draw(console, self.app.t, current_fonts(self.app).tileset, self.app.sprites)
        else:
            console.clear()
        w, h = self.W, self.H
        x, y = (console.width - w) // 2, (console.height - h) // 2
        box(console, x, y, w, h, "ABOUT", bg=(4, 8, 10))
        rows = len(self.menu.rows)
        self.view.draw(console, x + 3, y + 2, w - 7, h - rows - 6)
        self.menu.draw(console, x + 3, y + h - rows - 3, 40, rows)
        if self.status:
            console.print(x + 46, y + h - rows - 3, marquee(self.status, w - 49), fg=C.UI_DIM)
        console.print(x + 3, y + h - 2, hints.pick("Enter/click open link · Esc back", "A open link · right stick scroll · B back"), fg=C.UI_DIM)


class HelpScreen(State):
    def __init__(self, app, overlay: bool = False):
        super().__init__(app)
        self.view = TextView(rich=True)
        self.view.set(HELP.replace("{h|STEALTH}", hints.help_section(app.settings) + "\n{h|STEALTH}"), 100)
        self.overlay = overlay

    def on_event(self, event) -> None:
        if isinstance(event, tcod.event.KeyDown) and event.sym in CANCEL_KEYS | {KeySym.F1, KeySym.RETURN}:
            self.close()
            return
        if isinstance(event, tcod.event.MouseButtonDown) and event.button == tcod.event.MouseButton.RIGHT:
            self.close()
            return
        self.view.handle(event)

    def on_draw(self, console) -> None:
        console.clear()
        w, h = 108, 48
        x, y = (console.width - w) // 2, 1
        box(console, x, y, w, h, "HOW TO PLAY")
        self.view.draw(console, x + 3, y + 2, w - 7, h - 5)
        console.print(x + 3, y + h - 2, hints.pick("wheel / ↑↓ / PgUp PgDn scroll · Esc close", "D-pad or right stick scroll · B close"), fg=C.UI_DIM)
        # color key for the highlights
        from .base import TAG_COLORS
        legend = [("keys", "k"), ("danger", "d"), ("helps you", "g"), ("items", "i"), ("meters", "s"),
                  ("places", "p")]
        lx = x + w - 4 - sum(len(word) + 3 for word, _ in legend)
        for word, tag in legend:
            console.print(lx, y + h - 2, "■", fg=TAG_COLORS[tag])
            console.print(lx + 2, y + h - 2, word, fg=TAG_COLORS[tag])
            lx += len(word) + 3
