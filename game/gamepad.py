"""Controller support: pad input becomes the key presses screens already handle.

main.py feeds every event to Gamepad.translate() and calls Gamepad.update() once a frame; both
return ordinary events to dispatch to the top screen. What a button means depends on which
screen that is (see ACTIONS, MENU and PAD_BUTTONS below). In game the buttons can be remapped
(Options > Controller buttons). A screen with an on_pad(name, pressed) method sees raw button
names first and can swallow them (the radial menu, button capture).

tcod: tcod.sdl.joystick (SDL3 gamepads), tcod.event.ControllerButton / ControllerAxis /
ControllerDevice.
"""
from __future__ import annotations

import math

import tcod.event
import tcod.sdl.joystick
from tcod.event import KeySym, Modifier
from tcod.sdl.joystick import ControllerAxis as Axis
from tcod.sdl.joystick import ControllerButton as Btn

DEAD_ON, DEAD_OFF = 0.55, 0.35     # left stick: push past ON to engage, fall under OFF to let go
TRIGGER_ON = 0.5
SETTLE = 0.06                      # wait this long so two d-pad presses can make a diagonal
REPEAT_DELAY, REPEAT_RATE = 0.50, 0.13      # a normal press is up to ~half a second: one step
SCROLL_RATE = 0.08                 # right stick

ARROWS = {(0, -1): KeySym.UP, (0, 1): KeySym.DOWN, (-1, 0): KeySym.LEFT, (1, 0): KeySym.RIGHT}
DIAGONALS = {(-1, -1): KeySym.KP_7, (1, -1): KeySym.KP_9, (-1, 1): KeySym.KP_1, (1, 1): KeySym.KP_3}
DPAD = {Btn.DPAD_UP: (0, -1), Btn.DPAD_DOWN: (0, 1), Btn.DPAD_LEFT: (-1, 0), Btn.DPAD_RIGHT: (1, 0)}

# menus, dialogs and anything not listed below
MENU = {Btn.A: KeySym.RETURN, Btn.B: KeySym.ESCAPE, Btn.START: KeySym.ESCAPE,
        Btn.LEFTSHOULDER: KeySym.PAGEUP, Btn.RIGHTSHOULDER: KeySym.PAGEDOWN}
# screen class name -> changes to MENU
PAD_BUTTONS = {
    "TitleScreen": {Btn.B: None, Btn.START: None},            # Esc quits there: too easy to hit
    "MapScreen": {Btn.LEFTSHOULDER: KeySym.LEFT, Btn.RIGHTSHOULDER: KeySym.RIGHT, Btn.Y: KeySym.N},
}

# Bindable buttons, by the names saved in settings.json. The d-pad and Start are fixed.
BUTTONS = {"A": Btn.A, "B": Btn.B, "X": Btn.X, "Y": Btn.Y, "LB": Btn.LEFTSHOULDER, "RB": Btn.RIGHTSHOULDER,
           "LT": None, "RT": None, "L3": Btn.LEFTSTICK, "R3": Btn.RIGHTSTICK, "BACK": Btn.BACK}
NAMES = {b: n for n, b in BUTTONS.items() if b is not None}

# id: (label, key sent to the game screen, default button)
ACTIONS = {
    "interact": ("Interact", KeySym.E, "A"),
    "wait": ("Wait one second", KeySym.SPACE, "B"),
    "skip": ("Skip 10 seconds", KeySym.Z, "R3"),
    "crouch": ("Crouch / stand", KeySym.C, "X"),
    "flashlight": ("Flashlight", KeySym.F, "Y"),
    "tracker": ("Motion tracker", KeySym.T, "LB"),
    "breath": ("Hold breath", KeySym.H, "RB"),
    "wheel": ("Radial menu", None, "LT"),
    "run": ("Run (hold)", None, "RT"),
    "map": ("Map", KeySym.M, "BACK"),
    "door": ("Close door", KeySym.X, "L3"),
    "inventory": ("Inventory", KeySym.I, ""),
    "datapads": ("Datapads", KeySym.L, ""),
    "objectives": ("Objectives", KeySym.O, ""),
}


