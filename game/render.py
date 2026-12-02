"""Drawing the play screen: the scrolling map, the HUD, the motion tracker, the log.

Screen layout (150 x 50 tiles):

    row 0            top bar: deck, place, clock, self-destruct
    x 0..119, y 1..38   the map viewport (scrolls with you)
    x 0..119, y 39..49  the message log (mouse wheel scrolls it)
    x 120..149         the HUD: vitals, motion tracker, gear (clickable), objective

The map is drawn with numpy straight into console.rgb (tcod's structured array view of the
console), so a full-screen redraw is a handful of array operations, not 4,000 print calls.
"""
from __future__ import annotations

import math

import numpy as np

from . import colors as C
from . import hints, textures
from . import tiles as T
from .entities import AWAY
from .items import ITEMS, QUICK_SLOTS
from .ui.base import bar, box, wrap
from .ui.scroll import marquee, window

SCREEN_W, SCREEN_H = 150, 50
VIEW_X, VIEW_Y, VIEW_W, VIEW_H = 0, 1, 120, 38
LOG_Y, LOG_H = 39, 11
HUD_X, HUD_W = 120, 30

RADAR_W, RADAR_H = 28, 11
SHROUD = np.array((ord(" "), (0, 0, 0), (0, 0, 0)), dtype=T.graphic_dt)
CROUCH_SHADE = 0.45     # how bright the @ stays while crouched
GRATE_FG, GRATE_BG = (190, 240, 130), (34, 52, 24)    # grates seen from inside the ducts


# The map view has two ways to draw:
#   font mode     (no texture pack) each map cell is ZOOM x ZOOM console cells of enlarged glyph
#                 pieces (game/zoom.py), straight into the console
#   texture mode  the map is its own layer (MapLayer): one cell per map cell, drawn with a tileset
#                 the size of the pack's images (textures.map_tileset) and scaled by ZOOM into the
#                 map area by present.Presenter, under the console - whose map area is left
#                 transparent. Map cells then keep the textures' own shape, never the font's.
# While draw_map builds the one-cell-per-map-cell picture, _SMALL makes map_to_screen answer in
# those small cells.
ZOOM = 1
CELL = (8, 16)          # the font's cell in pixels (set by draw_map from the tileset)
SHAKE = (0, 0)          # screen-shake offset in console cells, applied to the map layer too
_SMALL = False
_scratch = None
_layer = None


class MapLayer:
    """This frame's texture-mode map: what present.Presenter draws under the console."""

    def __init__(self, console, tileset, cell: tuple[int, int], z: int, origin: tuple[int, int]):
        self.console, self.tileset, self.cell, self.z, self.origin = console, tileset, cell, z, origin
        self.veil = 1.0                 # brightness, lowered when a dialog dims the screen


def layered() -> bool:
    return textures.current is not None


HOLE = (3, 1, 4)        # background marking console cells where the map layer shows through


def begin_frame() -> None:
    """Forget last frame's map layer (only a screen that draws the map this frame has one)."""
    global _layer
    _layer = None


def holes(console) -> np.ndarray:
    """Cells still showing the map layer: marked by draw_map, not drawn over since."""
    rgb = console.rgb
    return (rgb["ch"] == ord(" ")) & np.all(rgb["bg"] == HOLE, axis=-1)


def dim_layer(k: float) -> None:
    """Darken the map layer (ui.base.shade does this for dialogs over the game)."""
    if _layer is not None:
        _layer.veil *= k


def finish_frame(console) -> None:
    """Before presenting: the marked map area becomes see-through, showing the map layer."""
    if _layer is not None:
        console.rgba["bg"][holes(console)] = (0, 0, 0, 0)


def frame_layer() -> MapLayer | None:
    return _layer


def cell_px() -> tuple[int, int]:
    """One map cell's size in console pixels."""
    if layered():
        tw, th = textures.current.size
        return tw * ZOOM, th * ZOOM
    return CELL[0] * ZOOM, CELL[1] * ZOOM


