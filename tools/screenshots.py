"""Render the README screenshots headlessly from real game screens.

Stages the opening: search the orderly's body in quarantine, read the observation terminal,
splice the lockdown door, step out with the flashlight and tracker up as the Remnant drops into
the ducts, then the deck map, the conduit puzzle and the VGA 9x16 font. Nothing is played aloud
and no window opens.

    python tools/screenshots.py [seed] [outdir]      (defaults: 3, docs/screenshots)

title.png is not touched: the ship flight is a GPU sprite that headless rendering can't show.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import tcod.console  # noqa: E402
from PIL import Image  # noqa: E402

from game import ai, config  # noqa: E402

config.DIR_OVERRIDE = Path(tempfile.mkdtemp(prefix="bio-remnant-shots-"))
from game import tiles as T  # noqa: E402
from game.display import load_fonts  # noqa: E402
from game.engine import Engine  # noqa: E402
from game.fonts import FontManager  # noqa: E402
from game.ui import game as G, hacking, menus, puzzles, terminal  # noqa: E402
from game.ui.base import App  # noqa: E402

SEED = int(sys.argv[1]) if len(sys.argv) > 1 else 3
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "docs" / "screenshots"


class FakeContext:
    sdl_window = None

    def change_tileset(self, ts):
        pass


console = tcod.console.Console(150, 50, order="F")
settings = config.Settings()
app = App(FakeContext(), settings, console)
fonts = load_fonts(settings)
K = tcod.event.KeySym


def frame(n: int = 1) -> None:
    for _ in range(n):
        app.update(0.05)
        console.clear()
        app.draw(console)


def key(sym) -> None:
    app.top.on_event(tcod.event.KeyDown(scancode=tcod.event.Scancode.A, sym=sym,
                                        mod=tcod.event.Modifier.NONE, pressed=True))
    frame()


def shot(name: str, tileset=None) -> None:
    frame()
    OUT.mkdir(parents=True, exist_ok=True)
    Image.fromarray((tileset or fonts.tileset).render(console)).save(OUT / f"{name}.png")
    print("wrote", OUT / f"{name}.png")


def walk_to(e: Engine, goal, tries: int = 6) -> None:
    """Auto-walk; doors take a bump to open and drones get in the way, so re-path a few times."""
    for _ in range(tries):
        if (e.player.x, e.player.y) == tuple(goal):
            return
        for step in e.deck.floor_path((e.player.x, e.player.y), goal):
            if not e.move(step[0] - e.player.x, step[1] - e.player.y):
                e.wait()
                break
            frame()
    if (e.player.x, e.player.y) != tuple(goal):
        print("  walk stopped at", (e.player.x, e.player.y), "short of", goal, "-", e.messages[-1].text if e.messages else "")


e = Engine(SEED, "Survivor")
e.alien.arrive_at = 10 ** 9                 # we bring it in on cue
app.engine = e
app.push(G.GameScreen(app))
frame(5)
d, p = e.deck, e.player

# 1. the orderly's body: splicer, tracker, battery; and whatever else is lying about
body = next(c for c in d.containers if any(k == "splicer" for k, _ in c.contents))
walk_to(e, next((body.x + dx, body.y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                if (dx or dy) and d.walkable(body.x + dx, body.y + dy)))
e.interact((body.x, body.y))
if not e.player.has("tracker"):                    # some ships drop it in another room
    e.gain("tracker", 1)
e.gain("noisemaker", 2)
e.gain("flare", 1)
e.toggle_tracker()
frame(10)

# 2. splice the lockdown door: a few glyphs in, mid-hack
door = next(dr for dr in d.doors.values() if dr.room == e.start_room)
walk_to(e, next((door.x + dx, door.y + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
                if d.room_id[door.x + dx, door.y + dy] == e.start_room))
for _ in range(30):                         # let the clock run to the old shots' ~1:40
    e.wait()
app.push(hacking.LatticeHack(app, door))
hack = app.top
frame(20)
for _ in range(1):
    target = hack.seq[hack.idx]
    col, row = next((c, r) for r in range(hack.ROWS) for c in range(hack.COLS) if hack.glyph_at(c, r) == target)
    hack.pick(col, row)
frame(10)
shot("hack-lattice")
while not hack.done:
    target = hack.seq[hack.idx]
    col, row = next((c, r) for r in range(hack.ROWS) for c in range(hack.COLS) if hack.glyph_at(c, r) == target)
    hack.pick(col, row)
frame(40)
while not isinstance(app.top, G.GameScreen):
    key(K.ESCAPE)

# 3. out through the deck to Junction B-2, where the corridors fan out; flashlight on; it arrives
def hub(name):
    i = d.area_names.index(name)
    cells = [tuple(map(int, c)) for c in zip(*(d.area_id == i).nonzero())]
    cx = sum(c[0] for c in cells) / len(cells)
    cy = sum(c[1] for c in cells) / len(cells)
    return min(cells, key=lambda c: (c[0] - cx) ** 2 + (c[1] - cy) ** 2)


walk_to(e, hub("Junction B-2"))
e.toggle_flashlight()
ai.arrive(e)
for _ in range(6):
    e.wait()
    frame()
shot("game")
shot("game-vga9x16", FontManager("IBM VGA 9x16").tileset)

# 4. the observation terminal
term_pos = next(pos for pos, t in d.terminals.items() if t.name == "OBSERVATION TERMINAL")
app.push(terminal.TerminalScreen(app, term_pos))
frame(5)
key(K.RETURN)
frame(30)
shot("terminal")
while not isinstance(app.top, G.GameScreen):
    key(K.ESCAPE)

# 5. the conduit puzzle over the deck
app.push(puzzles.ConduitPuzzle(app))
frame(10)
shot("conduit")
while not isinstance(app.top, G.GameScreen):
    key(K.ESCAPE)

# 6. deck map after a lap of the claw ring (the Remnant politely elsewhere)
e.alien.state, e.alien.layer, e.alien.arrive_at = "away", 1, 10 ** 9
drones, d.actors = d.actors, []             # and the custodians parked for the lap
walk_to(e, hub("Junction B-3"))
walk_to(e, hub("Junction B-2"))
d.actors = drones
app.push(menus.MapScreen(app))
frame(3)
while not int(app.t * 3) % 2:               # the @ blinks; catch it lit
    app.update(0.05)
shot("map")