def bindings(settings) -> dict:
    """action -> button name ('' = unbound): the defaults, then whatever the player saved."""
    out = {a: d for a, (_, _, d) in ACTIONS.items()}
    saved = getattr(settings, "pad_binds", None)
    if isinstance(saved, dict):
        out.update({a: b for a, b in saved.items() if a in out and (b == "" or b in BUTTONS)})
    return out


def rebind(settings, action: str, button: str) -> None:
    """Give `action` a button. Whatever had it takes the old one, so nothing doubles up."""
    binds = bindings(settings)
    for other, has in binds.items():
        if has == button and other != action:
            binds[other] = binds[action]
    binds[action] = button
    settings.pad_binds = binds
DIAGONAL_SCREENS = {"GameScreen", "TargetingScreen"}
PADDED = {"KeypadScreen": (3,), "CipherHack": (6, 2)}         # on-screen buttons per row


def key(sym: KeySym, mod: Modifier = Modifier.NONE) -> tcod.event.KeyDown:
    return tcod.event.KeyDown(scancode=tcod.event.Scancode(0), sym=sym, mod=mod, pressed=True)


class Gamepad:
    def __init__(self, settings=None):
        self.settings = settings
        self.active = False             # the controller was used last (hints.py)
        self.locked = False             # ignore directions until they're let go (a menu just closed)
        self.down: set = set()          # names of the buttons and triggers held
        self.right = [0.0, 0.0]         # right stick, for aiming the radial menu
        self.pads: list = []            # GameController objects; SDL closes them if dropped
        self.dpad: set = set()
        self.stick = [0.0, 0.0]
        self.stick_dir = (0, 0)
        self.right_y = 0.0
        self.triggers = {Axis.TRIGGERLEFT: False, Axis.TRIGGERRIGHT: False}
        self.held = (0, 0)              # direction currently pushed
        self.timer = 0.0
        self.fired = False
        self.scroll_timer = 0.0
        try:
            tcod.sdl.joystick.init()
            self.refresh()
            self.ok = True
        except Exception as exc:        # no controller support is never a reason not to start
            print(f"gamepad: unavailable ({exc})")
            self.ok = False

    def refresh(self) -> None:
        self.pads = tcod.sdl.joystick.get_controllers()
        self.release()

    def release(self) -> None:
        self.dpad.clear()
        self.stick = [0.0, 0.0]
        self.stick_dir = self.held = (0, 0)
        self.right_y = 0.0
        self.right = [0.0, 0.0]
        self.triggers = dict.fromkeys(self.triggers, False)
        self.down.clear()
        self.locked = False

    def names(self) -> list[str]:
        """What's plugged in, for the Options screen."""
        return [p.joystick.name for p in self.pads]

    def hold_off(self) -> None:
        """Don't walk off with a stick that was being used to aim a menu."""
        self.locked = True
        self.held = (0, 0)

    def aim(self) -> tuple[float, float]:
        """Whichever stick is pushed furthest, or (0, 0) inside the dead zone."""
        best = max((self.stick, self.right), key=lambda s: math.hypot(*s))
        return (best[0], best[1]) if math.hypot(*best) >= DEAD_ON else (0.0, 0.0)

    # ------------------------------------------------------------------ events
    def translate(self, event, screen) -> list:
        """The events to dispatch in place of `event` (non-controller events pass through)."""
        if not self.ok:
            return [event]
        self.note_device(event)
        if isinstance(event, tcod.event.ControllerDevice):
            self.refresh()
            self.active = self.active and bool(self.pads)
            return []
        if isinstance(event, tcod.event.ControllerButton):
            if event.button in DPAD:
                (self.dpad.add if event.pressed else self.dpad.discard)(event.button)
                if event.pressed and hasattr(screen, "on_dpad"):
                    screen.on_dpad(self.direction())
                return self.steer(screen)
            return self.button(event.button, event.pressed, screen)
        if isinstance(event, tcod.event.ControllerAxis):
            return self.axis(event.axis, max(-1.0, event.value / 32767), screen)
        if isinstance(event, tcod.event.ControllerEvent):
            return []
        return [event]

    def note_device(self, event) -> None:
        """Remember whether the pad or the keyboard / mouse was used last."""
        if isinstance(event, tcod.event.ControllerButton) and event.pressed \
                or isinstance(event, tcod.event.ControllerAxis) and abs(event.value) > DEAD_ON * 32767:
            self.active = True
        elif isinstance(event, (tcod.event.MouseButtonDown, tcod.event.MouseWheel)) \
                or isinstance(event, tcod.event.KeyDown) and event.scancode:      # ours have none
            self.active = False

    def axis(self, axis, value: float, screen) -> list:
        if axis in (Axis.LEFTX, Axis.LEFTY):
            self.stick[0 if axis == Axis.LEFTX else 1] = value
            x, y = self.stick
            size = math.hypot(x, y)
            if size >= DEAD_ON or (size >= DEAD_OFF and self.stick_dir != (0, 0)):
                octant = round(math.atan2(y, x) / (math.pi / 4)) % 8
                self.stick_dir = ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1))[octant]
            else:
                self.stick_dir = (0, 0)
            return self.steer(screen)
        if axis == Axis.RIGHTX:
            self.right[0] = value
        elif axis == Axis.RIGHTY:
            self.right[1] = value
            if abs(value) < DEAD_ON:
                self.right_y = 0.0
            else:
                if not self.right_y:
                    self.scroll_timer = 0.0
                self.right_y = value
        elif axis in self.triggers:
            down = value >= TRIGGER_ON
            was, self.triggers[axis] = self.triggers[axis], down
            if down != was:
                return self.button("LT" if axis == Axis.TRIGGERLEFT else "RT", down, screen)
        return []

    def button(self, button, pressed: bool, screen) -> list:
        name = button if isinstance(button, str) else NAMES.get(button)
        if name is not None:
            (self.down.add if pressed else self.down.discard)(name)
        if hasattr(screen, "on_pad"):
            if screen.on_pad(name or ("START" if button == Btn.START else ""), pressed):
                return []
        return self.press(button, screen) if pressed else []

    def press(self, button, screen) -> list:
        name = type(screen).__name__
        binds = bindings(self.settings)
        pressed = button if isinstance(button, str) else NAMES.get(button)
        if name == "GameScreen":
            if button == Btn.START:
                return [key(KeySym.ESCAPE)]
            action = next((a for a, b in binds.items() if b == pressed), None)
            if action == "wheel":
                from .ui.padscreens import RadialMenu
                screen.app.push(RadialMenu(screen.app, self, screen))
                return []
            sym = ACTIONS[action][1] if action else None
            return [key(sym)] if sym is not None else []
        if name == "MapScreen" and pressed == binds["map"]:
            return [key(KeySym.M)]
        if name == "InventoryScreen" and pressed == binds["inventory"]:
            return [key(KeySym.I)]
        if name in PADDED:
            if button == Btn.A:
                if screen.done and name == "CipherHack":
                    return [key(KeySym.RETURN)]
                if screen.hot is not None:
                    screen.press(screen.hot)
                return []
            if button == Btn.X:
                return [key(KeySym.BACKSPACE)]
            if button == Btn.Y:
                return [key(KeySym.RETURN)]
        if name == "ConduitPuzzle" and button == Btn.X:
            return [key(KeySym.RETURN, Modifier.LSHIFT)]          # rotate the other way
        if name == "TargetingScreen" and button == Btn.X:
            return [key(KeySym.ESCAPE)]
        sym = {**MENU, **PAD_BUTTONS.get(name, {})}.get(button)
        return [key(sym)] if sym is not None else []

    # ------------------------------------------------------------------ directions
    def direction(self) -> tuple[int, int]:
        if self.dpad:
            x = sum(DPAD[b][0] for b in self.dpad)
            y = sum(DPAD[b][1] for b in self.dpad)
            return x, y
        return self.stick_dir

    def steer(self, screen) -> list:
        """A direction changed. Nothing fires until it has settled (see update), except a tap
        that's already been released."""
        new = self.direction()
        if self.locked:
            self.locked = new != (0, 0)
            return []
        if new == self.held:
            return []
        out = []
        if new == (0, 0):
            if not self.fired:
                out = self.move(self.held, screen)
        else:
            # letting go of one half of a diagonal mustn't count as a fresh press
            partial = self.fired and all(n in (0, h) for n, h in zip(new, self.held))
            self.timer = REPEAT_DELAY if partial else SETTLE
            self.fired = partial
        self.held = new
        return out

    def move(self, direction, screen) -> list:
        if direction == (0, 0) or screen is None or hasattr(screen, "on_dpad") or getattr(screen, "listening", None):
            return []
        name = type(screen).__name__
        if name in PADDED and not screen.done:
            self.move_hot(screen, PADDED[name], direction)
            return []
        running = name == "GameScreen" and bindings(self.settings)["run"] in self.down
        mod = Modifier.LSHIFT if running else Modifier.NONE
        if direction in ARROWS:
            return [key(ARROWS[direction], mod)]
        if name in DIAGONAL_SCREENS:
            return [key(DIAGONALS[direction], mod)]
        dx, dy = direction                                        # menus: take the vertical part
        return [key(ARROWS[(0, dy)] if dy else ARROWS[(dx, 0)])]

    @staticmethod
    def move_hot(screen, widths, direction) -> None:
        """Move the highlight around a keypad's on-screen buttons."""
        keys = [b.key for b in screen.buttons]
        rows, i = [], 0
        while i < len(keys):
            w = widths[min(len(rows), len(widths) - 1)]
            rows.append(keys[i:i + w])
            i += w
        if screen.hot not in keys:
            screen.hot = keys[0]
            return
        r = next(n for n, row in enumerate(rows) if screen.hot in row)
        c = rows[r].index(screen.hot)
        dx, dy = direction
        if dy:
            r = (r + dy) % len(rows)
            c = min(c, len(rows[r]) - 1)
        else:
            c = (c + dx) % len(rows[r])
        screen.hot = rows[r][c]

    # ------------------------------------------------------------------ per frame
    def update(self, dt: float, screen) -> list:
        """Held directions repeating, and right-stick scrolling."""
        if not self.ok or screen is None:
            return []
        name = type(screen).__name__
        if name in PADDED and screen.hot is None and self.pads:
            screen.hot = screen.buttons[0].key                    # show where A will press
        out = []
        if self.held != (0, 0):
            self.timer -= dt
            if self.timer <= 0:
                out += self.move(self.held, screen)
                self.timer = REPEAT_RATE if self.fired else REPEAT_DELAY
                self.fired = True
        if self.right_y:
            self.scroll_timer -= dt
            if self.scroll_timer <= 0:
                self.scroll_timer = SCROLL_RATE
                out += self.scroll(1 if self.right_y > 0 else -1, screen)
        return out

    def scroll(self, way: int, screen) -> list:
        name = type(screen).__name__
        if name in ("HelpScreen", "VictoryScreen"):
            return [key(KeySym.DOWN if way > 0 else KeySym.UP)]
        if name in ("DatapadScreen", "TerminalScreen"):
            return [key(KeySym.PAGEDOWN if way > 0 else KeySym.PAGEUP)]
        if name == "AboutScreen":
            screen.view.handle(tcod.event.MouseWheel(x=0, y=-way, flipped=False))
        elif name == "GameScreen":                                # the message log
            screen.log_scroll = max(0, screen.log_scroll - way)
        return []
