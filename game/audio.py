"""Music and sound effects.

The sounds are pre-rendered into audio/ by tools/build_audio.py (22.05 kHz WAV, read with the
stdlib `wave` module) and played through tcod's SDL audio: a BasicMixer on the default output,
which resamples to the sound card. No device (tests, a machine without sound) = NullAudio:
everything is a no-op.

Music follows the situation (choose_music), crossfading between looping cues:
    menus           the title strings - and every 5 minutes, a minute of the reactor cue
    exploring       quarantine
    it sees you     chase - drums and a racing lead, in fast (and for a few seconds after)
    it lost you     hunted - the heartbeat, while it searches (held a while longer)
    reactor armed   reactor
    dead            fades out

Sound effects come from two places:
    - the engine queues them while it plays the game (Engine.sfx(name, x, y)); App.update
      drains the queue here, and positional ones are panned and faded by distance from you
    - menus with no game running call Audio.play directly
"""
from __future__ import annotations

import atexit
import math
import time
import wave
import warnings

import numpy as np

from .fonts import resource

RATE = 22050
FADE = 4.0                  # in-game crossfade, seconds
MENU_FADE = 8.0             # the menu's slow fade between the title strings and the reactor
MENU_TITLE = 300.0          # menus: 5 minutes of the title theme...
MENU_REACTOR = 60.0         # ...then a minute of the reactor cue, then back
CHASE_FADE = 1.5            # the chase cue slams in
CHASE_HOLD = 5.0            # keep the chase going this long after it loses sight of you
HUNT_HOLD = 20.0            # then the hunted cue while it searches, this long
HEARING = 32.0              # positional sounds fade out over this many cells


def load_wav(path) -> np.ndarray:
    """A 16-bit WAV as float32: (n,) mono or (n, 2) stereo."""
    with wave.open(str(path), "rb") as w:
        ch, frames = w.getnchannels(), w.readframes(w.getnframes())
    x = np.frombuffer(frames, "<i2").astype(np.float32) / 32768
    return x.reshape(-1, ch) if ch > 1 else x


def choose_music(app, audio, dt: float) -> tuple[str | None, float]:
    """(cue, fade seconds) for what's happening now."""
    eng = app.engine
    if eng is None:                                     # title, new game, options, help
        audio.menu_clock += dt
        phase = audio.menu_clock % (MENU_TITLE + MENU_REACTOR)
        return ("reactor" if phase >= MENU_TITLE else "title"), MENU_FADE
    audio.menu_clock = 0.0
    if eng.dead:
        return None, 2.5
    if eng.ending:
        return "title", MENU_FADE
    if eng.flags.get("armed_at") is not None:
        return "reactor", FADE
    from .ai import HUNT
    a = eng.alien
    if a.deck == eng.deck_letter and a.state == HUNT:
        audio.chase_hold, audio.hunt_hold = CHASE_HOLD, HUNT_HOLD
    elif audio.chase_hold > 0:
        audio.chase_hold = max(0.0, audio.chase_hold - dt)
    else:
        audio.hunt_hold = max(0.0, audio.hunt_hold - dt)
    if audio.chase_hold > 0:
        return "chase", CHASE_FADE
    return ("hunted" if audio.hunt_hold > 0 else "quarantine"), FADE


class NullAudio:
    """No sound device: does nothing (the tests use this)."""
    ok = False

    def play(self, name: str, pan: float = 0.0, gain: float = 1.0) -> None:
        pass

    def close(self) -> None:
        pass

    def update(self, dt: float, app) -> None:
        if app.engine is not None:
            getattr(app.engine, "fx", []).clear()


class Audio(NullAudio):
    def __init__(self, settings):
        self.settings = settings
        self.cache: dict = {}
        self.music: dict = {}              # cue -> {"level", "target", "fade"}
        self.current = "?"
        self.menu_clock = 0.0
        self.hunt_hold = 0.0
        self.chase_hold = 0.0
        self.last: dict = {}               # effect -> time last played (no machine-gunning)
        try:
            import tcod.sdl.audio
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                device = tcod.sdl.audio.get_default_playback().open()           # tcod: SDL audio
                self.mixer = tcod.sdl.audio.BasicMixer(device, frequency=RATE, channels=2)
            self.device = device
            self.ok = True
            atexit.register(self.close)     # or the process never ends: see close()
        except Exception:                  # no audio device: stay silent
            self.ok = False

    def close(self) -> None:
        """Stop the mixer before Python shuts down. The mixer is a Python callback on SDL's
        audio thread; left running, the process hangs after the window closes, still holding
        its audio session."""
        if not self.ok:
            return
        self.ok = False
        try:
            self.mixer.close()
            self.device.close()
        except Exception:
            pass

    def sound(self, kind: str, name: str):
        key = (kind, name)
        if key not in self.cache:
            path = resource("audio", kind, f"{name}.wav")
            self.cache[key] = load_wav(path) if path.exists() else None
        return self.cache[key]

    # ---------------------------------------------------------------- effects
    def play(self, name: str, pan: float = 0.0, gain: float = 1.0) -> None:
        if not self.ok:
            return
        v = gain * self.settings.sfx_volume / 100
        now = time.monotonic()
        if v <= 0.001 or now - self.last.get(name, 0.0) < 0.06:
            return
        snd = self.sound("sfx", name)
        if snd is None:
            return
        self.last[name] = now
        pan = max(-1.0, min(1.0, pan))
        self.mixer.play(snd, volume=(v * min(1.0, 1 - pan), v * min(1.0, 1 + pan)))

    def play_engine_fx(self, eng) -> None:
        """Play (and clear) what the engine queued: positional sounds are panned left/right by
        where they are relative to you, and fade with distance."""
        fx = getattr(eng, "fx", None)
        if not fx:
            return
        p = eng.player
        for name, x, y, deck in fx:
            if x is None:
                self.play(name)
                continue
            if deck != eng.deck_letter:
                continue
            dist = math.hypot(x - p.x, y - p.y)
            if dist > HEARING:
                continue
            self.play(name, pan=(x - p.x) / 18, gain=max(0.12, 1 - dist / HEARING))
        fx.clear()

    # ---------------------------------------------------------------- music
    def set_music(self, cue: str | None, fade: float) -> None:
        if cue == self.current:
            return
        self.current = cue
        for st in self.music.values():
            st["target"], st["fade"] = 0.0, fade
        if cue is None:
            return
        if cue in self.music:                          # still fading out: bring it back
            self.music[cue].update(target=1.0, fade=fade)
            return
        snd = self.sound("music", cue)
        if snd is None:
            return
        self.mixer.get_channel(("music", cue)).play(snd, volume=0.0, loops=-1)
        self.music[cue] = {"level": 0.0, "target": 1.0, "fade": fade}

    def update(self, dt: float, app) -> None:
        if not self.ok:
            super().update(dt, app)
            return
        cue, fade = choose_music(app, self, dt)
        self.set_music(cue, fade)
        vol = self.settings.music_volume / 100
        for name, st in list(self.music.items()):
            step = dt / max(0.01, st["fade"])
            st["level"] = (min(st["target"], st["level"] + step) if st["level"] < st["target"]
                           else max(st["target"], st["level"] - step))
            ch = self.mixer.get_channel(("music", name))
            # equal-power curve, so a crossfade doesn't dip in the middle
            ch.volume = math.sin(st["level"] * math.pi / 2) * vol
            if st["level"] <= 0.0 and st["target"] <= 0.0:
                ch.stop()
                del self.music[name]
        if app.engine is not None:
            self.play_engine_fx(app.engine)
