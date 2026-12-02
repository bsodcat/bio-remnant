"""Settings (a JSON file) and where saves live.

Settings and crash.log go in %APPDATA%/BIO-REMNANT on Windows (~/.bio-remnant elsewhere).
The player's own folders sit next to the game (the exe, or main.py when run from source):

    saves/      station.sav
    textures/   map texture packs (a folder of .png images each, Options > Display)
    fonts/      extra fonts

If that spot isn't writable (say, Program Files) they fall back to the data folder. Tests
point DIR_OVERRIDE at a temporary folder so they never touch the real files.
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

DIR_OVERRIDE: Path | None = None
USER_FOLDERS = ("saves", "textures", "fonts")


def data_dir() -> Path:
    if DIR_OVERRIDE is not None:
        path = DIR_OVERRIDE
    elif os.environ.get("APPDATA"):
        path = Path(os.environ["APPDATA"]) / "BIO-REMNANT"
    else:
        path = Path.home() / ".bio-remnant"
    path.mkdir(parents=True, exist_ok=True)
    return path


def game_dir() -> Path:
    """Where the game lives: the exe's folder, or the project root when run from source."""
    if DIR_OVERRIDE is not None:
        return DIR_OVERRIDE
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


_USER_DIRS: dict = {}


def user_dir(name: str) -> Path:
    """saves / textures / fonts next to the game, created on first use; the data folder if
    the game's folder is read-only."""
    key = (name, DIR_OVERRIDE)
    if key in _USER_DIRS and _USER_DIRS[key].is_dir():
        return _USER_DIRS[key]
    found = data_dir()
    for base in (game_dir(), data_dir()):
        path = base / name
        try:
            path.mkdir(parents=True, exist_ok=True)
            probe = path / ".write-test"
            probe.write_bytes(b"")
            probe.unlink()
            found = path
            break
        except OSError:
            continue
    _USER_DIRS[key] = found
    return found


def make_user_folders() -> None:
    """Create the player's folders at startup, so they're there to drop things into."""
    for name in USER_FOLDERS:
        user_dir(name)


# Options > Display > Texture colours: whether the game colours the pack's images
#   game  tinted by the game's palette and lighting (draw the images white / grey)
#   lit   the images' own colours, darkened by the lighting (and remembered cells dimmed)
#   flat  the images' own colours, full brightness where you can see (remembered cells dimmed)
TEXTURE_COLORS = {"game": "Game tint", "lit": "Own + lighting", "flat": "Own, unlit"}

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
    texture: str = ""               # map texture pack (a folder in textures/), "" = the font
    texture_colors: str = "game"    # how textures are coloured: TEXTURE_COLORS
    pixel_perfect: bool = False     # integer scaling only (sharper, with black borders)
    smooth_scaling: bool = False    # bilinear filtering when the picture is stretched to the window
                                    # (off = nearest neighbour: crisp pixels at every size)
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
    zoom: int = 1                   # map zoom, 1-4 (mouse wheel over the map; 0 resets)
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
