"""Hand-built frames: sprites over the console, and the CRT shader.

Most frames go through tcod's Context.present. A frame is built by hand here when either
    - something has to be drawn over the console before the flip (the title ship flying off,
      ui/backdrop.ShipSprite), or
    - the CRT shader is on (Options > CRT shader).

The CRT look is modelled on CRT-Royale (libretro): scanlines, an aperture-grille phosphor mask,
bloom / halation and barrel curvature - no bezel, so nothing covers the text. The game draws
with SDL's 2D renderer (Direct3D / Metal / OpenGL, whichever SDL picks), which can't run custom
shader code, so the effect is built from GPU render passes instead:

    1. console -> texture (tcod.render.SDLConsoleRender); sprites drawn on top in a render target
    2. that picture is drawn onto a curved triangle mesh (Renderer.geometry) - barrel distortion
       with the centre at 100% scale - then again additively to win back the mask's brightness
    3. a scanline + phosphor-mask texture is multiplied over it 1:1 with the real screen pixels:
       2 px scanlines and a 2 px magenta/green aperture grille (done after the curve, so the
       fine pattern never gets resampled into moire)
    4. bloom: the picture shrunk to 1/4 and 1/8 size and stretched back additively through the
       same mesh - the soft glow and halation of a bright CRT

Mouse positions are mapped back through the curve, so clicks land on the cell under the pointer.
"""
from __future__ import annotations

import copy

import numpy as np
import tcod
import tcod.event

CURVE = 0.02           # barrel distortion: corners pulled in ~4% (0 = flat)
SCANLINE_DARK = 0.6    # brightness of the dark row of each 2 px scanline pair
MASK_DIM = 0.72        # aperture grille: the colours a stripe lets through less of
MESH = (48, 32)        # curvature mesh resolution (quads across, down)


def warp(p: np.ndarray, k: float = CURVE) -> np.ndarray:
    """Picture point p ([-1, 1] each axis) -> where it appears on the glass (same units)."""
    return p / (1.0 + k * (p[..., :1] ** 2 + p[..., 1:] ** 2))


def unwarp(s: np.ndarray, k: float = CURVE) -> np.ndarray:
    """Inverse of warp: a point on the glass -> the picture point shown there."""
    p = s.copy()
    for _ in range(8):                                  # fixed point; k is small, so it converges
        p = s * (1.0 + k * (p[..., :1] ** 2 + p[..., 1:] ** 2))
    return p


def mask_pixels(w: int, h: int) -> np.ndarray:
    """Scanlines x aperture grille, RGBA [y, x], multiplied over the picture."""
    scan = np.where(np.arange(h) % 2 == 0, 1.0, SCANLINE_DARK)[:, None, None]
    grille = np.where((np.arange(w) % 2 == 0)[:, None],
                      np.array([1.0, MASK_DIM, 1.0]), np.array([MASK_DIM, 1.0, MASK_DIM]))[None]
    rgb = np.clip(scan * grille * 255, 0, 255).astype(np.uint8)
    return np.ascontiguousarray(np.dstack([rgb, np.full((h, w), 255, np.uint8)]))


