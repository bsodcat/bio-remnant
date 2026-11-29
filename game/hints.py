"""Control hints that match what you're holding.

Whatever was used last wins: touch the controller and on-screen hints name its buttons (as
currently mapped); press a key or click and they go back to keyboard and mouse.

Two ways in:
    pick(keyboard_text, pad_text)   for text drawn every frame
    fill("press ⟨interact⟩")        for stored text (the log, item descriptions), filled when
                                    drawn, so old messages follow the current device too
"""
from __future__ import annotations

import re

from .gamepad import ACTIONS, bindings

PAD = None              # the Gamepad (set by main.py); None = keyboard only

# token: what a keyboard player is told
KEYBOARD = {"interact": "E", "crouch": "C", "flashlight": "F", "tracker": "T", "breath": "H",
            "inventory": "I", "datapads": "L", "map": "M", "help": "F1", "move": "arrows / numpad"}
_TOKEN = re.compile(r"⟨(\w+)⟩")


def pad_active() -> bool:
    return PAD is not None and PAD.active


def pick(keyboard: str, pad: str) -> str:
    return pad if pad_active() else keyboard


def button(action: str, settings=None) -> str:
    """The button for an action, as the player knows it. Unbound ones live in the radial menu."""
    binds = bindings(settings if settings is not None else getattr(PAD, "settings", None))
    name = binds.get(action) or ""
    if name:
        return "Back" if name == "BACK" else name
    wheel = binds.get("wheel")
    return f"{wheel} menu" if wheel and action != "wheel" else "(unbound)"


def control(token: str) -> str:
    if not pad_active():
        return KEYBOARD.get(token, token)
    if token == "move":
        return "the D-pad or left stick"
    if token == "help":
        return f"{button('wheel')} menu"
    return button(token)


def fill(text: str) -> str:
    return _TOKEN.sub(lambda m: control(m.group(1)), text) if "⟨" in text else text


def help_section(settings) -> str:
    """The CONTROLLER part of How to Play, with the buttons as they're mapped now."""
    lines = ["{h|CONTROLLER}",
             "  Plug in or pair a pad at any time. On-screen hints show its buttons once you use it, and",
             "  go back to keys when you type or click. {g|Your buttons now:}",
             f"  {{k|{'D-pad / left stick':<20}}} move, including diagonals"]
    for action, (label, _, _) in ACTIONS.items():
        lines.append(f"  {{k|{button(action, settings):<20}}} {label.lower()}")
    wheel = button("wheel", settings)
    lines += [f"  {{k|{'Start':<20}}} pause menu",
              "",
              f"  {{i|Radial menu}}: hold {{k|{wheel}}}, point a stick or the D-pad, let go. Or tap it, point,",
              "  press {k|A}. {k|LB / RB} switch to the page with your quick items. No ship time passes.",
              "  {i|Menus}: {k|A} choose, {k|B} back, {k|LB / RB} page, {k|right stick} scroll long text.",
              "  {i|Puzzles}: D-pad moves, {k|A} presses or rotates, {k|X} deletes or rotates back,",
              "  {k|Y} sends a code, {k|B} leaves.",
              "",
              "  {g|Remap}: {k|Options > Controller > Controller buttons...} Pick an action, then press the",
              "  button you want; if it was taken, the two swap. D-pad, Start and menu A / B are fixed.",
              "  {d|Mouse only}: the examine / context menu, and typing a ship seed (or roll a random one).",
              ""]
    return "\n".join(lines)
