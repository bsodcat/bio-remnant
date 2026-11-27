"""BIO-REMNANT - run with `python main.py`.

The main loop is real-time (about 60 frames a second) even though the game itself is turn
based: lights flicker, the tracker sweeps, terminals type out, and "live" screens (hacking,
terminals, puzzles) let ship time run while you work.

tcod features used here:
    tcod.context.new / Context.present   - window + scaling (keep_aspect, integer_scaling)
    Context.convert_event                 - mouse pixels -> console tiles
    tcod.event.wait(timeout)              - event pump that still lets us animate
    tcod.render.SDLConsoleRender + Context.sdl_renderer - manual rendering on frames that draw
                                            sprites over the console (the title ship flying off)
    tcod.console.Console(order="F")       - [x, y] indexed console, matching our numpy maps
    Console.blit                          - screen shake
"""
from __future__ import annotations

import copy
import sys
import time
import traceback

import tcod
import tcod.event

from game import config, display
from game.display import SCREEN_H, SCREEN_W
from game.ui.base import App
from game.ui.title import TitleScreen

FRAME = 1 / 60


class SpritePresenter:
    """Presents a frame by hand when something must be drawn over the console between rendering
    and flipping: console -> texture (tcod.render), letterboxed with SDL logical presentation,
    sprites on top (console pixel coordinates), then present. Ordinary frames use
    context.present; mouse events are converted with whichever was used last."""

    def __init__(self, context):
        self.context = context
        self.renderer = context.sdl_renderer      # None if the context isn't SDL-rendered
        self.tileset = None
        self.console_render = None
        self.active = False                       # was the last frame drawn by hand?

    def present(self, console, tileset, sprites, integer_scaling: bool) -> bool:
        import tcod.render
        import tcod.sdl.render as R
        r = self.renderer
        if r is None:
            return False
        if self.tileset is not tileset:
            atlas = tcod.render.SDLTilesetAtlas(r, tileset)          # tcod: glyph atlas texture
            self.console_render = tcod.render.SDLConsoleRender(atlas)
            self.tileset = tileset
        tex = self.console_render.render(console)                    # tcod: console -> texture
        size = (console.width * tileset.tile_width, console.height * tileset.tile_height)
        mode = R.LogicalPresentation.INTEGER_SCALE if integer_scaling else R.LogicalPresentation.LETTERBOX
        r.set_logical_presentation(size, mode)
        r.draw_color = (0, 0, 0, 255)
        r.clear()
        r.copy(tex)
        r.draw_blend_mode = R.BlendMode.BLEND
        for sprite in sprites:
            sprite.draw(r, tex, console)
        r.present()
        self.active = True
        return True

    def finish(self) -> None:
        """Hand the renderer back to context.present."""
        if self.active and self.renderer is not None:
            import tcod.sdl.render as R
            self.renderer.set_logical_presentation((0, 0), R.LogicalPresentation.DISABLED)
            self.active = False

    def convert_event(self, event):
        if not self.active:
            return self.context.convert_event(event)              # tcod: pixel -> tile coordinates
        pos = getattr(event, "position", None)
        if pos is None:                       # motion, button down/up and wheel all carry one
            return event
        lx, ly = self.renderer.coordinates_from_window((pos[0], pos[1]))   # window -> console pixels
        out = copy.copy(event)
        out.position = tcod.event.Point(lx / self.tileset.tile_width, ly / self.tileset.tile_height)
        return out


def main() -> None:
    settings = config.Settings.load()
    fonts = display.load_fonts(settings)
    tileset = fonts.tileset
    console = tcod.console.Console(SCREEN_W, SCREEN_H, order="F")
    shaken = tcod.console.Console(SCREEN_W, SCREEN_H, order="F")
    with display.new_context(settings, tileset) as context:
        app = App(context, settings, console)
        app.fonts = fonts
        app.push(TitleScreen(app))
        presenter = SpritePresenter(context)
        last = time.perf_counter()
        while app.running and app.stack:
            now = time.perf_counter()
            dt = min(0.1, now - last)
            last = now
            app.update(dt)
            if not app.stack:
                break

            console.clear()
            app.sprites.clear()
            app.draw(console)
            out = console
            eng = app.engine
            if eng is not None and settings.screen_shake and getattr(eng, "shake", 0) > 0:
                eng.shake = max(0.0, eng.shake - dt)
                import random
                k = 1 if eng.shake < 0.25 else 2
                shaken.clear()
                console.blit(shaken, dest_x=random.randint(-k, k), dest_y=random.randint(-1, 1))
                out = shaken
            if not (app.sprites and out is console and
                    presenter.present(console, app.fonts.tileset, app.sprites, settings.pixel_perfect)):
                presenter.finish()
                context.present(out, keep_aspect=True, integer_scaling=settings.pixel_perfect)

            for event in tcod.event.wait(timeout=FRAME):
                event = presenter.convert_event(event)
                if isinstance(event, tcod.event.Quit):
                    app.running = False
                    break
                if isinstance(event, tcod.event.KeyDown) and (
                        event.sym == tcod.event.KeySym.F11 or
                        (event.sym == tcod.event.KeySym.RETURN and event.mod & tcod.event.Modifier.ALT)):
                    settings.fullscreen = not settings.fullscreen
                    display.set_fullscreen(context, settings.fullscreen)
                    settings.save()
                    continue
                if isinstance(event, tcod.event.MouseMotion):
                    pos = getattr(event, "integer_position", None)
                    if pos is not None:
                        app.mouse = (int(pos[0]), int(pos[1]))
                if app.top is not None:
                    app.top.on_event(event)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log = config.data_dir() / "crash.log"
        log.write_text(traceback.format_exc(), encoding="utf-8")
        traceback.print_exc()
        sys.exit(1)
