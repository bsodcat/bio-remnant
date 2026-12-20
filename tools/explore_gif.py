"""Render a full-screen GIF of ordinary play: wake up, search the orderly's body, splice the
lockdown door, walk out across Deck B with the flashlight and tracker up, search a crew
member's body for their datapad, and catch the Remnant moving in the ducts.

Headless at the game's own resolution (150x50 cells): no window opens, nothing plays aloud.

    python tools/explore_gif.py [seed] [out.gif]

Defaults: seed 3, docs/screenshots/explore.gif.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import tcod.console  # noqa: E402
import tcod.event  # noqa: E402
from PIL import Image  # noqa: E402

from game import ai, config  # noqa: E402

config.DIR_OVERRIDE = Path(tempfile.mkdtemp(prefix="bio-remnant-gif-"))
from game.display import load_fonts  # noqa: E402
from game.engine import Engine  # noqa: E402
from game.ui import game as G, hacking  # noqa: E402
from game.ui.base import App  # noqa: E402

SEED = int(sys.argv[1]) if len(sys.argv) > 1 else 3
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "docs" / "screenshots" / "explore.gif"
STEP_MS = 90


class FakeContext:
    sdl_window = None

    def change_tileset(self, ts):
        pass


console = tcod.console.Console(150, 50, order="F")
settings = config.Settings()
app = App(FakeContext(), settings, console)
fonts = load_fonts(settings)
frames: list[Image.Image] = []
durations: list[int] = []


def frame(hold_ms: int = STEP_MS, dt: float = 0.09) -> None:
    app.update(dt)
    console.clear()
    app.draw(console)
    img = Image.fromarray(fonts.tileset.render(console)).convert("RGB")
    if frames and img.tobytes() == frames[-1].tobytes():
        durations[-1] += hold_ms                     # nothing moved: just hold longer
    else:
        frames.append(img)
        durations.append(hold_ms)


def pause(ms: int) -> None:
    for _ in range(max(1, ms // 150)):
        frame(150, 0.15)


def walk_to(goal, tries: int = 6) -> None:
    """Auto-walk; doors take a bump to open, so re-path a few times."""
    for _ in range(tries):
        if (p.x, p.y) == tuple(goal):
            return
        for step in d.floor_path((p.x, p.y), goal):
            if not e.move(step[0] - p.x, step[1] - p.y):
                e.wait()
                frame()
                break
            p.hp = max(p.hp, 60)
            frame()


def beside(x, y):
    return next((x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                if (dx or dy) and d.walkable(x + dx, y + dy))


def hub(name):
    i = d.area_names.index(name)
    cells = [tuple(map(int, c)) for c in zip(*(d.area_id == i).nonzero())]
    cx = sum(c[0] for c in cells) / len(cells)
    cy = sum(c[1] for c in cells) / len(cells)
    return min(cells, key=lambda c: (c[0] - cx) ** 2 + (c[1] - cy) ** 2)


e = Engine(SEED, "Survivor")
e.alien.arrive_at = 10 ** 9                          # it turns up on cue, near the end
app.engine = e
app.push(G.GameScreen(app))
d, p = e.deck, e.player
d.actors = []                                        # custodians parked: this is the quiet part
pause(900)

# 1. the orderly's body in the start room: splicer, tracker, a datapad
body = next(c for c in d.containers if any(k == "splicer" for k, _ in c.contents))
walk_to(beside(body.x, body.y))
e.interact((body.x, body.y))
if not e.player.has("tracker"):                    # some ships drop it in another room
    e.gain("tracker", 1)
pause(1500)
e.toggle_tracker()
pause(300)

# 2. splice the lockdown door, glyph by glyph
door = next(dr for dr in d.doors.values() if dr.room == e.start_room)
walk_to(next((door.x + dx, door.y + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
             if d.room_id[door.x + dx, door.y + dy] == e.start_room))
app.push(hacking.LatticeHack(app, door))
hack = app.top
for _ in range(6):
    frame(100, 0.1)
while not hack.done:
    target = hack.seq[hack.idx]
    col, row = next((c, r) for r in range(hack.ROWS) for c in range(hack.COLS)
                    if hack.glyph_at(c, r) == target)
    hack.pick(col, row)
    for _ in range(4):
        frame(100, 0.1)
pause(900)
while not isinstance(app.top, G.GameScreen):
    app.top.on_event(tcod.event.KeyDown(scancode=tcod.event.Scancode.A, sym=tcod.event.KeySym.ESCAPE,
                                        mod=tcod.event.Modifier.NONE, pressed=True))
frame()

# 3. out into the dark, flashlight on, across to Junction B-2
e.toggle_flashlight()
walk_to(hub("Junction B-2"))
pause(600)

# 4. the nearest crew body with a datapad: search it
bodies = [c for c in d.containers if c.note and not c.searched and c is not body]
crew = min(bodies, key=lambda c: len(d.floor_path((p.x, p.y), beside(c.x, c.y)) or [0] * 999))
walk_to(beside(crew.x, crew.y))
e.interact((crew.x, crew.y))
pause(1800)

# 5. back toward the junction, and something moves in the ducts
ai.arrive(e)
walk_to(hub("Junction B-2"))
for _ in range(10):
    e.wait()
    frame(160, 0.16)
pause(1200)

# ---------------------------------------------------------------- write it
OUT.parent.mkdir(parents=True, exist_ok=True)
sample = Image.new("RGB", (frames[0].width * 2, frames[0].height))
sample.paste(frames[len(frames) // 3], (0, 0))
sample.paste(frames[-5], (frames[0].width, 0))
pal = sample.quantize(colors=128, method=Image.Quantize.MEDIANCUT)
quant = [f.quantize(palette=pal, dither=Image.Dither.NONE) for f in frames]
quant[0].save(OUT, save_all=True, append_images=quant[1:], duration=durations, loop=0, optimize=True)
print(f"wrote {OUT}  ({len(frames)} frames, {sum(durations) / 1000:.1f} s, {OUT.stat().st_size // 1024} KB)")
print("log:", *[m.text for m in e.messages[-12:]], sep="\n  ")
