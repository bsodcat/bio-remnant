"""Render the game's music and sound effects into audio/ (shipped with the game).

    python tools/build_audio.py

The music (tools/ambient.py) and effects (tools/sfx.py) are synthesized with numpy + scipy;
the physical effects (doors, fire, footsteps...) are then replaced by edits of CC0 recordings
(tools/sfx_found.py, needs ffmpeg). The game itself needs none of
that: this renders them once, with the same seeds as the listening tests, and downsamples to 22.05 kHz 16-bit WAV (the stdlib `wave` module reads them;
SDL resamples to the sound card). Loops are resampled circularly so their seams stay seamless.
"""
from __future__ import annotations

import sys
import wave
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ambient  # noqa: E402
import sfx  # noqa: E402
import sfx_found  # noqa: E402

OUT = HERE.parent / "audio"
RATE = 22050


def write(path: Path, x: np.ndarray, loop: bool) -> None:
    """44.1 kHz float -> 22.05 kHz int16 WAV."""
    if loop:                                   # wrap-pad so the filter sees the loop as circular
        pad = 2000
        x = np.concatenate([x[-pad:], x, x[:pad]])
        y = resample_poly(x, 1, 2, axis=0)[pad // 2: -pad // 2]
    else:
        y = resample_poly(x, 1, 2, axis=0)
    y = np.clip(y, -1, 1)
    data = (y * 32767).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1 if data.ndim == 1 else data.shape[1])
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(data.tobytes())


def main() -> None:
    for name, fn in ambient.CUES.items():
        write(OUT / "music" / f"{name}.wav", fn(np.random.default_rng(1979)), loop=True)
        print("music", name)
    for name, fn in sfx.EFFECTS.items():               # same order + rng as the listening test
        write(OUT / "sfx" / f"{name}.wav", fn(), loop=False)
    sfx_found.build(OUT / "sfx")                       # after all of them: it matches their loudness
    print(f"{len(sfx.EFFECTS)} effects, {len(sfx_found.EFFECTS)} from recordings")
    total = sum(p.stat().st_size for p in OUT.rglob("*.wav")) / 1e6
    print(f"audio/: {total:.1f} MB")


if __name__ == "__main__":
    main()