class Presenter:
    """Draws a frame by hand when sprites or the CRT shader need it (see module doc); otherwise
    leaves it to Context.present. Converts mouse events to console tiles for either path."""

    def __init__(self, context):
        self.context = context
        self.renderer = context.sdl_renderer      # None if the context isn't SDL-rendered
        self.tileset = None
        self.console_render = None
        self.active = False                       # was the last frame drawn by hand?
        self.view = (0.0, 0.0, 1.0, 1.0, 0.0)     # dest x, y, w, h (output px), curvature
        self.console_px = (1, 1)
        self.targets: dict = {}                   # name -> (size, texture)
        self.mesh_key = None
        self.mesh = None
        self.filter = None                        # scale mode for the final stretch (present)
        self.layer_tileset = None                 # the textured map's tileset + its renderer
        self.layer_render = None

    # ---------------------------------------------------------------- resources
    def target(self, name: str, w: int, h: int, scale_linear: bool = True):
        import tcod.sdl.render as R
        have = self.targets.get(name)
        if have is None or have[0] != (w, h):
            tex = self.renderer.new_texture(w, h, access=int(R.TextureAccess.TARGET))
            tex.scale_mode = R.ScaleMode.LINEAR if scale_linear else R.ScaleMode.NEAREST
            self.targets[name] = ((w, h), tex)
        return self.targets[name][1]

    def static(self, name: str, w: int, h: int, make, blend):
        import tcod.sdl.render as R
        have = self.targets.get(name)
        if have is None or have[0] != (w, h):
            tex = self.renderer.upload_texture(make(w, h))
            tex.scale_mode = R.ScaleMode.NEAREST
            tex.blend_mode = blend
            self.targets[name] = ((w, h), tex)
        return self.targets[name][1]

    def curved_mesh(self, dx: float, dy: float, dw: float, dh: float):
        key = (dx, dy, dw, dh)
        if self.mesh_key != key:
            nx, ny = MESH
            u, v = np.meshgrid(np.linspace(0, 1, nx + 1), np.linspace(0, 1, ny + 1))
            uv = np.dstack([u, v]).reshape(-1, 2).astype(np.float32)
            s = warp(uv * 2 - 1)
            xy = np.empty_like(uv)
            xy[:, 0] = dx + (s[:, 0] + 1) / 2 * dw
            xy[:, 1] = dy + (s[:, 1] + 1) / 2 * dh
            quads = []
            for j in range(ny):
                for i in range(nx):
                    a = j * (nx + 1) + i
                    b, c, d = a + 1, a + nx + 1, a + nx + 2
                    quads += [a, b, c, b, d, c]
            self.mesh = (xy, uv, np.array(quads, np.uint32))
            self.mesh_key = key
        return self.mesh

    def draw_mesh(self, tex, brightness: float) -> None:
        xy, uv, idx = self.mesh
        colour = np.full((len(xy), 4), brightness, np.float32)
        colour[:, 3] = 1.0
        self.renderer.geometry(tex, xy, colour, uv, idx)

    # ---------------------------------------------------------------- frames
    def present(self, console, tileset, sprites, integer_scaling: bool, crt: bool, smooth: bool = True,
                layer=None) -> bool:
        """Draw this frame by hand if it needs it. False = use Context.present instead.
        smooth=False (Options > Display > Smooth scaling off) always draws by hand, so the picture
        is stretched to the window nearest-neighbour: crisp pixels, no bilinear blur.
        layer (render.MapLayer) is the textured map, drawn under the console (see draw_layer)."""
        import tcod.render
        import tcod.sdl.render as R
        r = self.renderer
        if r is None or not (sprites or crt or not smooth or layer):
            return False
        self.filter = R.ScaleMode.LINEAR if smooth else R.ScaleMode.NEAREST
        if self.tileset is not tileset:
            atlas = tcod.render.SDLTilesetAtlas(r, tileset)          # tcod: glyph atlas texture
            self.console_render = tcod.render.SDLConsoleRender(atlas)
            self.tileset = tileset
        W, H = console.width * tileset.tile_width, console.height * tileset.tile_height
        self.console_px = (W, H)
        tex = self.console_render.render(console)                    # tcod: console -> texture
        picture = tex
        if sprites or layer:
            picture = self.target("picture", W, H)
            with r.set_render_target(picture):
                r.draw_color = (0, 0, 0, 255)
                r.clear()
                if layer:
                    self.draw_layer(layer, tileset)
                tex.blend_mode = R.BlendMode.BLEND if layer else R.BlendMode.NONE
                r.copy(tex)                     # the map area is see-through where the map shows
                r.draw_blend_mode = R.BlendMode.BLEND
                for sprite in sprites:
                    sprite.draw(r, tex, console)
        # letterbox (or whole-number scale) into the window
        ow, oh = r.output_size
        k = min(ow / W, oh / H)
        if integer_scaling and k >= 1:
            k = float(int(k))
        dw, dh = int(W * k), int(H * k)
        dx, dy = (ow - dw) // 2, (oh - dh) // 2
        r.draw_color = (0, 0, 0, 255)
        r.clear()
        picture.blend_mode = R.BlendMode.BLEND
        if not crt:
            picture.scale_mode = self.filter
            r.copy(picture, dest=(dx, dy, dw, dh))
            self.view = (dx, dy, dw, dh, 0.0)
        else:
            self.draw_crt(picture, W, H, dx, dy, dw, dh)
            self.view = (dx, dy, dw, dh, CURVE)
        r.present()
        self.active = True
        return True

    def draw_layer(self, layer, font) -> None:
        """The textured map: its console drawn with its own tileset (one texture per cell, at the
        pack's image size), scaled by the zoom - a whole number, nearest neighbour - into the map
        area, clipped to it. Texture pixels never take the font cell's shape."""
        import tcod.render
        import tcod.sdl.render as R
        from . import render as G
        r = self.renderer
        if self.layer_tileset is not layer.tileset:
            atlas = tcod.render.SDLTilesetAtlas(r, layer.tileset)
            self.layer_render = tcod.render.SDLConsoleRender(atlas)
            self.layer_tileset = layer.tileset
        ltex = self.layer_render.render(layer.console)
        ltex.scale_mode = R.ScaleMode.NEAREST
        ltex.blend_mode = R.BlendMode.NONE
        v = int(255 * max(0.0, min(1.0, layer.veil)))       # dialogs dim the map too
        ltex.color_mod = (v, v, v)
        cw, ch = font.tile_width, font.tile_height
        z = max(1, int(layer.z))
        vx, vy = G.VIEW_X * cw + G.SHAKE[0] * cw, G.VIEW_Y * ch + G.SHAKE[1] * ch
        vw, vh = G.VIEW_W * cw, G.VIEW_H * ch
        sw, sh = min(ltex.width, -(-vw // z)), min(ltex.height, -(-vh // z))
        dw, dh = min(sw * z, vw), min(sh * z, vh)          # the last cell may be cut off
        sw, sh = -(-dw // z), -(-dh // z)
        r.copy(ltex, source=(0, 0, sw, sh), dest=(vx, vy, sw * z, sh * z))
        if sw * z > dw or sh * z > dh:                     # trim the overhang back to the view
            r.draw_color = (0, 0, 0, 255)
            if sw * z > dw:
                r.fill_rect((vx + dw, vy, sw * z - dw, sh * z))
            if sh * z > dh:
                r.fill_rect((vx, vy + dh, sw * z, sh * z - dh))

    def draw_crt(self, picture, W: int, H: int, dx: int, dy: int, dw: int, dh: int) -> None:
        import tcod.sdl.render as R
        r = self.renderer
        self.curved_mesh(dx, dy, dw, dh)
        picture.scale_mode = self.filter                 # the bloom below stays soft either way
        # the picture, curved; then again on top, additively, to make up for the mask's darkening
        picture.blend_mode = R.BlendMode.BLEND
        self.draw_mesh(picture, 1.0)
        picture.blend_mode = R.BlendMode.ADD
        self.draw_mesh(picture, 0.3)
        # 2 px scanlines x aperture grille, 1:1 with the screen's pixels
        mask = self.static("mask", dw, dh, mask_pixels, R.BlendMode.MOD)
        r.copy(mask, dest=(dx, dy, dw, dh))
        # bloom + halation: blurred copies (downscale, then stretch back) added through the mesh
        b4 = self.target("bloom4", max(1, W // 4), max(1, H // 4))
        b8 = self.target("bloom8", max(1, W // 8), max(1, H // 8))
        picture.blend_mode = R.BlendMode.NONE
        with r.set_render_target(b4):
            r.copy(picture)
        b4.blend_mode = R.BlendMode.NONE
        with r.set_render_target(b8):
            r.copy(b4)
        for tex, amount in ((b4, 0.22), (b8, 0.28)):
            tex.blend_mode = R.BlendMode.ADD
            self.draw_mesh(tex, amount)
        picture.blend_mode = R.BlendMode.BLEND

    def finish(self) -> None:
        """This frame went through Context.present."""
        self.active = False

    # ---------------------------------------------------------------- input
    def to_tiles(self, wx: float, wy: float) -> tuple[float, float]:
        """Window pixel -> console tile, through the letterbox and the CRT curve."""
        win = self.context.sdl_window
        ow, oh = self.renderer.output_size
        if win is not None:
            ww, wh = win.size
            wx, wy = wx * ow / max(1, ww), wy * oh / max(1, wh)      # high-DPI: window -> output px
        dx, dy, dw, dh, k = self.view
        s = np.array([(wx - dx) / dw * 2 - 1, (wy - dy) / dh * 2 - 1], np.float32)
        p = unwarp(s, k) if k else s
        W, H = self.console_px
        px, py = (p[0] + 1) / 2 * W, (p[1] + 1) / 2 * H
        return px / self.tileset.tile_width, py / self.tileset.tile_height

    def convert_event(self, event):
        if not self.active:
            return self.context.convert_event(event)              # tcod: pixel -> tile coordinates
        pos = getattr(event, "position", None)
        if pos is None:                       # motion, button down/up and wheel all carry one
            return event
        out = copy.copy(event)
        out.position = tcod.event.Point(*self.to_tiles(pos[0], pos[1]))
        return out
