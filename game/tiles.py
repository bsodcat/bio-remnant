"""Tile types.

A deck stores tiles as a numpy array of small integer ids (shape (width, height), indexed
[x, y] like tcod's own arrays). Everything about a tile id lives in the lookup tables below, so
whole-map questions are single numpy expressions:

    WALKABLE[deck.tiles]      -> bool array of walkable cells
    TRANSPARENT[deck.tiles]   -> the array tcod.map.compute_fov wants
    GRAPHIC[deck.tiles]       -> a structured array ready to drop into console.rgb

(console.rgb is tcod's structured view of a console: fields "ch", "fg", "bg".)
"""
from __future__ import annotations

import numpy as np

# tcod: the dtype of console.rgb, so map graphics can be assigned in one shot
graphic_dt = np.dtype([("ch", np.int32), ("fg", "3B"), ("bg", "3B")])

_TABLE: list[dict] = []
NAMES: dict[int, str] = {}


def _tile(name: str, ch: str, fg, bg, walk: bool, see: bool, *, crouch_only=False,
          interact=False, hide=False, cover=False, desc="") -> int:
    """Register a tile type; returns its id."""
    tid = len(_TABLE)
    _TABLE.append(dict(name=name, ch=ord(ch), fg=fg, bg=bg, walk=walk, see=see,
                       crouch=crouch_only, interact=interact, hide=hide, cover=cover, desc=desc))
    NAMES[tid] = name
    return tid


VOID = _tile("space", " ", (0, 0, 0), (0, 0, 0), False, True, desc="The black between stars.")
FLOOR = _tile("deck plating", "·", (70, 80, 85), (14, 16, 18), True, True)
CORRIDOR = _tile("corridor grating", "∙", (60, 75, 80), (10, 14, 16), True, True)
WALL = _tile("bulkhead", "█", (75, 82, 90), (40, 44, 50), False, False)
HULL = _tile("outer hull", "█", (95, 95, 105), (50, 50, 58), False, False)
DOOR_CLOSED = _tile("door", "+", (180, 170, 140), (40, 36, 28), False, False, interact=True)
DOOR_OPEN = _tile("open door", "'", (150, 140, 110), (18, 16, 12), True, True, interact=True)
WINDOW = _tile("viewport", "▒", (60, 90, 140), (6, 10, 24), False, True,
               desc="Thick viewport glass. Stars wheel slowly past.")
VENT = _tile("vent grate", "≡", (120, 130, 110), (16, 18, 16), True, True, interact=True,
             desc="A crawlspace grate. You could squeeze in. So could something else.")
TERMINAL = _tile("terminal", "▣", (255, 176, 60), (30, 20, 6), False, True, interact=True,
                 desc="A crew terminal. The screen glows amber.")
LOCKER = _tile("locker", "▥", (110, 140, 150), (22, 30, 34), False, False, interact=True, hide=True,
               desc="A tall equipment locker. Big enough to hide in.")
DESK = _tile("desk", "╥", (150, 120, 90), (22, 18, 14), True, True, crouch_only=True, cover=True,
             desc="A workstation desk. You could crouch beneath it.")
CRATE = _tile("cargo crate", "■", (140, 120, 80), (26, 22, 14), False, True, cover=True,
              desc="A stack of cargo containers. Good cover if you stay low.")
LIFT = _tile("lift", "⌂", (120, 230, 200), (10, 40, 36), True, True, interact=True,
             desc="A deck-to-deck lift car.")
SAVE = _tile("emergency comm station", "☼", (120, 255, 160), (8, 40, 20), False, True, interact=True,
             desc="An emergency comm station. It can record your progress (save).")
JUNCTION = _tile("power junction", "Φ", (240, 220, 80), (40, 34, 6), False, True, interact=True,
                 desc="A deck power junction. Systems can be rewired from here.")
CONDUIT = _tile("breaker conduit", "Ψ", (250, 120, 60), (40, 16, 6), False, True, interact=True,
                desc="The main breaker conduit box.")
BUNK = _tile("bunk", "≈", (110, 110, 150), (20, 20, 30), False, True, cover=True)
TABLE = _tile("table", "╤", (140, 130, 110), (24, 22, 18), False, True, cover=True)
PLANT = _tile("hydroponic rack", "♣", (70, 170, 80), (10, 26, 12), False, False)
BLOOD = _tile("blood-slick plating", "·", (130, 20, 20), (40, 6, 6), True, True,
              desc="Something was dragged through here.")
RESIN = _tile("resin", "░", (90, 130, 80), (20, 30, 18), True, True,
              desc="Glossy, ribbed resin coats the plating. It's warm.")
REACTOR = _tile("reactor core", "◙", (120, 255, 255), (10, 50, 70), False, True,
                desc="The fusion reactor. It hums through your teeth.")
REACTOR_CONSOLE = _tile("reactor control", "Ω", (255, 80, 80), (50, 10, 10), False, True, interact=True,
                        desc="Reactor command console. Self-destruct is armed from here.")
INTERLOCK = _tile("coolant interlock", "Θ", (100, 200, 255), (8, 30, 50), False, True, interact=True,
                  desc="A coolant safety interlock valve.")
