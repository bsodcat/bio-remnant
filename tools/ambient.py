"""Procedural ambient music for BIO-REMNANT - a listening test.

    python tools/ambient.py [seed]       -> audio_tests/*.wav
    python tools/ambient.py title [seed] -> just one cue
    python tools/ambient.py play hunted  -> loop one cue through tcod's SDL audio mixer (the
                                            way the game would), to hear the seam; Ctrl+C stops

Everything is synthesised from scratch (numpy + scipy.signal): no samples. Each cue is a
seamless loop - LFOs complete whole cycles over the loop, one-off events wrap around the end,
and the reverb tail is folded back onto the start - so it can repeat forever in game.

Seamless: each cue renders LOOP + XF seconds, then the overflow is crossfaded (equal power)
over the first XF seconds, so oscillator phases, filter states and tails all flow through the
wrap point without a click.

Cues:
    title       the main menu: quiet strings in a vast, empty space - a low cello D that never
                leaves, slow swelling chords leaning on the flat second and the tritone, lonely
                high violins, all echoing away (ping-pong delay into a 7 s hall)
    quarantine  the ship at rest: a beating low drone, vent air breathing, the hull groaning,
                distant metal ticking as it cools, and now and then a dissonant swell
    hunted      something is in the ducts: a heartbeat, scraping in the walls, a tightening
                minor-second cluster, sub pressure
    chase       it has seen you: ~171 bpm drums, a 16th-note bass ostinato and a D-minor lead
                with a Phrygian turn, in eight 8-bar sections (exactly 64 bars per loop)
    reactor     the self-destruct is armed: a pulsing D-minor bass ostinato, a ticking clock,
                distant klaxon swells, rising noise
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, fftconvolve, sosfilt

SR = 44100
LOOP = 90.0                                   # seconds per loop
XF = 4.0                                      # extra seconds rendered, crossfaded into the start
OUT = Path(__file__).resolve().parent.parent / "audio_tests"


# ---------------------------------------------------------------------- building blocks
def t_axis(n: int) -> np.ndarray:
    return np.arange(n) / SR


def lfo(n: int, cycles: float, phase: float = 0.0) -> np.ndarray:
    """0..1 sine LFO doing a whole number of cycles over n samples (so it loops)."""
    return 0.5 + 0.5 * np.sin(2 * np.pi * (cycles * np.arange(n) / n + phase))


def saw(freq: float, n: int, rng) -> np.ndarray:
    ph = (rng.random() + freq * t_axis(n)) % 1.0
    return 2 * ph - 1


def brown(n: int, rng) -> np.ndarray:
    x = np.cumsum(rng.standard_normal(n))
    x -= np.linspace(x[0], x[-1], n)            # end where it starts: loops without a click
    return x / (np.abs(x).max() + 1e-9)


def lowpass(x, hz, order=2):
    return sosfilt(butter(order, min(hz, SR * 0.45), "low", fs=SR, output="sos"), x)


def highpass(x, hz, order=2):
    return sosfilt(butter(order, hz, "high", fs=SR, output="sos"), x)


def bandpass(x, lo, hi, order=2):
    return sosfilt(butter(order, [lo, min(hi, SR * 0.45)], "band", fs=SR, output="sos"), x)


def swept_lowpass(x, cutoff: np.ndarray, block: int = 1024) -> np.ndarray:
    """A lowpass whose cutoff follows a curve (per block, filter state carried across)."""
    out = np.empty_like(x)
    zi = np.zeros((1, 2))
    for i in range(0, len(x), block):
        sos = butter(2, float(np.clip(cutoff[i], 30, SR * 0.45)), "low", fs=SR, output="sos")
        out[i:i + block], zi = sosfilt(sos, x[i:i + block], zi=zi)
    return out


def env(n: int, attack: float, release: float) -> np.ndarray:
    a = max(1, int(attack * SR))
    e = np.ones(n)
    e[:a] = np.linspace(0, 1, a) ** 2
    r = max(1, int(release * SR))
    e[-r:] *= np.linspace(1, 0, r) ** 2
    return e


def place(buf: np.ndarray, snd: np.ndarray, at: float, pan: float = 0.0, gain: float = 1.0):
    """Add a mono sound into a stereo loop buffer, wrapping past the end."""
    start = int(at * SR) % len(buf)
    l, r = np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)
    idx = (start + np.arange(len(snd))) % len(buf)
    np.add.at(buf[:, 0], idx, snd * gain * l)
    np.add.at(buf[:, 1], idx, snd * gain * r)


def reverb(buf: np.ndarray, seconds: float, rng, wet: float = 0.35, damp_hz: float = 3500,
           width: float = 1.0) -> np.ndarray:
    """Big dark hall: convolution with decaying filtered noise; the tail wraps to the start.
    width 1 = a fully independent reverb per side (widest); lower shares part of one reverb
    between the sides, so long, low material can't drift out of phase and sound hollow."""
    n = int(seconds * SR)
    out = buf * (1 - wet)
    shared = rng.standard_normal(n) if width < 1.0 else None
    for ch in range(2):
        own = rng.standard_normal(n)
        if shared is not None:
            own = np.sqrt(1 - width) * shared + np.sqrt(width) * own
        ir = own * np.exp(-6.9 * np.arange(n) / n)                          # -60 dB over `seconds`
        ir = lowpass(ir, damp_hz)
        ir /= np.sqrt(np.sum(ir ** 2))
        wet_sig = fftconvolve(buf[:, ch], ir)
        loop = wet_sig[:len(buf)].copy()
        tail = wet_sig[len(buf):]
        loop[:len(tail)] += tail                                            # fold the tail around
        out[:, ch] += loop * wet
    return out


