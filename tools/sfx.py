"""Procedural sound effects for BIO-REMNANT - a listening test.

    python tools/sfx.py                 -> audio_tests/sfx/*.wav  +  audio_tests/sfx_reel.wav
    python tools/sfx.py play            -> play the whole reel (every effect, announced by gaps)
    python tools/sfx.py play emp        -> play one effect

Everything is synthesised (numpy + scipy.signal), in the same late-70s industrial-computer
spirit as the music: square-wave blips, relay clicks, pneumatic hiss, CRT whine, robot voices
built from a buzzing pulse train pushed through moving vowel formants, crackling discharges.
Every effect starts and ends at silence (short fades), so nothing clicks when it's triggered.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, fftconvolve, sosfilt

SR = 44100
OUT = Path(__file__).resolve().parent.parent / "audio_tests"
rng = np.random.default_rng(77)


# ---------------------------------------------------------------------- building blocks
def T(sec: float) -> np.ndarray:
    return np.arange(int(sec * SR)) / SR


def filt(x, kind, hz, order=2):
    hz = [min(h, SR * 0.45) for h in hz] if isinstance(hz, (list, tuple)) else min(hz, SR * 0.45)
    return sosfilt(butter(order, hz, kind, fs=SR, output="sos"), x)


def osc(freq, sec: float, wave: str = "sine", duty: float = 0.5) -> np.ndarray:
    """An oscillator; freq can be a number or a per-sample curve (glides)."""
    n = int(sec * SR)
    f = np.broadcast_to(np.asarray(freq, np.float64), (n,))
    ph = np.cumsum(f) / SR
    if wave == "sine":
        return np.sin(2 * np.pi * ph)
    if wave == "square":
        return np.where(ph % 1.0 < duty, 1.0, -1.0)
    if wave == "saw":
        return 2 * (ph % 1.0) - 1
    if wave == "tri":
        return 2 * np.abs(2 * (ph % 1.0) - 1) - 1
    raise ValueError(wave)


def glide(f0: float, f1: float, sec: float, curve: str = "exp") -> np.ndarray:
    n = int(sec * SR)
    return np.geomspace(f0, f1, n) if curve == "exp" else np.linspace(f0, f1, n)


def noise(sec: float) -> np.ndarray:
    return rng.standard_normal(int(sec * SR))


def adsr(n: int, a: float = 0.005, d: float = 0.0, s: float = 1.0, r: float = 0.05) -> np.ndarray:
    a, d, r = int(a * SR), int(d * SR), int(r * SR)
    e = np.full(n, s, np.float64)
    if a:
        e[:a] = np.linspace(0, 1, a)
    if d:
        e[a:a + d] = np.linspace(1, s, len(e[a:a + d]))
    if r:
        e[-r:] *= np.linspace(1, 0, len(e[-r:]))
    return e


def expdecay(n: int, sec: float) -> np.ndarray:
    return np.exp(-np.arange(n) / SR * (6.9 / sec))


def cat(*parts, gap: float = 0.0) -> np.ndarray:
    out = []
    for p in parts:
        out += [p, np.zeros(int(gap * SR))]
    return np.concatenate(out[:-1] if gap else out)


def mix(*parts) -> np.ndarray:
    n = max(len(p) for p in parts)
    out = np.zeros(n)
    for p in parts:
        out[:len(p)] += p
    return out


def at(sound: np.ndarray, sec: float, total: float | None = None) -> np.ndarray:
    pad = np.zeros(int(sec * SR))
    out = np.concatenate([pad, sound])
    if total:
        out = np.pad(out, (0, max(0, int(total * SR) - len(out))))
    return out


def room(x: np.ndarray, sec: float = 0.6, wet: float = 0.2, damp: float = 4000) -> np.ndarray:
    """A small metal room."""
    n = int(sec * SR)
    ir = filt(rng.standard_normal(n) * expdecay(n, sec), "low", damp)
    ir /= np.sqrt(np.sum(ir ** 2))
    y = fftconvolve(np.concatenate([x, np.zeros(n)]), ir)[: len(x) + n]
    return np.concatenate([x, np.zeros(n)]) * (1 - wet) + y * wet


def crush(x: np.ndarray, bits: int = 6, hold: int = 3) -> np.ndarray:
    """Bit-crush + sample-and-hold: cheap 70s digital grit."""
    q = 2 ** (bits - 1)
    y = np.round(np.clip(x, -1, 1) * q) / q
    return np.repeat(y[::hold], hold)[: len(x)]


def click(level: float = 1.0, tone: float = 3000) -> np.ndarray:
    """A relay / switch click."""
    n = int(0.012 * SR)
    return filt(rng.standard_normal(n) * expdecay(n, 0.006), "band", [tone * 0.4, tone * 1.6]) * level


def finish(x: np.ndarray, peak_db: float = -3.0) -> np.ndarray:
    """Remove DC, fade the ends, normalise."""
    x = filt(x, "high", 25)
    f = min(len(x) // 4, int(0.004 * SR))
    x[:f] *= np.linspace(0, 1, f)
    x[-f * 4:] *= np.linspace(1, 0, f * 4)
    return x / (np.abs(x).max() + 1e-12) * 10 ** (peak_db / 20)


# ---------------------------------------------------------------------- UI
def ui_move():
    return finish(osc(1760, 0.035, "square", 0.25) * adsr(int(0.035 * SR), 0.001, r=0.02), -16)


def ui_select():
    a = osc(1320, 0.05, "square") * adsr(int(0.05 * SR), 0.001, r=0.01)
    b = osc(1980, 0.08, "square") * adsr(int(0.08 * SR), 0.001, r=0.05)
    return finish(filt(cat(a, b), "low", 6000), -12)


def ui_back():
    a = osc(1320, 0.05, "square") * adsr(int(0.05 * SR), 0.001, r=0.01)
    b = osc(880, 0.09, "square") * adsr(int(0.09 * SR), 0.001, r=0.06)
    return finish(filt(cat(a, b), "low", 5000), -13)


def toggle_on():
    c = click(1.0, 2500)
    hum = osc(glide(300, 600, 0.18), 0.18, "tri") * adsr(int(0.18 * SR), 0.01, r=0.08) * 0.4
    return finish(mix(c, at(hum, 0.01)), -12)


def toggle_off():
    c = click(1.0, 1800)
    hum = osc(glide(600, 250, 0.16), 0.16, "tri") * adsr(int(0.16 * SR), 0.005, r=0.1) * 0.4
    return finish(mix(c, at(hum, 0.01)), -13)


# ---------------------------------------------------------------------- computers
def terminal_on():
    """Relay clunk, the set warming up (a soft rising swell, the faintest hint of CRT whine),
    then a rounded boot chirp."""
    clunk = filt(noise(0.06) * expdecay(int(0.06 * SR), 0.03), "low", 700) * 1.2
    swell = osc(glide(180, 720, 0.6), 0.6, "tri") * adsr(int(0.6 * SR), 0.25, r=0.3) * 0.25
    swell = filt(swell, "low", 1500)
    whine = filt(osc(glide(3000, 5200, 0.6), 0.6), "low", 4000) * adsr(int(0.6 * SR), 0.3, r=0.3) * 0.02
    hum = osc(120, 0.9, "saw") * adsr(int(0.9 * SR), 0.15, r=0.4)
    hum = filt(hum, "low", 400) * 0.3
    chirps = cat(*(osc(f, 0.05, "tri") * adsr(int(0.05 * SR), 0.004, r=0.02) * 0.4
                   for f in (523, 659, 784, 1047)), gap=0.015)
    chirps = filt(chirps, "low", 2500)
    return finish(room(mix(clunk, at(hum, 0.05), at(swell, 0.05), at(whine, 0.05), at(chirps, 0.55)),
                       0.4, 0.15), -4)


def terminal_off():
    """The picture collapsing: a soft falling sigh, a faint whine dying away, a last relay."""
    fall = osc(glide(900, 60, 0.4), 0.4, "tri") * expdecay(int(0.4 * SR), 0.35) * 0.6
    fall = filt(fall, "low", 2000)
    whine = filt(osc(glide(5000, 2500, 0.5), 0.5), "low", 4000) * adsr(int(0.5 * SR), 0.001, r=0.45) * 0.03
    return finish(room(mix(fall, whine, at(click(0.8, 1500), 0.36)), 0.4, 0.15), -5)


def terminal_type():
    """A burst of teletype keys."""
    out = np.zeros(int(0.5 * SR))
    t = 0.0
    while t < 0.42:
        k = click(rng.uniform(0.5, 1.0), rng.uniform(2200, 4200))
        k = mix(k, osc(rng.uniform(140, 190), 0.02) * expdecay(int(0.02 * SR), 0.01) * 0.3)
        s = int(t * SR)
        out[s:s + len(k)] += k[: len(out) - s]
        t += rng.uniform(0.035, 0.08)
    return finish(out, -4)


def terminal_beep():
    """Data chirps: the machine thinking."""
    notes = rng.choice([1047, 1319, 1568, 1760, 2093, 2349], 9)
    return finish(cat(*(osc(f, 0.04, "square", 0.3) * adsr(int(0.04 * SR), 0.001, r=0.008) for f in notes),
                      gap=0.012) * 0.6, -11)


def keypad_press():
    """Dual-tone key press."""
    n = int(0.09 * SR)
    return finish((osc(770, 0.09) + osc(1336, 0.09)) * adsr(n, 0.002, r=0.02), -12)


def keypad_ok():
    a = (osc(1209, 0.08) + osc(852, 0.08)) * adsr(int(0.08 * SR), 0.002, r=0.02)
    b = (osc(1477, 0.2) + osc(941, 0.2)) * adsr(int(0.2 * SR), 0.002, r=0.12)
    lock = mix(click(1.0, 900), at(filt(noise(0.25), "band", [800, 3000]) * adsr(int(0.25 * SR), 0.01, r=0.2) * 0.3, 0.02))
    return finish(mix(cat(a, b, gap=0.03), at(lock, 0.35)), -6)


def access_denied():
    buzz = osc(110, 0.5, "square") + osc(116, 0.5, "square")
    buzz = filt(buzz, "low", 1800) * adsr(int(0.5 * SR), 0.005, r=0.05)
    return finish(cat(buzz[: int(0.22 * SR)], buzz, gap=0.07), -6)


def hack_tick():
    return finish(mix(osc(2637, 0.03, "square", 0.2) * adsr(int(0.03 * SR), 0.001, r=0.02),
                      click(0.5, 5000)), -14)


def hack_success():
    """Lattice cracked: an arpeggio up, then the lock lets go."""
    arp = cat(*(osc(f, 0.06, "square") * adsr(int(0.06 * SR), 0.001, r=0.02) for f in (523, 659, 784, 1047, 1319)),
              gap=0.01)
    chord = sum(osc(f, 0.5, "square", 0.3) for f in (1047, 1319, 1568)) * adsr(int(0.5 * SR), 0.005, r=0.4) * 0.4
    return finish(room(filt(mix(arp, at(chord, 0.35)), "low", 7000), 0.5, 0.2), -6)


def hack_fail():
    """Window closed: a sour falling buzz and a lockout clack."""
    fall = osc(glide(600, 110, 0.6), 0.6, "square") + osc(glide(635, 116, 0.6), 0.6, "square")
    fall = filt(fall, "low", 2500) * adsr(int(0.6 * SR), 0.005, r=0.2) * 0.5
    return finish(room(mix(fall, at(click(1.2, 800), 0.58)), 0.5, 0.2), -5)


def cipher_peg():
    """Mastermind feedback: a hit (right place) pip and a near (wrong place) pip."""
    hit = osc(1568, 0.07, "sine") * adsr(int(0.07 * SR), 0.001, r=0.05)
    near = osc(1047, 0.07, "tri") * adsr(int(0.07 * SR), 0.001, r=0.05) * 0.8
    return finish(cat(hit, near, hit, gap=0.08), -12)


# ---------------------------------------------------------------------- devices and the ship
def flashlight_on():
    return finish(mix(click(1.0, 2200), at(click(0.5, 4000), 0.015),
                      at(osc(9000, 0.25) * adsr(int(0.25 * SR), 0.02, r=0.2) * 0.04, 0.02)), -10)


def flashlight_off():
    body = osc(glide(800, 300, 0.08), 0.08, "tri") * adsr(int(0.08 * SR), 0.002, r=0.06) * 0.3
    return finish(mix(click(1.0, 1700), at(click(0.4, 3000), 0.012), body), -11)


def tracker_raise():
    """The tracker spinning up."""
    whir = osc(glide(200, 1400, 0.4), 0.4, "saw")
    whir = filt(whir, "band", [300, 3000]) * adsr(int(0.4 * SR), 0.05, r=0.1) * 0.5
    ready = osc(2093, 0.08, "sine") * adsr(int(0.08 * SR), 0.002, r=0.06)
    return finish(mix(click(0.7, 1500), at(whir, 0.02), at(ready, 0.42)), -9)


def tracker_ping(close: bool = False):
    """A sonar-like ping with a falling tail; closer = higher and sharper."""
    f = 1480 if close else 1175
    n = int(0.7 * SR)
    ping = osc(f * (1 + 0.02 * np.exp(-T(0.7) * 8)), 0.7) * expdecay(n, 0.35 if close else 0.6)
    ping += osc(f * 2.01, 0.7) * expdecay(n, 0.15) * 0.2
    return finish(room(ping, 0.5, 0.25), -8)


def door_open():
    """Pneumatic hiss as it slides, then a thunk at the end of travel - all noise, no tone."""
    hiss = filt(noise(0.6), "band", [1500, 7000]) * adsr(int(0.6 * SR), 0.01, d=0.3, s=0.3, r=0.25) * 0.4
    thunk = filt(noise(0.12) * expdecay(int(0.12 * SR), 0.06), "low", 400) * 1.3
    return finish(room(mix(hiss, at(thunk, 0.68)), 0.6, 0.2), -4)


def door_close():
    """Matches door_open: the same sliding hiss, then a heavier slam and a puff of air - no tone."""
    slide = filt(noise(0.6), "band", [1500, 7000]) * adsr(int(0.6 * SR), 0.01, d=0.3, s=0.3, r=0.25) * 0.4
    slam = filt(noise(0.25) * expdecay(int(0.25 * SR), 0.12), "low", 600) * 1.5
    hiss = filt(noise(0.35), "band", [1200, 6000]) * adsr(int(0.35 * SR), 0.01, r=0.3) * 0.25
    return finish(room(mix(slide, at(slam, 0.58), at(hiss, 0.6)), 0.7, 0.25), -4)


def door_locked():
    rattle = mix(*(at(click(1.0, rng.uniform(600, 1100)), t) for t in (0, 0.07, 0.13)))
    return finish(mix(rattle, at(access_denied() * 0.6, 0.18)), -6)


def locker():
    creak = osc(glide(500, 380, 0.35), 0.35, "saw") * (1 + 0.5 * osc(37, 0.35, "square"))
    creak = filt(creak, "band", [400, 2500]) * adsr(int(0.35 * SR), 0.05, r=0.1) * 0.3
    shut = filt(noise(0.2) * expdecay(int(0.2 * SR), 0.08), "band", [200, 2500]) * 1.2
    ring = osc(410, 0.6) * expdecay(int(0.6 * SR), 0.5) * 0.15 + osc(1130, 0.6) * expdecay(int(0.6 * SR), 0.3) * 0.08
    return finish(room(mix(creak, at(shut + ring[: len(shut)], 0.33), at(ring, 0.33)), 0.4, 0.2), -5)


def vent_crawl():
    """Grate off, then knees and hands on sheet metal."""
    grate = mix(click(1.0, 900), at(osc(330, 0.5) * expdecay(int(0.5 * SR), 0.4) * 0.3, 0.005))
    out = np.zeros(int(1.6 * SR))
    for t in np.arange(0.45, 1.5, 0.22) + rng.uniform(-0.03, 0.03, 5):
        thud = filt(noise(0.1) * expdecay(int(0.1 * SR), 0.05), "band", [120, 900])
        boom = (osc(rng.uniform(320, 460), 0.3) * expdecay(int(0.3 * SR), 0.22) * 0.5
                + osc(rng.uniform(900, 1300), 0.3) * expdecay(int(0.3 * SR), 0.12) * 0.25)
        s = int(t * SR)
        snd = mix(thud, boom)
        out[s:s + len(snd)] += snd[: len(out) - s]
    return finish(room(mix(grate, out), 0.5, 0.3, 2500), -6)


def breaker_on():
    """A heavy breaker slammed home, then the deck's power humming up."""
    slam = filt(noise(0.2) * expdecay(int(0.2 * SR), 0.08), "low", 900) * 1.6
    arc = filt(noise(0.08), "high", 3000) * adsr(int(0.08 * SR), 0.001, r=0.06) * 0.5
    hum = sum(osc(f, 2.2, "saw") * a for f, a in ((60, 1), (120, 0.5), (180, 0.3)))
    hum = filt(hum * np.linspace(0, 1, len(hum)) ** 0.5, "low", glide(150, 900, 2.2).mean()) * adsr(int(2.2 * SR), 0.1, r=0.8) * 0.35
    return finish(room(mix(slam, arc, at(hum, 0.1)), 0.9, 0.3), -3)


