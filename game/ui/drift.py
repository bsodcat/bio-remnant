"""Title-screen toys: click the logo, the subtitle or the footer lines and they get shoved off
into space - and knocked apart.

Each piece is a `Body`: a little console it draws itself into (so the logo keeps shimmering
and glitching), a position, a velocity, a depth and a spin. Untouched, a body is drawn straight
into the console cells exactly where it always was, so the menu looks the same until you click.

A click pushes the body away from the pointer and further back into the dark:
    - velocity: away from where you clicked (click the left end, it goes right)
    - depth z: scale = 1 / (1 + z); each click multiplies the distance
    - spin: an off-centre click twists it
Momentum bleeds off exponentially. Bodies bounce off the screen edges, off the options box
(solid, never moved - so nothing hides behind it and everything stays clickable) and off each
other (boxes, elastic with some loss, the heavy logo shoves the small lines about) - but only
when they're at about the same depth; otherwise one simply passes in front of the other.

Breaking up: a body can be made of parts - a line of words, a word of letters, the logo of its
block letters. Every click and every hard knock adds damage; at BREAK it splits into its parts
(the first click only shoves it). The parts start exactly where they were drawn - turned and
scaled with the parent - and carry on with its velocity, depth and spin (spin turns into the
parts' own sideways speed), plus a small burst outwards. A click that breaks something shoves
the part under the pointer. Parts can break again, down to single letters.

Positions are screen cells (the centre of the body); depth only shrinks it about that centre.
A pushed body is drawn as a GPU sprite (like the departing ship): the little console is
rendered to a texture by tcod and drawn scaled and rotated, additively, so black is see-through.
Without an SDL renderer (headless tests) it falls back to cells, unscaled.
"""
from __future__ import annotations

import math
import random
import re

import numpy as np
import tcod
import tcod.console

PAD = 2                 # spare cells around each body's console (the logo glitch jitters 2 cells)
ASPECT = 2.0            # a cell is about twice as tall as wide: physics in square units
PUSH = 12.0             # speed a click adds (cells/s, as seen on screen)
DEPTH_PUSH = 0.045       # each click sends a body this much further away, relative to its distance
DAMP = 0.0025              # momentum lost per second (exponential)
DEPTH_DAMP = 1.4
SPIN = 3.0              # degrees/s of spin per cell of off-centre click
SPIN_DAMP = 0.007
MAX_SPIN = 160.0
BOUNCE = 0.58           # restitution, walls and bodies
SAME_DEPTH = 0.4        # |log(distance ratio)| under which two bodies can collide
GONE = 0.035            # scale at which a body has faded into the dark
BREAK = 2.0             # damage at which a body splits into its parts
CLICK_DAMAGE = 1.0      # each click (so the 2nd click on a piece breaks it)
KNOCK_DAMAGE = 14.0     # impact speed (cells/s) that does 1 damage
SCATTER = 3.0           # outward speed parts fly apart with (cells/s)
STEP = 1 / 60           # physics sub-step (s)

# a part: (name, x, y, w, h, draw, parts) - x, y relative to the parent's top-left cell
Part = tuple


class Body:
    def __init__(self, name: str, x: float, y: float, w: int, h: int, draw, parts=()):
        """`x, y` = home top-left cell, `w, h` = size in cells, `draw(console, x, y, t)` draws
        the piece with its top-left at (x, y); `parts` = what it breaks into (see Part)."""
        self.name, self.home, self.w, self.h, self.draw_fn = name, (x, y), w, h, draw
        self.parts = tuple(parts)
        self.pos = np.array([x + w / 2, y + h / 2], np.float64)   # centre, cells
        self.vel = np.zeros(2)
        self.z = self.vz = self.angle = self.spin = 0.0
        self.damage = 0.0
        self.awake = False
        self.gone = False
        self.mass = w * h * ASPECT
        self.con = tcod.console.Console(w + 2 * PAD, h + 2 * PAD, order="F")
        self.gpu = None                                    # (atlas, SDLConsoleRender)

    @property
    def scale(self) -> float:
        return 1.0 / (1.0 + self.z)

    def draw_cells(self, console, t: float) -> None:
        self.draw_fn(console, int(self.home[0]), int(self.home[1]), t)


