"""Menus and dialogs that sit on top of the game: pause, inventory, datapad, deck map,
objectives, lifts, saving, cranking an interlock, confirmations, death and victory."""
from __future__ import annotations

import math
import random

import numpy as np
import tcod
import tcod.event
import tcod.noise
from tcod.event import KeySym

from .. import hints
from .scroll import window
from .maplabels import place_labels
from .. import colors as C
from .. import lore
from .. import render as R
from .. import save
from .. import tiles as T
from ..items import ITEMS
from .base import (CANCEL_KEYS, CONFIRM_KEYS, LEFT_KEYS, RIGHT_KEYS, Button, MenuList, Row, State,
                   TextView, bar, box, centered, mouse_pos, shade, wrap)


class Dialog(State):
    """A centered panel over a darkened game."""
    opaque = False
    W, H, TITLE = 60, 20, ""

    @property
    def rect(self) -> tuple[int, int, int, int]:
        return (R.SCREEN_W - self.W) // 2, (R.SCREEN_H - self.H) // 2, self.W, self.H

    def frame(self, console, title: str | None = None, fg=C.UI_FRAME_HI) -> tuple[int, int, int, int]:
        shade(console)
        x, y, w, h = self.rect
        box(console, x, y, w, h, title if title is not None else self.TITLE, fg=fg)
        return x, y, w, h

    def outside(self, event) -> bool:
        """A left click outside the panel."""
        if isinstance(event, tcod.event.MouseButtonDown):
            pos = mouse_pos(event)
            x, y, w, h = self.rect
            return pos is not None and not (x <= pos[0] < x + w and y <= pos[1] < y + h)
        return False


# ---------------------------------------------------------------------- pause

class PauseMenu(Dialog):
    W, H, TITLE = 36, 14, "PAUSED"

    def __init__(self, app):
        super().__init__(app)
        self.menu = MenuList([Row("Resume", "resume"), Row("Objectives", "obj"), Row("Datapad", "pad"),
                              Row("Deck map", "map"), Row("Inventory", "inv"), Row("How to play", "help"),
                              Row("Options", "opt"), Row("Quit to title", "quit")])

    def on_event(self, event) -> None:
        if isinstance(event, tcod.event.KeyDown) and event.sym in CANCEL_KEYS:
            self.close()
            return
        key = self.menu.handle(event)
        if key == "resume":
            self.close()
        elif key == "obj":
            self.app.replace(ObjectivesScreen(self.app))
        elif key == "pad":
            self.app.replace(DatapadScreen(self.app))
        elif key == "map":
            self.app.replace(MapScreen(self.app))
        elif key == "inv":
            self.app.replace(InventoryScreen(self.app))
        elif key == "help":
            from .title import HelpScreen
            self.app.push(HelpScreen(self.app, overlay=True))
        elif key == "opt":
            from .title import OptionsScreen
            self.app.push(OptionsScreen(self.app, overlay=True))
        elif key == "quit":
            self.app.push(ConfirmDialog(self.app, "QUIT TO TITLE?",
                                        "Progress since your last comm-station save will be lost.",
                                        self.quit))

    def quit(self) -> None:
        from .title import TitleScreen
        self.app.engine = None
        self.app.reset(TitleScreen(self.app))

    def on_draw(self, console) -> None:
        x, y, w, h = self.frame(console)
        self.menu.draw(console, x + 3, y + 2, w - 6, h - 4)
        console.print(x + 3, y + h - 2, "Saving: use a ☼ comm station", fg=C.UI_DIM)


