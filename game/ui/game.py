"""The play screen: keyboard + mouse control of the player, auto-walk, the context menu,
throwing/aiming, and turning engine requests into the right screens.

Controls (also in the in-game help):
    move        arrows / WASD / numpad (diagonals: numpad or Home End PgUp PgDn)
    run         hold Shift while moving          wait/listen   Space . numpad-5
    crouch      C        flashlight  F        tracker  T        interact  E
    close door  X        hold breath H        quick items 1-6
    inventory I   datapad L   map M   objectives O   menu Esc   help F1
Mouse:
    left click  walk there (or use the thing you clicked if you're next to it)
    right click context menu (throw here, sneak here, examine...)
    hover       describes what's there; the planned path is highlighted
    wheel       zoom the map (1x-4x) over the map; scroll the log / lists over them
    + - 0       zoom in / out / reset (the [ RESET ] button bottom-right of the map too)
"""
from __future__ import annotations

import math

import numpy as np
import tcod
import tcod.event
import tcod.los
import tcod.path
from tcod.event import KeySym

from .. import hints
from .. import colors as C
from .. import render as R
from .. import tiles as T
from .. import zoom
from ..entities import AWAY
from ..items import ITEMS, QUICK_SLOTS
from .base import (CANCEL_KEYS, CONFIRM_KEYS, DIGIT_KEYS, MOVE_KEYS, WAIT_KEYS, MenuList, Row, State, box,
                   mouse_fpos, mouse_pos, shift, wheel_lines)

STEP_DELAY = 0.07           # seconds between auto-walk steps
VENT_STEP_DELAY = 0.11
SKIP_SECONDS = 10           # one press of Z (or the pad's skip button)