def power_down():
    hum = sum(osc(glide(f, f * 0.4, 1.6), 1.6, "saw") * a for f, a in ((60, 1), (120, 0.5)))
    hum = filt(hum, "low", 600) * adsr(int(1.6 * SR), 0.001, r=1.4) * 0.5
    whine = osc(glide(1800, 220, 1.4), 1.4, "tri") * adsr(int(1.4 * SR), 0.005, r=1.0) * 0.25
    return finish(room(mix(click(1.2, 900), at(hum, 0.01), at(whine, 0.01)), 0.9, 0.3), -4)


def lift():
    """Cargo lift: a motor winding up, running, and a clank on arrival."""
    m = osc(glide(40, 70, 3.0, "lin"), 3.0, "saw") + 0.5 * osc(glide(80, 140, 3.0, "lin"), 3.0, "square")
    m = filt(m, "low", 500) * adsr(int(3.0 * SR), 0.6, r=0.6) * 0.5
    rattle = filt(noise(3.0), "band", [800, 3000]) * (0.5 + 0.5 * osc(11, 3.0, "square")) * adsr(int(3.0 * SR), 0.6, r=0.6) * 0.2
    m += filt(osc(glide(300, 520, 3.0, "lin"), 3.0, "saw"), "band", [300, 1500]) * adsr(int(3.0 * SR), 0.6, r=0.6) * 0.15
    clank = filt(noise(0.3) * expdecay(int(0.3 * SR), 0.15), "low", 1200) * 1.4
    return finish(room(mix(m, rattle, at(clank, 2.9)), 1.0, 0.3), -3)


