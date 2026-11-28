"""Render a short GIF of the escape: the last steps across the docking pad with the reactor
counting down, into NARROW MERCY's airlock, then the launch cutscene (menus.VictoryScreen):
the shuttle falls away, the CALDERA VANE goes up, the flight log types out.

Headless: no window opens and nothing is played aloud.

    python tools/escape_gif.py [seed] [out.gif]

Defaults: seed 3, docs/screenshots/escape.gif.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import tcod.console  # noqa: E402
from PIL import Image  # noqa: E402

from game import config  # noqa: E402

config.DIR_OVERRIDE = Path(tempfile.mkdtemp(prefix="bio-remnant-gif-"))
from game import render as R  # noqa: E402
from game.display import load_fonts  # noqa: E402
from game.engine import COUNTDOWN, Engine  # noqa: E402
from game.ui import game as G, menus  # noqa: E402
from game.ui.base import App  # noqa: E402

SEED = int(sys.argv[1]) if len(sys.argv) > 1 else 3
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "docs" / "screenshots" / "escape.gif"
COLS = 76                     # GIF width in cells (the flight log box is 76 wide)
SECONDS_LEFT = 31             # on the clock as you reach the shuttle


class FakeContext:
    sdl_window = None

    def change_tileset(self, ts):
        pass


console = tcod.console.Console(150, 50, order="F")
settings = config.Settings()
app = App(FakeContext(), settings, console)
fonts = load_fonts(settings)
tw, th = fonts.tileset.tile_width, fonts.tileset.tile_height
W, H = COLS * tw, R.SCREEN_H * th
frames: list[Image.Image] = []
durations: list[int] = []

# ---------------------------------------------------------------- staging: Deck C, armed, clamps ready
e = Engine(SEED, "Survivor")
e.alien.arrive_at = 10 ** 9
app.engine = e
app.push(G.GameScreen(app))
e.deck_letter = "C"
d, p = e.deck, e.player
for dr in d.actors:                                  # nobody else on the pad
    dr.x, dr.y, dr.stunned_until = 1, 1, 10 ** 9
lock = next(pos for pos, f in d.features.items() if f["kind"] == "shuttle")
clamp = next(f for f in d.features.values() if f["kind"] == "clamps")
clamp["fuse"] = True
e.flags["fuse"] = True
d.system("clamps").on = True
e.flags["interlocks"] = [True, True, True]
e.flags["override"] = True
e.flags["left_start"] = True
e.flags["seen_rooms"] = {(k, int(r.id)) for k, deck in e.ship.decks.items() for r in deck.rooms}
e.time = 20000
e.flags["armed_at"] = e.time - COUNTDOWN[e.difficulty] + SECONDS_LEFT * 10
if p.crouched:
    e.toggle_stance()
e.toggle_flashlight()

# start a dozen steps from the airlock, out on the open bay floor
stand = (lock[0] - 1, lock[1])
bay = next(r for r in d.rooms if r.kind == "bay")
far = sorted((c for c in bay.cells() if d.walkable(*c)),
             key=lambda c: abs(len(d.floor_path(c, stand, crouched=False) or []) - 12))[0]
p.x, p.y = far
path = d.floor_path(far, stand, crouched=False)
for x, y in bay.cells():                             # you've been here: the bay and the shuttle
    d.explored[x - 1:x + 2, y - 1:y + 2] = True      # show up in memory, not just your torch beam
e.messages.clear()
e.alert('SHIP VOICE: "Reactor overload in 40 seconds."', R.C.ALARM)
e.say("The overload is running. GET TO THE SHUTTLE.", R.C.ALARM)
e.update_fov()


def game_frame(hold: int = 1) -> None:
    """Top bar (with the countdown spliced in), the map around the airlock, and the log."""
    app.update(0.1)
    console.clear()
    app.draw(console)
    img = Image.fromarray(fonts.tileset.render(console)).convert("RGB")
    cx, cy = R.camera(e)
    mw, mh = COLS // 2, R.VIEW_H // 2                    # the bay, shown at 2x
    bx = (bay.x0 + bay.x1) // 2 - mw // 2 - cx + R.VIEW_X
    by = (bay.y0 + bay.y1) // 2 - mh // 2 - cy + R.VIEW_Y
    bx = min(max(R.VIEW_X, bx), R.VIEW_X + R.VIEW_W - mw)
    by = min(max(R.VIEW_Y, by), R.VIEW_Y + R.VIEW_H - mh)
    view = img.crop((bx * tw, by * th, (bx + mw) * tw, (by + mh) * th))
    view = view.resize((view.width * 2, view.height * 2), Image.NEAREST)
    out = Image.new("RGB", (W, H))
    out.paste(img.crop((0, 0, W, th)), (0, 0))                                  # top bar, left
    s = (e.countdown_left() or 0) // 10
    tag = f" ☢ DETONATION {s // 60:02d}:{s % 60:02d} ☢ "
    right = f"{tag}│ SHIP TIME {e.clock()} │ F1 help  Esc menu "
    tx = R.SCREEN_W - len(right)
    out.paste(img.crop((tx * tw, 0, (tx + len(tag)) * tw, th)), (W - len(tag) * tw, 0))
    out.paste(view, (0, th))
    out.paste(img.crop((0, R.LOG_Y * th, W, R.SCREEN_H * th)), (0, (R.VIEW_Y + R.VIEW_H) * th))
    frames.extend([out] * hold)
    durations.extend([100] * hold)


def cutscene_frame(dt: float = 0.1) -> None:
    app.update(dt)
    console.clear()
    app.draw(console)
    img = Image.fromarray(fonts.tileset.render(console)).convert("RGB")
    x0 = (R.SCREEN_W - COLS) // 2
    frames.append(img.crop((x0 * tw, 0, x0 * tw + W, H)))
    durations.append(int(dt * 1000))


# ---------------------------------------------------------------- the run
game_frame(5)
for step in path:
    e.move(step[0] - p.x, step[1] - p.y)
    game_frame(2)
p.facing = (1, 0)
game_frame(3)
# the flight log ends with run stats; show a plausible full run rather than this staged one
e.stats.update(steps=2318, seen=6, hidden=9, saves=4)
e.interact(lock)                                     # -> launch -> ending
for _ in range(4):
    app.update(0.0)
    if isinstance(app.top, menus.VictoryScreen):
        break
if not isinstance(app.top, menus.VictoryScreen):
    sys.exit(f"the launch didn't start - last message: {e.messages[-1].text if e.messages else '?'}")
app.top.t0 = app.t
for _ in range(7):                                   # the launch itself, smoothly
    cutscene_frame(0.1)
for _ in range(64):                                  # then ~9.5 s of fireball and flight log
    cutscene_frame(0.15)
durations[-1] = 2500                                 # hold on the finished flight log

# ---------------------------------------------------------------- write it
OUT.parent.mkdir(parents=True, exist_ok=True)
# one palette for both halves: sample a frame from the bay and one from the fireball
sample = Image.new("RGB", (W * 2, H))
sample.paste(frames[len(path)], (0, 0))
sample.paste(frames[-50], (W, 0))
pal = sample.quantize(colors=128, method=Image.Quantize.MEDIANCUT)
quant = [f.quantize(palette=pal, dither=Image.Dither.NONE) for f in frames]
quant[0].save(OUT, save_all=True, append_images=quant[1:], duration=durations, loop=0, optimize=True)
print(f"wrote {OUT}  ({len(frames)} frames, {OUT.stat().st_size // 1024} KB)")
