"""Saving happens only at emergency comm stations (☼), the way survival horror should.

The whole Engine is pickled and zlib-compressed. Decks drop their tcod caches (pathfinding
graph, light maps, noise generator) when pickled and rebuild them on first use.

The file is MAGIC + the playthrough's run id (32 hex chars) + the compressed pickle, so the
death screen can tell whether the save belongs to the run that just died without unpickling
it. Saves from before run ids (OLD_MAGIC, no id) count as the run LEGACY.
"""
from __future__ import annotations

import pickle
import shutil
import zlib
from datetime import datetime

from .config import data_dir, user_dir

MAGIC = b"BIOR2"
OLD_MAGIC = b"BIOR1"
ID_LEN = 32
LEGACY = "legacy"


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
        rid = run_of(engine).encode("ascii").ljust(ID_LEN)[:ID_LEN]
        blob = MAGIC + rid + zlib.compress(pickle.dumps(engine, protocol=pickle.HIGHEST_PROTOCOL), 6)
        tmp = path().with_suffix(".tmp")
        tmp.write_bytes(blob)
        tmp.replace(path())
        return True
    except Exception:
        return False


def load():
    try:
        blob = path().read_bytes()
        if blob.startswith(MAGIC):
            body = blob[len(MAGIC) + ID_LEN:]
        elif blob.startswith(OLD_MAGIC):
            body = blob[len(OLD_MAGIC):]
        else:
            return None
        engine = pickle.loads(zlib.decompress(body))
        if not hasattr(engine, "run_id"):              # pickled before run ids
            engine.run_id = LEGACY
        engine.requests = []
        engine.ripples = []
        engine.update_fov()
        return engine
    except Exception:
        return None


def run_of(engine) -> str:
    return getattr(engine, "run_id", LEGACY)


def saved_run() -> str | None:
    """The run id of the playthrough that wrote the save, or None with no (readable) save."""
    try:
        with path().open("rb") as f:
            head = f.read(len(MAGIC) + ID_LEN)
    except OSError:
        return None
    if head.startswith(MAGIC) and len(head) == len(MAGIC) + ID_LEN:
        return head[len(MAGIC):].decode("ascii", "replace").strip()
    if head.startswith(OLD_MAGIC):
        return LEGACY
    return None


def belongs_to(engine) -> bool:
    """Is there a save, written by this playthrough? A new game, or a restart of the same ship,
    has none of its own until it reaches a comm station, even if an older run's save is there."""
    return saved_run() == run_of(engine)


def delete() -> None:
    try:
        path().unlink()
    except OSError:
        pass