def klaxon():
    """Reactor alarm: two tones a tritone apart, harsh, in a big room."""
    a = osc(440, 0.55, "square") * adsr(int(0.55 * SR), 0.02, r=0.05)
    b = osc(622.25, 0.55, "square") * adsr(int(0.55 * SR), 0.02, r=0.05)
    return finish(room(filt(cat(a, b, a, b, gap=0.02), "band", [250, 2500]), 1.2, 0.35), -4)


def save_station():
    """Comm station: a carrier tone, a modem burst, a confirming tone."""
    carrier = osc(2100, 0.35) * adsr(int(0.35 * SR), 0.01, r=0.02) * 0.4
    burst = crush(filt(noise(0.5), "band", [600, 3200]) * osc(glide(5, 30, 0.5), 0.5, "square"), 5, 4) * 0.25
    ok = osc(1760, 0.3) * adsr(int(0.3 * SR), 0.005, r=0.2) * 0.5
    return finish(cat(carrier, burst, ok, gap=0.04), -8)


# ---------------------------------------------------------------------- items
def emp():
    """A capacitor whining up, the pulse, then crackling as electronics die."""
    charge = osc(glide(300, 6000, 0.9), 0.9, "sine") * adsr(int(0.9 * SR), 0.1, r=0.02) * 0.35
    charge += osc(glide(150, 3000, 0.9), 0.9, "square") * adsr(int(0.9 * SR), 0.2, r=0.02) * 0.1
    boom = filt(noise(0.6) * expdecay(int(0.6 * SR), 0.3), "low", 1500) * 1.2
    sub = osc(glide(120, 30, 0.6), 0.6) * expdecay(int(0.6 * SR), 0.5)
    crackle = np.zeros(int(1.3 * SR))
    for t in rng.uniform(0, 1.2, 60):
        s = int(t * SR)
        k = filt(noise(0.004), "high", 2000) * rng.uniform(0.2, 1.0) * np.exp(-t * 2.5)
        crackle[s:s + len(k)] += k[: len(crackle) - s]
    return finish(room(mix(charge, at(mix(boom, sub), 0.9), at(crackle, 0.95)), 0.8, 0.25), -2)