def loopify(buf: np.ndarray) -> np.ndarray:
    """Fold the XF overflow back over the start with an equal-power crossfade."""
    n, f = int(LOOP * SR), int(XF * SR)
    out = buf[:n].copy()
    k = np.linspace(0, np.pi / 2, f)[:, None]
    out[:f] = buf[:f] * np.sin(k) + buf[n:n + f] * np.cos(k)
    return out


def master(buf: np.ndarray, peak_db: float = -1.0) -> np.ndarray:
    buf = highpass(buf.T, 30).T              # no inaudible sub rumble (before the fold, so its
    buf = loopify(buf)                       # start-up transient is faded out by the crossfade)
    buf = buf - buf.mean(axis=0)
    buf = np.tanh(buf / (np.abs(buf).max() + 1e-9) * 1.4)                   # gentle saturation
    return buf / np.abs(buf).max() * 10 ** (peak_db / 20)


def metal_ping(freq: float, decay: float, rng) -> np.ndarray:
    """Inharmonic struck-metal partials (a pipe or a bulkhead plate ticking as it cools)."""
    n = int(decay * 1.5 * SR)
    t = t_axis(n)
    s = np.zeros(n)
    for ratio, amp in ((1.0, 1.0), (2.76, 0.5), (5.40, 0.28), (8.93, 0.15)):
        f = freq * ratio * (1 + rng.uniform(-0.004, 0.004))
        s += amp * np.sin(2 * np.pi * f * t) * np.exp(-t * (3.5 / decay) * ratio ** 0.5)
    return s * env(n, 0.002, 0.05)


def groan(seconds: float, f0: float, f1: float, rng) -> np.ndarray:
    """The hull flexing: a low, gliding, resonant growl."""
    n = int(seconds * SR)
    f = np.geomspace(f0, f1, n) * (1 + 0.01 * np.sin(2 * np.pi * 0.7 * t_axis(n)))
    ph = np.cumsum(f) / SR
    s = np.sign(np.sin(2 * np.pi * ph)) * 0.5 + np.sin(2 * np.pi * ph * 2.01) * 0.4
    s = bandpass(s + 0.3 * rng.standard_normal(n), 30, 260)
    return s * env(n, seconds * 0.35, seconds * 0.5)


