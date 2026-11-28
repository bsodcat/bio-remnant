"""Crash reports: write crash.log with enough context to act on, then tell the player.

main.py wraps the game in `handle()`. The log starts with a header (game version, time, OS,
Python/tcod, exe or source, a few settings, and where in the game you were), then the traceback.
On Windows a message box says where the log is and offers to open the folder - the exe has no
console, so without it a crash just looks like the window vanishing.
"""
from __future__ import annotations

import datetime
import os
import platform
import sys
import traceback
from pathlib import Path

from . import NAME, __version__, config

ITCH_URL = "https://bsodcat.itch.io/bio-remnant"
ISSUES_URL = "https://github.com/bsodcat/bio-remnant/issues"

app = None          # main.py sets this once the App exists, so the report can say where you were


def _safe(fn) -> str:
    try:
        return str(fn())
    except Exception as e:                            # a report must never crash itself
        return f"? ({type(e).__name__})"


def header() -> list[str]:
    import tcod
    lines = [
        f"{NAME} v{__version__} crash report",
        f"Time:     {datetime.datetime.now().astimezone():%Y-%m-%d %H:%M:%S %Z}",
        f"Build:    {'exe' if getattr(sys, 'frozen', False) else 'source'}",
        f"OS:       {_safe(platform.platform)}",
        f"Python:   {_safe(platform.python_version)}   python-tcod {_safe(lambda: tcod.__version__)}",
    ]
    a = app
    if a is not None:
        s = getattr(a, "settings", None)
        if s is not None:
            lines.append("Settings: " + _safe(lambda: f"font={s.font} size={s.font_size} scale={s.font_scale} "
                                                       f"crt={s.crt} fullscreen={s.fullscreen} "
                                                       f"pixel_perfect={s.pixel_perfect}"))
        lines.append("Screen:   " + _safe(lambda: " > ".join(type(st).__name__ for st in a.stack) or "none"))
        e = getattr(a, "engine", None)
        if e is not None:
            lines.append("Game:     " + _safe(lambda: f"seed={e.seed} difficulty={e.difficulty} "
                                                       f"deck={e.deck_letter} ship time={e.clock()}"))
    return lines


def write_report(tb: str) -> Path | None:
    """Writes crash.log; returns its path, or None if it couldn't be written."""
    text = "\n".join(header()) + "\n\n" + tb
    try:
        log = config.data_dir() / "crash.log"
        log.write_text(text, encoding="utf-8")
        return log
    except OSError:
        return None


def show_dialog(log: Path | None) -> None:
    """Windows message box; Yes opens the folder with crash.log selected."""
    if os.name != "nt":
        return
    import ctypes
    import subprocess
    if log is not None:
        msg = (f"{NAME} crashed. Sorry about that.\n\n"
               f"A crash report was saved to:\n{log}\n\n"
               f"Please send it, with a note on what you were doing, as a comment on the itch.io page "
               f"or a GitHub issue:\n{ITCH_URL}\n{ISSUES_URL}\n\n"
               f"Open the folder now?")
        flags = 0x04 | 0x10 | 0x10000          # MB_YESNO | MB_ICONERROR | MB_SETFOREGROUND
    else:
        msg = (f"{NAME} crashed, and the crash report couldn't be saved.\n\n"
               f"Please report what you were doing at:\n{ISSUES_URL}")
        flags = 0x00 | 0x10 | 0x10000          # MB_OK
    try:
        answer = ctypes.windll.user32.MessageBoxW(None, msg, f"{NAME} crashed", flags)
        if log is not None and answer == 6:    # IDYES
            subprocess.Popen(["explorer", "/select,", str(log)])
    except Exception:
        pass


def handle() -> Path | None:
    """Call from inside `except`: write the report, print it, show the dialog."""
    tb = traceback.format_exc()
    log = write_report(tb)
    traceback.print_exc()
    show_dialog(log)
    return log
