"""Fonts and the window.

The fonts themselves (Classic Console, the BIOS / ROM bitmap fonts, dot matrix, Windows and
user fonts) live in game/fonts.py; this module turns the player's font settings into a tileset
and opens the window.

tcod features used here:
    tcod.context.new                  - the SDL window + renderer
    Context.change_tileset            - live font switching (Options > Font)
"""
from __future__ import annotations

import sys

import tcod

from .config import Settings

SCREEN_W, SCREEN_H = 150, 50   # the console is always this many tiles; the window scales it

# every glyph the game draws beyond CP437 (tcod.tileset.CHARMAP_CP437). If you add a new symbol
# anywhere in the code, add it here too or fonts.FontManager won't give it a tile (it draws blank).
EXTRA_GLYPHS = "¡¤¥§±²¶·ÄÖ÷ΔΘΣΦΨΩδλπ—•⁞ⁿ←↑→↓↔↕∆∙√∞∶≈≋≡⌂─│┄┆┈┊┌┐└┘═║╔╗╚╝╞╠╡╣╤╥╦╨╩╬╭╮╯╰╳▀▄█▉▊▋▌▍▎▏░▒▓■□▣▤▥▦▧▨▩▪▫▮▯▲△▷►▼▽◁◄◉○◌◎●◘◙◦☢☼♠♣♥♦♪♫"


def load_fonts(settings: Settings):
    """A fonts.FontManager for the font in `settings`. Anything it had to correct (an old
    settings file, a font that's gone) is written back to `settings`."""
    from . import textures
    from .fonts import FontManager
    fm = FontManager(settings.font, settings.font_size, settings.font_scale, settings.texture)
    settings.font, settings.font_size, settings.font_scale = fm.face, fm.size, fm.scale
    textures.current = fm.pack                      # the map draws with the pack's images
    return fm


def screen_size() -> tuple[int, int] | None:
    """The primary monitor's resolution (Windows), or None."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        user32 = ctypes.windll.user32
        return int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))
    except Exception:
        return None


def window_size(tileset: tcod.tileset.Tileset) -> tuple[int, int]:
    """150 x 50 tiles of this font, shrunk (keeping the aspect) to fit on the screen."""
    w, h = SCREEN_W * tileset.tile_width, SCREEN_H * tileset.tile_height
    scr = screen_size()
    if scr:
        k = min(1.0, scr[0] * 0.9 / w, scr[1] * 0.85 / h)
        w, h = int(w * k), int(h * k)
    return w, h


def new_context(settings: Settings, tileset: tcod.tileset.Tileset) -> tcod.context.Context:
    """The window. Resizable; the console is stretched to fit (keep_aspect in present())."""
    flags = tcod.context.SDL_WINDOW_RESIZABLE
    if settings.maximized:
        flags |= tcod.context.SDL_WINDOW_MAXIMIZED
    if settings.fullscreen:
        flags |= tcod.context.SDL_WINDOW_FULLSCREEN
    from . import NAME, __version__
    width, height = window_size(tileset)
    return tcod.context.new(        # tcod: SDL3 window + renderer in one call
        width=width, height=height, tileset=tileset,
        title=f"{NAME}  v{__version__}", vsync=True, sdl_window_flags=flags)


def set_fullscreen(context: tcod.context.Context, on: bool) -> None:
    window = context.sdl_window
    if window is None:
        return
    try:
        window.fullscreen = on      # tcod.sdl.video.Window (SDL3 takes a bool)
    except Exception:
        try:
            window.fullscreen = tcod.context.SDL_WINDOW_FULLSCREEN_DESKTOP if on else 0
        except Exception:
            pass