# ---------------------------------------------------------------------- cues
def quarantine(rng) -> np.ndarray:
    n = int((LOOP + XF) * SR)
    buf = np.zeros((n, 2))
    # drone: A1 + E2, each doubled and detuned so they beat slowly; the filter breathes
    drone = sum(saw(f + d, n, rng) for f in (55.0, 82.41) for d in (-0.13, 0.11))
    drone = swept_lowpass(drone, 260 + 900 * lfo(n, 3, 0.2) * lfo(n, 2, 0.6))
    drone = highpass(drone, 45) + 0.15 * np.sin(2 * np.pi * 55.0 * t_axis(n))
    buf[:, 0] += drone * 0.22
    buf[:, 1] += np.roll(drone, int(0.013 * SR)) * 0.22                     # a little width
    # vent air: brown noise, band-limited, slowly breathing in and out
    for ch in range(2):
        air = bandpass(rng.standard_normal(n), 250, 2500, order=1) * (0.25 + 0.75 * lfo(n, 10, ch * 0.3))
        buf[:, ch] += air * 0.08
    # the hull groans, a few times a loop
    for at in rng.uniform(0, LOOP, 5):
        buf_g = groan(rng.uniform(2.5, 5.0), rng.uniform(40, 52), rng.uniform(30, 38), rng)
        place(buf, buf_g, at, rng.uniform(-0.6, 0.6), 0.45)
    # distant metal ticking as the ship cools
    for at in rng.uniform(0, LOOP, 14):
        place(buf, metal_ping(rng.uniform(600, 1700), rng.uniform(1.5, 3.5), rng), at,
              rng.uniform(-0.9, 0.9), rng.uniform(0.12, 0.25))
    # now and then, a dissonant swell (A3 against B-flat 3)
    for at in (18.0, 61.0):
        m = int(9 * SR)
        tt = t_axis(m)
        cl = sum(np.sin(2 * np.pi * f * tt + rng.uniform(0, 6)) for f in (220.0, 233.08, 329.63))
        cl = lowpass(cl * (1 + 0.3 * np.sin(2 * np.pi * 5.5 * tt)), 1200)
        place(buf, cl * env(m, 4.0, 4.0), at, rng.uniform(-0.3, 0.3), 0.22)
    return master(reverb(buf, 4.5, rng, wet=0.45))


def hunted(rng) -> np.ndarray:
    n = int((LOOP + XF) * SR)
    buf = np.zeros((n, 2))
    # heartbeat: lub-dub at 64 bpm, low and felt more than heard
    beat = 60 / 64
    for k in range(int(LOOP / beat)):
        for off, g in ((0.0, 1.0), (0.24, 0.7)):
            m = int(0.35 * SR)
            tt = t_axis(m)
            thump = np.sin(2 * np.pi * (48 * np.exp(-tt * 9) + 32) * tt) * np.exp(-tt * 14)
            place(buf, thump, k * beat + off, 0.0, 0.3 * g)
    # a tightening cluster: minor seconds that swell and fade
    tt = t_axis(n)
    for f, cyc in ((146.83, 3), (155.56, 3), (220.0, 2), (233.08, 2)):
        tone = saw(f, n, rng) * (0.15 + 0.85 * lfo(n, cyc, rng.random()) ** 3)
        tone = lowpass(tone, 1800)
        p = rng.uniform(-0.7, 0.7)
        buf[:, 0] += tone * 0.16 * (1 - p) / 2
        buf[:, 1] += tone * 0.16 * (1 + p) / 2
    # sub pressure
    sub = np.sin(2 * np.pi * 36.71 * tt) * (0.4 + 0.6 * lfo(n, 6))
    buf += sub[:, None] * 0.08
    # scraping in the walls: rough noise with a fast flutter, here and there
    for at in rng.uniform(0, LOOP, 9):
        m = int(rng.uniform(0.6, 2.2) * SR)
        sc = bandpass(rng.standard_normal(m), rng.uniform(900, 1600), rng.uniform(2500, 4500))
        sc *= (0.5 + 0.5 * np.sign(np.sin(2 * np.pi * rng.uniform(18, 32) * t_axis(m)))) * env(m, 0.15, 0.4)
        place(buf, sc, at, rng.uniform(-1, 1), 0.3)
    # vent air, closer and rougher than on the quiet deck
    for ch in range(2):
        buf[:, ch] += bandpass(rng.standard_normal(n), 400, 3000, order=1) * 0.04 * (0.4 + 0.6 * lfo(n, 15, ch * 0.5))
    return master(reverb(buf, 3.0, rng, wet=0.35))