def printer(text: str, fg):
    return lambda con, x, y, t: con.print(x, y, text, fg=fg)


def text_parts(name: str, text: str, fg) -> tuple:
    """A line's parts: its words, each made of its letters (a one-word line: its letters)."""
    def letters(owner: str, tok: str, base: int) -> tuple:
        return tuple((f"{owner}:{j}{ch}", base + j, 0, 1, 1, printer(ch, fg), ())
                     for j, ch in enumerate(tok)) if len(tok) > 1 else ()
    words = [(m.start(), m.group()) for m in re.finditer(r"\S+", text)]
    if len(words) == 1:
        start, tok = words[0]
        return letters(name, tok, start)
    return tuple((f"{name}:{tok}@{start}", start, 0, len(tok), 1, printer(tok, fg),
                  letters(f"{name}:{tok}@{start}", tok, 0)) for start, tok in words)


def text_body(name: str, x: int, y: int, text: str, fg) -> Body:
    return Body(name, x, y, len(text), 1, printer(text, fg), text_parts(name, text, fg))


class Field:
    def __init__(self, bodies: list[Body], width: int, height: int, avoid=(0, 0, 0, 0), sound=None):
        self.bodies = list(bodies)
        self.W, self.H = width, height
        self.avoid = avoid                                # x, y, w, h of the options box (cells)
        self.sound = sound or (lambda *a, **k: None)
        self.rng = random.Random()
        self.touched = False            # anything pushed yet (so it's no longer as it started)
        self.fade = 1.0                 # brightness of the pushed sprites (the title's reset fade)

    def find(self, name: str) -> Body | None:
        return next((b for b in self.bodies if b.name == name and not b.gone), None)

    # ---------------------------------------------------------------- geometry
    def screen_box(self, b: Body) -> tuple[float, float, float, float]:
        """Centre x, y and size w, h on screen (cells)."""
        s = b.scale
        return b.pos[0], b.pos[1], b.w * s, b.h * s

    def in_avoid(self, x: float, y: float) -> bool:
        ax, ay, aw, ah = self.avoid
        return ax <= x < ax + aw and ay <= y < ay + ah

    def body_at(self, x: float, y: float, among=None) -> Body | None:
        hits = []
        for b in (among if among is not None else self.bodies):
            if b.gone:
                continue
            cx, cy, w, h = self.screen_box(b)
            # the click, turned into the body's own frame (so a tilted word is hit where it's drawn)
            a = math.radians(-b.angle)
            dx, dy = x - cx, (y - cy) * ASPECT
            lx, ly = dx * math.cos(a) - dy * math.sin(a), (dx * math.sin(a) + dy * math.cos(a)) / ASPECT
            # a little slack around thin one-line text so it's easy to hit
            if abs(lx) <= w / 2 + 0.5 and abs(ly) <= h / 2 + 0.5:
                hits.append(b)
        return min(hits, key=lambda b: b.z) if hits else None    # the nearest one is on top

    def half(self, b: Body) -> np.ndarray:
        """Half-size (cells) of the on-screen box around the body as it's turned right now."""
        a = math.radians(b.angle)
        c, s = abs(math.cos(a)), abs(math.sin(a))
        w, h = b.w * b.scale, b.h * b.scale * ASPECT           # square units
        return np.array([c * w + s * h, (s * w + c * h) / ASPECT]) / 2

    # ---------------------------------------------------------------- input
    def push(self, x: float, y: float) -> Body | None:
        """A click at screen cell (x, y): shove whatever is there (breaking it apart if it's had
        enough). Returns the body that was shoved, or None."""
        if self.in_avoid(x, y):
            return None
        b = self.body_at(x, y)
        if b is None:
            return None
        b.damage += CLICK_DAMAGE
        if b.parts and b.damage >= BREAK:
            kids = self.split(b)
            b = self.body_at(x, y, kids) or min(
                kids, key=lambda k: (k.pos[0] - x) ** 2 + ((k.pos[1] - y) * ASPECT) ** 2)
            b.damage += CLICK_DAMAGE
        cx, cy, w, h = self.screen_box(b)
        off = np.array([cx - x, (cy - y) * ASPECT])           # click -> centre, square units
        n = np.linalg.norm(off)
        if n < 0.5:
            ang = self.rng.uniform(0, math.tau)
            d = np.array([math.cos(ang), math.sin(ang)])
        else:
            d = off / n
        # a click well off-centre along a long line mostly pushes along it; give it some lift too
        d = d + np.array([0.0, self.rng.uniform(-0.35, 0.35)])
        d /= np.linalg.norm(d)
        b.vel += np.array([d[0], d[1] / ASPECT]) * PUSH
        b.vz += DEPTH_PUSH * (1.0 + b.z) * DEPTH_DAMP          # moves it ~DEPTH_PUSH*(1+z) back
        torque = (-off[0] * d[1] + off[1] * d[0])              # off-centre clicks twist it
        b.spin = max(-MAX_SPIN, min(MAX_SPIN, b.spin + torque * SPIN + self.rng.uniform(-15, 15)))
        b.awake = True
        self.touched = True
        self.sound("toggle_off", pan=(x / self.W) * 2 - 1, gain=0.7)
        return b

    def split(self, b: Body) -> list[Body]:
        """Break `b` into its parts, each placed where it was drawn and moving as it was."""
        s, a = b.scale, math.radians(b.angle)
        ca, sa = math.cos(a), math.sin(a)
        omega = math.radians(b.spin)
        kids = []
        for name, rx, ry, w, h, draw, sub in b.parts:
            # the part's centre relative to the parent's, turned and scaled like the parent
            lx, ly = rx + w / 2 - b.w / 2, (ry + h / 2 - b.h / 2) * ASPECT      # square units
            px, py = (lx * ca - ly * sa) * s, (lx * sa + ly * ca) * s
            k = Body(name, 0, 0, w, h, draw, sub)
            k.pos = b.pos + np.array([px, py / ASPECT])
            k.z, k.vz, k.angle = b.z, b.vz, b.angle
            r = math.hypot(px, py)
            out = np.array([px, py]) / r if r > 1e-6 else np.array([math.cos(self.rng.uniform(0, 6.3)), 0.0])
            v = omega * np.array([-py, px]) + out * SCATTER * self.rng.uniform(0.6, 1.4)  # spin -> speed
            k.vel = b.vel + np.array([v[0], v[1] / ASPECT])
            k.spin = b.spin + self.rng.uniform(-40, 40)
            k.awake = True
            kids.append(k)
        i = self.bodies.index(b)
        self.bodies[i:i + 1] = kids
        b.gone = True
        self.sound("keypad_press", pan=(b.pos[0] / self.W) * 2 - 1, gain=0.9)
        return kids

    # ---------------------------------------------------------------- simulation
    def step(self, dt: float) -> None:
        dt = min(dt, 0.1)
        n = max(1, int(math.ceil(dt / STEP)))
        for _ in range(n):
            self._step(dt / n)

    def _step(self, dt: float) -> None:
        damp, ddamp, sdamp = math.exp(-DAMP * dt), math.exp(-DEPTH_DAMP * dt), math.exp(-SPIN_DAMP * dt)
        for b in self.bodies:
            if not b.awake or b.gone:
                continue
            b.pos += b.vel * dt
            b.z = max(0.0, b.z + b.vz * dt)
            b.angle = (b.angle + b.spin * dt) % 360
            b.vel *= damp
            b.vz *= ddamp
            b.spin *= sdamp
            self._walls(b)
            self._options_box(b)
            if b.scale < GONE:
                b.gone = True
        self.bodies = [b for b in self.bodies if not b.gone]
        self._collisions()

    def _collisions(self) -> None:
        """Broad phase in numpy (every pair at once), then resolve the few that touch."""
        live = self.bodies
        if len(live) < 2:
            return
        pos = np.array([b.pos for b in live])
        half = np.array([self.half(b) for b in live])
        lz = np.log1p(np.array([b.z for b in live]))
        awake = np.array([b.awake for b in live])
        near = ((np.abs(pos[:, None, 0] - pos[None, :, 0]) < half[:, None, 0] + half[None, :, 0])
                & (np.abs(pos[:, None, 1] - pos[None, :, 1]) < half[:, None, 1] + half[None, :, 1])
                & (np.abs(lz[:, None] - lz[None, :]) <= SAME_DEPTH)
                & (awake[:, None] | awake[None, :]))
        broken = []
        for i, j in zip(*np.nonzero(np.triu(near, 1))):
            a, b = live[i], live[j]
            if self._collide(a, b):
                broken += [x for x in (a, b) if x.parts and x.damage >= BREAK and x not in broken]
        for b in broken:
            if not b.gone:
                self.split(b)

    def _walls(self, b: Body) -> None:
        """Keep the body's on-screen box inside the screen."""
        lo, hi = np.zeros(2), np.array([self.W, self.H], np.float64)
        half = self.half(b)
        for axis in (0, 1):
            if half[axis] * 2 >= hi[axis] - lo[axis]:
                continue
            if b.pos[axis] - half[axis] < lo[axis]:
                b.pos[axis] = lo[axis] + half[axis]
                if b.vel[axis] < 0:
                    b.vel[axis] = -b.vel[axis] * BOUNCE
                    b.spin *= -0.8
            elif b.pos[axis] + half[axis] > hi[axis]:
                b.pos[axis] = hi[axis] - half[axis]
                if b.vel[axis] > 0:
                    b.vel[axis] = -b.vel[axis] * BOUNCE
                    b.spin *= -0.8

    def _options_box(self, b: Body) -> None:
        """The options box is solid and immovable: bounce off it."""
        ax, ay, aw, ah = self.avoid
        if not (aw and ah):
            return
        centre = np.array([ax + aw / 2, ay + ah / 2])
        d = b.pos - centre
        half = self.half(b)
        ox = half[0] + aw / 2 - abs(d[0])
        oy = half[1] + ah / 2 - abs(d[1])
        if ox <= 0 or oy <= 0:
            return
        axis = 0 if ox < oy * ASPECT else 1
        side = math.copysign(1, d[axis] or 1)
        b.pos[axis] += side * (ox if axis == 0 else oy)
        if b.vel[axis] * side < 0:
            b.vel[axis] = -b.vel[axis] * BOUNCE
            b.spin *= -0.8
            if abs(b.vel[axis]) > 2:
                self.sound("keypad_press", pan=(b.pos[0] / self.W) * 2 - 1, gain=min(1.0, abs(b.vel[axis]) / 25))

    def _collide(self, a: Body, b: Body) -> bool:
        """Push two overlapping bodies apart and bounce them. True if they hit (not just touched)."""
        d = b.pos - a.pos
        ha, hb = self.half(a), self.half(b)
        ox = ha[0] + hb[0] - abs(d[0])
        oy = ha[1] + hb[1] - abs(d[1])
        if ox <= 0 or oy <= 0:
            return False
        # separate along the axis of least overlap (compared in square units)
        if ox < oy * ASPECT:
            nrm, depth = np.array([math.copysign(1, d[0] or 1), 0.0]), ox
        else:
            nrm, depth = np.array([0.0, math.copysign(1, d[1] or 1)]), oy
        ia = 1 / a.mass if a.awake else 0.0
        ib = 1 / b.mass if b.awake else 0.0
        if ia == 0 and ib == 0:
            return False
        # whoever was resting gets knocked loose (it joins the simulation, light as it is)
        if not a.awake:
            a.awake, ia = True, 1 / a.mass
        if not b.awake:
            b.awake, ib = True, 1 / b.mass
        a.pos -= nrm * depth * ia / (ia + ib)
        b.pos += nrm * depth * ib / (ia + ib)
        rel = float(np.dot(b.vel - a.vel, nrm))
        if rel >= 0:
            return False
        j = -(1 + BOUNCE) * rel / (ia + ib)
        a.vel -= nrm * j * ia
        b.vel += nrm * j * ib
        kick = min(60.0, abs(rel) * 2)
        a.spin += self.rng.uniform(-kick, kick)
        b.spin += self.rng.uniform(-kick, kick)
        hit = abs(rel) / KNOCK_DAMAGE
        a.damage += hit
        b.damage += hit
        if abs(rel) > 2:
            mid = (a.pos[0] + b.pos[0]) / 2
            self.sound("keypad_press", pan=(mid / self.W) * 2 - 1, gain=min(1.0, abs(rel) / 25))
        return True

    # ---------------------------------------------------------------- drawing
    def draw(self, console, t: float, sprites: list | None, tileset=None) -> None:
        """Resting bodies into the cells; moving ones as sprites (or unscaled cells, no GPU:
        pass tileset=None). Call after the backdrop and before the options box."""
        last = None
        for b in self.bodies:
            if b.gone:
                continue
            if not b.awake:
                b.draw_cells(console, t)
            elif tileset is not None and sprites is not None:
                last = DriftSprite(self, b, t, tileset)
                sprites.append(last)
            elif b.scale > 0.5:                               # headless fallback
                cx, cy, _, _ = self.screen_box(b)
                b.draw_fn(console, int(round(cx - b.w / 2)), int(round(cy - b.h / 2)), t)
        if last is not None:
            last.restore_box = True                           # once, after every piece is drawn