class GameScreen(State):
    def __init__(self, app):
        super().__init__(app)
        self.log_scroll = 0
        self.hover: tuple[int, int] | None = None
        self.preview: list = []
        self.walk: list = []
        self.walk_then: tuple[int, int] | None = None   # interact with this when we arrive
        self.walk_timer = 0.0
        self.walk_alerts = 0
        self.walk_seen = False
        self.skip_left = 0
        self.regions: dict = {}
        self.hot_slot: int | None = None
        self.zoom_reset: tuple | None = None            # the [ RESET ] button, while zoomed in
        R.ZOOM = zoom.step(getattr(getattr(app, "settings", None), "zoom", 1), 0)

    # ------------------------------------------------------------------ input
    def on_event(self, event) -> None:
        e = self.engine
        if e.dead or e.ending:
            return
        if isinstance(event, tcod.event.KeyDown):
            if self.walk or self.skip_left:
                self.stop_walk()
                self.skip_left = 0
                return
            self.key(event)
        elif isinstance(event, tcod.event.MouseMotion):
            self.mouse_move(mouse_pos(event), mouse_fpos(event))
        elif isinstance(event, tcod.event.MouseButtonDown):
            pos = mouse_pos(event)
            if pos is None:
                return
            if self.walk:
                self.stop_walk()
            self.skip_left = 0
            self.click(pos, event.button, mouse_fpos(event))
        elif isinstance(event, tcod.event.MouseWheel):
            pos = mouse_pos(event) or self.app.mouse
            if pos and R.over_log(*pos):
                self.log_scroll = max(0, self.log_scroll - wheel_lines(event) * 2)
            elif pos and R.screen_to_map(e, *pos) is not None and wheel_lines(event):
                self.set_zoom(zoom.step(R.ZOOM, 1 if wheel_lines(event) < 0 else -1))   # wheel up = in

    def key(self, event) -> None:
        e, sym = self.engine, event.sym
        from . import menus
        if sym in MOVE_KEYS:
            dx, dy = MOVE_KEYS[sym]
            e.move(dx, dy, run=shift(event))
            self.log_scroll = 0
        elif sym in WAIT_KEYS:
            e.wait()
        elif sym == KeySym.Z:
            self.start_skip()
        elif sym == KeySym.C:
            e.toggle_stance()
        elif sym == KeySym.F:
            e.toggle_flashlight()
        elif sym == KeySym.T:
            e.toggle_tracker()
        elif sym in (KeySym.E, KeySym.RETURN, KeySym.KP_ENTER):
            e.interact()
        elif sym == KeySym.X:
            e.close_door()
        elif sym == KeySym.H:
            e.hold_breath()
        elif sym == KeySym.I:
            self.app.push(menus.InventoryScreen(self.app))
        elif sym == KeySym.L:
            self.app.push(menus.DatapadScreen(self.app))
        elif sym == KeySym.M:
            self.app.push(menus.MapScreen(self.app))
        elif sym == KeySym.O:
            self.app.push(menus.ObjectivesScreen(self.app))
        elif sym in CANCEL_KEYS:
            self.app.push(menus.PauseMenu(self.app))
        elif sym in (KeySym.F1, KeySym.SLASH, KeySym.QUESTION):
            from .title import HelpScreen
            self.app.push(HelpScreen(self.app, overlay=True))
        elif sym in DIGIT_KEYS and DIGIT_KEYS[sym] in "123456":
            self.quick(int(DIGIT_KEYS[sym]))
        elif sym in DIGIT_KEYS and DIGIT_KEYS[sym] == "0":
            self.set_zoom(1)
        elif sym in (KeySym.EQUALS, KeySym.PLUS, KeySym.KP_PLUS):
            self.set_zoom(zoom.step(R.ZOOM, 1))
        elif sym in (KeySym.MINUS, KeySym.KP_MINUS):
            self.set_zoom(zoom.step(R.ZOOM, -1))

    def start_skip(self) -> None:
        """Let SKIP_SECONDS pass, a second at a time, stopping if anything happens."""
        if self.threat_visible():
            self.engine.say("Not with that thing in sight.", C.WARN)
            return
        self.skip_left = SKIP_SECONDS
        self.walk_timer = 0.0
        self.skip_alerts, self.skip_hp = self.engine.alerts, self.engine.player.hp

    def skip_step(self) -> None:
        e = self.engine
        e.wait()
        self.skip_left -= 1
        if e.alerts != self.skip_alerts or e.player.hp < self.skip_hp or self.threat_visible() or e.requests:
            self.skip_left = 0
            e.say("You stop waiting - something's happening.", C.WARN)

    def quick(self, slot: int) -> None:
        kind = QUICK_SLOTS.get(slot)
        e = self.engine
        if kind is None or not e.player.has(kind):
            e.say(f"Slot {slot}: you don't have a {ITEMS[kind].name}." if kind else "Empty slot.", C.MSG_SYSTEM)
            return
        e.use_item(kind)

    def mouse_move(self, pos, fpos=None) -> None:
        if pos is None:
            return
        self.app.mouse = pos
        self.mouse_f = fpos
        cell = R.screen_to_map(self.engine, *(fpos or pos))
        if cell != self.hover:
            self.hover = cell
            self.preview = self.plan(cell) if cell else []
        self.hot_slot = None
        for name, (x, y, w, h) in self.regions.items():
            if x <= pos[0] < x + w and y <= pos[1] < y + h:
                self.hot_slot = int(name[4:])

    def click(self, pos, button, fpos=None) -> None:
        e = self.engine
        r = self.zoom_reset
        if r and r[0] <= pos[0] < r[0] + r[2] and pos[1] == r[1]:
            if button == tcod.event.MouseButton.LEFT:
                self.set_zoom(1)
            return
        for name, (x, y, w, h) in self.regions.items():
            if x <= pos[0] < x + w and y <= pos[1] < y + h and button == tcod.event.MouseButton.LEFT:
                self.quick(int(name[4:]))
                return
        cell = R.screen_to_map(e, *(fpos or pos))
        if cell is None:
            return
        if button == tcod.event.MouseButton.RIGHT:
            self.app.push(ContextMenu(self.app, cell, pos))
            return
        if button != tcod.event.MouseButton.LEFT:
            return
        p = e.player
        if max(abs(cell[0] - p.x), abs(cell[1] - p.y)) <= 1 and cell in e.interact_targets():
            e.interact(cell)
            return
        if cell == (p.x, p.y):
            e.wait()
            return
        self.start_walk(cell)

    # ------------------------------------------------------------------ auto-walk
    def plan(self, goal) -> list:
        """The route a left-click would take (also drawn as a preview)."""
        e = self.engine
        p, d = e.player, e.deck
        if goal is None or not d.in_bounds(*goal):
            return []
        if p.in_vent:
            if not d.duct[goal]:
                return []
            cost = d.duct.astype(np.int32)
            return [tuple(c) for c in tcod.path.path2d(cost, start_points=[(p.x, p.y)], end_points=[goal],
                                                        cardinal=2, diagonal=None).tolist()[1:]]
        if not (d.explored[goal] or e.visible[goal]):
            return []
        if p.hidden_in:
            return []
        return d.floor_path((p.x, p.y), goal, crouched=p.crouched)

    def start_walk(self, goal) -> None:
        e = self.engine
        path = self.plan(goal)
        if not path:
            e.say("You can't find a way there.", C.MSG_SYSTEM)
            return
        d = e.deck
        last = path[-1]
        self.walk_then = None
        if not d.walkable(*last, e.player.crouched) and not (d.door_at(*last)):
            self.walk_then = last
            path = path[:-1]
        elif last in d.terminals or last in d.features:
            self.walk_then = last
            path = path[:-1]
        self.walk = path
        self.walk_alerts = e.alerts
        self.walk_seen = self.threat_visible()
        self.walk_timer = 0.0
        if not path and self.walk_then:
            e.interact(self.walk_then)
            self.walk_then = None

    def stop_walk(self, why: str = "") -> None:
        self.walk, self.walk_then = [], None
        if why:
            self.engine.say(why, C.WARN)

    def threat_visible(self) -> bool:
        e = self.engine
        a = e.alien
        if a.deck == e.deck_letter and a.state != AWAY and e.visible[a.x, a.y] and (a.layer == 0 or e.player.in_vent):
            return True
        return any(dr.alive and dr.state == "hostile" and e.visible[dr.x, dr.y] for dr in e.deck.actors)

    def walk_step(self) -> None:
        e = self.engine
        p = e.player
        if not self.walk:
            if self.walk_then:
                target = self.walk_then
                self.walk_then = None
                if max(abs(target[0] - p.x), abs(target[1] - p.y)) <= 1:
                    e.interact(target)
            return
        nx, ny = self.walk[0]
        if max(abs(nx - p.x), abs(ny - p.y)) != 1:
            self.walk = self.plan(self.walk[-1]) if self.walk else []
            if not self.walk:
                return
            nx, ny = self.walk[0]
        before = (p.x, p.y)
        ok = e.move(nx - p.x, ny - p.y)
        if (p.x, p.y) == (nx, ny):
            self.walk.pop(0)
        elif not ok:
            self.stop_walk()
            return
        if self.app.settings.autowalk_stop:
            if e.alerts != self.walk_alerts:
                self.stop_walk("You freeze.")
            elif self.threat_visible() and not self.walk_seen:
                self.stop_walk("You stop dead - something's there.")
        if e.requests:
            self.stop_walk()
        if before == (p.x, p.y) and not ok:
            self.stop_walk()

    # ------------------------------------------------------------------ frame
    def update(self, dt: float) -> None:
        e = self.engine
        e.real_time = self.app.t
        self.handle_requests()
        if self.skip_left:
            if e.dead or e.ending or self.app.top is not self:
                self.skip_left = 0
            else:
                self.walk_timer += dt
                if self.walk_timer >= STEP_DELAY:
                    self.walk_timer = 0.0
                    self.skip_step()
        if self.walk or self.walk_then:
            self.walk_timer += dt
            delay = VENT_STEP_DELAY if e.player.in_vent else STEP_DELAY
            if self.walk_timer >= delay:
                self.walk_timer = 0.0
                self.walk_step()
                self.preview = self.plan(self.hover) if self.hover else []

    def handle_requests(self) -> None:
        from . import hacking, menus, puzzles, terminal
        e, app = self.engine, self.app
        while e.requests and app.top is self:
            req = e.requests.pop(0)
            kind = req[0]
            if kind == "death":
                app.push(menus.DeathScreen(app))
            elif kind == "ending":
                app.push(menus.VictoryScreen(app, req[1]))
            elif kind == "hack":
                app.push(hacking.LatticeHack(app, req[1]))
            elif kind == "keypad":
                app.push(puzzles.KeypadScreen(app, req[1]))
            elif kind == "terminal":
                app.push(terminal.TerminalScreen(app, req[1]))
            elif kind == "lift":
                app.push(menus.LiftMenu(app, req[1]))
            elif kind == "save":
                app.push(menus.SaveDialog(app))
            elif kind == "rewire":
                app.push(puzzles.RewirePanel(app))
            elif kind == "conduit":
                app.push(puzzles.ConduitPuzzle(app))
            elif kind == "crank":
                app.push(menus.CrankScreen(app, req[1]))
            elif kind == "target":
                app.push(TargetingScreen(app, req[1]))
            elif kind == "launch":
                if e.flags["armed_at"] is None:
                    app.push(menus.ConfirmDialog(app, "LAUNCH WITHOUT DESTROYING THE SHIP?",
                                                 "The reactor isn't armed. The Remnant - and the "
                                                 "company's prize - will still be aboard when the "
                                                 "recovery team arrives.\n\nLaunch anyway?",
                                                 e.launch))
                else:
                    e.launch()

    def set_zoom(self, z: int) -> None:
        """Zoom the map (1x-4x) and remember it. The cell under the mouse is re-read, since the
        same screen spot now shows another map cell."""
        s = self.app.settings
        z = zoom.step(z, 0)
        if z == R.ZOOM:
            return
        R.ZOOM = s.zoom = z
        s.save()
        self.hover, self.preview = None, []
        if self.app.mouse:
            self.mouse_move(self.app.mouse, getattr(self, "mouse_f", None))

    def draw_zoom(self, console) -> None:
        """Bottom-right of the map: the zoom level, and a reset button while zoomed in."""
        z = R.ZOOM
        y = R.VIEW_Y + R.VIEW_H - 1
        label = f" ZOOM {z}x "
        hint = hints.pick(" wheel/+- · 0 resets ", "")
        reset = "[ RESET ]" if z > 1 else ""
        x = R.VIEW_X + R.VIEW_W - len(label) - len(reset) - (len(hint) if z == 1 else 0) - 1
        console.print(x, y, label, fg=C.UI_TEXT if z > 1 else C.UI_DIM, bg=(8, 14, 16))
        if z == 1:
            console.print(x + len(label), y, hint, fg=C.UI_DIM, bg=(8, 14, 16))
            self.zoom_reset = None
            return
        rx = x + len(label)
        mx, my = self.app.mouse or (-1, -1)
        hot = my == y and rx <= mx < rx + len(reset)
        console.print(rx, y, reset, fg=C.UI_SELECT_FG if hot else C.UI_TEXT,
                      bg=C.UI_SELECT_BG if hot else (20, 40, 36))
        self.zoom_reset = (rx, y, len(reset), 1)

    def on_draw(self, console) -> None:
        e, t = self.engine, self.app.t
        console.clear()
        tileset = self.app.fonts.tileset if self.app.fonts else None
        R.draw_map(console, e, t, self.app.settings, self.hover, self.walk or self.preview, tileset)
        self.draw_zoom(console)
        flash = self.app.settings.alarm_flash
        R.draw_topbar(console, e, t, flash)
        self.log_scroll = R.draw_log(console, e, self.log_scroll)
        self.regions = R.draw_hud(console, e, t, self.hot_slot, flash)
        if self.hover and self.app.settings.tooltips and not self.walk:
            lines = e.describe(*self.hover)
            if lines and lines != ["unexplored"]:
                s = R.map_to_screen(e, *self.hover)
                if s:
                    R.draw_tooltip(console, lines, *s)
        if e.player.hidden_in and e.player.holding_breath:
            console.print(R.VIEW_W // 2 - 9, R.VIEW_Y + 1, " HOLDING BREATH ", fg=C.BLACK, bg=C.BREATH)


class ContextMenu(State):
    """Right-click menu for a map cell."""
    opaque = False

    def __init__(self, app, cell, pos):
        super().__init__(app)
        self.cell, self.pos = cell, pos
        e = self.engine
        p = e.player
        rows = []
        adjacent = max(abs(cell[0] - p.x), abs(cell[1] - p.y)) <= 1
        if adjacent and cell in e.interact_targets():
            rows.append(Row("Use / interact", "use"))
        if cell != (p.x, p.y):
            rows.append(Row("Walk here", "walk"))
            rows.append(Row("Sneak here (crouched)", "sneak"))
        for kind, label in (("noisemaker", "Throw noisemaker here"), ("flare", "Throw flare here"),
                            ("emp", "Throw EMP charge here")):
            if p.has(kind) and cell != (p.x, p.y):
                rows.append(Row(label + f"  (x{p.inventory[kind]})", ("throw", kind)))
        if p.has("flamer") and cell != (p.x, p.y):
            rows.append(Row(f"Flamethrower burst this way ({p.fuel}%)", ("flame",)))
        rows.append(Row("Examine", "look"))
        rows.append(Row("Cancel", "cancel"))
        self.menu = MenuList(rows)
        self.w = max(len(r.label) for r in rows) + 6
        self.h = len(rows) + 2

    def on_event(self, event) -> None:
        if isinstance(event, tcod.event.KeyDown) and event.sym in CANCEL_KEYS:
            self.close()
            return
        if isinstance(event, tcod.event.MouseButtonDown) and event.button == tcod.event.MouseButton.RIGHT:
            self.close()
            return
        if isinstance(event, tcod.event.MouseButtonDown):
            pos = mouse_pos(event)
            x, y, w, h = self.menu.rect
            if pos and not (x - 2 <= pos[0] < x + w + 2 and y - 1 <= pos[1] < y + h + 1):
                self.close()
                return
        key = self.menu.handle(event)
        if key is not None:
            self.choose(key)

    def choose(self, key) -> None:
        e = self.engine
        game = self.app.stack[-2]
        self.close()
        if key == "use":
            e.interact(self.cell)
        elif key == "walk":
            game.start_walk(self.cell)
        elif key == "sneak":
            if not e.player.crouched:
                e.toggle_stance()
            game.start_walk(self.cell)
        elif isinstance(key, tuple) and key[0] == "throw":
            e.throw(key[1], *self.cell)
        elif isinstance(key, tuple) and key[0] == "flame":
            e.flame(*self.cell)
        elif key == "look":
            lines = e.describe(*self.cell)
            e.say("You see: " + ", ".join(lines) + ".", C.MSG_SYSTEM)
            if e.visible[self.cell] or e.deck.explored[self.cell]:
                desc = e.flavour(*self.cell)
                if desc:
                    e.say(desc, C.MSG_SYSTEM)

    def on_draw(self, console) -> None:
        x = min(self.pos[0] + 1, R.SCREEN_W - self.w - 1)
        y = min(self.pos[1], R.SCREEN_H - self.h - 1)
        box(console, x, y, self.w, self.h, deco="┌─┐│ │└─┘", fg=C.UI_FRAME_HI)
        self.menu.draw(console, x + 1, y + 1, self.w - 2, self.h - 2)


class TargetingScreen(State):
    """Aim a throw (noisemaker, flare, EMP) or a flamethrower burst with mouse or keys."""
    opaque = False

    def __init__(self, app, kind: str):
        super().__init__(app)
        self.kind = kind
        p = self.engine.player
        self.cursor = (p.x + p.facing[0] * 4, p.y + p.facing[1] * 4)
        self.range = 6 if kind == "flamer" else 9

    def clamp(self) -> None:
        p = self.engine.player
        x, y = self.cursor
        x = max(p.x - self.range, min(p.x + self.range, x))
        y = max(p.y - self.range, min(p.y + self.range, y))
        self.cursor = (x, y)

    def fire(self) -> None:
        e = self.engine
        self.close()
        if self.kind == "flamer":
            e.flame(*self.cursor)
        else:
            e.throw(self.kind, *self.cursor)

    def on_event(self, event) -> None:
        if isinstance(event, tcod.event.KeyDown):
            if event.sym in CANCEL_KEYS:
                self.close()
            elif event.sym in MOVE_KEYS:
                dx, dy = MOVE_KEYS[event.sym]
                self.cursor = (self.cursor[0] + dx, self.cursor[1] + dy)
                self.clamp()
            elif event.sym in CONFIRM_KEYS or event.sym == KeySym.T:
                self.fire()
        elif isinstance(event, tcod.event.MouseMotion):
            pos = mouse_fpos(event) or mouse_pos(event)
            cell = R.screen_to_map(self.engine, *pos) if pos else None
            if cell:
                self.cursor = cell
                self.clamp()
        elif isinstance(event, tcod.event.MouseButtonDown):
            if event.button == tcod.event.MouseButton.LEFT:
                self.fire()
            else:
                self.close()

    def on_draw(self, console) -> None:
        e, t = self.engine, self.app.t
        p = e.player
        if self.kind == "flamer":
            dx, dy = self.cursor[0] - p.x, self.cursor[1] - p.y
            n = math.hypot(dx, dy) or 1
            for x in range(p.x - 6, p.x + 7):
                for y in range(p.y - 6, p.y + 7):
                    vx, vy = x - p.x, y - p.y
                    dist = math.hypot(vx, vy)
                    if 0 < dist <= 5.5 and (vx * dx + vy * dy) / (dist * n) > 0.8:
                        R.shade_cell(console, e, x, y, (120, 50, 10))
        else:
            land = e.throw_path(*self.cursor)
            for x, y in tcod.los.bresenham((p.x, p.y), land).tolist()[1:]:
                R.shade_cell(console, e, x, y, (40, 70, 60))
            R.shade_cell(console, e, *land, (80, 60, 10))
            R.mark_cell(console, e, *land, "X", fg=C.WARN if int(t * 4) % 2 else C.WHITE, bg=(80, 60, 10))
        name = ITEMS[self.kind].name
        verb = "fire" if self.kind == "flamer" else "throw"
        how = hints.pick(f"mouse or keys, click/Enter to {verb}, Esc cancels", f"D-pad aims, A to {verb}, B cancels")
        msg = f" AIM {name.upper()} - {how} "
        console.print((R.VIEW_W - len(msg)) // 2, R.VIEW_Y, msg, fg=C.BLACK, bg=C.WARN)