def flare():
    """Strike, ignite, and a hissing, popping burn."""
    strike = filt(noise(0.12), "band", [1500, 8000]) * adsr(int(0.12 * SR), 0.005, r=0.08) * 0.8
    whoomp = filt(noise(0.4) * expdecay(int(0.4 * SR), 0.25), "low", 900) * 1.0
    burn = filt(noise(2.2), "band", [2000, 9000]) * (0.7 + 0.3 * filt(noise(2.2), "low", 6)) * adsr(int(2.2 * SR), 0.15, r=0.6) * 0.35
    pops = np.zeros(int(2.2 * SR))
    for t in rng.uniform(0.2, 2.0, 30):
        s = int(t * SR)
        k = click(rng.uniform(0.3, 1.0), rng.uniform(1500, 5000))
        pops[s:s + len(k)] += k[: len(pops) - s]
    return finish(mix(strike, at(whoomp, 0.1), at(burn + pops * 0.5, 0.12)), -3)


def noisemaker():
    """Thrown, clatters down, then an insistent electronic warble."""
    clatter = mix(*(at(click(rng.uniform(0.5, 1), rng.uniform(1500, 4000)), t) for t in (0, 0.09, 0.16, 0.21)))
    warble = osc(1600 + 500 * osc(9, 1.6, "square"), 1.6, "square", 0.4) * adsr(int(1.6 * SR), 0.01, r=0.2)
    warble = filt(warble, "low", 5000) * 0.5
    return finish(room(mix(clatter, at(warble, 0.35)), 0.7, 0.3), -4)


