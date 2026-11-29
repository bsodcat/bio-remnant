"""Things on the map: the player, the Remnant, custodian drones, loose items and searchable
containers (crew bodies, supply crates).

Every actor has `next_act`, the ship-time tick at which it next gets a turn; the engine's
scheduler always runs whoever is due soonest (see engine.Engine.advance). 10 ticks = 1 second.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import colors as C
from .items import ITEMS


@dataclass
class Entity:
    x: int
    y: int
    ch: str = "?"
    fg: tuple = C.WHITE
    name: str = "thing"


@dataclass
class Item(Entity):
    kind: str = "medkit"
    qty: int = 1

    @classmethod
    def make(cls, kind: str, x: int, y: int, qty: int = 1) -> "Item":
        d = ITEMS[kind]
        return cls(x, y, d.ch, d.fg, d.name, kind=kind, qty=qty)


@dataclass
class Container(Entity):
    """Something you can search with E: a body, a supply cache. Items inside are (kind, qty)."""
    contents: list = field(default_factory=list)
    searched: bool = False
    note: tuple | None = None       # (title, body) datapad entry found here
    body: bool = False


@dataclass
class Actor(Entity):
    hp: int = 100
    max_hp: int = 100
    next_act: int = 0
    alive: bool = True


@dataclass
class Player(Actor):
    stance: str = "walk"            # "walk" | "sneak"
    running: bool = False           # this turn's move is a sprint (Shift)
    stamina: float = 100.0
    breath: float = 100.0
    holding_breath: bool = False
    hidden_in: tuple | None = None  # locker position while hiding
    out_of: tuple | None = None     # where to step back to when leaving the locker
    in_vent: bool = False
    flashlight: bool = False
    battery: float = 100.0          # flashlight + tracker + baton
    tracker_up: bool = False
    fuel: int = 0
    inventory: dict = field(default_factory=dict)   # kind -> qty
    facing: tuple = (1, 0)
    last_noise: int = 0             # loudness of your last action (HUD meter)
    visibility: float = 0.0         # how visible you are right now (HUD meter)

    def has(self, kind: str) -> bool:
        return self.inventory.get(kind, 0) > 0

    def add(self, kind: str, qty: int = 1) -> None:
        self.inventory[kind] = self.inventory.get(kind, 0) + qty

    def take(self, kind: str, qty: int = 1) -> bool:
        if self.inventory.get(kind, 0) < qty:
            return False
        self.inventory[kind] -= qty
        if self.inventory[kind] <= 0:
            del self.inventory[kind]
        return True

    @property
    def crouched(self) -> bool:
        return self.stance == "sneak"


# The Remnant's moods (see ai.py)
ROAM, INVESTIGATE, HUNT, SEARCH, RETREAT, AWAY = "roam", "investigate", "hunt", "search", "retreat", "away"


@dataclass
class Alien(Actor):
    deck: str = "B"
    layer: int = 1                  # 0 on the deck, 1 in the ducts
    state: str = ROAM
    target: tuple | None = None     # (layer, x, y)
    path: list = field(default_factory=list)
    suspicion: float = 0.0          # 0..100: at 100 it hunts
    last_known: tuple | None = None
    linger: int = 0                 # turns left standing about (sniffing, listening)
    until: int = 0                  # tick when the current state times out
    search_spots: list = field(default_factory=list)
    saw_hide: bool = False          # watched you climb into that locker
    arrive_at: int = 0              # AWAY: tick it reaches the player's deck
    heard_at: int = 0
    menace: float = 0.0             # the director's pressure gauge
    moved: bool = False             # for the motion tracker
    bashing: bool = False           # this turn was a blow on a door


@dataclass
class Drone(Actor):
    waypoints: list = field(default_factory=list)
    wp: int = 0
    state: str = "patrol"           # patrol | hostile | return
    stunned_until: int = 0
    last_seen: tuple | None = None
    path: list = field(default_factory=list)
    lost: int = 0
    moved: bool = False
    spoke_at: int = 0
    script: int = -1                # which lore.CUSTODIAN_SCRIPTS it is reciting this chase
    line: int = 0                   # next line of it
