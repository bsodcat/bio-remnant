"""The physical sound effects, edited together from CC0 recordings.

Run through tools/build_audio.py, which synthesizes every effect first (tools/sfx.py) and then
calls build() here to replace the physical ones. Clips and their sources: tools/sfx_src/.
Each effect is cut, pitched, filtered and layered, then matched in loudness to the synthesized
one it replaces. Needs scipy and ffmpeg (the game needs neither).
"""
from __future__ import annotations

import subprocess
import sys
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sfx  # noqa: E402
from sfx import SR, at, filt, finish, mix, room  # noqa: E402

SRC = HERE / "sfx_src"
RATE = 22050


@lru_cache(None)
def _load(path: str) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(SRC / path), "-ac", "1", "-ar", str(SR),
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, "<f4").astype(np.float64)
    return x / np.abs(x).max()


def clip(path: str, a: float = 0.0, b: float | None = None, speed: float = 1.0,
         fin: float = 0.003, fout: float = 0.03) -> np.ndarray:
    """Seconds a..b of a clip at peak 1, optionally slowed/sped like tape, with faded ends."""
    x = _load(path)
    x = x[int(a * SR): None if b is None else int(b * SR)].copy()
    if speed != 1.0:
        x = np.interp(np.arange(0, len(x) - 1, speed), np.arange(len(x)), x)
    return fade(x / np.abs(x).max(), fin, fout)


def fade(x: np.ndarray, fin: float, fout: float) -> np.ndarray:
    x = x.copy()
    i, o = min(len(x), int(fin * SR)), min(len(x), int(fout * SR))
    if i:
        x[:i] *= np.linspace(0, 1, i)
    if o:
        x[-o:] *= np.linspace(1, 0, o)
    return x


def tape(x: np.ndarray, s0: float, s1: float) -> np.ndarray:
    """Varispeed: playback speed glides from s0 to s1 (motors winding up or down)."""
    pos = np.cumsum(np.geomspace(s0, s1, int(len(x) / ((s0 + s1) / 2))))
    return np.interp(pos[pos < len(x) - 1], np.arange(len(x)), x)


# ---------------------------------------------------------------------- the effects
DOORS, SH1, SH2, WM, LOOP = "qubodup-doors", "100-cc0-sfx", "100-cc0-sfx-2", "metal-wood", "sfx-loops"
VAR, CLICK, MECH, KEN, MORE = "various", "clicks", "mechanical", "kenney-scifi", "more-sounds"


def toggle_on():
    return clip(f"{CLICK}/click.3.ogg", 0.05, 0.20)


def toggle_off():
    return clip(f"{CLICK}/click.4.ogg", 0.03, 0.18, 0.88)


def flashlight_on():
    return clip(f"{VAR}/switch_on.wav", 0.06, 0.35)


def flashlight_off():
    return clip(f"{VAR}/switch_off.wav", 0.07, 0.30, 0.92)


def pickup():
    return mix(clip(f"{SH2}/sfx100v2_metal_04.ogg", 0, 0.3) * 0.7, clip(f"{MECH}/lightclunk1.wav", 0.2, 0.37))


def terminal_type():
    """One typewriter key, struck nine times with uneven timing, pitch and weight."""
    r = np.random.default_rng(5)
    t = np.cumsum(r.uniform(0.035, 0.065, 9))
    return mix(*(at(clip(f"{MECH}/typewriter.wav", speed=r.uniform(0.9, 1.2)) * r.uniform(0.5, 1), s) for s in t))


def door_open():
    """Air release, the panel sliding, a thunk at the end of travel."""
    air = clip(f"{SH2}/sfx100v2_air_02.ogg", 0, 0.7, fout=0.3) * 0.45
    slide = filt(clip(f"{MECH}/elevator_door.wav", 1.6, 2.3, fin=0.08, fout=0.12), "high", 150) * 0.35
    thunk = clip(f"{SH1}/metal_09.ogg", 0.03, 0.55, 0.85, fout=0.2)
    return room(mix(air, at(slide, 0.05), at(thunk, 0.66)), 0.5, 0.12)