def flamethrower():
    """Igniter tick, then a roaring, rumbling gout of fire."""
    tick = mix(click(1.0, 3000), at(click(0.8, 3000), 0.05))
    roar = filt(noise(1.6), "low", 1800) + 0.6 * filt(noise(1.6), "band", [80, 400]) * (0.6 + 0.4 * osc(7, 1.6))
    roar *= adsr(int(1.6 * SR), 0.12, r=0.5)
    hiss = filt(noise(1.6), "high", 3500) * adsr(int(1.6 * SR), 0.05, r=0.4) * 0.15
    return finish(room(mix(tick, at(roar + hiss, 0.08)), 0.6, 0.2), -2)


def stun_baton():
    """A snapping, crackling electric arc."""
    n = int(0.55 * SR)
    arc = osc(60 + 40 * rng.standard_normal(n).cumsum() / np.sqrt(n), 0.55, "square") * 0.3
    arc += filt(noise(0.55), "high", 2500) * (rng.random(n) < 0.02).astype(float) * 4
    arc = crush(arc * adsr(n, 0.003, r=0.15), 5, 2)
    zap = osc(glide(3000, 400, 0.08), 0.08, "saw") * 0.6
    return finish(mix(zap, arc), -3)


def trauma_kit():
    """Velcro rip, a hiss of spray, an autoinjector click."""
    rip = filt(noise(0.35), "band", [900, 5000]) * (rng.random(int(0.35 * SR)) < 0.3) * adsr(int(0.35 * SR), 0.01, r=0.05)
    spray = filt(noise(0.5), "band", [2000, 6500]) * adsr(int(0.5 * SR), 0.02, r=0.2) * 0.4
    inject = mix(click(1.0, 2000), at(osc(glide(900, 1400, 0.15), 0.15) * adsr(int(0.15 * SR), 0.005, r=0.1) * 0.3, 0.01))
    return finish(cat(rip, spray, inject, gap=0.12), -5)