def reactor(rng) -> np.ndarray:
    n = int((LOOP + XF) * SR)
    buf = np.zeros((n, 2))
    bpm = 100
    step = 60 / bpm / 2                                                      # eighth notes
    # pulsing bass ostinato in D minor: D D F D  C D A, D
    notes = [73.42, 73.42, 87.31, 73.42, 65.41, 73.42, 110.0, 73.42]
    steps = int(LOOP / step)
    cutoff = 500 + 2200 * lfo(n, 4) ** 2
    bass = np.zeros(n)
    for k in range(steps):
        m = int(step * 0.9 * SR)
        s = saw(notes[k % len(notes)], m, rng) + 0.5 * saw(notes[k % len(notes)] * 1.005, m, rng)
        a = int(k * step * SR)
        bass[a:a + m] += s[: max(0, min(m, n - a))] * np.exp(-t_axis(m)[: max(0, min(m, n - a))] * 5)
    bass = swept_lowpass(bass, cutoff)
    buf += bass[:, None] * 0.4
    # the clock
    for k in range(int(LOOP / (step * 2))):
        place(buf, metal_ping(2400, 0.08, rng), k * step * 2, 0.35 if k % 2 else -0.35, 0.2)
    # distant klaxon swells: two tones a tritone apart, through a long hall
    for at in np.arange(6, LOOP, 15):
        m = int(4 * SR)
        tt = t_axis(m)
        kl = np.sign(np.sin(2 * np.pi * 440 * tt)) * 0.5 + np.sign(np.sin(2 * np.pi * 622.25 * tt)) * 0.5
        kl = bandpass(kl, 300, 1400) * env(m, 0.8, 1.5)
        place(buf, kl, at, rng.uniform(-0.5, 0.5), 0.16)
    # rising noise: tension that builds over each 15 s phrase
    for ch in range(2):
        rise = (np.arange(n) % int(15 * SR)) / (15 * SR)
        noise = highpass(rng.standard_normal(n), 1500) * rise ** 2
        buf[:, ch] += noise * 0.03
    # floor rumble
    buf += (np.sin(2 * np.pi * 36.71 * t_axis(n)) * 0.08)[:, None]
    return master(reverb(buf, 2.2, rng, wet=0.25))


