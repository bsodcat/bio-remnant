"""Render a short GIF of a custodian chasing you, headless (no window, nothing played aloud).

The player stands in a Deck B corridor with a custodian a few tiles off and in sight, flashlight
on; it spots them and recites one of its chase scripts (lore.CUSTODIAN_SCRIPTS) while the player
backs away down the corridor. The Remnant is kept away.

    python tools/chase_gif.py [seed] [out.gif] [script]

Defaults: seed 3, docs/screenshots/chase.gif, script 2 ("Personnel identification required").
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import tcod.console  # noqa: E402
from PIL import Image  # noqa: E402

from game import config, lore  # noqa: E402
from game import render as R  # noqa: E402

config.DIR_OVERRIDE = Path(tempfile.mkdtemp(prefix="bio-remnant-gif-"))
from game import tiles as T  # noqa: E402
from game.display import load_fonts  # noqa: E402
from game.engine import Engine  # noqa: E402
from game.ui import game as G  # noqa: E402
from game.ui.base import App  # noqa: E402

SEED = int(sys.argv[1]) if len(sys.argv) > 1 else 3
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "docs" / "screenshots" / "chase.gif"
SCRIPT = int(sys.argv[3]) if len(sys.argv) > 3 else 2


class FakeContext:
    sdl_window = None

    def change_tileset(self, ts):
        pass


console = tcod.console.Console(150, 50, order="F")
settings = config.Settings()
app = App(FakeContext(), settings, console)
fonts = load_fonts(settings)
e = Engine(SEED, "Survivor")
e.alien.arrive_at = 10 ** 9                       # just the custodian in this one
app.engine = e
app.push(G.GameScreen(app))
d, p = e.deck, e.player
e.flags["left_start"] = True
e.flags["seen_rooms"] = {("B", int(r.id)) for r in d.rooms}   # no room-entry lines in the log
e.gain("tracker", 1)
e.toggle_tracker()
if p.crouched:
    e.toggle_stance()
e.toggle_flashlight()


def corridor_cells():
    return [(x, y) for x in range(d.tiles.shape[0]) for y in range(d.tiles.shape[1])
            if d.tiles[x, y] == T.CORRIDOR and not d.actor_at(x, y)]


# a straight run of corridor, so it never loses sight of you: the custodian at one end, you six
# steps along, backing away down the rest of it
RUN = 26
drones = [a for a in d.actors if a.alive]
cells = corridor_cells()
best = None
for c in cells:
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        run = [(c[0] + dx * k, c[1] + dy * k) for k in range(RUN)]
        if all(d.in_bounds(*r) and d.tiles[r] == T.CORRIDOR and not d.door_at(*r)
               and not d.actor_at(*r) for r in run):
            best = run
            break
    if best:
        break
if best is None:
    sys.exit("no straight corridor that long on this seed - try another")
dr = drones[0]
dr.x, dr.y = best[0]
dr.path, dr.state, dr.waypoints = [], "patrol", [best[0]]
start, path = best[6], best[7:]
for other in drones:                              # only one custodian in shot
    if other is not dr:
        other.x, other.y = 1, 1
        other.stunned_until = 10 ** 9
p.x, p.y = start
p.hp = p.max_hp
e.messages.clear()
e.update_fov()
real_choice = e.rng.choice


def pick_script(seq):                             # make it recite the script we asked for
    if seq and all(isinstance(i, int) and 0 <= i < len(lore.CUSTODIAN_SCRIPTS) for i in seq) \
            and len(seq) >= len(lore.CUSTODIAN_SCRIPTS) - 1:
        return SCRIPT if SCRIPT in seq else seq[0]
    return real_choice(seq)


e.rng.choice = pick_script
e.last_script = -1

# a fixed window on the map that covers the whole chase; each frame is cropped to it (shifted by
# however far the camera has moved) with the log panel stacked underneath
xs = [dr.x, start[0]] + [s[0] for s in path]
ys = [dr.y, start[1]] + [s[1] for s in path]
CW_, CH_ = max(xs) - min(xs) + 9, max(ys) - min(ys) + 9      # just the corridor, shown at 2x
mx0 = (min(xs) + max(xs)) // 2 - CW_ // 2
my0 = (min(ys) + max(ys)) // 2 - CH_ // 2
tw, th = fonts.tileset.tile_width, fonts.tileset.tile_height
crops: list[Image.Image] = []


def frame(hold: int = 1) -> None:
    app.update(0.05)
    console.clear()
    app.draw(console)
    img = Image.fromarray(fonts.tileset.render(console)).convert("RGB")
    cx, cy = R.camera(e)
    sx = min(max(R.VIEW_X, mx0 - cx + R.VIEW_X), R.VIEW_X + R.VIEW_W - CW_)
    sy = min(max(R.VIEW_Y, my0 - cy + R.VIEW_Y), R.VIEW_Y + R.VIEW_H - CH_)
    view = img.crop((sx * tw, sy * th, (sx + CW_) * tw, (sy + CH_) * th))
    view = view.resize((view.width * 2, view.height * 2), Image.NEAREST)
    log = img.crop((0, (R.LOG_Y) * th, view.width, (R.LOG_Y + 7) * th))
    out = Image.new("RGB", (view.width, view.height + log.height))
    out.paste(view, (0, 0))
    out.paste(log, (0, view.height))
    crops.extend([out] * hold)


def done() -> bool:
    return 0 <= dr.script and dr.line >= len(lore.CUSTODIAN_SCRIPTS[dr.script])


frame(6)                                          # a beat: it hasn't noticed yet
e.wait()                                          # it turns and sees you
frame(8)
def face_it() -> None:
    """Back away with the flashlight kept on it."""
    p.facing = (int((dr.x > p.x) - (dr.x < p.x)), int((dr.y > p.y) - (dr.y < p.y)))
    e.update_fov()


for step in path:
    if not e.move(step[0] - p.x, step[1] - p.y):
        e.wait()
    face_it()
    p.hp = max(p.hp, p.max_hp // 2)               # keep the HUD from showing you dying
    frame(2)
    if done():
        break
for _ in range(120):                              # cornered: it finishes its script
    if done():
        break
    e.wait()
    face_it()
    p.hp = max(p.hp, p.max_hp // 2)
    frame(2)
frame(14)                                         # hold on the last line

OUT.parent.mkdir(parents=True, exist_ok=True)
# full size so the log is readable; one shared palette, no dithering
pal = crops[-1].quantize(colors=96, method=Image.Quantize.MEDIANCUT)
quant = [f.quantize(palette=pal, dither=Image.Dither.NONE) for f in crops]
frames = crops
quant[0].save(OUT, save_all=True, append_images=quant[1:], duration=90, loop=0, optimize=True)
print(f"wrote {OUT}  ({len(frames)} frames, {OUT.stat().st_size // 1024} KB)")
print("log:", *[m.text for m in e.messages if "ustodian" in m.text or "CU-" in m.text], sep="\n  ")