def pickup():
    return finish(mix(click(0.6, 2500), at(osc(glide(700, 1400, 0.1), 0.1, "tri") * adsr(int(0.1 * SR), 0.003, r=0.06) * 0.6, 0.01)), -11)


# ---------------------------------------------------------------------- custodian drones
def robot_voice(sec: float, f0: float = 92, seed: int = 0) -> np.ndarray:
    """Garbled synthetic speech: a buzzing pulse train through vowel formants that jump
    syllable by syllable, ring-modulated and bit-crushed. Not words - the impression of them."""
    r = np.random.default_rng(seed)
    n = int(sec * SR)
    pitch = f0 * (1 + 0.04 * np.sin(2 * np.pi * 3 * T(sec)))
    src = osc(pitch, sec, "saw") + 0.3 * filt(noise(sec), "high", 3000)
    vowels = [(730, 1090), (270, 2290), (300, 870), (530, 1840), (660, 1720), (440, 1020)]
    out = np.zeros(n)
    syl = 0.11
    for i in range(int(sec / syl) + 1):
        a, b = int(i * syl * SR), int(min(n, (i + 1) * syl * SR))
        if a >= n:
            break
        f1, f2 = vowels[r.integers(len(vowels))]
        seg = src[a:b]
        y = filt(seg, "band", [f1 * 0.8, f1 * 1.25]) + 0.7 * filt(seg, "band", [f2 * 0.85, f2 * 1.15])
        gate = adsr(len(y), 0.01, r=0.02) * (0.0 if r.random() < 0.15 else 1.0)
        out[a:b] = y * gate
    out *= osc(57, sec)                                         # ring mod: the metallic edge
    return crush(out, 7, 2)