def door_close():
    slide = filt(clip(f"{MECH}/elevator_door.wav", 1.8, 2.4, fin=0.05, fout=0.05), "high", 150) * 0.4
    slam = clip(f"{WM}/metal_slam_01.ogg", 0.04, None, 0.8, fout=0.2)
    body = clip(f"{KEN}/impactMetal_000.ogg", fout=0.2) * 0.6
    puff = clip(f"{SH2}/sfx100v2_air_03.ogg") * 0.25
    return room(mix(slide, at(slam, 0.56), at(body, 0.57), at(puff, 0.68)), 0.6, 0.12)


def door_locked():
    """A handle that won't give."""
    return room(mix(clip(f"{VAR}/cant_open.wav", 0.15, 0.62, 0.9),
                    at(clip(f"{SH2}/sfx100v2_metal_hit_01.ogg", 0, 0.5, fout=0.2) * 0.35, 0.14)), 0.4, 0.12)


def vent_crawl():
    """The grate dragged off, then hands and knees on sheet metal."""
    grate = clip(f"{VAR}/manhole_open.wav", 0.2, 0.7, 1.15, fout=0.15) * 0.8
    steps = [("metal_sheet_02", 0.80, 0.8), ("metal_sheet_05", 0.70, 0.6), ("metal_sheet_02", 0.72, 0.9),
             ("metal_sheet_06", 0.85, 0.6), ("metal_sheet_05", 0.78, 0.7)]
    walk = [at(filt(clip(f"{WM}/{n}.ogg", speed=s, fout=0.15), "low", 1800) * g, 0.5 + i * 0.24)
            for i, (n, s, g) in enumerate(steps)]
    return room(mix(grate, *walk), 0.7, 0.25, 2500)


def breaker_on():
    """A heavy lever thrown home, then the transformer hum coming up."""
    lever = clip(f"{MECH}/mechanical1.wav", 0.05, 0.6, 0.85, fout=0.1) * 0.5
    slam = clip(f"{SH1}/metal_08.ogg", 0.01, None, 0.8, fout=0.2)
    hum = tape(clip(f"{SH2}/sfx100v2_loop_machine_01.ogg", 0, 2.2), 0.5, 1.0)
    hum = fade(hum[: int(2.4 * SR)], 0.5, 0.9) * 0.4
    return mix(lever, at(slam, 0.32), at(hum, 0.4))


def power_down():
    """Machinery losing power: the motor's own pitch sags to nothing."""
    motor = clip(f"{SH2}/sfx100v2_loop_machine_04.ogg", 0, 1.5)
    motor = fade(tape(motor, 1.3, 0.2)[: int(2.2 * SR)], 0.01, 1.5) * 0.7
    return room(mix(clip(f"{SH1}/switch_02.ogg", 0.03, 0.3, 0.8), at(motor, 0.03)), 0.8, 0.2)


def lift():
    """Old elevator: motor winds up, runs, and the car clanks to a stop."""
    motor = clip(f"{LOOP}/machine_08.ogg", 0, 4.5)
    motor = fade(tape(motor, 0.6, 1.1)[: int(3.2 * SR)], 0.5, 0.6) * 0.6
    rattle = fade(clip(f"{MECH}/elevator_door.wav", 0.9, 3.4), 0.7, 0.6) * 0.25
    clank = clip(f"{MECH}/old_elevator_door.mp3", 1.85, 3.0, 0.9, fout=0.5)
    return room(mix(motor, at(rattle, 0.4), at(clank, 2.9)), 0.8, 0.15)


def flare():
    """A match strike, ignition, then a hissing burn."""
    strike = clip(f"{VAR}/match.wav", 0, 0.9, 0.8, fout=0.4) * 0.6
    whoomp = clip(f"{MECH}/flame_0.ogg", fin=0.02, fout=0.15) * 0.6
    burn = filt(clip(f"{KEN}/thrusterFire_004.ogg", 0.5, 2.6, 1.15, fin=0.2, fout=0.8), "high", 900) * 1.3
    crackle = filt(clip(f"{MECH}/fire-1.wav", 0.3, 2.3, 1.4, fout=0.4), "high", 700) * 0.5
    return mix(strike, at(whoomp, 0.06), at(burn, 0.12), at(crackle, 0.4))


