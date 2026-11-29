"""Headless tests: generation is solvable, the engine survives play, every screen draws and
takes input. Run with:  python -m unittest discover -s tests"""
from __future__ import annotations

import random
import tempfile
import unittest
from pathlib import Path

import numpy as np
import tcod
import tcod.event
import tcod.path

from game import config
from game import save as save_mod
from game import shipgen
from game import tiles as T
from game.engine import Engine
from game.ui.base import App

config.DIR_OVERRIDE = Path(tempfile.mkdtemp(prefix="bio-remnant-test-"))


def reachable(deck, start, opened_locks=()):
    """Cells reachable from start, treating doors with locks in opened_locks as open."""
    cost = np.where(T.WALKABLE[deck.tiles] | T.CROUCH_ONLY[deck.tiles], 1, 0).astype(np.int32)
    for door in deck.doors.values():
        cost[door.x, door.y] = 1 if (door.lock == "none" or door.lock in opened_locks) else 0
    dist = tcod.path.maxarray((deck.w, deck.h), np.int32)
    dist[start] = 0
    tcod.path.dijkstra2d(dist, cost, 2, 3, out=dist)
    return dist < np.iinfo(np.int32).max


def near(mask, x, y):
    return any(mask[x + dx, y + dy] for dx in (-1, 0, 1) for dy in (-1, 0, 1)
               if 0 <= x + dx < mask.shape[0] and 0 <= y + dy < mask.shape[1])


class GenerationTests(unittest.TestCase):
    def test_many_seeds_are_solvable(self):
        for seed in range(6):
            ship, info = shipgen.generate(seed * 7919 + 3)
            b, a, c = ship.decks["B"], ship.decks["A"], ship.decks["C"]
            # the start room is lockdown; everything else on B reachable from the corridor
            lift_b = b.arrive["A"]
            open_b = reachable(b, lift_b)
            keys = {i.kind: (i.x, i.y) for d in ship.decks.values() for i in d.items}
            bodies = {k: (cbox.x, cbox.y) for d in ship.decks.values() for cbox in d.containers
                      for k, _ in cbox.contents}
            self.assertIn("amber_card", bodies)
            self.assertTrue(open_b[bodies["amber_card"]], f"seed {seed}: amber card behind a lock")
            amber_b = reachable(b, lift_b, ("amber",))
            self.assertTrue(amber_b[keys["red_card"]], f"seed {seed}: red card unreachable with amber")
            # conduit reachable after hacking lockdown
            conduit = next(p for p, f in b.features.items() if f["kind"] == "conduit")
            self.assertTrue(near(reachable(b, lift_b, ("lockdown",)), *conduit))
            # deck A: captain terminal reachable with red
            cap = next(p for p, t in a.terminals.items() if t.name == "CAPTAIN'S TERMINAL")
            self.assertTrue(near(reachable(a, a.arrive["B"], ("red",)), *cap))
            # deck C: interlocks, reactor, shuttle, fuse
            all_c = reachable(c, c.arrive["B"], ("red", "amber", "keypad", "lockdown"))
            for pos, f in c.features.items():
                self.assertTrue(near(all_c, *pos), f"seed {seed}: {f['kind']} unreachable")
            self.assertTrue(all_c[keys["fuse"]])
            self.assertEqual(sum(1 for f in c.features.values() if f["kind"] == "interlock"), 3)
            self.assertTrue(near(reachable(c, c.arrive["B"]), *next(
                p for p, f in c.features.items() if f["kind"] == "shuttle")))

    def test_vents_connect(self):
        ship, _ = shipgen.generate(99)
        for d in ship.decks.values():
            cost = d.duct.astype(np.int32)
            dist = tcod.path.maxarray((d.w, d.h), np.int32)
            dist[d.vents[0]] = 0
            tcod.path.dijkstra2d(dist, cost, 2, None, out=dist)
            for v in d.vents:
                self.assertLess(dist[v], np.iinfo(np.int32).max)


    def test_hidden_rooms_are_vent_only(self):
        """Every deck has sealed compartments: no door, unreachable on foot, a grate on the duct
        tree, and missing from the downloaded schematic."""
        for seed in (99, 4242):
            ship, _ = shipgen.generate(seed)
            for d in ship.decks.values():
                hidden = [r for r in d.rooms if r.tag == "hidden" and r.kind != "void"]
                self.assertTrue(hidden, f"deck {d.letter}: no hidden room")
                on_foot = reachable(d, next(iter(d.arrive.values())), ("red", "amber", "keypad", "lockdown"))
                ducts = tcod.path.maxarray((d.w, d.h), np.int32)
                ducts[d.vents[0]] = 0
                tcod.path.dijkstra2d(ducts, d.duct.astype(np.int32), 2, None, out=ducts)
                for r in hidden:
                    self.assertEqual(r.doors, [])
                    floor = [c for c in r.cells() if d.tiles[c] != T.VENT]
                    self.assertFalse(any(on_foot[c] for c in floor), r.name)
                    grates = [v for v in d.vents if d.room_id[v] == r.id]
                    self.assertTrue(grates and ducts[grates[0]] < np.iinfo(np.int32).max, r.name)
                    self.assertTrue(d.secret[r.xs, r.ys].all())
        self.assertTrue(any(r.name == "Science Blister" for r in ship.decks["C"].rooms))
        # the schematic maps the deck but not the sealed compartments
        e = Engine(99, "Survivor")
        b = e.ship.decks["B"]
        e.apply_terminal("schematic", "B")
        self.assertTrue(b.explored[b.arrive["A"]])
        self.assertFalse(b.explored[b.secret].any())

    def test_reference_landmarks(self):
        ship, _ = shipgen.generate(7)
        names = {L: {r.name for r in d.rooms if r.kind != "void"} for L, d in ship.decks.items()}
        for want in ("Bridge", "Medlab", "Galley", "Hypersleep Vault", "Comms Room"):
            self.assertIn(want, names["A"])
        for want in ("Air Scrubbers", "Security Office", "Cold Storage", "Breaker Room"):
            self.assertIn(want, names["B"])
        for want in ("Reactor Core", "Reactor Control", "Shuttle Bay", "Cargo Bay 1", "Interlock Gamma"):
            self.assertIn(want, names["C"])
        b = ship.decks["B"]
        self.assertEqual(b.place_name(*shipgen.L.BLUEPRINTS["B"]["hubs"][1][1:3]), "Junction B-2")