def custodian_alert():
    """'INTRUDER': an alert chirp, a clipped robot phrase, a second chirp."""
    chirp = cat(*(osc(f, 0.07, "square") * adsr(int(0.07 * SR), 0.001, r=0.01) for f in (1568, 2093, 1568, 2093)),
                gap=0.01) * 0.5
    voice = robot_voice(0.9, 96, seed=3)
    return finish(room(cat(chirp, voice, chirp, gap=0.06), 0.5, 0.2), -2)


def custodian_talk():
    """Idle chatter as it patrols."""
    return finish(room(robot_voice(1.4, 84, seed=9) * 0.8, 0.5, 0.25), -6)


def custodian_shutdown():
    """Stunned / EMP'd: the voice smears down, servos sag, a final relay."""
    v = robot_voice(0.8, 100, seed=5)
    slow = np.interp(np.linspace(0, len(v) - 1, int(len(v) * 1.8)) ** 1.0, np.arange(len(v)), v)
    slow *= np.linspace(1, 0, len(slow)) ** 0.7
    sag = osc(glide(400, 60, 1.0), 1.0, "saw") * adsr(int(1.0 * SR), 0.01, r=0.6)
    sag = filt(sag, "low", 1200) * 0.4
    return finish(room(mix(slow, sag, at(click(1.0, 700), 1.3)), 0.5, 0.2), -4)