# ---------------------------------------------------------------------- the title theme
def string_note(freq: float, sec: float, rng, attack: float = 3.0, release: float = 4.0,
                bright: float = 1.0, voices: int = 5) -> np.ndarray:
    """One bowed note from a small string section: detuned saw voices, each with its own slowly
    blooming vibrato, darkened, with body resonances and a breath of bow noise. Mono."""
    n = int(sec * SR)
    t = t_axis(n)
    out = np.zeros(n)
    bloom = np.clip(t / 2.5, 0, 1)                                    # vibrato grows into the note
    for v in range(voices):
        cents = rng.uniform(-7, 7)
        rate = rng.uniform(4.6, 5.6)
        depth = rng.uniform(0.0018, 0.0035)
        f = freq * 2 ** (cents / 1200) * (1 + depth * bloom * np.sin(2 * np.pi * rate * t + rng.uniform(0, 6)))
        ph = np.cumsum(f) / SR + rng.random()
        out += 2 * (ph % 1.0) - 1
    out /= voices
    out = lowpass(out, min(7000, (2200 + 4 * freq) * bright), order=2)
    body = bandpass(out, 250, 600) * 0.5 + bandpass(out, 900, 1400) * 0.3 + bandpass(out, 2300, 3200) * 0.15
    bow = bandpass(rng.standard_normal(n), max(freq * 4, 1500), 6000) * 0.02   # rosin and hair
    tone = out * 0.6 + body + bow
    a, r = int(attack * SR), int(release * SR)
    e = np.ones(n)
    e[:a] = np.sin(np.linspace(0, np.pi / 2, a)) ** 2                # a slow, bowed swell
    e[-r:] *= np.cos(np.linspace(0, np.pi / 2, r)) ** 2
    return tone * e


def ping_pong(buf: np.ndarray, delay: float, feedback: float, repeats: int, damp_hz: float) -> np.ndarray:
    """A long stereo echo: each repeat bounces to the other side, darker and quieter. Repeats
    wrap around the loop, so the echoes of the last phrase fall on the first."""
    d = int(delay * SR)
    out = buf.copy()
    tap = buf.copy()
    for k in range(repeats):
        tap = np.roll(tap[:, ::-1], d, axis=0) * feedback                  # swap sides, delay
        tap = lowpass(tap.T, damp_hz, order=1).T
        out += tap
    return out


def title(rng) -> np.ndarray:
    """Main menu: quiet strings in a vast, empty space. D minor, leaning on the flat second
    (E-flat) and the tritone (A-flat) - nothing ever quite resolves. Phrases swell slowly,
    hang, and echo away while the next one gathers."""
    n = int((LOOP + XF) * SR)
    buf = np.zeros((n, 2))
    D2, D3 = 73.42, 146.83
    # the cello: a low D that never leaves, breathing in long swells
    for at_s in (0.0, 30.0, 60.0):
        place(buf, string_note(D2, 34.0, rng, attack=6, release=8, bright=0.6, voices=4), at_s, -0.15, 0.35)
    # chords: (start, length, notes Hz) - Dm with E-flat, B-flat over D, an A-flat tritone rub,
    # G minor with a raised edge, and back to the unresolved D
    phrases = [
        (2.0, 16.0, (146.83, 174.61, 220.00, 311.13)),     # D F A  Eb   - minor with a flat 2nd
        (17.0, 16.0, (116.54, 146.83, 174.61, 233.08)),    # Bb D F Bb   - the floor drops
        (32.0, 15.0, (146.83, 207.65, 233.08, 293.66)),    # D Ab Bb D   - the tritone
        (46.0, 16.0, (98.00, 146.83, 196.00, 233.08)),     # G D G Bb    - G minor, hollow
        (61.0, 15.0, (138.59, 164.81, 207.65, 277.18)),    # C# E G# C#  - a sliding half-step up
        (75.0, 17.0, (146.83, 174.61, 220.00, 293.66)),    # D F A D     - home, still uneasy
    ]
    for start, length, notes in phrases:
        for i, f in enumerate(notes):
            pan = (-0.5, 0.45, -0.2, 0.25)[i]
            place(buf, string_note(f, length, rng, attack=4.5, release=5.5, bright=0.8), start + i * 0.35,
                  pan, 0.16)
    # high violins: lonely long notes, very quiet, mostly the dissonant ones
    for start, f in ((9.0, 622.25), (38.0, 830.61), (52.0, 587.33), (80.0, 622.25)):
        place(buf, string_note(f, 9.0, rng, attack=3.5, release=4.5, bright=0.7, voices=3), start,
              rng.uniform(-0.7, 0.7), 0.05)
    # a faint, distant air, so the silence has a room in it
    for ch in range(2):
        buf[:, ch] += bandpass(brown(n, rng), 120, 700) * 0.04 * (0.5 + 0.5 * lfo(n, 4, ch * 0.4))
    # echo for a time: ping-pong repeats, then a big dark hall
    buf = ping_pong(buf, delay=1.15, feedback=0.48, repeats=7, damp_hz=3200)
    return master(reverb(buf, 7.0, rng, wet=0.55, damp_hz=4200, width=0.45), peak_db=-6.0)


