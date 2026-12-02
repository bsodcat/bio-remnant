"""Saving happens only at emergency comm stations (☼), the way survival horror should.

The whole Engine is pickled and zlib-compressed. Decks drop their tcod caches (pathfinding
graph, light maps, noise generator) when pickled and rebuild them on first use.
"""
from __future__ import annotations

import pickle
import shutil
import zlib
from datetime import datetime

from .config import data_dir, user_dir

MAGIC = b"BIOR1"


def path():
    """saves/station.sav next to the game. A save from before 0.7.0 (in the data folder) is
    copied over the first time, and the old file is left where it was."""
    new = user_dir("saves") / "station.sav"
    if not new.exists():
        old = data_dir() / "station.sav"
        if old.exists() and old != new:
            try:
                shutil.copy2(old, new)          # keeps the date shown under Continue
            except OSError:
                return old
    return new


def exists() -> bool:
    return path().exists()


def saved_label() -> str | None:
    """When the save was written, by the system clock: 'Nov 28, 2026  7:20 PM'. Only saving
    writes the file, so its modification time is the last save (older saves have it too)."""
    try:
        t = datetime.fromtimestamp(path().stat().st_mtime)
    except (OSError, OverflowError, ValueError):
        return None
    return f"{t:%b} {t.day}, {t.year}  {t.hour % 12 or 12}:{t.minute:02d} {'PM' if t.hour >= 12 else 'AM'}"


def save(engine) -> bool:
    try:
        engine.stats["saves"] += 1
        blob = MAGIC + zlib.compress(pickle.dumps(engine, protocol=pickle.HIGHEST_PROTOCOL), 6)
        tmp = path().with_suffix(".tmp")
        tmp.write_bytes(blob)
        tmp.replace(path())
        return True
    except Exception:
        return False


def load():
    try:
        blob = path().read_bytes()
        if not blob.startswith(MAGIC):
            return None
        engine = pickle.loads(zlib.decompress(blob[len(MAGIC):]))
        engine.requests = []
        engine.ripples = []
        engine.update_fov()
        return engine
    except Exception:
        return None


def delete() -> None:
    try:
        path().unlink()
    except OSError:
        pass
