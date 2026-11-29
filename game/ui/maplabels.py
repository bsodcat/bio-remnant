"""Room names for the deck map.

The map is drawn at half height (two deck rows per screen row), so there isn't room for every
name in full. Big places go first; a name may wrap onto two lines or move a row or two, and if
it still can't fit without covering another, it's left to the mouse-hover readout.
"""
from __future__ import annotations

import textwrap

import numpy as np

WRAP = 14           # names longer than the room (and this) break onto two lines


def places(deck) -> list[tuple[str, np.ndarray, np.ndarray]]:
    """(name, xs, ys) of the explored cells of every room and named area, biggest first."""
    found = []
    for room in deck.rooms:
        seen = deck.explored[room.xs, room.ys]
        if seen.any():
            found.append((room.name, room.xs, room.ys, int(seen.sum())))
    for i, name in enumerate(deck.area_names):
        xs, ys = np.nonzero((deck.area_id == i) & (deck.room_id < 0))
        if len(xs) and deck.explored[xs, ys].any():
            found.append((name, xs, ys, int(deck.explored[xs, ys].sum())))
    found.sort(key=lambda p: -len(p[1]))
    return [(name, xs, ys) for name, xs, ys, _ in found]


def place_labels(deck, rows: int, keep=()) -> list[tuple[int, int, str]]:
    """(x, screen row, text) for each line of each label that fits. `keep` cells (the player)
    are never covered."""
    taken = np.zeros((deck.w, rows), bool)
    for x, y in keep:
        taken[max(0, x - 1):x + 2, y:y + 1] = True
    out = []
    for name, xs, ys in places(deck):
        span = int(xs.max() - xs.min()) + 1
        lines = [name] if len(name) <= max(span + 2, WRAP) else textwrap.wrap(name, max(span + 2, WRAP))[:3]
        cx = int(round((int(xs.min()) + int(xs.max())) / 2))
        cy = int(round((int(ys.min()) + int(ys.max())) / 2)) // 2
        top = cy - (len(lines) - 1) // 2
        for dy in (0, -1, 1, -2, 2):
            spots = []
            for i, line in enumerate(lines):
                x = max(0, min(deck.w - len(line), cx - len(line) // 2))
                spots.append((x, top + dy + i, line))
            # a cell of air either side, so neighbouring names don't read as one
            if all(0 <= y < rows and not taken[max(0, x - 1):x + len(t) + 1, y].any() for x, y, t in spots):
                for x, y, t in spots:
                    taken[x:x + len(t), y] = True
                out += spots
                break
    return out