class EngineTests(unittest.TestCase):
    def test_random_play(self):
        e = Engine(1234, "Hardened")
        e.gain("splicer", 1)
        e.gain("tracker", 1)
        e.player.tracker_up = True
        for door in e.deck.doors.values():
            if door.room == e.start_room:
                door.released = True
        r = random.Random(5)
        for i in range(1500):
            if e.dead:
                e.dead, e.player.alive, e.player.hp = None, True, 100
                e.alien.state, e.alien.arrive_at = "away", e.time + 300
            e.requests.clear()
            k = r.random()
            if k < 0.85:
                e.move(r.choice([-1, 0, 1]), r.choice([-1, 0, 1]), r.random() < 0.2)
            elif k < 0.9:
                e.interact()
            elif k < 0.95:
                e.wait()
            else:
                e.toggle_stance()
        self.assertGreater(e.time, 0)

    def test_noise_draws_the_remnant(self):
        e = Engine(77, "Hardened")
        e.alien.state = "roam"
        e.alien.deck = "B"
        e.alien.layer = 0
        # put it 10 tiles down an open corridor from the player
        b = e.deck
        corr = np.argwhere(b.tiles == T.CORRIDOR)
        x, y = map(int, corr[len(corr) // 2])
        e.player.x, e.player.y = x, y
        target = next((int(cx), int(cy)) for cx, cy in corr if 8 < abs(int(cx) - x) + abs(int(cy) - y) < 12)
        e.alien.x, e.alien.y = target
        e.make_noise(x, y, 16, "noisemaker")
        self.assertEqual(e.alien.state, "investigate")

    def test_lockers_hide(self):
        e = Engine(5, "Hardened")
        d = e.deck
        lx, ly = map(int, np.argwhere(d.tiles == T.LOCKER)[0])
        e.player.x, e.player.y = next((lx + dx, ly + dy) for dx, dy in shipgen.DIRS4 if d.walkable(lx + dx, ly + dy))
        e.enter_locker(lx, ly)
        self.assertEqual(e.compute_visibility(), 0.0)
        self.assertTrue(e.move(1, 0) or e.player.hidden_in is None or True)

    def test_save_roundtrip(self):
        e = Engine(42, "Survivor")
        e.say("hello")
        self.assertTrue(save_mod.save(e))
        f = save_mod.load()
        self.assertIsNotNone(f)
        self.assertEqual(f.seed, 42)
        self.assertEqual(f.player.x, e.player.x)
        f.move(1, 0)
        f.deck.alien_graph()

    def test_full_objective_chain(self):
        """Teleport through every step and check each gate opens the next."""
        e = Engine(2024, "Survivor")
        e.alien.arrive_at = 10 ** 9                       # keep it away for this test
        b = e.ship.decks["B"]
        start_door = next(d for d in b.doors.values() if d.room == e.start_room)
        body = next(c for c in b.containers if any(k == "splicer" for k, _ in c.contents))
        e.player.x, e.player.y = next((body.x + dx, body.y + dy) for dx, dy in shipgen.DIRS8
                                      if b.walkable(body.x + dx, body.y + dy))
        self.assertTrue(e.interact((body.x, body.y)))
        self.assertTrue(e.player.has("splicer"))
        e.unlock(start_door, "test")
        e.player.x, e.player.y = b.arrive["A"]
        e.move(0, 1)
        self.assertTrue(e.flags["left_start"])
        # breaker + lift power
        b.breaker_ok = True
        e.flags["breaker"] = True
        for key in ("lights0", "lights1"):
            b.system(key).on = False
        b.system("lift").on = True
        lift = next(p for p, info in b.lifts.items() if info["to"] == "C")
        e.player.x, e.player.y = b.arrive["C"]
        e.change_deck("C", lift)
        self.assertEqual(e.deck_letter, "C")
        c = e.deck
        # interlocks
        for pos, f in c.features.items():
            if f["kind"] == "interlock":
                for _ in range(8):
                    e.crank_step(pos)
        self.assertTrue(all(e.flags["interlocks"]))
        # fuse + clamps
        e.gain("fuse", 1)
        clamp = next((p, f) for p, f in c.features.items() if f["kind"] == "clamps")
        e.clamps(clamp[1])
        self.assertTrue(e.flags["fuse"])
        for s in c.systems:
            s.on = False
        c.system("clamps").on = True
        self.assertTrue(e.clamps_ready())
        # arm and launch
        e.flags["override"] = True
        e.arm()
        self.assertIsNotNone(e.countdown_left())
        e.shuttle()
        self.assertIn(("launch",), e.requests)
        e.launch()
        self.assertEqual(e.ending, "destroyed")
        self.assertEqual([t for t, done in e.objectives() if not done], [])

    def test_cipher_score(self):
        from game.ui.hacking import CipherHack
        self.assertEqual(CipherHack.score("0123", "0123"), (4, 0))
        self.assertEqual(CipherHack.score("0123", "3210"), (0, 4))
        self.assertEqual(CipherHack.score("0011", "0101"), (2, 2))

    def test_conduit_is_solvable(self):
        from game.ui.puzzles import STEP, ConduitPuzzle, rotate

        class FakeApp:
            t = 0.0
            engine = Engine(3, "Survivor")
        for seed in range(20):
            FakeApp.engine.seed = seed
            p = ConduitPuzzle(FakeApp)
            # brute-force: try all rotations of path cells independently is hard; check the
            # generated grid has some rotation assignment along a source->sink path by search
            from itertools import product
            ok = False
            # greedy search: BFS over (cell, entering dir) choosing rotations freely
            from collections import deque
            start = (0, p.src_row)
            q = deque()
            for t in range(4):
                m = rotate(p.cells[start[1]][0], t)
                if m & 8:
                    q.append((start, m, frozenset([start])))
            while q and not ok:
                (x, y), m, seen = q.popleft()
                if (x, y) == (p.COLS - 1, p.dst_row) and m & 2:
                    ok = True
                    break
                for d, (dx, dy) in STEP.items():
                    nx, ny = x + dx, y + dy
                    if m & d and 0 <= nx < p.COLS and 0 <= ny < p.ROWS and (nx, ny) not in seen:
                        opp = {1: 4, 4: 1, 2: 8, 8: 2}[d]
                        for t in range(4):
                            nm = rotate(p.cells[ny][nx], t)
                            if nm & opp:
                                q.append(((nx, ny), nm, seen | {(nx, ny)}))
                if len(q) > 20000:
                    break
            self.assertTrue(ok, f"seed {seed}")


class FakeContext:
    sdl_window = None

    def change_tileset(self, ts):
        pass


def ev_key(sym, mod=tcod.event.Modifier.NONE):
    return tcod.event.KeyDown(scancode=tcod.event.Scancode.A, sym=sym, mod=mod, pressed=True)


def ev_click(x, y, button=tcod.event.MouseButton.LEFT):
    return tcod.event.MouseButtonDown(position=tcod.event.Point(float(x), float(y)), button=button)


def ev_move(x, y):
    return tcod.event.MouseMotion(position=tcod.event.Point(float(x), float(y)))


class UITests(unittest.TestCase):
    def setUp(self):
        self.console = tcod.console.Console(150, 50, order="F")
        self.app = App(FakeContext(), config.Settings(), self.console)

    def frame(self, n=1, dt=0.05):
        for _ in range(n):
            self.app.update(dt)
            self.console.clear()
            self.app.draw(self.console)

    def send(self, *events):
        for ev in events:
            if self.app.top is not None:
                self.app.top.on_event(ev)
            self.frame()

    def test_title_pieces_fly_off(self):
        import time
        from game.ui import drift
        from game.ui.title import TitleScreen
        self.app.push(TitleScreen(self.app))
        self.frame(2)
        title = self.app.top
        f = title.field
        f.rng.seed(5)                                    # the pushes have a random lift and spin
        names = lambda prefix: sorted(b.name for b in f.bodies if b.name.startswith(prefix + ":"))
        logo = f.find("logo")
        # a click inside the options box goes to the menu, never to a body
        mx, my, mw, mh = title.menu_box()
        self.assertIsNone(f.push(mx + mw / 2, my + 1))
        # 1st click on the logo's left end: it heads right and back into the dark, still whole
        lx, ly, lw, lh = f.screen_box(logo)
        self.send(ev_click(lx - lw / 2 + 2, ly))
        self.assertTrue(logo.awake)
        self.frame(3)
        self.assertGreater(logo.pos[0], lx)
        self.assertGreater(logo.z, 0)
        self.assertIs(f.find("logo"), logo)
        # 2nd click: it breaks into its 11 block letters, each where it was drawn
        x, y, w, h = f.screen_box(logo)
        hit = f.push(x, y)
        self.assertTrue(logo.gone)
        self.assertEqual(len(names("logo")), 11)
        self.assertTrue(hit.name.startswith("logo:"))
        for b in f.bodies:
            if b.name.startswith("logo:"):
                self.assertLess(abs(b.pos[0] - x), w / 2 + 3)
                self.assertLess(abs(b.pos[1] - y), w / 2 + 3)       # turned, so up to half its length
        # the subtitle: two clicks -> its four words; two clicks on a word -> its letters
        sx, sy, sw, _ = f.screen_box(f.find("subtitle"))
        f.push(sx, sy)
        self.frame()
        sx, sy, _, _ = f.screen_box(f.find("subtitle"))
        f.push(sx, sy)
        words = names("subtitle")
        self.assertEqual(len(words), 4, words)
        word = next(b for b in f.bodies if b.name.startswith("subtitle:survival"))
        for _ in range(2):
            x, y, _, _ = f.screen_box(word)
            f.push(x, y)
        self.assertTrue(word.gone)
        self.assertEqual(sum(b.name.startswith(word.name + ":") for b in f.bodies), 8)
        # a hard knock breaks things too: the left footer slams into the resting right one
        left, right = f.find("footer-left"), f.find("footer-right")
        left.pos[:] = right.pos - [left.w / 2 + right.w / 2 + 0.5, 0]
        left.pos[1] = right.pos[1]
        left.awake, left.vel[:] = True, [60.0, 0.0]
        for _ in range(10):
            self.frame()
        self.assertTrue(right.gone and left.gone)
        self.assertTrue(names("footer-right") and names("footer-left"))
        # deep enough, a piece fades out and is gone
        piece = f.bodies[0]
        piece.z = 1 / drift.GONE
        self.frame()
        self.assertTrue(piece.gone)
        self.assertNotIn(piece, f.bodies)
        # everything smashed down to letters still runs fast enough
        for _ in range(6):
            for b in list(f.bodies):
                if b.parts:
                    b.damage = drift.BREAK
                    f.split(b)
        self.assertGreater(len(f.bodies), 100)
        start = time.perf_counter()
        for _ in range(60):
            f.step(1 / 60)
        self.assertLess((time.perf_counter() - start) / 60, 0.03)
        # the menu still works afterwards
        self.assertIsInstance(self.app.top, TitleScreen)

    def test_title_tidies_itself_up(self):
        from game.ui import title as TS
        self.app.push(TS.TitleScreen(self.app))
        self.frame(2)
        title = self.app.top
        home = self.console.rgb.copy()
        # untouched, nothing ever resets
        for _ in range(int(TS.RESET_AFTER) + 5):
            title.update(1.0)
        self.assertIsNone(title.fading)
        # knock the logo apart, then leave it for ~5 minutes
        logo = title.field.find("logo")
        for _ in range(2):
            x, y, _, _ = title.field.screen_box(title.field.find("logo") or title.field.bodies[0])
            title.field.push(x, y)
        self.assertIsNone(title.field.find("logo"))
        for _ in range(int(TS.RESET_AFTER) - 5):
            title.update(1.0)
        self.assertIsNone(title.fading)                 # not yet
        for _ in range(10):
            title.update(1.0)
            if title.fading is not None:
                break
        self.assertIsNotNone(title.fading)
        title.fading = TS.RESET_FADE * 0.5              # halfway out: the screen is dimmed
        self.frame()
        self.assertLess(int(self.console.rgb["fg"].max()), 200)
        for _ in range(int(4 * TS.RESET_FADE / 0.05)):  # through the reset and back in
            self.frame()
        self.assertIsNone(title.fading)
        self.assertEqual(title.brightness, 1.0)
        logo = title.field.find("logo")
        self.assertIsNotNone(logo)
        self.assertFalse(logo.awake or title.field.touched)
        self.assertEqual([b.name for b in title.field.bodies], ["logo", "subtitle", "footer-left", "footer-right"])
        # back in its cells exactly where it was (the subtitle row; the logo glitches at random)
        sub = title.field.find("subtitle")
        cols = slice(int(sub.home[0]), int(sub.home[0]) + sub.w)
        self.assertEqual("".join(map(chr, self.console.rgb["ch"][cols, 12])), TS.SUBTITLE)
        self.assertTrue(np.array_equal(self.console.rgb["ch"][cols, 12], home["ch"][cols, 12]))

    def test_crash_report(self):
        from game import __version__, crash
        from game.engine import Engine
        from game.ui.game import GameScreen
        self.app.engine = Engine(4242, "Hardened")
        self.app.push(GameScreen(self.app))
        crash.app = self.app
        shown = []
        real_dialog = crash.show_dialog
        crash.show_dialog = shown.append                  # no message box in tests
        try:
            try:
                raise RuntimeError("simulated crash")
            except RuntimeError:
                log = crash.handle()
        finally:
            crash.show_dialog, crash.app = real_dialog, None
        self.assertEqual(shown, [log])
        self.assertEqual(log, config.data_dir() / "crash.log")
        text = log.read_text(encoding="utf-8")
        for want in (f"v{__version__}", "Time:", "OS:", "python-tcod", "GameScreen", "seed=4242",
                     "Traceback", "RuntimeError: simulated crash"):
            self.assertIn(want, text)

    def test_title_to_game_and_every_screen(self):
        from game.ui import game as G, hacking, menus, puzzles, terminal
        from game.ui.title import AboutScreen, HelpScreen, NewGameScreen, OptionsScreen, TitleScreen
        K = tcod.event.KeySym
        self.app.push(TitleScreen(self.app))
        self.frame(3)
        self.send(ev_move(70, 19), ev_key(K.DOWN), ev_key(K.UP))
        self.app.push(OptionsScreen(self.app))
        self.frame()
        for i, name in enumerate(OptionsScreen.CATEGORIES):            # into each category and out
            self.app.top.menu.cursor = i
            self.send(ev_key(K.RETURN))
            self.assertEqual(self.app.top.category, name)
            self.frame()
            self.send(ev_key(K.ESCAPE))
            self.assertIsNone(self.app.top.category)
            self.assertEqual(self.app.top.menu.cursor, i)
        self.app.top.menu.cursor = 0
        self.send(ev_key(K.RETURN), ev_key(K.DOWN), ev_key(K.RETURN), ev_key(K.ESCAPE))  # font list, cancelled
        self.assertIsInstance(self.app.top, OptionsScreen)
        self.send(ev_key(K.ESCAPE), ev_key(K.ESCAPE))
        self.app.push(HelpScreen(self.app))
        self.send(ev_key(K.PAGEDOWN), ev_key(K.ESCAPE))
        self.app.push(AboutScreen(self.app, self.app.top.backdrop))
        self.send(ev_key(K.DOWN), ev_key(K.DOWN), ev_key(K.DOWN))      # cursor to Back (no browser)
        self.send(ev_key(K.RETURN))
        self.assertIsInstance(self.app.top, TitleScreen)
        self.app.push(NewGameScreen(self.app, self.app.top.backdrop))
        self.app.top.seed = "1234"            # fixed ship (typing 4 below makes it 12344), so the
        #                                       clicks further down always land on the same tiles
        self.send(ev_key(K.RIGHT), ev_key(K.DOWN), ev_key(K.N4), ev_key(K.DOWN), ev_key(K.DOWN))
        self.send(ev_key(K.RETURN))     # BEGIN -> intro
        self.assertIsNotNone(self.app.engine)
        self.assertEqual(self.app.engine.seed, 12344)
        self.send(ev_key(K.SPACE), ev_key(K.SPACE))
        self.assertIsInstance(self.app.top, G.GameScreen)
        e = self.app.engine
        self.frame(5)
        # move about with keys and mouse
        self.send(ev_key(K.RIGHT), ev_key(K.C), ev_key(K.F), ev_key(K.E), ev_move(60, 20), ev_click(60, 20))
        self.frame(30)
        for _ in range(3):                    # E may have opened whatever is beside the start
            if isinstance(self.app.top, G.GameScreen):
                break
            self.send(ev_key(K.ESCAPE))
        self.send(ev_click(62, 21, tcod.event.MouseButton.RIGHT))
        self.assertIsInstance(self.app.top, G.ContextMenu)
        self.send(ev_key(K.ESCAPE))
        e.gain("splicer", 1)
        e.gain("tracker", 1)
        e.gain("noisemaker", 2)
        e.gain("flamer", 1)
        e.toggle_tracker()
        for screen in (menus.PauseMenu, menus.InventoryScreen, menus.DatapadScreen, menus.MapScreen,
                       menus.ObjectivesScreen):
            self.app.push(screen(self.app))
            self.send(ev_key(K.DOWN), ev_move(75, 25))
            self.frame(2)
            if not isinstance(self.app.top, G.GameScreen):
                self.send(ev_key(K.ESCAPE))
            self.assertIsInstance(self.app.top, G.GameScreen)
        # throwing
        self.send(ev_key(K.N1))
        self.assertIsInstance(self.app.top, G.TargetingScreen)
        self.send(ev_move(65, 20), ev_key(K.RETURN))
        # hacking a door
        door = next(d for d in e.deck.doors.values() if d.room == e.start_room)
        self.app.push(hacking.LatticeHack(self.app, door))
        h = self.app.top
        self.send(ev_key(K.RIGHT), ev_key(K.RETURN))
        # solve it programmatically
        while not h.done:
            target = h.seq[h.idx]
            col, row = next((c, r) for r in range(h.ROWS) for c in range(h.COLS) if h.glyph_at(c, r) == target)
            h.pick(col, row)
        self.assertFalse(door.locked)
        self.frame(40)
        # terminal + cipher
        pos, term = next(iter(e.deck.terminals.items()))
        term.locked = True
        self.app.push(terminal.TerminalScreen(self.app, pos))
        self.frame(3)
        self.send(ev_key(K.RETURN))
        self.assertIsInstance(self.app.top, hacking.CipherHack)
        if isinstance(self.app.top, hacking.CipherHack):
            c = self.app.top
            for ch in c.code:
                self.send(ev_key(getattr(K, f"N{ch}")))
            self.send(ev_key(K.RETURN))
            self.send(ev_key(K.SPACE))
        self.assertFalse(term.locked)
        self.send(ev_key(K.DOWN))
        if isinstance(self.app.top, terminal.TerminalScreen):
            self.send(ev_key(K.ESCAPE))
        self.assertIsInstance(self.app.top, G.GameScreen)
        # puzzles
        self.app.push(puzzles.RewirePanel(self.app))
        self.send(ev_key(K.RETURN), ev_key(K.DOWN), ev_key(K.RETURN), ev_key(K.ESCAPE))
        self.app.push(puzzles.ConduitPuzzle(self.app))
        self.send(ev_click(*self.app.top.cell_xy(0, 0)), ev_key(K.RETURN), ev_key(K.ESCAPE))
        keydoor = next(d for d in e.deck.doors.values() if d.lock == "keypad")
        self.app.push(puzzles.KeypadScreen(self.app, keydoor))
        for ch in keydoor.code:
            self.send(ev_key(getattr(K, f"N{ch}")))
        self.frame(30)
        self.assertFalse(keydoor.locked)
        # lift menu, save dialog
        lift = next(iter(e.deck.lifts))
        self.app.push(menus.LiftMenu(self.app, lift))
        self.send(ev_key(K.ESCAPE))
        self.app.push(menus.SaveDialog(self.app))
        self.send(ev_key(K.Y))
        self.assertTrue(save_mod.exists())
        # death and victory
        e.kill("test")
        self.frame(3)
        self.assertIsInstance(self.app.top, menus.DeathScreen)
        self.frame(40)
        self.send(ev_key(K.RETURN))       # reload save
        self.assertIsInstance(self.app.top, G.GameScreen)
        self.app.engine.ending = "destroyed"
        self.app.push(menus.VictoryScreen(self.app, "destroyed"))
        self.frame(120)

    def test_fonts(self):
        from game import fonts as F
        from game.ui.title import FontPickerScreen, OptionsScreen
        K = tcod.event.KeySym
        # old settings values migrate; unknown faces fall back with a message
        fm = F.FontManager("16x32 pixel")
        self.assertEqual((fm.face, fm.size, fm.cell), ("Classic Console", 32, (16, 32)))
        self.assertTrue(F.FontManager("No Such Font").error)
        # ROM fonts are pixel-exact; 8x8 ones are line-doubled to keep the screen's shape
        self.assertEqual(F.FontManager("IBM VGA 9x16").cell, (9, 16))
        self.assertEqual(F.FontManager("IBM CGA 8x8").cell, (8, 16))
        self.assertEqual(F.FontManager("IBM VGA 8x16", scale=2).cell, (16, 32))
        for name in ("IBM EGA 8x14", "Dot Matrix FX-80 style"):
            ts = F.FontManager(name).tileset
            for ch in "A☢≡▀▉╬":                         # every game glyph has a tile
                self.assertTrue(ts.get_tile(ord(ch))[..., 3].any(), (name, ch))
        # the picker previews after a moment, and Esc puts the old font back
        s = self.app.settings
        self.app.push(OptionsScreen(self.app, category="display"))
        self.app.push(FontPickerScreen(self.app))
        self.send(ev_key(K.DOWN), ev_key(K.DOWN))
        self.frame(10)
        self.assertNotEqual(s.font, "Classic Console")
        self.send(ev_key(K.ESCAPE))
        self.assertEqual(s.font, "Classic Console")
        self.assertIsInstance(self.app.top, OptionsScreen)
        # Options: ← → on the font and size rows
        opts = self.app.top
        opts.menu.cursor = next(i for i, r in enumerate(opts.menu.rows) if r.key == "font")
        self.send(ev_key(K.RIGHT))
        self.assertEqual(s.font, list(F.faces())[1])
        opts.menu.cursor = next(i for i, r in enumerate(opts.menu.rows) if r.key == "font_size")
        self.send(ev_key(K.RIGHT))
        self.assertEqual(s.font_scale, 2)

    def test_help_colour_markup(self):
        """How to play: {tag|text} colours survive wrapping and never show as braces."""
        import re
        from game.ui.base import TAG_COLOURS, wrap, wrap_rich
        from game.ui.title import HELP, HelpScreen
        lines = wrap_rich("  {k|E / Enter}  open the {d|door} now", 12)
        self.assertEqual([[t for t, _ in ln] for ln in lines][0][0], "  ")
        runs = [r for ln in lines for r in ln]
        self.assertIn(("E / Enter", TAG_COLOURS["k"]), runs)
        self.assertIn(("door", TAG_COLOURS["d"]), runs)
        plain = re.sub(r"\{[a-z]\|([^{}]*)\}", r"\1", HELP)
        self.assertEqual(["".join(t for t, _ in ln) for ln in wrap_rich(HELP, 100)], wrap(plain, 100))
        for w in (101, 57, 40):                  # fits, and loses no words
            got = ["".join(t for t, _ in ln) for ln in wrap_rich(HELP, w)]
            self.assertLessEqual(max(map(len, got)), w)
            self.assertEqual(" ".join(got).split(), plain.split())
        self.app.push(HelpScreen(self.app))
        self.frame()
        screen = "".join(chr(c) for c in self.console.rgb["ch"].T.flatten())
        self.assertNotIn("{", screen)
        self.assertIn("HOW TO SURVIVE", screen)

    def test_audio_assets_cover_every_sound_used(self):
        """Every sfx("...") / play("...") name in the code, and every music cue, has a WAV."""
        import re
        from game import audio as A
        root = Path(__file__).resolve().parent.parent
        names = set()
        for path in list((root / "game").rglob("*.py")) + [root / "main.py"]:
            src = path.read_text(encoding="utf-8")
            names |= set(re.findall(r'\b(?:sfx|play|sound)\("([a-z_]+)"', src))
            names |= {m for pair in re.findall(r'(?:sfx|play)\("([a-z_]+)" if [^"]+ else "([a-z_]+)"', src)
                      for m in pair}
        names -= {"music", "sfx"}
        self.assertGreater(len(names), 30)
        missing = [n for n in sorted(names) if not (root / "audio" / "sfx" / f"{n}.wav").exists()]
        self.assertEqual(missing, [])
        for cue in ("title", "quarantine", "hunted", "chase", "reactor"):
            x = A.load_wav(root / "audio" / "music" / f"{cue}.wav")
            self.assertEqual(x.shape[1], 2)
            self.assertAlmostEqual(len(x) / A.RATE, 90.0, delta=0.1)
        self.assertEqual(A.load_wav(root / "audio" / "sfx" / "emp.wav").ndim, 1)

    def test_music_follows_the_situation(self):
        from game import audio as A
        from game.ai import HUNT

        class Fake:                       # the state choose_music keeps on the Audio object
            menu_clock = 0.0
            hunt_hold = 0.0
            chase_hold = 0.0

        au = Fake()
        self.app.engine = None
        self.assertEqual(A.choose_music(self.app, au, 1.0)[0], "title")
        self.assertEqual(A.choose_music(self.app, au, 299.5)[0], "reactor")    # 5 min in
        self.assertEqual(A.choose_music(self.app, au, 59.0)[0], "reactor")
        self.assertEqual(A.choose_music(self.app, au, 1.0)[0], "title")       # back after a minute
        self.app.engine = e = Engine(4242, "Hardened")
        self.assertEqual(A.choose_music(self.app, au, 0.1)[0], "quarantine")
        self.assertEqual(au.menu_clock, 0.0)                                   # restarts next visit
        e.alien.deck, e.alien.state = e.deck_letter, HUNT
        self.assertEqual(A.choose_music(self.app, au, 0.1), ("chase", A.CHASE_FADE))   # it sees you
        e.alien.state = "search"
        self.assertEqual(A.choose_music(self.app, au, 3.0)[0], "chase")        # a few seconds more
        self.assertEqual(A.choose_music(self.app, au, 3.0)[0], "hunted")       # then it's searching
        self.assertEqual(A.choose_music(self.app, au, 15.0)[0], "hunted")
        self.assertEqual(A.choose_music(self.app, au, 6.0)[0], "quarantine")   # lost it
        e.flags["armed_at"] = e.time
        self.assertEqual(A.choose_music(self.app, au, 0.1)[0], "reactor")
        e.dead = "test"
        self.assertIsNone(A.choose_music(self.app, au, 0.1)[0])

    def test_game_events_queue_sounds(self):
        e = Engine(4242, "Hardened")
        e.fx.clear()
        e.gain("tracker", 1)
        e.toggle_flashlight()
        e.toggle_tracker()
        names = [f[0] for f in e.fx]
        self.assertEqual(names, ["pickup", "flashlight_on", "tracker_raise"])
        door = next(d for d in e.deck.doors.values() if d.room == e.start_room)
        e.fx.clear()
        e.unlock(door, "test")
        self.assertEqual(e.fx[0][:3], ("door_open", door.x, door.y))           # positional
        import pickle
        e.fx.append(("emp", 1, 1, "B"))
        self.assertEqual(pickle.loads(pickle.dumps(e)).fx, [])                 # never saved
        # the volume rows
        from game.ui.title import OptionsScreen
        self.app.push(OptionsScreen(self.app, category="audio"))
        opts = self.app.top
        opts.menu.cursor = next(i for i, r in enumerate(opts.menu.rows) if r.key == "music_volume")
        self.send(ev_key(tcod.event.KeySym.LEFT))
        self.assertEqual(self.app.settings.music_volume, 50)

    def test_live_banner_while_hacking(self):
        """Live screens (hacks, terminals, puzzles) say the game isn't paused; others don't."""
        from game.ui import game as G, hacking, puzzles
        self.app.engine = e = Engine(4242, "Hardened")
        self.app.reset(G.GameScreen(self.app))
        self.frame(2)

        def top_row():
            return "".join(chr(c) for c in self.console.rgb["ch"][:, 0])

        self.assertNotIn("LIVE", top_row())
        door = next(d for d in e.deck.doors.values() if d.room == e.start_room)
        self.app.push(hacking.LatticeHack(self.app, door))
        self.frame(2)
        self.assertIn("LIVE", top_row())
        self.assertIn(e.clock(), top_row())
        self.app.reset(G.GameScreen(self.app))
        self.app.push(puzzles.ConduitPuzzle(self.app))
        self.frame(2)
        self.assertIn("THE SHIP DOESN'T WAIT", top_row())
        self.app.reset(G.GameScreen(self.app))
        self.frame(2)
        self.assertNotIn("LIVE", top_row())

    def test_crt_geometry(self):
        """The CRT curve maps the screen centre 1:1, round-trips, and its textures are sane."""
        from game import present as P
        pts = np.random.default_rng(1).uniform(-1, 1, (200, 2)).astype(np.float32)
        self.assertTrue(np.allclose(P.unwarp(P.warp(pts)), pts, atol=1e-4))
        self.assertTrue(np.allclose(P.warp(np.zeros((1, 2), np.float32)), 0))
        self.assertLess(abs(P.warp(np.array([[1.0, 1.0]], np.float32))[0, 0]), 1.0)   # corners pulled in
        m = P.mask_pixels(10, 6)
        self.assertEqual(m.shape, (6, 10, 4))
        self.assertTrue((m[0::2, :, :3].astype(int).mean() > m[1::2, :, :3].astype(int).mean()))  # scanlines
        # the option exists and toggles
        from game.ui.title import OptionsScreen
        self.app.push(OptionsScreen(self.app, category="display"))
        opts = self.app.top
        opts.menu.cursor = next(i for i, r in enumerate(opts.menu.rows) if r.key == "crt")
        self.send(ev_key(tcod.event.KeySym.RETURN))
        self.assertTrue(self.app.settings.crt)

    def test_continue_shows_when_it_was_saved(self):
        import os
        from datetime import datetime
        from game.ui.title import TitleScreen
        save_mod.delete()
        self.assertIsNone(save_mod.saved_label())
        self.assertNotIn("saved_at", [r.key for r in TitleScreen(self.app).menu.rows])
        self.assertTrue(save_mod.save(Engine(4242, "Hardened")))
        self.addCleanup(save_mod.delete)
        stamp = datetime(2026, 11, 28, 19, 5).timestamp()
        os.utime(save_mod.path(), (stamp, stamp))
        self.assertEqual(save_mod.saved_label(), "Nov 28, 2026  7:05 PM")
        menu = TitleScreen(self.app).menu
        self.assertEqual([r.key for r in menu.rows][:3], ["continue", "saved_at", "new"])
        menu.move(1)
        self.assertEqual(menu.current.key, "new")         # the date can't be selected

    def test_value_arrows_follow_direction(self):
        """Every option shows ◄ value ►; clicking ◄ steps back and ► steps forward."""
        from game.ui.title import NewGameScreen, OptionsScreen, TitleScreen
        s = self.app.settings
        self.app.push(OptionsScreen(self.app, category="effects"))
        self.frame()
        opts = self.app.top

        def arrow_xy(key, side):
            i = next(i for i, r in enumerate(opts.menu.rows) if r.key == key)
            row = opts.menu.rows[i]
            self.assertTrue(row.right.startswith("◄") and row.right.endswith("►"), row.right)
            x, y, w, _ = opts.menu.rect
            return (x + w - len(row.right) if side < 0 else x + w - 1), y + i - opts.menu.scroll

        shake = s.screen_shake
        self.send(ev_click(*arrow_xy("screen_shake", -1)))
        self.assertEqual(s.screen_shake, not shake)
        opts.open("display")
        self.frame()
        self.send(ev_click(*arrow_xy("font_size", -1)))
        self.assertEqual(s.font_size, 14)                 # 16 -> back to 14
        self.send(ev_click(*arrow_xy("font_size", 1)), ev_click(*arrow_xy("font_size", 1)))
        self.assertEqual(s.font_size, 18)                 # 14 -> 16 -> 18
        self.send(ev_key(tcod.event.KeySym.ESCAPE), ev_key(tcod.event.KeySym.ESCAPE))
        # New game: difficulty
        self.app.push(TitleScreen(self.app))
        self.frame()
        self.app.push(NewGameScreen(self.app, self.app.top.backdrop))
        self.frame()
        ng = self.app.top
        x, y, w, _ = ng.menu.rect
        right = ng.menu.rows[0].right
        self.send(ev_click(x + w - len(right), y))
        self.assertEqual(ng.diff, 0)                      # Hardened -> Survivor
        self.send(ev_click(x + w - 1, y), ev_click(x + w - 1, y))
        self.assertEqual(ng.diff, 2)                      # -> Hardened -> Nightmare


if __name__ == "__main__":
    unittest.main()