# ---------------------------------------------------------------------- the chase
def midi(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


def kick(rng) -> np.ndarray:
    t = t_axis(int(0.32 * SR))
    body = np.sin(2 * np.pi * np.cumsum(45 + 95 * np.exp(-t * 28)) / SR) * np.exp(-t * 9)
    click = highpass(rng.standard_normal(len(t)), 2500) * np.exp(-t * 300) * 0.4
    return body + click


def snare(rng, tight: float = 1.0) -> np.ndarray:
    t = t_axis(int(0.22 * SR))
    tone = np.sin(2 * np.pi * 185 * t) * np.exp(-t * 30) * 0.6
    rattle = bandpass(rng.standard_normal(len(t)), 1200, 7000) * np.exp(-t * 18 * tight)
    return tone + rattle


def hat(rng, open_: bool = False) -> np.ndarray:
    t = t_axis(int((0.18 if open_ else 0.05) * SR))
    n = highpass(rng.standard_normal(len(t)), 7000)
    ring = np.sign(np.sin(2 * np.pi * 3170 * t)) * np.sign(np.sin(2 * np.pi * 4730 * t))   # metallic
    return (n * 0.7 + highpass(ring, 5000) * 0.3) * np.exp(-t * (14 if open_ else 70))


def tom(rng, f: float) -> np.ndarray:
    t = t_axis(int(0.4 * SR))
    return np.sin(2 * np.pi * np.cumsum(f * (1 + 0.6 * np.exp(-t * 20))) / SR) * np.exp(-t * 7) \
        + bandpass(rng.standard_normal(len(t)), 200, 2000) * np.exp(-t * 40) * 0.2


def bass_note(f: float, sec: float, rng, accent: float = 1.0) -> np.ndarray:
    """A plucky, gritty bass: two detuned saws, the filter snapping shut after each pluck."""
    t = t_axis(int(sec * SR))
    raw = saw(f, len(t), rng) + saw(f * 1.006, len(t), rng) * 0.7 + np.sin(2 * np.pi * f / 2 * t) * 0.6
    bright = lowpass(raw, 2200 * accent) * np.exp(-t * 22)
    body = lowpass(raw, 320)
    return (body * 0.7 + bright * 0.6) * env(len(t), 0.003, min(0.03, sec * 0.3))


def lead_note(f: float, sec: float, rng, warm: bool = False) -> np.ndarray:
    """The chase lead: detuned square + saw with a touch of vibrato - bright and urgent
    (warm=True: a darker, cello-ish version for the low statement)."""
    t = t_axis(int(sec * SR))
    vib = 1 + 0.004 * np.clip(t / 0.25, 0, 1) * np.sin(2 * np.pi * 6 * t)
    ph = np.cumsum(f * vib) / SR
    sq = np.where((ph + rng.random()) % 1.0 < 0.5, 1.0, -1.0)
    sw = 2 * ((ph * 1.004 + rng.random()) % 1.0) - 1
    tone = lowpass(sq * 0.5 + sw * 0.6, 1600 if warm else 4200)
    return tone * env(len(t), 0.008, min(0.06, sec * 0.4))


def stab(freqs, sec: float, rng) -> np.ndarray:
    """A short brassy chord hit on the off-beat."""
    t = t_axis(int(sec * SR))
    raw = sum(saw(f, len(t), rng) + saw(f * 1.005, len(t), rng) for f in freqs)
    return lowpass(raw, 2600) * np.exp(-t * 9) * env(len(t), 0.004, 0.03)


def chase(rng) -> np.ndarray:
    """The Remnant has seen you. ~171 bpm (exactly 64 bars in the 90 s loop, so the groove loops
    in time), D minor with a Phrygian-dominant turn (the C-sharp over A). Eight 8-bar sections:
    drums + bass / + the lead / + stabs and 16th hats / tom breakdown / the lead low and dark /
    full / harmonised lead / a snare roll that builds back into the top."""
    n = int((LOOP + XF) * SR)
    buf = np.zeros((n, 2))
    beat = LOOP / 256
    six = beat / 4
    roots = [62, 62, 58, 58, 55, 55, 57, 57]                            # D D Bb Bb G G A A (MIDI)
    third = [3, 3, 4, 4, 3, 3, 4, 4]                                    # minor / major chord thirds
    bass_pat = [0, 0, 12, 0, 0, 12, 0, 0, 0, 0, 12, 0, 7, 0, 10, 12]  # 16ths, from the bar's root
    melody = [  # (beat in the 8-bar phrase, length in beats, MIDI)
        *[(i * .5, .5, m) for i, m in enumerate([74, 74, 81, 74, 82, 81, 77, 74])],
        (4, 1, 75), (5, .5, 74), (5.5, .5, 72), (6, 1.5, 73), (7.5, .5, 69),
        *[(8 + i * .5, .5, m) for i, m in enumerate([70, 74, 77, 82, 81, 77, 74, 77])],
        (12, 1, 79), (13, .5, 77), (13.5, .5, 75), (14, 2, 74),
        *[(16 + i * .5, .5, m) for i, m in enumerate([79, 79, 86, 79, 82, 81, 79, 77])],
        (20, 1, 75), (21, .5, 74), (21.5, .5, 75), (22, 1, 77), (23, 1, 79),
        *[(24 + i * .5, .5, m) for i, m in enumerate([81, 82, 81, 79, 77, 76, 73, 76])],
        (28, 2, 81), (30, .5, 73), (30.5, .5, 74), (31, .5, 76), (31.5, .5, 77),
    ]
    scale_up = {69: 72, 70: 74, 72: 76, 73: 76, 74: 77, 75: 79, 76: 79, 77: 81, 79: 82, 81: 85,
                82: 86, 86: 89}                                         # a diatonic third above
    bars = int(np.ceil((LOOP + XF) / (4 * beat))) + 1
    for bar in range(bars):
        sec = (bar // 8) % 8                                             # which section
        b8 = bar % 8
        t0 = bar * 4 * beat
        root = roots[b8]
        drums = sec != 3
        # ---- drums
        if drums:
            for k in (0, 1.5, 2, 3.5) if sec in (2, 5, 6) else (0, 1.5, 2.5):
                place(buf, kick(rng), t0 + k * beat, 0.0, 0.9)
            for k in (1, 3):
                place(buf, snare(rng), t0 + k * beat, 0.05, 0.6)
            step = six if sec in (2, 5, 6) else 2 * six
            for i in range(int(4 * beat / step)):
                place(buf, hat(rng, open_=(i * step / beat) % 2 == 1.5), t0 + i * step, 0.35,
                      0.16 if i % 2 else 0.24)
        else:                                                            # breakdown: toms + clanks
            for i, f in enumerate((110, 110, 82, 98, 110, 82, 73, 82)):
                place(buf, tom(rng, f), t0 + i * beat / 2, -0.3 + 0.6 * (i % 2), 0.45)
            if b8 in (0, 4):
                place(buf, metal_ping(rng.uniform(380, 520), 1.2, rng), t0, rng.uniform(-0.6, 0.6), 0.3)
        if sec == 7 and b8 >= 6:                                         # snare roll into the top
            for i in range(32):
                place(buf, snare(rng, 1.6), t0 + (b8 - 6) * 0 + i * six / 2, 0.0, 0.2 + 0.4 * i / 32)
        # ---- bass: 16th ostinato on the bar's root
        for i, off in enumerate(bass_pat):
            m = root - 12 + off
            if off == 0 and i % 4 == 0 and b8 in (6, 7):
                m = root - 12                                            # keep the A pedal solid
            place(buf, bass_note(midi(m), six * 0.95, rng, accent=1.4 if i % 4 == 0 else 0.8),
                  t0 + i * six, -0.05, 0.55 if i % 4 == 0 else 0.4)
        # ---- stabs on the off-beats
        if sec in (2, 5, 6):
            chord = [midi(root), midi(root + third[b8]), midi(root + 7)]
            for k in (0.5, 1.5, 2.5, 3.5):
                place(buf, stab(chord, beat * 0.45, rng), t0 + k * beat, 0.4 if k % 2 else -0.4, 0.12)
        # ---- the lead melody (once per 8-bar phrase, at the phrase's first bar)
        if b8 == 0 and sec in (1, 2, 4, 5, 6):
            shift = -12 if sec == 4 else 0
            for b, length, m in melody:
                note = lead_note(midi(m + shift), length * beat * 0.92, rng, warm=(sec == 4))
                place(buf, note, t0 + b * beat, -0.2, 0.32)
                if sec == 6:
                    place(buf, lead_note(midi(scale_up.get(m, m + 3)), length * beat * 0.92, rng),
                          t0 + b * beat, 0.3, 0.2)
        # ---- a riser into each section change
        if b8 == 7:
            m = int(4 * beat * SR)
            rise = highpass(rng.standard_normal(m), 1500) * np.linspace(0, 1, m) ** 3
            place(buf, rise, t0, rng.uniform(-0.3, 0.3), 0.08)
    # the lead gets a dotted-eighth echo, the room is small and hard
    echo = ping_pong(buf, delay=beat * 0.75, feedback=0.22, repeats=3, damp_hz=3500)
    buf = buf * 0.7 + echo * 0.3
    return master(reverb(buf, 1.3, rng, wet=0.16, damp_hz=5000, width=0.5), peak_db=-1.0)


CUES = {"title": title, "quarantine": quarantine, "hunted": hunted, "chase": chase, "reactor": reactor}


def play(name: str) -> None:
    """Loop a rendered cue forever with tcod.sdl.audio (no extra dependencies)."""
    import time
    import tcod.sdl.audio
    sr, data = wavfile.read(OUT / f"{name}.wav")
    sound = data.astype(np.float32) / 32768
    device = tcod.sdl.audio.get_default_playback().open(frequency=sr)      # tcod: SDL audio
    mixer = tcod.sdl.audio.BasicMixer(device)       # fine for a test; the game would use streams
    mixer.play(sound, loops=-1, volume=0.8)
    print(f"looping {name} ({len(sound) / sr:.0f} s) - listen for the seam every 90 s. Ctrl+C to stop.")
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass


def main() -> None:
    if len(sys.argv) > 2 and sys.argv[1] == "play":
        play(sys.argv[2])
        return
    args = sys.argv[1:]
    only = [a for a in args if a in CUES]
    nums = [a for a in args if a.isdigit()]
    seed = int(nums[0]) if nums else 1979
    OUT.mkdir(exist_ok=True)
    for name, fn in CUES.items():
        if only and name not in only:
            continue
        audio = fn(np.random.default_rng(seed))
        path = OUT / f"{name}.wav"
        wavfile.write(path, SR, (audio * 32767).astype(np.int16))
        print(f"{path}  {len(audio) / SR:.0f} s")


if __name__ == "__main__":
    main()