def custodian_servo():
    """Footstep: a heavy servo stride."""
    whine = osc(glide(500, 900, 0.18), 0.18, "saw")
    whine = filt(whine, "band", [400, 2500]) * adsr(int(0.18 * SR), 0.02, r=0.08) * 0.25
    stomp = filt(noise(0.15) * expdecay(int(0.15 * SR), 0.07), "low", 500) * 1.3
    return finish(mix(whine, at(stomp, 0.16)), -6)


EFFECTS = {
    # ui
    "ui_move": ui_move, "ui_select": ui_select, "ui_back": ui_back,
    "toggle_on": toggle_on, "toggle_off": toggle_off,
    # computers
    "terminal_on": terminal_on, "terminal_off": terminal_off, "terminal_type": terminal_type,
    "terminal_beep": terminal_beep, "keypad_press": keypad_press, "keypad_ok": keypad_ok,
    "access_denied": access_denied, "hack_tick": hack_tick, "hack_success": hack_success,
    "hack_fail": hack_fail, "cipher_peg": cipher_peg, "save_station": save_station,
    # devices / ship
    "flashlight_on": flashlight_on, "flashlight_off": flashlight_off, "tracker_raise": tracker_raise,
    "tracker_ping": tracker_ping, "tracker_ping_close": lambda: tracker_ping(True),
    "door_open": door_open, "door_close": door_close, "door_locked": door_locked, "locker": locker,
    "vent_crawl": vent_crawl, "breaker_on": breaker_on, "power_down": power_down, "lift": lift,
    "klaxon": klaxon,
    # items
    "pickup": pickup, "emp": emp, "flare": flare, "noisemaker": noisemaker,
    "flamethrower": flamethrower, "stun_baton": stun_baton, "trauma_kit": trauma_kit,
    # custodians
    "custodian_alert": custodian_alert, "custodian_talk": custodian_talk,
    "custodian_shutdown": custodian_shutdown, "custodian_servo": custodian_servo,
}


def render() -> dict:
    sfx_dir = OUT / "sfx"
    sfx_dir.mkdir(parents=True, exist_ok=True)
    sounds = {}
    for name, fn in EFFECTS.items():
        x = fn()
        sounds[name] = x
        wavfile.write(sfx_dir / f"{name}.wav", SR, (x * 32767).astype(np.int16))
    # one reel with everything, 0.8 s apart, to audition in one go
    reel = np.concatenate([np.concatenate([x, np.zeros(int(0.8 * SR))]) for x in sounds.values()])
    wavfile.write(OUT / "sfx_reel.wav", SR, (reel * 32767).astype(np.int16))
    return sounds


def play(name: str | None) -> None:
    import time
    import tcod.sdl.audio
    path = OUT / ("sfx_reel.wav" if name is None else f"sfx/{name}.wav")
    sr, data = wavfile.read(path)
    sound = np.repeat((data.astype(np.float32) / 32768)[:, None], 2, axis=1)
    device = tcod.sdl.audio.get_default_playback().open(frequency=sr)        # tcod: SDL audio
    ch = tcod.sdl.audio.BasicMixer(device).play(sound, volume=0.9)
    if name is None:
        print("playing the reel:", ", ".join(EFFECTS))
    while ch.busy:
        time.sleep(0.1)


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "play":
        play(sys.argv[2] if len(sys.argv) > 2 else None)
        return
    sounds = render()
    total = sum(len(x) for x in sounds.values()) / SR
    print(f"{len(sounds)} effects ({total:.1f} s) -> {OUT / 'sfx'}  +  {OUT / 'sfx_reel.wav'}")


if __name__ == "__main__":
    main()