SHUTTLE = _tile("shuttle airlock", "Δ", (255, 255, 255), (30, 30, 50), False, True, interact=True,
                desc="The airlock of the escape shuttle NARROW MERCY.")
CLAMP_PANEL = _tile("launch clamp panel", "¤", (255, 200, 120), (40, 30, 10), False, True, interact=True,
                    desc="Shuttle launch clamp control. A fuse socket gapes open.")
CRYO = _tile("cryo pod", "○", (140, 200, 230), (14, 26, 36), False, True)
TANK = _tile("specimen tank", "◘", (100, 220, 160), (10, 30, 24), False, True,
             desc="A specimen tank. The glass is broken from the inside.")
MEDSTATION = _tile("med station", "+", (255, 90, 90), (40, 10, 10), False, True, interact=True,
                   desc="An auto-medic station.")
PIPES = _tile("pipework", "╬", (110, 100, 90), (24, 20, 18), False, True)
CONSOLE = _tile("control console", "▤", (120, 200, 255), (10, 22, 34), False, True,
                desc="Banks of control readouts, mostly dead.")
GURNEY = _tile("gurney", "═", (180, 180, 190), (24, 24, 28), False, True, cover=True)
TANKAGE = _tile("tankage", "▦", (40, 92, 90), (8, 24, 24), False, False,
                desc="Refinery tankage: a wall of riveted tanks, ticking as they cool.")
MACHINERY = _tile("heavy machinery", "▓", (52, 70, 76), (12, 18, 22), False, False,
                  desc="Heavy machinery space. Massive, sealed, and not meant for people.")
VENDING = _tile("vending machine", "▮", (90, 220, 230), (14, 30, 36), False, True, interact=True,
                desc="Press ⟨interact⟩ to eat something: it heals a little, but the machine is loud.")
# the shuttle bay's docking area and the shuttle itself (shipgen.Gen.build_shuttle)
DOCK_PAD = _tile("docking pad", "▫", (150, 130, 50), (22, 20, 10), True, True,
                 desc="Painted docking markings around the launch clamps.")
BAY_DOOR = _tile("bay doors", "▨", (230, 160, 40), (40, 26, 6), False, False,
                 desc="The bay's space doors. They open when the shuttle launches.")
_HULL_FG, _PAD_BG = (205, 210, 220), (22, 20, 10)
SHUTTLE_HULL = _tile("shuttle hull", "█", _HULL_FG, (70, 72, 80), False, False,
                     desc="The hull of the escape shuttle NARROW MERCY.")
SHUTTLE_TOP = _tile("shuttle hull", "▄", _HULL_FG, _PAD_BG, False, False,
                    desc="The hull of the escape shuttle NARROW MERCY.")
SHUTTLE_LOW = _tile("shuttle hull", "▀", _HULL_FG, _PAD_BG, False, False,
                    desc="The hull of the escape shuttle NARROW MERCY.")
SHUTTLE_GLASS = _tile("cockpit glass", "▒", (120, 190, 240), (20, 34, 56), False, False,
                      desc="The shuttle's cockpit canopy.")
DOOR_BROKEN = _tile("wrecked door", ";", (230, 125, 70), (34, 18, 10), True, True, interact=True,
                    desc="Torn off its track. It will never close again.")

N = len(_TABLE)
WALKABLE = np.array([t["walk"] for t in _TABLE], bool)
TRANSPARENT = np.array([t["see"] for t in _TABLE], bool)
CROUCH_ONLY = np.array([t["crouch"] for t in _TABLE], bool)
INTERACTIVE = np.array([t["interact"] for t in _TABLE], bool)
COVER = np.array([t["cover"] for t in _TABLE], bool)
GRAPHIC = np.array([(t["ch"], t["fg"], t["bg"]) for t in _TABLE], graphic_dt)
DESCRIPTIONS = {i: t["desc"] for i, t in enumerate(_TABLE)}

# what a solid wall-like tile is for generation purposes (furniture never goes on these)
SOLID = ~WALKABLE

# how much a tile muffles sound passing through it (0 = sound can't pass), for the noise map
SOUND_COST = np.ones(N, np.int32) * 0
SOUND_COST[WALKABLE] = 1
for _t in (DESK, CRATE, BUNK, TABLE, PLANT, TERMINAL, CONSOLE, GURNEY, CRYO, TANK, PIPES,
           JUNCTION, CONDUIT, SAVE, MEDSTATION, INTERLOCK, REACTOR, REACTOR_CONSOLE, CLAMP_PANEL,
           LOCKER, WINDOW, VENDING):
    SOUND_COST[_t] = 1          # furniture doesn't stop sound
SOUND_COST[DOOR_CLOSED] = 4     # a closed door muffles it a lot
SOUND_COST[WALL] = 9            # bulkheads carry a dull thud a little way
SOUND_COST[TANKAGE] = 9
SOUND_COST[MACHINERY] = 9
for _t in (SHUTTLE_HULL, SHUTTLE_TOP, SHUTTLE_LOW, SHUTTLE_GLASS, BAY_DOOR):
    SOUND_COST[_t] = 9
SOUND_COST[HULL] = 0
SOUND_COST[VOID] = 0


def name(tid: int) -> str:
    return NAMES.get(int(tid), "?")