class ConfirmDialog(Dialog):
    W, H = 58, 14

    def __init__(self, app, title: str, text: str, on_yes, on_no=None):
        super().__init__(app)
        self.title, self.text, self.on_yes, self.on_no = title, text, on_yes, on_no
        self.buttons = [Button("Yes", True), Button("No", False)]
        self.sel = 1
        self.H = 8 + len(wrap(text, self.W - 6))

    def decide(self, yes: bool) -> None:
        self.close()
        if yes:
            self.on_yes()
        elif self.on_no:
            self.on_no()

    def on_event(self, event) -> None:
        if isinstance(event, tcod.event.KeyDown):
            if event.sym in CANCEL_KEYS or event.sym == KeySym.N:
                self.decide(False)
            elif event.sym == KeySym.Y:
                self.decide(True)
            elif event.sym in LEFT_KEYS | RIGHT_KEYS | {KeySym.TAB}:
                self.sel = 1 - self.sel
            elif event.sym in (KeySym.RETURN, KeySym.KP_ENTER, KeySym.SPACE):
                self.decide(self.buttons[self.sel].key)
        elif isinstance(event, tcod.event.MouseMotion):
            pos = mouse_pos(event)
            for i, b in enumerate(self.buttons):
                if pos and b.hit(*pos):
                    self.sel = i
        elif isinstance(event, tcod.event.MouseButtonDown):
            pos = mouse_pos(event)
            for b in self.buttons:
                if pos and b.hit(*pos):
                    self.decide(b.key)

    def on_draw(self, console) -> None:
        x, y, w, h = self.frame(console, self.title)
        for i, line in enumerate(wrap(self.text, w - 6)):
            console.print(x + 3, y + 2 + i, line, fg=C.UI_TEXT)
        self.buttons[0].draw(console, x + w // 2 - 12, y + h - 3, hot=self.sel == 0)
        self.buttons[1].draw(console, x + w // 2 + 4, y + h - 3, hot=self.sel == 1)


class MessageBox(Dialog):
    W = 60

    def __init__(self, app, title: str, text: str, fg=C.UI_TEXT):
        super().__init__(app)
        self.title, self.text, self.fg = title, text, fg
        self.H = 6 + len(wrap(text, self.W - 6))

    def on_event(self, event) -> None:
        if isinstance(event, (tcod.event.KeyDown, tcod.event.MouseButtonDown)):
            self.close()

    def on_draw(self, console) -> None:
        x, y, w, h = self.frame(console, self.title)
        for i, line in enumerate(wrap(hints.fill(self.text), w - 6)):
            console.print(x + 3, y + 2 + i, line, fg=self.fg)
        console.print(x + w - 22, y + h - 2, hints.pick("any key to continue", "A to continue"), fg=C.UI_DIM)


class SaveDialog(ConfirmDialog):
    def __init__(self, app):
        super().__init__(app, "EMERGENCY COMM STATION",
                         "The station can record your position and vitals to the ship's black box. "
                         "If you die, you'll wake up here.\n\nRecord progress? (takes a few seconds)",
                         self.do_save)

    def do_save(self) -> None:
        e = self.engine
        e.pass_time(30)
        if e.dead:
            return
        if save.save(e):
            e.sfx("save_station")
            e.say("Progress recorded at the comm station.", C.MSG_GOOD)
        else:
            e.say("The comm station sputters - save failed (disk?).", C.BAD)


# ---------------------------------------------------------------------- inventory

class InventoryScreen(Dialog):
    W, H, TITLE = 76, 26, "INVENTORY"

    def __init__(self, app):
        super().__init__(app)
        self.build()

    def build(self) -> None:
        p = self.engine.player
        rows = []
        order = ["splicer", "tracker", "amber_card", "red_card", "fuse", "flamer", "baton", "medkit",
                 "battery", "fuel", "noisemaker", "flare", "emp"]
        for kind in order:
            if p.has(kind):
                d = ITEMS[kind]
                qty = p.inventory[kind]
                right = "key item" if d.key and kind not in ("flamer", "baton") else f"x{qty}"
                if kind == "flamer":
                    right = f"fuel {p.fuel}%"
                rows.append(Row(f"{d.ch} {d.name}", kind, right=right, fg=d.fg))
        if not rows:
            rows.append(Row("(empty pockets)", None, enabled=False))
        old = getattr(self, "menu", None)
        self.menu = MenuList(rows)
        if old:
            self.menu.cursor = min(old.cursor, len(rows) - 1)

    def on_event(self, event) -> None:
        if isinstance(event, tcod.event.KeyDown) and event.sym in CANCEL_KEYS | {KeySym.I}:
            self.close()
            return
        if self.outside(event):
            self.close()
            return
        key = self.menu.handle(event)
        if key:
            d = ITEMS[key]
            if d.use:
                self.close()
                self.engine.use_item(key)
            else:
                self.engine.say(d.desc, C.MSG_ITEM)

    def on_draw(self, console) -> None:
        x, y, w, h = self.frame(console)
        self.menu.draw(console, x + 2, y + 2, 34, h - 4)
        row = self.menu.current
        console.print(x + 39, y + 1, "│", fg=C.UI_FRAME)
        for i in range(h - 2):
            console.print(x + 38, y + 1 + i, "│", fg=C.UI_FRAME)
        if row and row.key:
            d = ITEMS[row.key]
            console.print(x + 40, y + 2, d.name.upper(), fg=d.fg)
            for i, line in enumerate(wrap(hints.fill(d.desc), w - 43)):
                console.print(x + 40, y + 4 + i, line, fg=C.UI_TEXT)
            hint = {"self": "Enter: use", "throw": "Enter: throw (aim)", "aim": "Enter: aim & fire",
                    "melee": "Enter: jolt an adjacent drone"}.get(d.use, "")
            if hints.pad_active():
                hint = hint.replace("Enter:", "A:")
            console.print(x + 40, y + h - 3, hint, fg=C.UI_DIM)
        console.print(x + 2, y + h - 2, hints.pick("Esc/I close   wheel/arrows scroll", "B close   D-pad choose"), fg=C.UI_DIM)


# ---------------------------------------------------------------------- datapad

class DatapadScreen(Dialog):
    W, H, TITLE = 110, 40, "DATAPAD"

    def __init__(self, app):
        super().__init__(app)
        e = self.engine
        rows = [Row("— Door & console codes —", ("codes",), fg=C.WARN)]
        for i, (title, _) in enumerate(e.notes):
            rows.append(Row(title, ("note", i)))
        self.menu = MenuList(rows, wrap_around=False)
        if len(rows) > 1:
            self.menu.cursor = len(rows) - 1
        self.view = TextView()
        self.shown = None
        self.focus_text = False

    def text_for(self, key) -> str:
        e = self.engine
        if key[0] == "codes":
            if not e.known_codes:
                return "No codes recorded yet.\n\nCodes you read in logs and terminals are noted here automatically."
            return "\n".join(f"{label:<22} {code}" for label, code in e.known_codes.items())
        title, body = e.notes[key[1]]
        return f"{title}\n{'─' * min(60, len(title))}\n\n{body}"

    def on_event(self, event) -> None:
        if isinstance(event, tcod.event.KeyDown) and event.sym in CANCEL_KEYS | {KeySym.L}:
            self.close()
            return
        if self.outside(event):
            self.close()
            return
        if isinstance(event, tcod.event.MouseWheel):
            pos = mouse_pos(event)
            vx, vy, vw, vh = self.view.rect
            if pos and vx <= pos[0] <= vx + vw:
                self.view.handle(event)
                return
        if isinstance(event, tcod.event.KeyDown) and event.sym in (KeySym.PAGEUP, KeySym.PAGEDOWN):
            self.view.handle(event)
            return
        self.menu.handle(event)

    def on_draw(self, console) -> None:
        x, y, w, h = self.frame(console)
        self.menu.draw(console, x + 2, y + 2, 42, h - 4)
        for i in range(h - 2):
            console.print(x + 46, y + 1 + i, "│", fg=C.UI_FRAME)
        key = self.menu.current.key if self.menu.current else None
        if key and key != self.shown:
            self.view.set(self.text_for(key), w - 52)
            self.shown = key
        self.view.draw(console, x + 48, y + 2, w - 52, h - 5, fg=C.UI_TEXT)
        console.print(x + 2, y + h - 2, hints.pick("↑↓ choose  PgUp/PgDn or wheel scroll text  Esc close", "D-pad choose  right stick or LB/RB scroll text  B close"), fg=C.UI_DIM)


# ---------------------------------------------------------------------- objectives

class ObjectivesScreen(Dialog):
    W, H, TITLE = 70, 18, "OBJECTIVES"

    def on_event(self, event) -> None:
        if isinstance(event, (tcod.event.KeyDown, tcod.event.MouseButtonDown)):
            self.close()

    def on_draw(self, console) -> None:
        e = self.engine
        x, y, w, h = self.frame(console)
        console.print(x + 3, y + 2, "Destroy the CALDERA VANE. Get off it alive.", fg=C.MSG_STORY)
        for i, (text, done) in enumerate(e.objectives()):
            console.print(x + 3, y + 4 + i, "■" if done else "□", fg=C.GOOD if done else C.UI_DIM)
            console.print(x + 5, y + 4 + i, text, fg=C.UI_DIM if done else C.UI_TEXT)
        console.print(x + 3, y + h - 4, "Next:", fg=C.WARN)
        for i, line in enumerate(window(wrap(hints.fill(e.hint()), w - 12), 2)):
            console.print(x + 9, y + h - 4 + i, line, fg=C.UI_TEXT)


# ---------------------------------------------------------------------- map

class MapScreen(State):
    """The whole deck at half height: tcod's half-block trick (▀ with fg = upper map row,
    bg = lower map row) fits a 144x64 deck into 144x32 cells."""
    opaque = True

    def __init__(self, app):
        super().__init__(app)
        self.letter = self.engine.deck_letter
        self.hover = None

    def on_event(self, event) -> None:
        if isinstance(event, tcod.event.KeyDown):
            if event.sym in CANCEL_KEYS | {KeySym.M}:
                self.close()
            elif event.sym == KeySym.N:
                self.app.settings.map_names = not self.app.settings.map_names
                self.app.settings.save()
            elif event.sym in (KeySym.TAB, KeySym.RIGHT):
                order = self.engine.ship.order
                self.letter = order[(order.index(self.letter) + 1) % len(order)]
            elif event.sym == KeySym.LEFT:
                order = self.engine.ship.order
                self.letter = order[(order.index(self.letter) - 1) % len(order)]
        elif isinstance(event, tcod.event.MouseMotion):
            self.hover = mouse_pos(event)
        elif isinstance(event, tcod.event.MouseButtonDown):
            self.close()

    def colors(self, d) -> np.ndarray:
        g = T.GRAPHIC[d.tiles]
        col = g["bg"].astype(np.float32) * 1.6 + g["fg"].astype(np.float32) * 0.35
        walk = T.WALKABLE[d.tiles]
        col[walk] = (38, 46, 50)
        col[d.tiles == T.CORRIDOR] = (30, 52, 58)
        col[d.tiles == T.DOOR_CLOSED] = (150, 130, 90)
        for door in d.doors.values():
            if door.locked:
                col[door.x, door.y] = {"amber": C.AMBER, "red": C.RED, "keypad": C.VIOLET,
                                       "lockdown": (200, 200, 60)}.get(door.lock, (150, 130, 90))
        for pos in d.features:
            col[pos] = T.GRAPHIC[d.tiles[pos]]["fg"]
        for pos in d.terminals:
            col[pos] = C.TERM_FG
        for pos in d.lifts:
            col[pos] = (120, 255, 220)
        col[~d.explored] = (0, 0, 0)
        return np.clip(col, 0, 255).astype(np.uint8)

    def on_draw(self, console) -> None:
        e, t = self.engine, self.app.t
        d = e.ship.decks[self.letter]
        console.clear()
        box(console, 0, 0, R.SCREEN_W, R.SCREEN_H, f"DECK MAP — DECK {d.letter}: {d.name.upper()}")
        ox, oy = (R.SCREEN_W - d.w) // 2, 3
        col = self.colors(d)
        top, bot = col[:, 0::2], col[:, 1::2]
        hh = min(top.shape[1], bot.shape[1])
        rgb = console.rgb[ox:ox + d.w, oy:oy + hh]
        rgb["ch"] = ord("▀")
        rgb["fg"] = top[:, :hh]
        rgb["bg"] = bot[:, :hh]
        if self.app.settings.map_names:
            keep = [(e.player.x, e.player.y // 2)] if self.letter == e.deck_letter else []
            for x, y, text in place_labels(d, hh, keep):
                console.print(ox + x, oy + y, text, fg=(225, 240, 235), bg=(14, 24, 28))
        if self.letter == e.deck_letter:
            p = e.player
            if int(t * 3) % 2:
                console.print(ox + p.x, oy + p.y // 2, "@", fg=C.WHITE, bg=(200, 40, 40))
        legend = [("@", "you", C.WHITE), ("■", "locked: lockdown", (200, 200, 60)), ("■", "amber", C.AMBER),
                  ("■", "red", C.RED), ("■", "keypad", C.VIOLET), ("■", "lift", (120, 255, 220)),
                  ("■", "terminal", C.TERM_FG), ("☼", "comm station (save)", (120, 255, 160)),
                  ("Φ", "power junction", (240, 220, 80))]
        lx = 3
        for ch, text, fg in legend:
            console.print(lx, oy + hh + 2, ch, fg=fg)
            console.print(lx + 2, oy + hh + 2, text, fg=C.UI_DIM)
            lx += len(text) + 5
        console.print(3, R.SCREEN_H - 3, hints.pick("Tab/←→ other decks   N room names on/off   Esc/M close   hover a room for its name", "LB/RB other decks   Y room names on/off   B close"), fg=C.UI_DIM)
        if self.hover:
            mx, my = self.hover[0] - ox, (self.hover[1] - oy) * 2
            if 0 <= mx < d.w and 0 <= my < d.h and (d.explored[mx, my] or d.explored[mx, min(d.h - 1, my + 1)]):
                name = d.place_name(mx, my if d.room_id[mx, my] >= 0 else min(d.h - 1, my + 1))
                console.print(3, 1, f" {name} ", fg=C.UI_TITLE, bg=C.UI_SELECT_BG)


# ---------------------------------------------------------------------- lift

class LiftMenu(Dialog):
    W, H, TITLE = 50, 12, "LIFT"

    def __init__(self, app, pos):
        super().__init__(app)
        self.pos = pos
        e = self.engine
        info = e.deck.lifts[pos]
        dest = info["to"]
        ok = not info["needs"] or (e.deck.powered(info["needs"]) and e.deck.breaker_ok)
        rows = [Row(f"Deck {dest}: {e.ship.decks[dest].name}", dest, enabled=ok,
                    right="" if ok else "NO POWER"), Row("Stay here", None)]
        self.menu = MenuList(rows)
        self.ok = ok

    def on_event(self, event) -> None:
        if isinstance(event, tcod.event.KeyDown) and event.sym in CANCEL_KEYS:
            self.close()
            return
        key = self.menu.handle(event)
        if self.menu.current and isinstance(event, tcod.event.KeyDown) and event.sym in CONFIRM_KEYS \
                and self.menu.current.key is None:
            self.close()
            return
        if key:
            self.close()
            self.engine.change_deck(key, self.pos)
        elif isinstance(event, tcod.event.MouseButtonDown) and self.menu.current and self.menu.current.key is None \
                and self.menu.row_at(*mouse_pos(event)) is not None:
            self.close()

    def on_draw(self, console) -> None:
        x, y, w, h = self.frame(console)
        self.menu.draw(console, x + 3, y + 2, w - 6, 3)
        if not self.ok:
            for i, line in enumerate(wrap("Cargo lift offline: restore the breaker and route it power "
                                          "at this deck's junction (Φ).", w - 6)):
                console.print(x + 3, y + 6 + i, line, fg=C.WARN)


# ---------------------------------------------------------------------- interlock crank

class CrankScreen(Dialog):
    """Crank a coolant interlock open: 8 loud seconds. The world keeps running."""
    W, H, TITLE = 56, 11, "COOLANT INTERLOCK"

    def __init__(self, app, pos):
        super().__init__(app)
        self.pos = pos
        self.acc = 0.0
        self.running = True
        self.progress = self.engine.deck.features[pos].get("progress", 0) / 8

    def on_event(self, event) -> None:
        if isinstance(event, tcod.event.KeyDown) and event.sym in CANCEL_KEYS | {KeySym.E}:
            self.engine.say("You let go of the crank.", C.MSG_SYSTEM)
            self.close()
        elif isinstance(event, tcod.event.MouseButtonDown) and event.button == tcod.event.MouseButton.RIGHT:
            self.close()

    def update(self, dt: float) -> None:
        e = self.engine
        self.acc += dt
        if self.acc >= 0.6:
            self.acc = 0
            self.progress = e.crank_step(self.pos)
            if e.dead:
                return
            if self.progress >= 1:
                self.close()

    def on_draw(self, console) -> None:
        x, y, w, h = self.frame(console)
        console.print(x + 3, y + 2, "You throw your weight on the valve wheel.", fg=C.UI_TEXT)
        console.print(x + 3, y + 3, "It shrieks with every turn. Everything can hear it.", fg=C.WARN)
        bar(console, x + 3, y + 5, w - 6, self.progress, (100, 200, 255))
        console.print(x + 3, y + h - 2, hints.pick("Esc / E: let go (progress is kept)", "B: let go (progress is kept)"), fg=C.UI_DIM)


# ---------------------------------------------------------------------- death & victory

class DeathScreen(State):
    opaque = False
    endgame = True

    def __init__(self, app):
        super().__init__(app)
        self.t0 = app.t
        rows = []
        if save.belongs_to(self.engine):              # not a save left by an earlier run
            rows.append(Row("Reload last comm-station save", "load"))
        rows.append(Row("Restart this ship (same seed)", "restart"))
        rows.append(Row("Return to title", "title"))
        self.menu = MenuList(rows)

    def on_event(self, event) -> None:
        if self.app.t - self.t0 < 1.2:
            return
        key = self.menu.handle(event)
        from .title import TitleScreen, start_game
        if key == "load":
            eng = save.load()
            if eng is None:
                self.engine.say("The save is unreadable.", C.BAD)
                return
            eng.dead = None
            eng.player.alive = True
            from .game import GameScreen
            self.app.engine = eng
            self.app.reset(GameScreen(self.app))
            eng.say("You come to at the comm station, heart hammering.", C.MSG_STORY)
        elif key == "restart":
            e = self.engine
            start_game(self.app, e.seed, e.difficulty, intro=False)
        elif key == "title":
            self.app.engine = None
            self.app.reset(TitleScreen(self.app))

    def on_draw(self, console) -> None:
        t = self.app.t - self.t0
        k = max(0.15, 1 - t * 0.6)
        shade(console, k)
        rgb = console.rgb
        rgb["bg"][..., 0] = np.clip(rgb["bg"][..., 0].astype(int) + int(40 * min(1, t)), 0, 255).astype("u1")
        if t < 0.25:
            return
        msg = "SIGNAL LOST"
        y = 14
        jitter = random.Random(int(self.app.t * 12))
        for i, ch in enumerate(msg):
            dx = jitter.randint(-1, 1) if jitter.random() < 0.1 else 0
            console.print((R.SCREEN_W - len(msg) * 2) // 2 + i * 2 + dx, y, ch, fg=(255, 60, 50))
        centered(console, y + 3, self.engine.dead or "", fg=C.UI_TEXT)
        s = self.engine.stats
        centered(console, y + 5, f"ship time {self.engine.clock()}  ·  times spotted {s['seen']}  ·  "
                                f"saves {s['saves']}", fg=C.UI_DIM)
        if t > 1.2:
            self.menu.draw(console, R.SCREEN_W // 2 - 18, y + 9, 40, 4)


class VictoryScreen(State):
    """The shuttle falls away; the ship (maybe) goes up. Explosion done with tcod noise."""
    opaque = True
    endgame = True

    def __init__(self, app, kind: str):
        super().__init__(app)
        self.kind = kind
        self.t0 = app.t
        self.noise = tcod.noise.Noise(2, algorithm=tcod.noise.Algorithm.SIMPLEX, octaves=4, seed=7)
        self.text = TextView()
        if kind == "destroyed":
            body = lore.VICTORY
        else:
            body = ("NARROW MERCY tears free of the clamps and falls away into the dark.\n\n"
                    "Behind you, the CALDERA VANE drifts on, lights still burning, exactly as "
                    "Halvorsen-Okafor wanted it: intact, cargo preserved, awaiting recovery.\n\n"
                    "You survived. Whatever is still aboard will meet the recovery team in "
                    "sixty-one days.\n\nYou think about warning them. You think about it for a long time.")
        e = self.engine
        s = e.stats
        body += (f"\n\n— ship time {e.clock()} · spotted {s['seen']} times · hid {s['hidden']} times · "
                 f"{s['steps']} steps · {s['saves']} saves —")
        self.text.set(body, 70)
        from .. import save as sv
        sv.delete()

    def on_event(self, event) -> None:
        if self.app.t - self.t0 < 3:
            return
        if isinstance(event, tcod.event.KeyDown) and event.sym in CANCEL_KEYS | CONFIRM_KEYS \
                or isinstance(event, tcod.event.MouseButtonDown):
            from .title import TitleScreen
            self.app.engine = None
            self.app.reset(TitleScreen(self.app))
        else:
            self.text.handle(event)

    def on_draw(self, console) -> None:
        t = self.app.t - self.t0
        console.clear()
        w, h = R.SCREEN_W, 30
        # stars
        for i in range(160):
            x = (i * 7919 + int(t * (1 + i % 3) * 2)) % w
            y = (i * 104729) % h
            console.print(x, y, "·", fg=(90 + i % 120, 90 + i % 120, 140))
        cx, cy = w // 2 + int(t * 3), 14
        if self.kind == "destroyed" and t > 1.0:
            r = min(40.0, (t - 1.0) * 14)
            gx, gy = np.mgrid[0:w, 0:h]
            dist = np.hypot((gx - cx) / 2.0, gy - cy)
            # tcod: sample noise on a grid for a churning fireball edge
            n = self.noise.sample_ogrid([np.arange(w, dtype=np.float32) / 6 + t, np.arange(h, dtype=np.float32) / 3])
            heat = np.clip(1 - dist / (r + 6 * n + 1e-3), 0, 1) * max(0.0, 1 - (t - 1.0) / 9)
            fire = heat > 0.02
            col = np.stack([255 * np.clip(heat * 2.2, 0, 1), 255 * np.clip(heat * 1.6 - 0.2, 0, 1),
                            255 * np.clip(heat * 2 - 1.2, 0, 1)], -1).astype(np.uint8)
            rgb = console.rgb[0:w, 0:h]
            rgb["ch"][fire] = ord("█")
            rgb["fg"][fire] = col[fire]
            rgb["bg"][fire] = (col[fire] * 0.7).astype(np.uint8)
        elif t <= 1.0 or self.kind != "destroyed":
            ship = "▄▄▄██████████████████▀▀"
            console.print(cx - len(ship) // 2, cy, ship, fg=(130, 130, 150))
        sx = w // 2 - int(t * 9)
        if sx > 0:
            console.print(sx, cy + 5, "◄═", fg=(220, 220, 255))
        if t > 2.5:
            box(console, (w - 76) // 2, 31, 76, 18, "NARROW MERCY — FLIGHT LOG" if self.kind == "destroyed"
                else "NARROW MERCY — FLIGHT LOG (INCOMPLETE)")
            chars = int((t - 2.5) * 90)
            self.text.draw(console, (w - 76) // 2 + 3, 33, 70, 14, chars=chars)
        if t > 3:
            centered(console, R.SCREEN_H - 1, hints.pick("press any key to return to the title", "press A to return to the title"), fg=C.UI_DIM)


class IntroScreen(State):
    """Typewriter intro before the first turn."""

    def __init__(self, app):
        super().__init__(app)
        self.t0 = app.t
        self.text = TextView()
        self.intro = lore.intro(getattr(self.engine, "wake", "gurney"))
        self.text.set(self.intro, 70)

    def on_event(self, event) -> None:
        if isinstance(event, (tcod.event.KeyDown, tcod.event.MouseButtonDown)):
            if (self.app.t - self.t0) * 70 < len(self.intro):
                self.t0 = -999
            else:
                from .game import GameScreen
                self.app.replace(GameScreen(self.app))

    def on_draw(self, console) -> None:
        console.clear()
        t = self.app.t - self.t0
        x = (R.SCREEN_W - 76) // 2
        box(console, x, 10, 76, 26, "DSV CALDERA VANE — DECK B", fg=C.UI_FRAME)
        self.text.draw(console, x + 3, 12, 70, 20, chars=int(t * 70))
        if t * 70 >= len(self.intro):
            centered(console, 37, hints.pick("press any key", "press A"), fg=C.UI_DIM if int(self.app.t * 2) % 2 else C.UI_TEXT)
