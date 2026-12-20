"""Paint the remaining station32-detail textures in the style of the hand-edited ones:
muted grimy metal, top-left light, bevels, wear, painted at 4x then box-downsampled to 32x32.

usage: python tools/station32_detail.py <pack dir> [out dir] [names...]
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

N, K = 32, 4
W = N * K
YY, XX = np.mgrid[0:W, 0:W].astype(np.float32)


# ---------------------------------------------------------------- helpers
def fbm(seed, cell=16, octaves=4, sx=1.0, sy=1.0):
    """Smooth value noise in 0..1; cell = feature size in 4x pixels; sx/sy stretch."""
    r = np.random.default_rng(seed)
    out = np.zeros((W, W), np.float32)
    amp, tot, c = 1.0, 0.0, float(cell)
    for _ in range(octaves):
        gw = max(2, int(W / (c * sx)) + 2)
        gh = max(2, int(W / (c * sy)) + 2)
        g = r.random((gh, gw)).astype(np.float32)
        im = Image.fromarray(g, mode="F").resize((W, W), Image.BICUBIC)
        out += amp * np.asarray(im)
        tot += amp
        amp *= 0.5
        c = max(1.0, c / 2)
    return np.clip(out / tot, 0, 1)


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def S(*v):
    return [x * K for x in v]


def mask(fn):
    im = Image.new("L", (W, W), 0)
    fn(ImageDraw.Draw(im))
    return np.asarray(im) > 127


def rect(x0, y0, x1, y1, r=0):
    if r:
        return mask(lambda d: d.rounded_rectangle(S(x0, y0, x1, y1), radius=r * K, fill=255))
    return mask(lambda d: d.rectangle(S(x0, y0, x1, y1), fill=255))


def ellipse(x0, y0, x1, y1):
    return mask(lambda d: d.ellipse(S(x0, y0, x1, y1), fill=255))


def circle(cx, cy, r):
    return ellipse(cx - r, cy - r, cx + r, cy + r)


def ring(cx, cy, r0, r1):
    return circle(cx, cy, r1) & ~circle(cx, cy, r0)


def poly(pts):
    return mask(lambda d: d.polygon([(x * K, y * K) for x, y in pts], fill=255))


def line(pts, w):
    return mask(lambda d: d.line([(x * K, y * K) for x, y in pts], fill=255, width=int(w * K), joint="curve"))


def shift(m, dy, dx):
    out = np.zeros_like(m)
    h, w = m.shape
    ys, yd = (slice(0, h - dy), slice(dy, h)) if dy >= 0 else (slice(-dy, h), slice(0, h + dy))
    xs, xd = (slice(0, w - dx), slice(dx, w)) if dx >= 0 else (slice(-dx, w), slice(0, w + dx))
    out[yd, xd] = m[ys, xs]
    return out


def blur(a, r):
    from scipy.ndimage import gaussian_filter
    return gaussian_filter(a.astype(np.float32), r / 2, mode="nearest")


class Canvas:
    def __init__(self):
        self.rgb = np.zeros((W, W, 3), np.float32)
        self.a = np.zeros((W, W), np.float32)
        self.seed = 1

    def paint(self, m, color, rough=0.12, bevel=0.75, hi=1.3, lo=0.55, grime=0.25,
              ao=0.25, light=0.28, cyl=None, streak=0.0, rust=0.0, cell=6):
        """Fill mask m with a material: noisy base, top-left light, AO at the edges,
        bevel highlight/shadow, grime blotches, rust, vertical streaks."""
        self.seed += 7
        s = self.seed
        col = np.array(color, np.float32) / 255
        n = fbm(s, cell)
        base = col[None, None, :] * (1 + rough * (n - 0.5) * 2)[..., None]
        base = np.broadcast_to(base, (W, W, 3)).copy()
        if light:
            base *= (1 + light / 2 - light * (XX + YY) / (2 * W))[..., None]
        if cyl:
            ys, xs = np.nonzero(m)
            if cyl == "h":
                t = (XX - xs.min()) / max(1, xs.max() - xs.min())
            else:
                t = (YY - ys.min()) / max(1, ys.max() - ys.min())
            t = np.clip(t, 0, 1)
            sh = 0.45 + 0.75 * np.sin(np.pi * t) ** 0.7 + 0.35 * np.exp(-((t - 0.3) / 0.08) ** 2)
            base *= sh[..., None]
        if ao:
            inner = np.clip((blur(m, 2.5 * K) - 0.5) * 2.2, 0, 1)
            base *= (1 - ao + ao * inner)[..., None]
        if grime:
            g = fbm(s + 1, 22)
            d = smooth(0.52, 0.78, g) * grime
            dirt = np.array([0.20, 0.17, 0.11], np.float32)
            base = base * (1 - d[..., None] * 0.7) + dirt * d[..., None] * 0.35
        if streak:
            st = fbm(s + 2, 10, sx=0.25, sy=4)
            d = smooth(0.55, 0.85, st) * streak
            base *= (1 - d * 0.55)[..., None]
        if rust:
            rr = fbm(s + 3, 9)
            d = smooth(0.6, 0.8, rr) * rust
            rc = np.array([0.42, 0.22, 0.10], np.float32) * (0.7 + 0.6 * fbm(s + 4, 3))[..., None]
            base = base * (1 - d[..., None]) + rc * d[..., None]
        if bevel:
            b = max(1, int(round(bevel * K)))
            tl = m & ~shift(m, b, b)
            br = m & ~shift(m, -b, -b)
            base[tl] *= hi
            base[br] *= lo
        self.rgb[m] = np.clip(base[m], 0, 1)
        self.a[m] = 1

    def tint(self, m, factor):
        self.rgb[m] *= factor

    def glow(self, m, color, strength=0.8, radius=2.0, inside=True):
        c = np.array(color, np.float32) / 255
        g = blur(m, radius * K) * strength
        add = g[..., None] * c
        self.rgb[m] = np.clip(self.rgb[m] * 0.3 + c * 1.0, 0, 1)
        sel = self.a > 0 if inside else np.ones_like(self.a, bool)
        self.rgb[sel] = np.clip(self.rgb[sel] + add[sel], 0, 1)

    def rivet(self, x, y, r=0.9, color=(120, 116, 104)):
        self.paint(circle(x, y, r), color, rough=0.05, bevel=0.35, hi=1.6, lo=0.4, grime=0, ao=0)

    def shadow(self, m, dx=1.0, dy=1.0, strength=0.45):
        """Drop shadow of m onto what is already painted."""
        sh = blur(shift(m, int(dy * K), int(dx * K)), 1.0 * K) * strength
        sh[m] = 0
        self.rgb *= (1 - sh)[..., None]

    def out(self, seed=0, sat=0.88, noise=0.035):
        a = self.a
        prem = self.rgb * a[..., None]
        small = lambda x: np.asarray(Image.fromarray(x.astype(np.float32), mode="F")
                                     .resize((N, N), Image.BOX))
        a32 = small(a)
        rgb = np.stack([small(prem[..., i]) for i in range(3)], -1) / np.maximum(a32, 1e-4)[..., None]
        r = np.random.default_rng(seed)
        rgb *= (1 + r.normal(0, noise, (N, N)))[..., None]
        grey = rgb.mean(-1, keepdims=True)
        rgb = grey + (rgb - grey) * sat
        out = np.zeros((N, N, 4), np.uint8)
        out[..., :3] = np.clip(rgb * 255, 0, 255).astype(np.uint8)
        out[..., 3] = np.where(a32 >= 0.5, 255, 0)
        out[out[..., 3] == 0, :3] = 0
        return Image.fromarray(out, "RGBA")


FULL = rect(0, 0, 32, 32)


# ---------------------------------------------------------------- the things
def battery(c):
    c.paint(rect(13, 4.5, 19, 9, 1), (120, 118, 110), bevel=0.5, grime=0.2)
    c.paint(rect(14.5, 3, 17.5, 5), (150, 140, 110), bevel=0.4, grime=0)
    body = rect(9.5, 8, 22.5, 30, 2)
    c.paint(body, (72, 78, 60), cyl="h", bevel=0, grime=0.35, rough=0.15)
    for y0 in (8, 27.5):
        c.paint(rect(9.5, y0, 22.5, y0 + 2.5, 1), (110, 108, 100), cyl="h", bevel=0, grime=0.2)
    c.paint(rect(11.5, 12, 20.5, 26), (128, 120, 92), cyl="h", bevel=0, grime=0.5, rough=0.2)
    c.paint(rect(13, 13.5, 19, 24.5), (22, 26, 20), bevel=0.4, hi=0.6, lo=1.4, grime=0, light=0)
    for i, y in enumerate((14.5, 18, 21.5)):
        m = rect(14, y, 18, y + 2.2)
        c.paint(m, (90, 200, 90) if i else (40, 70, 40), bevel=0, grime=0, ao=0, light=0, rough=0.1)
        if i:
            c.glow(m, (70, 190, 80), 0.25, 1.2)


def bay_door(c):
    c.paint(FULL, (78, 76, 70), bevel=0, grime=0.3, rust=0.3)
    stripes = (((XX + YY) // (7 * K)) % 2 == 0)
    for y0, y1 in ((2, 15), (17, 30)):
        p = rect(1, y0, 31, y1)
        c.paint(p, (170, 132, 38), bevel=0.8, grime=0.35, streak=0.5, rough=0.18)
        dark = p & stripes
        c.paint(dark, (34, 31, 27), bevel=0, grime=0.2, streak=0.3, light=0.2)
        chip = p & (smooth(0.6, 0.66, fbm(c.seed + 50, 5)) > 0.5)
        c.paint(chip, (112, 106, 96), bevel=0, grime=0.1, ao=0)
        c.paint(p & ~shift(p, -K, 0) | (p & ~shift(p, K, 0)), (40, 38, 34), bevel=0, grime=0, ao=0)
    c.paint(rect(0, 15, 32, 17), (28, 27, 24), bevel=0.4, hi=0.6, lo=1.3, grime=0, ao=0)
    c.paint(rect(0, 0, 32, 2), (60, 58, 52), bevel=0.4, grime=0.2)
    c.paint(rect(0, 30, 32, 32), (50, 48, 44), bevel=0.4, grime=0.2)
    for x in (4, 12, 20, 28):
        c.rivet(x, 1, 0.7)
        c.rivet(x, 31, 0.7)


def bunk(c):
    frame = rect(6, 2, 26, 30.5, 1)
    c.paint(frame, (92, 94, 90), bevel=0.8, grime=0.25, rust=0.2)
    c.paint(rect(7.5, 3.5, 24.5, 29), (26, 25, 23), bevel=0, grime=0, ao=0)
    mat = rect(8, 4, 24, 28.5, 1.5)
    c.paint(mat, (80, 86, 70), rough=0.3, cell=10, bevel=0.6, grime=0.4, ao=0.35)
    wr = fbm(c.seed + 9, 12, sx=0.4, sy=1.6)
    c.tint(mat & (YY > 13 * K), (0.85 + 0.3 * wr[mat & (YY > 13 * K)])[:, None])
    c.paint(rect(8, 11.5, 24, 14, 1), (150, 146, 128), rough=0.15, bevel=0.5, grime=0.3)
    pil = rect(9.5, 4.5, 22.5, 10.5, 2.5)
    c.paint(pil, (168, 162, 146), rough=0.2, cell=8, bevel=0.6, grime=0.35, ao=0.4)
    c.shadow(pil, 0.6, 0.8, 0.35)
    for x in (7, 25):
        for y in (3, 29.5):
            c.rivet(x, y, 0.7)


def clamp_panel(c):
    c.paint(ellipse(12.5, 2, 19.5, 8), (200, 140, 40), bevel=0.5, hi=1.5, grime=0)
    c.glow(circle(16, 4.5, 1.6), (255, 190, 70), 0.6, 1.5)
    c.paint(rect(11, 6.5, 21, 8), (70, 66, 58), bevel=0.3, grime=0)
    box = rect(6, 7.5, 26, 30.5, 1)
    c.paint(box, (128, 108, 56), bevel=0.9, grime=0.4, rust=0.25, streak=0.4)
    plate = rect(8.5, 10, 23.5, 27)
    c.paint(plate, (62, 58, 44), bevel=0.6, hi=0.6, lo=1.35, grime=0.3)
    c.paint(rect(14.5, 12, 17.5, 25, 1), (20, 19, 17), bevel=0, grime=0, ao=0)
    base = rect(10.5, 23, 21.5, 26.5, 0.8)
    c.paint(base, (150, 132, 78), bevel=0.5, grime=0.3)
    lever = line([(16, 24), (20.5, 13.5)], 2.0)
    c.shadow(lever, 1.0, 1.0, 0.5)
    c.paint(lever, (140, 138, 130), bevel=0.4, grime=0.1, rough=0.05)
    knob = circle(21, 12.5, 2.4)
    c.shadow(knob, 0.8, 0.8, 0.5)
    c.paint(knob, (200, 160, 60), bevel=0.6, hi=1.6, lo=0.45, grime=0.1)
    hz = rect(8.5, 28, 23.5, 29.5) & (((XX - YY) // (2 * K)) % 2 == 0)
    c.paint(rect(8.5, 28, 23.5, 29.5), (180, 140, 40), bevel=0, grime=0.4, ao=0)
    c.paint(hz, (30, 28, 24), bevel=0, grime=0.2, ao=0)
    for x, y in ((7.5, 9), (24.5, 9), (7.5, 29), (24.5, 29)):
        c.rivet(x, y, 0.7)


def conduit(c):
    for x in (9, 15, 21):
        cab = rect(x, 0, x + 3.5, 12)
        c.paint(cab, (58, 54, 46), cyl="h", bevel=0, grime=0.2, ao=0, light=0.1)
        for y in (1.5, 5.5, 9.5):
            c.paint(rect(x - 0.3, y, x + 3.8, y + 1.3) & ~rect(0, 0, x - 0.2, 32), (165, 130, 40),
                    cyl="h", bevel=0, grime=0.3, ao=0, light=0.1)
    box = rect(6, 10, 27, 29.5, 1)
    c.paint(box, (98, 96, 88), bevel=0.9, grime=0.45, streak=0.5, rust=0.2)
    lab = rect(10, 13.5, 23, 26)
    c.paint(lab, (172, 138, 44), bevel=0.4, hi=1.2, lo=0.7, grime=0.5, rough=0.2)
    bolt = poly([(17.5, 14.5), (12.5, 20.5), (16, 20.5), (14, 25), (20.5, 18.5), (16.8, 18.5), (19.5, 14.5)])
    c.paint(bolt, (30, 28, 22), bevel=0, grime=0.1, ao=0, light=0)
    chip = lab & (smooth(0.62, 0.68, fbm(c.seed + 77, 4)) > 0.5)
    c.paint(chip, (110, 106, 96), bevel=0, grime=0.2, ao=0)
    for x, y in ((7.5, 11.5), (25.5, 11.5), (7.5, 28), (25.5, 28)):
        c.rivet(x, y, 0.7)
    c.glow(circle(24.5, 15, 0.9), (255, 120, 50), 0.4, 1.0)


def console(c):
    for x in (8, 22):
        c.paint(rect(x, 23, x + 2.5, 30.5), (48, 47, 44), cyl="h", bevel=0, grime=0.2)
    c.paint(rect(6, 29, 26, 30.5), (40, 39, 36), bevel=0.3, grime=0.2)
    body = rect(4, 5.5, 28, 25, 1)
    c.paint(body, (104, 98, 82), bevel=0.9, grime=0.4, streak=0.3)
    scr = rect(6.5, 7.5, 25.5, 15.5)
    c.paint(scr, (16, 20, 18), bevel=0.6, hi=0.5, lo=1.6, grime=0, light=0.4, rough=0.2)
    for i, (x1, y) in enumerate(((19, 9), (15, 11), (21, 13))):
        m = rect(8, y, x1, y + 0.9)
        c.paint(m, (70, 150, 90), bevel=0, grime=0, ao=0, light=0, rough=0.25)
    c.glow(scr & (YY > 8.5 * K) & (YY < 14.5 * K) & (XX < 21 * K), (40, 110, 60), 0.12, 1.2)
    c.paint(rect(6.5, 17, 25.5, 23), (70, 66, 56), bevel=0.4, hi=0.7, lo=1.3, grime=0.3)
    lit = {(0, 1): (90, 160, 200), (1, 4): (210, 150, 60), (0, 5): (90, 190, 100), (1, 0): (200, 70, 60)}
    for row in range(2):
        for col in range(6):
            x, y = 7.5 + col * 3, 18 + row * 2.6
            m = rect(x, y, x + 2, y + 1.6)
            if (row, col) in lit:
                c.paint(m, lit[(row, col)], bevel=0, grime=0, ao=0, light=0)
                c.glow(m, lit[(row, col)], 0.2, 0.8)
            else:
                c.paint(m, (120, 116, 100), bevel=0.3, hi=1.4, grime=0.2, ao=0)


def corridor(c):
    c.paint(FULL, (16, 15, 13), bevel=0, grime=0.2, light=0.1, rough=0.3)
    for i in range(8):
        y = 0.8 + 4 * i
        bar = rect(3, y, 29, y + 2)
        c.shadow(bar, 0, 1.0, 0.6)
        c.paint(bar, (112, 106, 70), bevel=0.4, hi=1.4, lo=0.5, grime=0.45, rust=0.25, ao=0.1)
    beam = rect(14, 0, 18, 32)
    c.shadow(beam, 0.8, 0, 0.5)
    c.paint(beam, (70, 68, 48), bevel=0.5, hi=1.3, lo=0.55, grime=0.4, rust=0.3, ao=0)
    for x0 in (0, 29):
        rail = rect(x0, 0, x0 + 3, 32)
        c.paint(rail, (128, 122, 78), bevel=0.6, hi=1.35, grime=0.4, rust=0.3, cyl="h", ao=0)
        for y in (4, 12, 20, 28):
            c.rivet(x0 + 1.5, y, 0.6, (150, 142, 100))


def desk(c):
    chair = rect(11, 23, 21, 31.5, 3)
    c.paint(chair, (46, 45, 43), bevel=0.6, grime=0.2, rough=0.2)
    c.paint(rect(12.5, 25, 19.5, 30, 2.5), (60, 58, 54), bevel=0.4, grime=0.3, rough=0.25)
    top = rect(3.5, 4.5, 28.5, 23.5, 0.8)
    c.shadow(top, 0.8, 1.0, 0.5)
    c.paint(top, (98, 86, 66), bevel=0.8, grime=0.4, rough=0.14, cell=4)
    c.paint(rect(3.5, 21.5, 28.5, 23.5), (62, 54, 42), bevel=0.3, grime=0.2, ao=0)
    p1 = poly([(6.5, 8), (14.5, 7), (15.5, 15.5), (7.5, 16.5)])
    c.shadow(p1, 0.5, 0.5, 0.35)
    c.paint(p1, (168, 162, 140), bevel=0, grime=0.45, rough=0.08, ao=0.2)
    for y in (9.5, 11, 12.5, 14):
        c.tint(p1 & line([(8, y), (13.5, y - 0.7)], 0.5), 0.6)
    p2 = poly([(11, 11), (17.5, 12), (16.5, 19), (10, 18)])
    c.shadow(p2, 0.5, 0.5, 0.35)
    c.paint(p2, (150, 146, 128), bevel=0, grime=0.4, rough=0.08, ao=0.2)
    kb = rect(17, 15, 26.5, 19.5, 0.5)
    c.shadow(kb, 0.5, 0.6, 0.4)
    c.paint(kb, (54, 52, 48), bevel=0.4, hi=1.5, grime=0.2)
    keys = kb & (((XX // K) % 2 == 0) & ((YY // K) % 2 == 0)) & ~rect(17, 15, 26.5, 15.8)
    c.tint(keys, 1.6)
    mug = circle(23, 9, 2.3)
    c.shadow(mug, 0.6, 0.6, 0.5)
    c.paint(mug, (128, 58, 44), bevel=0.4, hi=1.4, grime=0.2)
    c.paint(circle(23, 9, 1.4), (34, 22, 16), bevel=0.3, hi=0.6, lo=1.3, grime=0, ao=0)


def dock_pad(c):
    c.paint(FULL, (52, 56, 62), bevel=0, grime=0.35, rough=0.15, streak=0.2)
    for p in (rect(1, 1, 15.5, 15.5), rect(16.5, 1, 31, 15.5), rect(1, 16.5, 15.5, 31), rect(16.5, 16.5, 31, 31)):
        c.paint(p, (58, 62, 68), bevel=0.4, hi=1.25, lo=0.6, grime=0.35, rough=0.15)
    paint = (ring(16, 16, 9.5, 11.5) | rect(15, 6, 17, 26) | rect(6, 15, 26, 17)) & ~circle(16, 16, 2.5)
    worn = paint & (smooth(0.35, 0.45, fbm(c.seed + 31, 6)) > 0.5)
    c.paint(worn, (140, 162, 176), bevel=0, grime=0.4, ao=0, rough=0.2, light=0.2)
    c.paint(circle(16, 16, 2.4), (90, 94, 98), bevel=0.4, hi=1.4, grime=0.2)
    skid = (fbm(c.seed + 40, 8, sx=3, sy=0.3) > 0.68)
    c.tint(skid, 0.7)
    for x, y in ((3, 3), (29, 3), (3, 29), (29, 29)):
        c.rivet(x, y, 0.8)


def gurney(c):
    for x in (7, 25):
        c.paint(rect(x - 0.6, 22, x + 0.6, 26), (80, 82, 82), bevel=0, grime=0)
        w = circle(x, 27, 2.1)
        c.paint(w, (36, 36, 36), bevel=0.4, hi=1.6, grime=0)
        c.paint(circle(x, 27, 0.8), (120, 120, 116), bevel=0.2, hi=1.5, grime=0, ao=0)
    frame = rect(4, 8.5, 28, 23, 1)
    c.shadow(frame, 0.5, 1.0, 0.4)
    c.paint(frame, (124, 126, 122), bevel=0.6, hi=1.4, grime=0.25, rust=0.1)
    mat = rect(6, 10, 26, 21.5, 1.5)
    c.paint(mat, (118, 134, 128), bevel=0.5, grime=0.35, rough=0.15, ao=0.35)
    pil = rect(6.5, 10.5, 11.5, 21, 1.5)
    c.paint(pil, (160, 166, 158), bevel=0.4, grime=0.3, ao=0.3)
    stain = mat & (smooth(0.6, 0.72, fbm(c.seed + 13, 8)) > 0.5) & ~pil
    c.paint(stain, (92, 50, 40), bevel=0, grime=0.2, ao=0, rough=0.2)
    for x in (15, 21):
        st = rect(x, 9.5, x + 1.5, 22)
        c.paint(st, (52, 48, 42), bevel=0.2, grime=0.2, ao=0)
        c.paint(rect(x - 0.3, 14.8, x + 1.8, 16.6), (150, 148, 140), bevel=0.3, hi=1.5, grime=0, ao=0)
    for x in (3.5, 28.5):
        c.paint(rect(x - 0.8, 13, x + 0.8, 18.5, 0.6), (150, 150, 146), bevel=0.3, hi=1.5, grime=0.1, ao=0)


def medstation(c):
    unit = rect(4.5, 4, 27.5, 28, 1.2)
    c.paint(unit, (166, 158, 140), bevel=0.9, grime=0.5, streak=0.5, rough=0.1)
    pnl = rect(7.5, 6.5, 24.5, 19.5)
    c.paint(pnl, (118, 34, 30), bevel=0.6, hi=0.6, lo=1.4, grime=0.4, rough=0.15)
    cross = rect(14, 8, 18, 18) | rect(10, 11, 22, 15)
    c.paint(cross, (200, 192, 176), bevel=0.4, hi=1.2, lo=0.7, grime=0.3, ao=0)
    c.paint(rect(7.5, 21.5, 19, 25.5), (24, 22, 20), bevel=0.5, hi=0.5, lo=1.5, grime=0, ao=0)
    c.paint(rect(8.5, 22.5, 18, 23.5), (55, 50, 44), bevel=0, grime=0, ao=0)
    led = rect(21, 22, 23.5, 24.5, 0.5)
    c.paint(led, (80, 200, 100), bevel=0, grime=0, ao=0, light=0)
    c.glow(led, (70, 190, 90), 0.3, 1.0)
    for x, y in ((6, 5.5), (26, 5.5), (6, 26.5), (26, 26.5)):
        c.rivet(x, y, 0.6)


def shuttle(c):
    c.paint(circle(16, 16, 15.5), (104, 106, 110), bevel=0.9, grime=0.35, rust=0.15)
    hz = ring(16, 16, 11.2, 13.3)
    c.paint(hz, (170, 136, 40), bevel=0.3, grime=0.35, ao=0)
    ang = np.arctan2(YY - 16 * K, XX - 16 * K)
    c.paint(hz & ((np.floor(ang / (np.pi / 8)) % 2) == 0), (32, 30, 26), bevel=0, grime=0.2, ao=0)
    door = circle(16, 16, 11)
    c.paint(door, (70, 72, 76), bevel=0.6, hi=1.3, lo=0.5, grime=0.35, ao=0.4)
    for k in range(8):
        a = k * np.pi / 4 + np.pi / 8
        x, y = 16 + 14.4 * np.cos(a), 16 + 14.4 * np.sin(a)
        c.rivet(x, y, 0.8, (130, 130, 128))
    spokes = mask(lambda d: [d.line(S(16 - 5.5 * np.cos(a), 16 - 5.5 * np.sin(a),
                                       16 + 5.5 * np.cos(a), 16 + 5.5 * np.sin(a)), fill=255, width=int(1.4 * K))
                             for a in (np.pi / 4, 3 * np.pi / 4)])
    wheel = ring(16, 16, 4.2, 5.8) | spokes
    c.shadow(wheel, 0.8, 0.8, 0.55)
    c.paint(wheel, (150, 150, 146), bevel=0.4, hi=1.5, lo=0.45, grime=0.15, ao=0)
    c.paint(circle(16, 16, 1.6), (120, 118, 112), bevel=0.3, hi=1.6, grime=0, ao=0)
    c.paint(ring(16, 16, 10.6, 11.2), (28, 28, 30), bevel=0, grime=0, ao=0)


def shuttle_hull(c):
    c.paint(FULL, (40, 42, 46), bevel=0, grime=0)
    for p in (rect(0, 0, 15.2, 15.2), rect(16.8, 0, 32, 15.2), rect(0, 16.8, 15.2, 32), rect(16.8, 16.8, 32, 32)):
        c.paint(p, (142, 147, 152), bevel=0.6, hi=1.15, lo=0.65, grime=0.25, streak=0.25, rough=0.05, ao=0.2, cell=10)
    scorch = fbm(c.seed + 21, 18, sx=0.5, sy=2)
    d = smooth(0.5, 0.8, scorch) * smooth(8 * K, 32 * K, YY)
    c.rgb *= (1 - 0.35 * d)[..., None]
    for t in (4, 10, 22, 28):
        c.rivet(t, 16, 0.55, (150, 152, 154))
        c.rivet(16, t, 0.55, (150, 152, 154))


def table(c):
    for x in (5.5, 24.5):
        c.paint(rect(x, 22, x + 2.5, 30.5), (52, 46, 38), cyl="h", bevel=0, grime=0.2)
    top = rect(3.5, 6, 28.5, 23.5, 0.8)
    c.shadow(top, 0.8, 1.0, 0.5)
    c.paint(top, (102, 90, 70), bevel=0.8, grime=0.45, rough=0.14, cell=4)
    c.paint(rect(3.5, 21.5, 28.5, 23.5), (64, 56, 44), bevel=0.3, grime=0.2, ao=0)
    tray = rect(7, 9, 14, 15, 0.6)
    c.shadow(tray, 0.6, 0.6, 0.4)
    c.paint(tray, (120, 122, 120), bevel=0.4, hi=1.4, grime=0.3)
    c.paint(rect(8, 10, 13, 14), (88, 76, 54), bevel=0.3, hi=0.7, lo=1.3, grime=0.4, ao=0, rough=0.3)
    cup = circle(21, 12, 2.0)
    c.shadow(cup, 0.6, 0.6, 0.5)
    c.paint(cup, (170, 164, 150), bevel=0.4, hi=1.3, grime=0.2)
    c.paint(circle(21, 12, 1.2), (60, 40, 26), bevel=0.2, hi=0.6, lo=1.3, grime=0, ao=0)
    can = rect(16, 16, 19, 19.5, 0.8)
    c.shadow(can, 0.5, 0.5, 0.4)
    c.paint(can, (140, 70, 40), bevel=0.4, hi=1.4, grime=0.3)
    c.tint(top & (smooth(0.62, 0.7, fbm(c.seed + 5, 6)) > 0.5) & ~rect(0, 21.5, 32, 32), 0.75)


def tank(c):
    c.paint(rect(7, 25, 25, 30.5, 1), (88, 90, 88), bevel=0.7, grime=0.3, rust=0.2)
    c.paint(rect(8.5, 28, 23.5, 29.5), (50, 50, 48), bevel=0, grime=0.2, ao=0)
    glass = rect(8.5, 5.5, 23.5, 25.5)
    c.paint(glass, (34, 110, 84), cyl="h", bevel=0, grime=0, rough=0.2, ao=0, light=0.2)
    c.glow(rect(11, 9, 21, 23), (60, 200, 150), 0.35, 3.0)
    spec = (ellipse(12.5, 11, 19.5, 20) | line([(14, 19), (12.5, 23.5)], 1) | line([(18, 19), (20, 23.5)], 1)
            | line([(13, 13), (10.5, 10)], 0.9) | line([(19, 13), (21.5, 10.5)], 0.9) | circle(16, 10, 2.3))
    c.paint(spec & glass, (26, 48, 38), bevel=0, grime=0, ao=0, rough=0.3, light=0)
    c.tint(spec & glass & ~shift(spec, -K, -K), 1.6)
    r = np.random.default_rng(4)
    for _ in range(6):
        x, y = r.uniform(10, 22), r.uniform(7, 24)
        c.paint(circle(x, y, 0.45) & glass, (170, 240, 210), bevel=0, grime=0, ao=0, light=0)
    c.tint(rect(9.5, 6, 11, 25), 1.45)
    c.tint(glass & ~shift(glass, 0, 2 * K) | (glass & ~shift(glass, 0, -2 * K)), 0.55)
    c.paint(rect(7, 2, 25, 6.5, 1), (92, 94, 92), bevel=0.7, grime=0.3, rust=0.2)
    c.paint(rect(14, 0.5, 18, 2.5), (60, 60, 58), bevel=0.3, grime=0.2)
    for x in (9, 23):
        c.rivet(x, 4.2, 0.6)
        c.rivet(x, 27, 0.6)


def tankage(c):
    c.paint(FULL, (30, 38, 36), bevel=0, grime=0.3, rough=0.2)
    dome = circle(16, 16, 15.2)
    c.paint(dome, (60, 92, 86), bevel=0, grime=0.4, streak=0.4, rust=0.2, ao=0.2)
    d = np.hypot(XX - 12 * K, YY - 12 * K) / (19 * K)
    c.rgb[dome] *= np.clip(1.35 - d[dome] * 0.9, 0.45, 1.4)[:, None]
    for r0 in (10.5, 5.5):
        c.tint(ring(16, 16, r0, r0 + 0.6), 0.55)
        c.tint(ring(16, 16, r0 + 0.6, r0 + 1.0), 1.2)
    c.tint(ring(16, 16, 14.6, 15.2), 0.55)
    for k in range(12):
        a = k * np.pi / 6
        c.rivet(16 + 13 * np.cos(a), 16 + 13 * np.sin(a), 0.55, (110, 130, 124))
    hatch = circle(16, 16, 3.2)
    c.paint(hatch, (96, 100, 96), bevel=0.5, hi=1.5, lo=0.45, grime=0.25)
    c.paint(line([(14, 16), (18, 16)], 0.8), (40, 42, 40), bevel=0, grime=0, ao=0)


def door_broken(pack: Path):
    """Built from the pack's own (hand-made) door_closed and door_open: the door leaves are
    torn open, ragged edges scorched, a few bits of debris at the foot."""
    closed = np.asarray(Image.open(pack / "door_closed.png").convert("RGBA")).astype(np.float32)
    opened = np.asarray(Image.open(pack / "door_open.png").convert("RGBA")).astype(np.float32)
    big = lambda pts: np.asarray(Image.fromarray(mask(lambda d: d.polygon(
        [(x * K, y * K) for x, y in pts], fill=255)).astype(np.uint8) * 255)
        .resize((N, N), Image.BOX)) > 127
    left = big([(4, 3), (13, 3), (11, 6), (14, 9), (10, 12), (12, 15), (8, 18), (10, 21), (6, 25),
                (7, 28), (4, 32)])
    right = big([(28, 3), (19, 3), (21, 5), (18, 8), (22, 11), (19, 14), (23, 17), (21, 20),
                 (25, 23), (23, 26), (26, 29), (28, 32)])
    shards = left | right
    out = opened.copy()
    out[shards] = closed[shards]
    edge = shards & ~(np.roll(shards, 1, 1) & np.roll(shards, -1, 1) & np.roll(shards, 1, 0)
                      & np.roll(shards, -1, 0))
    interior = np.zeros((N, N), bool)
    interior[3:, 4:28] = True
    edge &= interior
    out[edge, :3] *= 0.38
    out[edge, 0] += 18
    near = shards & interior & ~edge & (np.roll(edge, 1, 1) | np.roll(edge, -1, 1))
    out[near, :3] *= 0.7
    r = np.random.default_rng(11)
    for _ in range(9):
        x, y = int(r.integers(9, 23)), int(r.integers(26, 32))
        if not shards[y, x]:
            out[y, x] = closed[int(r.integers(8, 24)), int(r.integers(8, 24))] * [0.6, 0.6, 0.6, 1]
            out[y, x, 3] = 255
    for x, y in ((14, 22), (17, 25)):
        out[y, x] = [255, 190, 90, 255]
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGBA")


THINGS = {f.__name__: f for f in (battery, bay_door, bunk, clamp_panel, conduit, console, corridor,
                                   desk, dock_pad, gurney, medstation, shuttle, shuttle_hull, table,
                                   tank, tankage)}

if __name__ == "__main__":
    pack = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else pack
    names = sys.argv[3:] or list(THINGS) + ["door_broken"]
    out.mkdir(parents=True, exist_ok=True)
    for i, n in enumerate(names):
        if n == "door_broken":
            im = door_broken(pack)
        else:
            c = Canvas()
            c.seed = 1000 + i * 101
            THINGS[n](c)
            im = c.out(seed=i)
        im.save(out / f"{n}.png")
        print("wrote", n)