def flamethrower():
    """Igniter clicks, then a rough roar with a real fire underneath."""
    tick = clip(f"{CLICK}/click.5.ogg", 0.03, 0.12) * 0.5
    roar = clip(f"{KEN}/thrusterFire_001.ogg", 0.3, 2.1, 0.9, fin=0.12, fout=0.7)
    fire = clip(f"{MECH}/fire_sound_effect_0.mp3", 0, 2.0, fin=0.02, fout=0.8) * 0.8
    return mix(tick, at(tick, 0.08), at(roar, 0.14), at(fire, 0.12))


def noisemaker():
    """Clatters across the deck; the electronic warble stays synthesized."""
    from sfx import adsr, osc
    clatter = clip(f"{WM}/metal_falling_01.ogg", 0.05, 1.3, 1.25, fout=0.3)
    warble = osc(1600 + 500 * osc(9, 1.6, "square"), 1.6, "square", 0.4) * adsr(int(1.6 * SR), 0.01, r=0.2)
    return room(mix(clatter, at(filt(warble, "low", 5000) * 0.3, 0.75)), 0.5, 0.15)


def trauma_kit():
    """Velcro, a spray, the injector."""
    rip = clip(f"{MORE}/Velcro_02.wav", 0.28, 0.6) * 0.6
    spray = clip(f"{MORE}/Nasal_Spray.wav", speed=0.7, fout=0.1) * 0.5
    return mix(rip, at(spray, 0.38), at(clip(f"{MECH}/squeakyclick1.wav", 0.17, 0.36), 0.95))


def custodian_servo():
    """One heavy stride: a short motor whirr into a metal footfall."""
    whirr = filt(clip(f"{LOOP}/pump_01.ogg", 0.5, 0.75, 1.3, fin=0.04, fout=0.06), "band", [300, 3500]) * 0.35
    foot = clip(f"{SH1}/metal_10.ogg", 0.01, 0.4, 0.75, fout=0.2)
    return mix(whirr, at(foot, 0.13), at(clip(f"{KEN}/impactMetal_004.ogg", fout=0.1) * 0.5, 0.13))


EFFECTS = [toggle_on, toggle_off, flashlight_on, flashlight_off, pickup, terminal_type, door_open, door_close,
           door_locked, vent_crawl, breaker_on, power_down, lift, flare, flamethrower, noisemaker,
           trauma_kit, custodian_servo]


# ---------------------------------------------------------------------- output
def loudness(x: np.ndarray) -> float:
    """Loudest 100 ms, low end discounted: roughly how loud a one-shot feels."""
    y = np.convolve(filt(x, "high", 120, 1) ** 2, np.ones(RATE // 10) / (RATE // 10))
    return float(np.sqrt(y.max()))


def read(path: Path) -> np.ndarray:
    with wave.open(str(path)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (RATE, 1, 2), path
        return np.frombuffer(w.readframes(w.getnframes()), "<i2") / 32768


def build(out: Path) -> None:
    """Replace the synthesized WAVs already in `out` with the recorded versions."""
    sfx.rng = np.random.default_rng(77)                    # room() draws from it: same result every run
    for fn in EFFECTS:
        path = out / f"{fn.__name__}.wav"
        x = resample_poly(finish(fn()), 1, 2)
        live = np.flatnonzero(np.abs(x) > 0.002)
        x = x[: live[-1] + 1]                              # drop the inaudible tail
        n = min(len(x), 200)
        x[-n:] *= np.linspace(1, 0, n)
        x *= min(loudness(read(path)) / loudness(x), 0.95 / np.abs(x).max())
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes((x * 32767).astype("<i2").tobytes())
