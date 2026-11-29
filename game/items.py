"""The item catalogue. Behaviour for using items lives in engine.Engine.use_item; this file is
just data so the UI, generation and engine all agree on names and glyphs."""
from __future__ import annotations

from dataclasses import dataclass

from . import colors as C


@dataclass(frozen=True)
class ItemDef:
    name: str
    ch: str
    fg: tuple
    desc: str
    key: bool = False        # quest/tool item: never consumed, can't be dropped
    use: str = ""            # "" | "self" | "throw" | "aim" | "melee"
    quick: int = 0           # hotbar slot 1..6 (0 = none)


ITEMS: dict[str, ItemDef] = {
    "splicer": ItemDef("signal splicer", "¥", C.CYAN,
                       "A jury-rigged signal splicer. Lets you hack lockdown doors and crack "
                       "terminal passwords.", key=True),
    "tracker": ItemDef("motion tracker", "◘", C.GOOD,
                       "Pings anything that moves within 18 metres - through walls, through vents. "
                       "Press ⟨tracker⟩ to raise or lower it. It chirps when something's close, and "
                       "chirps carry.", key=True),
    "amber_card": ItemDef("amber keycard", "▪", C.AMBER,
                          "Level-2 security card. Opens amber-coded doors.", key=True),
    "red_card": ItemDef("red keycard", "▪", C.RED,
                        "Command-level card. Opens red-coded doors.", key=True),
    "fuse": ItemDef("launch fuse", "≡", (255, 200, 120),
                    "A heavy ceramic fuse rated for the shuttle's launch clamps.", key=True),
    "medkit": ItemDef("trauma kit", "+", C.HP,
                      "Restores 45 health. Takes a few seconds to apply.", use="self", quick=4),
    "battery": ItemDef("power cell", "■", C.STAMINA,
                       "Recharges your flashlight, tracker and stun baton by 50%.", use="self"),
    "noisemaker": ItemDef("noisemaker", "♪", C.WARN,
                          "A wind-up alarm. Throw it and it shrieks for a few seconds. "
                          "Things come to look.", use="throw", quick=1),
    "flare": ItemDef("flare", "¡", (255, 90, 60),
                     "A bright magnesium flare. Lights an area, and draws attention.",
                     use="throw", quick=2),
    "emp": ItemDef("EMP charge", "∆", C.CYAN,
                   "Throwable pulse charge. Shuts down custodian drones for a while and kills "
                   "lights nearby.", use="throw", quick=3),
    "flamer": ItemDef("flamethrower", "Ψ", (255, 120, 40),
                      "Improvised flamethrower. A burst drives the Remnant off - for a while. "
                      "Uses 20 fuel per burst.", key=True, use="aim", quick=5),
    "fuel": ItemDef("fuel canister", "♦", (255, 140, 60), "Flamethrower fuel (+30).", use="self"),
    "baton": ItemDef("stun baton", "/", C.INFO,
                     "Shock prod. Stuns a custodian drone you're next to. Useless against the "
                     "Remnant. Each jolt uses 25% charge.", key=True, use="melee", quick=6),
}

QUICK_SLOTS = {d.quick: k for k, d in ITEMS.items() if d.quick}

# random loot by deck: (kind, weight)
LOOT = {
    "A": [("medkit", 3), ("battery", 3), ("noisemaker", 3), ("flare", 2), ("fuel", 1)],
    "B": [("medkit", 2), ("battery", 3), ("noisemaker", 3), ("flare", 2), ("emp", 2), ("fuel", 2)],
    "C": [("medkit", 2), ("battery", 2), ("noisemaker", 2), ("flare", 3), ("emp", 2), ("fuel", 3)],
}


def name(kind: str, qty: int = 1) -> str:
    d = ITEMS[kind]
    return d.name if qty == 1 else f"{d.name} x{qty}"