def cell_extent() -> tuple[int, int]:
    """Roughly how many console cells (across, down) one map cell covers - for placing tooltips
    and marks beside it."""
    pw, ph = cell_px()
    return max(1, -(-pw // CELL[0])), max(1, -(-ph // CELL[1]))


def view_cells() -> tuple[int, int]:
    """How many map cells the view shows (the last row/column may be cut off)."""
    pw, ph = cell_px()
    return -(-VIEW_W * CELL[0] // pw), -(-VIEW_H * CELL[1] // ph)


def camera(engine) -> tuple[int, int]:
    d, p = engine.deck, engine.player
    vw, vh = view_cells()
    x0 = max(0, min(d.w - vw, p.x - vw // 2))
    y0 = max(0, min(d.h - vh, p.y - vh // 2))
    return x0, y0


def screen_to_map(engine, sx: float, sy: float) -> tuple[int, int] | None:
    """The map cell under console position (sx, sy). Pass the mouse's fractional position when
    there is one: in texture mode map cells don't line up with console cells."""
    if not (VIEW_X <= sx < VIEW_X + VIEW_W and VIEW_Y <= sy < VIEW_Y + VIEW_H):
        return None
    if isinstance(sx, (int, np.integer)) and isinstance(sy, (int, np.integer)):
        sx, sy = sx + 0.5, sy + 0.5                      # a whole cell: aim at its middle
    x0, y0 = camera(engine)
    pw, ph = cell_px()
    mx = int((sx - VIEW_X) * CELL[0] // pw)
    my = int((sy - VIEW_Y) * CELL[1] // ph)
    return mx + x0, my + y0


def map_to_screen(engine, x: int, y: int) -> tuple[int, int] | None:
    """The console cell at the top-left of map cell (x, y)."""
    x0, y0 = camera(engine)
    if _SMALL:
        vw, vh = view_cells()
        sx, sy = x - x0 + VIEW_X, y - y0 + VIEW_Y
        if VIEW_X <= sx < VIEW_X + vw and VIEW_Y <= sy < VIEW_Y + vh:
            return sx, sy
        return None
    pw, ph = cell_px()
    sx = VIEW_X + (x - x0) * pw // CELL[0]
    sy = VIEW_Y + (y - y0) * ph // CELL[1]
    if x >= x0 and y >= y0 and VIEW_X <= sx < VIEW_X + VIEW_W and VIEW_Y <= sy < VIEW_Y + VIEW_H:
        return sx, sy
    return None


def _layer_cell(engine, x: int, y: int):
    """(column, row) of map cell (x, y) in the map layer, or None."""
    if _layer is None or _SMALL:
        return None
    x0, y0 = _layer.origin
    c = _layer.console
    if 0 <= x - x0 < c.width and 0 <= y - y0 < c.height:
        return x - x0, y - y0
    return None


def shade_cell(console, engine, x: int, y: int, bg) -> None:
    """Set the background of map cell (x, y) on screen - all of it, whatever its size."""
    lc = _layer_cell(engine, x, y)
    if lc is not None:
        _layer.console.rgb["bg"][lc] = bg
        return
    if _layer is not None and not _SMALL:
        return                                           # texture mode, off the map layer
    s = map_to_screen(engine, x, y)
    if s:
        bw, bh = (1, 1) if _SMALL else cell_extent()
        x1, y1 = min(s[0] + bw, VIEW_X + VIEW_W), min(s[1] + bh, VIEW_Y + VIEW_H)
        console.rgb["bg"][s[0]:x1, s[1]:y1] = bg


def mark_cell(console, engine, x: int, y: int, ch: str, fg, bg=None) -> None:
    """Draw a marker glyph on map cell (x, y) (aiming's X), in the middle of the cell."""
    lc = _layer_cell(engine, x, y)
    if lc is not None:
        _layer.console.print(lc[0], lc[1], ch, fg=fg, bg=bg)
        return
    s = map_to_screen(engine, x, y)
    if s:
        bw, bh = cell_extent()
        console.print(s[0] + (bw - 1) // 2, s[1] + (bh - 1) // 2, ch, fg=fg, bg=bg)


def put(console, engine, x: int, y: int, ch: str, fg, bg=None) -> None:
    s = map_to_screen(engine, x, y)
    if s:
        console.print(s[0], s[1], ch, fg=fg, bg=bg)


def compose(console, font) -> np.ndarray:
    """The frame as an RGB image, headless (screenshots, tests): the console rendered with the
    font, laid over the textured map layer the way present.Presenter does it on the GPU."""
    import tcod.console
    see = holes(console) if _layer is not None else None
    opaque = tcod.console.Console(console.width, console.height, order="F")
    opaque.rgba[:] = console.rgba
    opaque.rgba["bg"][..., 3] = 255       # Tileset.render divides by zero on see-through cells
    img = font.render(opaque)[..., :3].astype(np.float32)
    lay = _layer
    if lay is None:
        return img.astype(np.uint8)
    cw, ch = font.tile_width, font.tile_height
    z = max(1, int(lay.z))
    m = lay.tileset.render(lay.console)[..., :3].repeat(z, 0).repeat(z, 1) * lay.veil
    vx, vy, vw, vh = VIEW_X * cw, VIEW_Y * ch, VIEW_W * cw, VIEW_H * ch
    under = np.zeros((vh, vw, 3), np.float32)
    h, w = min(vh, m.shape[0]), min(vw, m.shape[1])
    under[:h, :w] = m[:h, :w]
    a = (~see).T.astype(np.float32)                                    # per cell, [y, x]
    a = a.repeat(ch, 0).repeat(cw, 1)[vy:vy + vh, vx:vx + vw, None]
    view = img[vy:vy + vh, vx:vx + vw]
    img[vy:vy + vh, vx:vx + vw] = view * a + under * (1 - a)
    return img.astype(np.uint8)


# ---------------------------------------------------------------------- the map

def draw_map(console, engine, t: float, settings, hover=None, path=None, tileset=None) -> None:
    """The map view (see the notes above ZOOM). Zoomed in or textured, it's first drawn one cell
    per map cell into a scratch console, then blown up (font mode) or handed over as the map
    layer (texture mode)."""
    global _SMALL, _scratch, _layer, CELL
    if tileset is not None:
        CELL = (tileset.tile_width, tileset.tile_height)
    textured = layered() and tileset is not None
    if not textured and (ZOOM == 1 or tileset is None):
        _draw_map(console, engine, t, settings, hover, path)
        return
    import tcod.console
    from . import zoom
    vw, vh = view_cells()
    need = (max(console.width, VIEW_X + vw), max(console.height, VIEW_Y + vh))
    if _scratch is None or (_scratch.width, _scratch.height) != need:
        _scratch = tcod.console.Console(*need, order="F")
    _scratch.clear()
    _SMALL = True
    try:
        _draw_map(_scratch, engine, t, settings, hover, path)
    finally:
        _SMALL = False
    vw, vh = min(vw, engine.deck.w), min(vh, engine.deck.h)
    small = _scratch.rgb[VIEW_X:VIEW_X + vw, VIEW_Y:VIEW_Y + vh]
    if not textured:
        zoom.pieces(tileset).expand(small, console.rgb[VIEW_X:VIEW_X + VIEW_W, VIEW_Y:VIEW_Y + VIEW_H],
                                    ZOOM, ZOOM)
        return
    con = _layer.console if _layer is not None else None
    if con is None or (con.width, con.height) != (vw, vh):
        con = tcod.console.Console(vw, vh, order="F")
    con.rgb[:] = small
    if getattr(settings, "texture_colors", "game") in ("lit", "flat"):
        own_colours(con, engine)
    _layer = MapLayer(con, textures.map_tileset(tileset), textures.current.size, ZOOM, camera(engine))
    # mark the map area; whatever's drawn over it later (tooltips, the zoom label, dialogs) changes
    # those cells, and finish_frame turns only the untouched ones see-through
    hole = console.rgb[VIEW_X:VIEW_X + VIEW_W, VIEW_Y:VIEW_Y + VIEW_H]
    hole["ch"] = ord(" ")
    hole["bg"] = HOLE


MEMORY_SHADE = 0.3      # remembered (explored, out of sight) cells, in own-colour textures
_SHADE = None           # last _draw_map's per-cell brightness, 0-1 (same shape as the view)


def own_colours(con, engine) -> None:
    """Texture colours "lit" / "flat": cells showing one of the pack's images get a grey
    foreground - just how bright the cell is - instead of the game's colour, so tcod's
    tile-times-foreground keeps the image's own colours. Font glyphs (things without art) keep
    the game's colours; they're white masks and would lose their meaning otherwise."""
    if _SHADE is None or textures.current is None:
        return
    rgb = con.rgb
    w, h = min(rgb.shape[0], _SHADE.shape[0]), min(rgb.shape[1], _SHADE.shape[1])
    cells = rgb[:w, :h]
    k = _SHADE[:w, :h].copy()
    p = engine.player
    x0, y0 = camera(engine)
    px, py = p.x - x0, p.y - y0
    if p.crouched and not p.in_vent and not p.hidden_in and 0 <= px < w and 0 <= py < h:
        k[px, py] *= CROUCH_SHADE                       # still shows you're low
    art = (cells["ch"] >= textures.PUA) & (cells["ch"] < textures.PUA + len(textures.THINGS))
    grey = np.repeat((k * 255).astype(np.uint8)[..., None], 3, -1)
    cells["fg"][art] = grey[art]


def _draw_map(console, engine, t: float, settings, hover=None, path=None) -> None:
    global _SHADE
    d, p = engine.deck, engine.player
    x0, y0 = camera(engine)
    vw, vh = view_cells()
    vw, vh = min(vw, d.w), min(vh, d.h)
    xs, ys = slice(x0, x0 + vw), slice(y0, y0 + vh)
    tiles = d.tiles[xs, ys]
    g = T.GRAPHIC[tiles]                                   # tcod-ready structured graphics
    light = engine.dynamic_light()[xs, ys] if settings.flicker else \
        np.maximum(d.light_map(0, flicker=False), engine.flash)[xs, ys]
    vis = engine.visible[xs, ys]
    mem = d.explored[xs, ys] & ~vis

    fg = g["fg"].astype(np.float32)
    bg = g["bg"].astype(np.float32)
    k = np.clip(0.3 + light * 1.35, 0.3, 1.6)[..., None]
    lit_fg = np.clip(fg * k + 30 * light[..., None], 0, 255)
    lit_bg = np.clip(bg * k, 0, 255)
    alarm_flash = getattr(settings, "alarm_flash", True)
    if engine.flags["armed_at"] is not None:                # klaxon red wash (steady if flashing is off)
        pulse = 0.5 + 0.5 * math.sin(t * 5.0) if alarm_flash else 0.4
        lit_bg = np.clip(lit_bg + np.array(C.ALARM, np.float32) * (0.05 + 0.12 * pulse), 0, 255)
    mem_fg = fg * 0.18 + np.array(C.MEMORY, np.float32) * 0.9
    mem_bg = bg * 0.12

    out = np.empty(tiles.shape, dtype=T.graphic_dt)
    out["ch"] = np.where(vis | mem, textures.tile_glyphs(tiles, g["ch"]), ord(" "))
    out["fg"] = np.where(vis[..., None], lit_fg, np.where(mem[..., None], mem_fg, 0)).astype(np.uint8)
    out["bg"] = np.where(vis[..., None], lit_bg, np.where(mem[..., None], mem_bg, 0)).astype(np.uint8)
    # how bright each cell is, for textures in their own colours (own_colours): lighting, or
    # (flat) full where you can see; remembered cells dim either way, so you can tell them apart
    flat = getattr(settings, "texture_colors", "game") == "flat"
    seen_k = np.ones_like(light) if flat else np.clip(0.3 + light * 1.35, 0.3, 1.0)
    _SHADE = np.where(vis, seen_k, np.where(mem, MEMORY_SHADE, 0.0)).astype(np.float32)

    # space outside the hull: a slow starfield behind the viewports
    void = tiles == T.VOID
    if void.any():
        gx, gy = np.mgrid[x0:x0 + vw, y0:y0 + vh]
        star = ((gx * 7919 + gy * 104729) % 97) == 0
        twinkle = ((gx * 31 + gy * 17 + int(t * 2)) % 13) == 0
        star &= vis | mem                                  # only through viewports you've seen
        out["ch"][void & star] = ord("·")
        out["fg"][void & star] = np.where(twinkle[void & star][:, None], (200, 200, 230), (90, 90, 120))

    # the crawlspace: when you're inside, ducts are drawn and the deck below is dimmed
    if p.in_vent:
        duct = d.duct[xs, ys]
        seen = engine.seen_ducts[xs, ys] if engine.seen_ducts is not None else duct
        out["fg"] = (out["fg"] * 0.35).astype(np.uint8)
        out["bg"] = (out["bg"] * 0.35).astype(np.uint8)
        _SHADE *= 0.35
        _SHADE[duct] = 0.45
        _SHADE[seen] = 0.75
        out["ch"][duct] = ord(textures.glyph("duct", "░"))
        out["fg"][duct] = (55, 55, 75)
        out["bg"][duct] = (12, 12, 18)
        out["ch"][seen] = ord(textures.glyph("duct_seen", "▒"))
        out["fg"][seen] = (120, 120, 150)
        out["bg"][seen] = (22, 22, 32)
        # the ways out, on top of the ducts: only grates you've seen, so none are given away
        grate = (d.tiles[xs, ys] == T.VENT) & (seen | d.explored[xs, ys])
        out["ch"][grate] = ord(textures.glyph("vent", "≡"))
        out["fg"][grate] = GRATE_FG
        out["bg"][grate] = GRATE_BG
        _SHADE[grate] = 1.0

    console.rgb[VIEW_X:VIEW_X + vw, VIEW_Y:VIEW_Y + vh] = out

    # decals, fires, items, containers
    for (x, y), (ch, col) in d.decals.items():
        if engine.visible[x, y]:
            put(console, engine, x, y, ch, col)
    for x, y, deck, _ in engine.fires:
        if deck == engine.deck_letter:
            f = (math.sin(t * 20 + x * 3 + y) + 1) / 2
            ch = textures.glyph("fire", "▲") if f > 0.5 else textures.glyph("fire2", "♠")
            put(console, engine, x, y, ch, (255, int(120 + 120 * f), 30), (90, 20, 0))
    for x, y, deck, _ in engine.noisemakers:
        if deck == engine.deck_letter and engine.visible[x, y]:
            put(console, engine, x, y, textures.glyph("noisemaker", "♪"), C.WARN if int(t * 6) % 2 else C.WHITE)
    for item in d.items:
        if engine.visible[item.x, item.y] or (d.explored[item.x, item.y] and ITEMS[item.kind].key):
            col = item.fg if engine.visible[item.x, item.y] else C.DARK_GREY
            put(console, engine, item.x, item.y, textures.glyph(item.kind, item.ch), col)
    for c in d.containers:
        if d.explored[c.x, c.y]:
            col = c.fg if engine.visible[c.x, c.y] else (70, 30, 30)
            if c.searched:
                col = tuple(v // 2 for v in col)
            put(console, engine, c.x, c.y, textures.glyph("body", c.ch), col)
    for dr in d.actors:
        if dr.alive and engine.visible[dr.x, dr.y]:
            col = C.DRONE
            if dr.stunned_until > engine.time:
                col = (90, 90, 140) if int(t * 4) % 2 else (40, 40, 80)
            elif dr.state == "hostile":
                col = (255, 120, 120)
            put(console, engine, dr.x, dr.y, textures.glyph("drone", dr.ch), col)
        elif not dr.alive and d.explored[dr.x, dr.y]:
            put(console, engine, dr.x, dr.y, textures.glyph("drone_dead", "%"), (90, 90, 110))
    a = engine.alien
    if a.deck == engine.deck_letter and a.state != AWAY:
        show = (a.layer == 0 and engine.visible[a.x, a.y]) or \
               (a.layer == 1 and p.in_vent and engine.visible[a.x, a.y])
        if show:
            col = C.ALIEN if int(t * 8) % 4 else (220, 255, 200)
            put(console, engine, a.x, a.y, textures.glyph("remnant", a.ch), col, (20, 40, 10))

    # you
    if p.hidden_in:
        put(console, engine, p.x, p.y, textures.glyph("locker", "▥"), (140, 255, 170), (10, 40, 20))
    else:
        col = C.PLAYER if not p.in_vent else (190, 160, 255)
        if engine.flags["armed_at"] is not None and alarm_flash and int(t * 4) % 2:
            col = (255, 220, 220)
        if p.crouched and not p.in_vent:                    # low and in shadow
            col = tuple(int(v * CROUCH_SHADE) for v in col)
        put(console, engine, p.x, p.y, textures.glyph("player", "@"), col)

    draw_ripples(console, engine, t)
    if path:
        for i, (x, y) in enumerate(path[:60]):
            s = map_to_screen(engine, x, y)
            if s and (d.explored[x, y] or p.in_vent):
                cell = console.rgb[s[0], s[1]]
                cell["bg"] = np.clip(cell["bg"].astype(int) + (25, 45, 40), 0, 255)
    if hover:
        s = map_to_screen(engine, *hover)
        if s:
            cell = console.rgb[s[0], s[1]]
            cell["bg"] = (60, 110, 100)


def draw_ripples(console, engine, t: float) -> None:
    """Rings showing how far your noise carried (the stealth feedback loop)."""
    keep = []
    for r in engine.ripples:
        x, y, loud, start, deck = r[:5]
        source = r[5] if len(r) > 5 else "you"
        age = t - start
        if age > 0.9 or deck != engine.deck_letter:
            continue
        keep.append(r)
        if source not in ("you", "noisemaker", "flare", "tracker", "interlock", "emp") and not engine.visible[x, y]:
            continue
        rad = loud * min(1.0, age / 0.7)
        fade = max(0.0, 1 - age / 0.9)
        col = (int(240 * fade), int(140 * fade), int(60 * fade)) if source != "tracker" else \
            (int(80 * fade), int(230 * fade), int(120 * fade))
        steps = max(8, int(rad * 6))
        for i in range(steps):
            ang = i / steps * math.tau
            cx, cy = int(round(x + math.cos(ang) * rad)), int(round(y + math.sin(ang) * rad * 0.55))
            s = map_to_screen(engine, cx, cy)
            if s:
                cell = console.rgb[s[0], s[1]]
                cell["bg"] = np.maximum(cell["bg"], col)
    engine.ripples = keep[-40:]


# ---------------------------------------------------------------------- top bar & log

def draw_topbar(console, engine, t: float, alarm_flash: bool = True) -> None:
    console.draw_rect(0, 0, SCREEN_W, 1, ord(" "), bg=(12, 20, 22))
    d, p = engine.deck, engine.player
    left = f" BIO-REMNANT │ DECK {d.letter} · {d.name.upper()} │ {d.place_name(p.x, p.y)}"
    keys = hints.pick("F1 help  Esc menu", f"{hints.button('wheel')} menu  Start pause")
    right = f"SHIP TIME {engine.clock()} │ {keys} "
    left_t = engine.countdown_left()
    if left_t is not None:
        s = left_t // 10
        flash = int(t * 3) % 2 == 0 or not alarm_flash   # steady white-on-red when off
        right = f" ☢ DETONATION {s // 60:02d}:{s % 60:02d} ☢ │ " + right
        console.print(SCREEN_W - len(right), 0, right, fg=(255, 255, 255) if flash else C.ALARM,
                      bg=(90, 0, 0) if flash else (30, 0, 0))
    else:
        console.print(SCREEN_W - len(right), 0, right, fg=C.UI_DIM, bg=(12, 20, 22))
    head = " BIO-REMNANT │ "
    console.print(0, 0, head + marquee(left[len(head):], SCREEN_W - len(right) - len(head) - 1),
                  fg=C.UI_TEXT, bg=(12, 20, 22))


def log_lines(engine, width: int) -> list[tuple[str, tuple, int]]:
    out = []
    for m in engine.messages:
        for i, line in enumerate(wrap(hints.fill(m.full), width)):
            out.append((line if i == 0 else "  " + line, m.fg, m.tick))
    return out


def draw_log(console, engine, scroll: int) -> int:
    """Returns the clamped scroll (lines back from the newest)."""
    box(console, 0, LOG_Y, VIEW_W, LOG_H, "LOG" + (hints.pick("  ▲ scrolled - wheel down", "  ▲ scrolled - right stick down") if scroll else ""), deco="╠═╣║ ║╚═╝")
    inner = LOG_H - 2
    lines = log_lines(engine, VIEW_W - 4)
    scroll = max(0, min(scroll, max(0, len(lines) - inner)))
    view = lines[max(0, len(lines) - inner - scroll): len(lines) - scroll]
    for i, (text, fg, tick) in enumerate(view):
        age = engine.time - tick
        k = 1.0 if age < 60 else 0.75 if age < 300 else 0.5
        console.print(2, LOG_Y + 1 + i, text, fg=tuple(int(v * k) for v in fg))
    return scroll


def over_log(sx: int, sy: int) -> bool:
    return 0 <= sx < VIEW_W and LOG_Y <= sy < LOG_Y + LOG_H


# ---------------------------------------------------------------------- HUD

def meter(console, x: int, y: int, n: int, frac: float, on, off=(40, 40, 40)) -> None:
    lit = int(round(frac * n))
    for i in range(n):
        console.print(x + i, y, "■" if i < lit else "·", fg=on if i < lit else off)


def draw_hud(console, engine, t: float, hot_slot: int | None = None, alarm_flash: bool = True) -> dict:
    """Returns clickable regions: {"slot<n>": (x, y, w, h), ...}."""
    p = engine.player
    x, w = HUD_X, HUD_W
    regions = {}
    box(console, x, 1, w, SCREEN_H - 1, "VITALS")
    ix = x + 2
    console.print(ix, 3, "HEALTH", fg=C.UI_DIM)
    bar(console, ix + 8, 3, 15, p.hp / p.max_hp, C.HP if p.hp > 30 or int(t * 3) % 2 else (255, 140, 140))
    console.print(ix + 24, 3, f"{p.hp:>3}", fg=C.UI_TEXT)
    console.print(ix, 4, "STAMINA", fg=C.UI_DIM)
    bar(console, ix + 8, 4, 15, p.stamina / 100, C.STAMINA)
    console.print(ix, 5, "BREATH", fg=C.UI_DIM)
    bar(console, ix + 8, 5, 15, p.breath / 100, C.BREATH if not p.holding_breath else (160, 210, 255))
    console.print(ix, 6, "BATTERY", fg=C.UI_DIM)
    bar(console, ix + 8, 6, 15, p.battery / 100, (200, 200, 120))
    console.print(ix + 24, 6, f"{int(p.battery):>3}", fg=C.UI_TEXT)
    if p.has("flamer"):
        console.print(ix, 7, "FUEL", fg=C.UI_DIM)
        bar(console, ix + 8, 7, 15, p.fuel / 100, (255, 120, 40))
        console.print(ix + 24, 7, f"{p.fuel:>3}", fg=C.UI_TEXT)

    stance = "HIDING" if p.hidden_in else "IN VENT" if p.in_vent else "CROUCHED" if p.crouched else "STANDING"
    console.print(ix, 9, "STANCE", fg=C.UI_DIM)
    console.print(ix + 8, 9, stance + ("  ◌ HOLDING BREATH" if p.holding_breath else ""),
                  fg=C.GOOD if stance in ("HIDING", "CROUCHED") else C.UI_TEXT)
    console.print(ix, 10, "NOISE", fg=C.UI_DIM)
    meter(console, ix + 8, 10, 16, min(1.0, p.last_noise / 16), C.NOISE)
    console.print(ix, 11, "SEEN", fg=C.UI_DIM)
    vis = min(1.0, p.visibility)
    eye = "◉" if vis > 0.6 else "◎" if vis > 0.3 else "○" if vis > 0.08 else "·"
    meter(console, ix + 8, 11, 14, vis, C.VISIBLE if vis < 0.6 else C.BAD)
    console.print(ix + 23, 11, eye, fg=C.VISIBLE if vis < 0.6 else C.BAD)
    console.print(ix, 12, "LIGHT", fg=C.UI_DIM)
    console.print(ix + 8, 12, ("ON " if p.flashlight else "off") + f" [{hints.control('flashlight')}]", fg=C.WARN if p.flashlight else C.UI_DIM)

    # motion tracker
    ry = 14
    box(console, x, ry - 1, w, RADAR_H + 3, "MOTION TRACKER", deco="╠═╣║ ║╠═╣", clear=False)
    draw_radar(console, engine, ix - 1, ry, t)

    # gear
    gy = ry + RADAR_H + 2
    title = hints.pick("GEAR", f"GEAR · {hints.button('wheel')}, then RB")
    box(console, x, gy, w, 12, title, deco="╠═╣║ ║╠═╣", clear=False)
    row = gy + 1
    for slot in range(1, 7):
        kind = QUICK_SLOTS[slot]
        d = ITEMS[kind]
        have = p.inventory.get(kind, 0)
        if kind == "flamer":
            info = f"{p.fuel}%" if have else ""
        elif kind == "baton":
            info = f"{int(p.battery)}%" if have else ""
        else:
            info = f"x{have}" if have else ""
        hot = hot_slot == slot and have
        bg = C.UI_SELECT_BG if hot else None
        fg = d.fg if have else (50, 55, 55)
        console.print(ix, row, hints.pick(f"{slot}", "·"), fg=C.UI_TEXT if have else (50, 55, 55), bg=bg)
        console.print(ix + 2, row, d.ch, fg=fg, bg=bg)
        console.print(ix + 4, row, f"{marquee(d.name, 16):<16}", fg=C.UI_TEXT if have else (50, 55, 55), bg=bg)
        console.print(ix + 21, row, f"{info:>5}", fg=C.UI_DIM, bg=bg)
        regions[f"slot{slot}"] = (ix, row, w - 4, 1)
        row += 1
    keys = [(k, ITEMS[k]) for k in ("splicer", "tracker", "amber_card", "red_card", "fuse")]
    row += 1
    cx = ix
    for kind, d in keys:
        if p.has(kind):
            console.print(cx, row, d.ch, fg=d.fg)
            cx += 2
    console.print(ix, row + 1, f"cells {p.inventory.get('battery', 0)}  fuel cans {p.inventory.get('fuel', 0)}",
                  fg=C.UI_DIM)
    console.print(ix, row + 2, hints.pick("I inventory  L datapad  M map",
                                         f"{hints.button('wheel')} menu  {hints.button('map')} map"), fg=C.UI_DIM)

    # objective
    oy = gy + 12
    box(console, x, oy, w, SCREEN_H - oy, "OBJECTIVE", deco="╠═╣║ ║╚═╝", clear=False)
    lines = wrap(hints.fill(engine.hint()), w - 4)
    for i, line in enumerate(window(lines, SCREEN_H - oy - 3)):
        console.print(ix, oy + 1 + i, line, fg=C.MSG_STORY)
    left = engine.countdown_left()
    if left is not None:
        s = left // 10
        console.print(ix, SCREEN_H - 2, f"☢ DETONATION  {s // 60:02d}:{s % 60:02d}",
                      fg=C.ALARM if alarm_flash and int(t * 3) % 2 else C.WHITE)
    return regions


def draw_radar(console, engine, x: int, y: int, t: float) -> None:
    """The motion tracker: a squashed circle (tiles are twice as tall as wide), a sweep line,
    and pings. Contacts in the ducts show as hollow rings."""
    from .engine import TRACKER_RANGE
    p = engine.player
    cx, cy = x + RADAR_W // 2, y + RADAR_H // 2
    rx, ry = RADAR_W // 2 - 1, RADAR_H // 2
    if not p.has("tracker"):
        console.print(x + 4, cy, "- no tracker -", fg=C.UI_DIM)
        return
    on = p.tracker_up and p.battery > 0
    ring = (30, 90, 60) if on else (30, 40, 40)
    for i in range(48):
        ang = i / 48 * math.tau
        console.print(int(round(cx + math.cos(ang) * rx)), int(round(cy + math.sin(ang) * ry)), "·", fg=ring)
    for i in range(1, 3):
        for j in range(24):
            ang = j / 24 * math.tau
            console.print(int(round(cx + math.cos(ang) * rx * i / 3)), int(round(cy + math.sin(ang) * ry * i / 3)),
                          "·", fg=(20, 50, 36) if on else (25, 30, 30))
    if not on:
        console.print(x + 6, cy, f"[{hints.control('tracker')}] raise tracker", fg=C.UI_DIM)
        return
    sweep = (t * 2.2) % math.tau
    for k in range(1, rx + 1):
        sx = int(round(cx + math.cos(sweep) * k))
        sy = int(round(cy + math.sin(sweep) * k * ry / rx))
        console.print(sx, sy, "∙", fg=(60, 200, 120))
    fx, fy = p.facing
    console.print(cx, cy, "▲" if fy < 0 else "▼" if fy > 0 else "►" if fx > 0 else "◄", fg=C.WHITE)
    nearest = None
    for px, py, layer, kind in engine.pings:
        dx, dy = px - p.x, py - p.y
        dist = math.hypot(dx, dy)
        nearest = dist if nearest is None else min(nearest, dist)
        ang = math.atan2(dy, dx)
        sx = int(round(cx + dx / TRACKER_RANGE * rx))
        sy = int(round(cy + dy / TRACKER_RANGE * ry))
        diff = (sweep - ang) % math.tau
        bright = max(0.35, 1 - diff / math.tau)
        col = (int(120 * bright), int(255 * bright), int(150 * bright))
        console.print(sx, sy, "○" if layer == 1 else "●", fg=col)
    if nearest is not None:
        m = nearest * 1.0
        col = C.BAD if m < 6 else C.WARN if m < 11 else C.GOOD
        console.print(x + 1, y + RADAR_H - 1, f"{m:4.1f}m", fg=col)
    else:
        console.print(x + 1, y + RADAR_H - 1, " --  ", fg=C.UI_DIM)


def draw_tooltip(console, lines: list[str], sx: int, sy: int) -> None:
    if not lines:
        return
    lines = [part for s in lines for part in wrap(hints.fill(s), 36)]
    w = min(40, max(len(s) for s in lines) + 4)
    h = len(lines) + 2
    bw, bh = cell_extent()                       # clear the whole zoomed cell, not just its corner
    x = sx + bw + 1 if sx + bw + 1 + w < VIEW_W else sx - w - 1
    y = sy + bh if sy + bh + h < VIEW_Y + VIEW_H else sy - h
    x, y = max(0, x), max(1, y)
    box(console, x, y, w, h, deco="┌─┐│ │└─┘", fg=C.UI_FRAME, bg=(8, 14, 16))
    for i, line in enumerate(lines):
        console.print(x + 2, y + 1 + i, line[: w - 4], fg=C.UI_TEXT, bg=(8, 14, 16))
