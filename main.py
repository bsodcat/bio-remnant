"""BIO-REMNANT - run with `python main.py`.

The main loop is real-time (about 60 frames a second) even though the game itself is turn
based: lights flicker, the tracker sweeps, terminals type out, and "live" screens (hacking,
terminals, puzzles) let ship time run while you work.

tcod features used here:
    tcod.context.new / Context.present   - window + scaling (keep_aspect, integer_scaling)
    Context.convert_event                 - mouse pixels -> console tiles
    tcod.event.wait(timeout)              - event pump that still lets us animate
    tcod.render.SDLConsoleRender + Context.sdl_renderer - hand-built frames (game/present.py):
                                            sprites over the console, and the CRT shader
    tcod.console.Console(order="F")       - [x, y] indexed console, matching our numpy maps
    Console.blit                          - screen shake
"""
from __future__ import annotations

import sys
import time

import tcod
import tcod.event

from game import config, crash, display, hints, render
from game.display import SCREEN_H, SCREEN_W
from game.gamepad import Gamepad
from game.present import Presenter
from game.ui.base import App
from game.ui.title import TitleScreen

FRAME = 1 / 60
SpritePresenter = Presenter          # old name


def main() -> None:
    settings = config.Settings.load()
    config.make_user_folders()          # saves/ textures/ fonts/ next to the game
    from game import textures
    textures.seed_samples()             # the bundled sample pack, for an exe's first run
    fonts = display.load_fonts(settings)
    tileset = fonts.tileset
    console = tcod.console.Console(SCREEN_W, SCREEN_H, order="F")
    shaken = tcod.console.Console(SCREEN_W, SCREEN_H, order="F")
    with display.new_context(settings, tileset) as context:
        app = App(context, settings, console)
        crash.app = app                     # so a crash report can say where you were
        app.fonts = fonts
        from game.audio import Audio
        app.audio = Audio(settings)
        app.push(TitleScreen(app))
        presenter = Presenter(context)
        pad = app.pad = hints.PAD = Gamepad(settings)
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
            render.begin_frame()                        # the textured map layer, if drawn this frame
            app.draw(console)
            render.finish_frame(console)                # untouched map area -> see-through
            out = console
            eng = app.engine
            render.SHAKE = (0, 0)
            if eng is not None and settings.screen_shake and getattr(eng, "shake", 0) > 0:
                eng.shake = max(0.0, eng.shake - dt)
                import random
                k = 1 if eng.shake < 0.25 else 2
                dx, dy = random.randint(-k, k), random.randint(-1, 1)
                shaken.clear()
                # copied by hand, not blit(): blit would blend away the see-through map area
                sx0, sx1 = max(0, -dx), SCREEN_W - max(0, dx)
                sy0, sy1 = max(0, -dy), SCREEN_H - max(0, dy)
                shaken.rgba[sx0 + dx:sx1 + dx, sy0 + dy:sy1 + dy] = console.rgba[sx0:sx1, sy0:sy1]
                render.SHAKE = (dx, dy)
                out = shaken
            if not presenter.present(out, app.fonts.tileset, app.sprites, settings.pixel_perfect, settings.crt,
                                     settings.smooth_scaling, render.frame_layer()):
                presenter.finish()
                context.present(out, keep_aspect=True, integer_scaling=settings.pixel_perfect)

            events = list(tcod.event.wait(timeout=FRAME))
            events += pad.update(dt, app.top)           # held directions repeat
            for raw in events:
                if not app.running:
                    break
                for event in pad.translate(raw, app.top):
                    dispatch(app, context, settings, presenter, event)


def dispatch(app, context, settings, presenter, event) -> None:
    event = presenter.convert_event(event)
    if isinstance(event, tcod.event.Quit):
        app.running = False
        return
    if isinstance(event, tcod.event.KeyDown) and (
            event.sym == tcod.event.KeySym.F11 or
            (event.sym == tcod.event.KeySym.RETURN and event.mod & tcod.event.Modifier.ALT)):
        settings.fullscreen = not settings.fullscreen
        display.set_fullscreen(context, settings.fullscreen)
        settings.save()
        return
    if isinstance(event, tcod.event.MouseMotion):
        pos = getattr(event, "integer_position", None)
        if pos is not None:
            app.mouse = (int(pos[0]), int(pos[1]))
    if app.top is not None:
        depth = len(app.stack)
        app.top.on_event(event)
        if (isinstance(event, tcod.event.KeyDown) and event.sym == tcod.event.KeySym.ESCAPE
                and len(app.stack) < depth):
            app.audio.play("ui_back")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        crash.handle()          # crash.log (with version, time, OS, where you were) + a message box
        sys.exit(1)
