"""Auto-scroll for text that doesn't fit, so nothing is ever just cut off.

Text slides to its end, waits, slides back, waits. A leading log timestamp ("2291.219 23:55")
stays put while the title after it moves.
"""
from __future__ import annotations

import re
import time

CHAR_SECONDS = 0.16         # sideways: one character
LINE_SECONDS = 1.4          # up and down: one line
PAUSE = 1.4                 # rest at each end

clock = time.monotonic      # tests swap this
_STAMP = re.compile(r"^\d{4}\.\d{3} (?:\d\d:\d\d )?")


def offset(span: int, step: float, t: float) -> int:
    """How far along (0..span) a bouncing scroll is at time t."""
    if span <= 0:
        return 0
    travel = span * step
    phase = t % (2 * (PAUSE + travel))
    if phase < PAUSE:
        return 0
    if phase < PAUSE + travel:
        return min(span, int((phase - PAUSE) / step))
    if phase < 2 * PAUSE + travel:
        return span
    return max(0, span - int((phase - 2 * PAUSE - travel) / step))


def marquee(text: str, width: int) -> str:
    """`text` in at most `width` cells, sliding if it's longer."""
    if len(text) <= width:
        return text
    if width <= 0:
        return ""
    stamp = _STAMP.match(text)
    fixed = stamp.group() if stamp and width - len(stamp.group()) >= 8 else ""
    rest, room = text[len(fixed):], width - len(fixed)
    i = offset(len(rest) - room, CHAR_SECONDS, clock())
    return fixed + rest[i:i + room]


def window(lines: list, height: int) -> list:
    """The `height` lines to show of `lines`, rolling if there are more."""
    if len(lines) <= height:
        return lines
    i = offset(len(lines) - height, LINE_SECONDS, clock())
    return lines[i:i + max(0, height)]
