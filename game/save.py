"""Saving happens only at emergency comm stations (☼), the way survival horror should.

The whole Engine is pickled and zlib-compressed. Decks drop their tcod caches (pathfinding
graph, light maps, noise generator) when pickled and rebuild them on first use.
"""
from __future__ import annotations

import pickle
import zlib

from .config import data_dir

MAGIC = b"BIOR1"


def path():
    return data_dir() / "station.sav"


def exists() -> bool:
    return path().exists()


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