_atlas: dict = {}


def atlas_for(renderer, tileset):
    import tcod.render
    key = (id(renderer), id(tileset))
    if key not in _atlas:
        _atlas.clear()
        _atlas[key] = tcod.render.SDLTilesetAtlas(renderer, tileset)     # tcod: glyph atlas texture
    return _atlas[key]


class DriftSprite:
    """One frame of a pushed body over the console (main.py's Presenter calls draw)."""

    def __init__(self, field: Field, body: Body, t: float, tileset):
        self.field, self.body, self.t, self.tileset = field, body, t, tileset
        self.restore_box = False

    def draw(self, renderer, console_tex, console) -> None:
        import tcod.render
        import tcod.sdl.render as R
        b, f = self.body, self.field
        atlas = atlas_for(renderer, self.tileset)
        if b.gpu is None or b.gpu[0] is not atlas:
            b.gpu = (atlas, tcod.render.SDLConsoleRender(atlas))
        b.con.clear()
        b.draw_fn(b.con, PAD, PAD, self.t)
        tex = b.gpu[1].render(b.con)                                   # tcod: console -> texture
        tw, th = atlas.tileset.tile_width, atlas.tileset.tile_height
        cx, cy, _, _ = f.screen_box(b)
        s = b.scale
        w, h = b.con.width * tw * s, b.con.height * th * s
        fade = max(0.0, min(1.0, (s - GONE) / 0.12)) * f.fade
        tex.blend_mode = R.BlendMode.ADD                               # black = see-through
        tex.scale_mode = R.ScaleMode.LINEAR
        tex.alpha_mod = int(255 * fade)
        renderer.copy(tex, dest=(cx * tw - w / 2, cy * th - h / 2, w, h), angle=b.angle)
        # the options box always stays in front
        ax, ay, aw, ah = f.avoid
        if self.restore_box and aw and ah:
            rect = (ax * tw, ay * th, aw * tw, ah * th)
            renderer.copy(console_tex, source=rect, dest=rect)
