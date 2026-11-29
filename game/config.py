"""Settings (a JSON file) and where saves live.

Everything goes in %APPDATA%/BIO-REMNANT on Windows (~/.bio-remnant elsewhere). Tests point
DIR_OVERRIDE at a temporary folder so they never touch the real files.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

DIR_OVERRIDE: Path | None = None


def data_dir() -> Path:
    if DIR_OVERRIDE is not None:
        path = DIR_OVERRIDE
    elif os.environ.get("APPDATA"):
        path = Path(os.environ["APPDATA"]) / "BIO-REMNANT"
    else:
        path = Path.home() / ".bio-remnant"
    path.mkdir(parents=True, exist_ok=True)
    return path


DIFFICULTIES = ["Survivor", "Hardened", "Nightmare"]
# what the player reads; the names above are what saves and settings store
DIFFICULTY_LABELS = {"Survivor": "Survivor (Easy)", "Hardened": "Hardened (Medium)",
                     "Nightmare": "Nightmare (Difficult)"}


@dataclass
class Settings:
    fullscreen: bool = False
    maximized: bool = True          # open the window maximised
    font: str = "Classic Console"  # a face from fonts.faces(); old "8x16 pixel" values are migrated
    font_size: int = 16             # cell height for TrueType faces
    font_scale: int = 1             # whole-number zoom for bitmap faces
    pixel_perfect: bool = False     # integer scaling only (sharper, with black borders)
    flicker: bool = True            # damaged lights flicker, the CRT shimmers
    music_volume: int = 60          # percent
    sfx_volume: int = 80            # percent
    crt: bool = False               # CRT-Royale-style shader (scanlines, mask, bloom, curve)
    screen_shake: bool = True
    alarm_flash: bool = True        # self-destruct klaxon: pulsing red wash, blinking timer and @
    tooltips: bool = True           # describe what's under the mouse
    autowalk_stop: bool = True      # stop auto-walking when something is seen or heard
    difficulty: str = DIFFICULTIES[1]
    map_names: bool = True          # room names written on the deck map (N toggles)
    pad_binds: dict = field(default_factory=dict)   # controller: action -> button (gamepad.ACTIONS)

    @classmethod
    def load(cls) -> "Settings":
        try:
            raw = json.loads((data_dir() / "settings.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        known = {f.name for f in fields(cls)}
        out = cls(**{k: v for k, v in raw.items() if k in known})
        if out.difficulty not in DIFFICULTIES:
            out.difficulty = DIFFICULTIES[1]
        return out

    def save(self) -> None:
        try:
            (data_dir() / "settings.json").write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        except OSError:
            pass
