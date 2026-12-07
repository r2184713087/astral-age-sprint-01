#!/usr/bin/env python3
"""
Astral Age Sprint - video generator (runs on the author's own machine).

Renders an original 45 s vertical (720x1280, 24 fps) 80s New Age space-magic
fantasy pilot, entirely from code: procedural nebula sky, chrome polyhedron,
glowing original rune glyphs, a hooded traveller silhouette, a light portal,
and a synthesized ambient synth-pad soundtrack (no borrowed footage, art,
music or characters anywhere).

Outputs (in this directory):
  video.mp4      H.264 + AAC, 720x1280, 45 s
  keyframes.jpg  8-still sheet made with the kit's exact ffmpeg commands

Usage:
  python3 generate_video.py            # renders frames, audio, video, sheet
  python3 generate_video.py --frames-only
"""
import argparse
import math
import os
import random
import struct
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 720, 1280
FPS = 24
DURATION = 45.0
NFRAMES = int(DURATION * FPS)  # 1080

# ---------------------------------------------------------------- palette
DEEP = (16, 6, 40)
INDIGO = (38, 12, 84)
VIOLET = (96, 32, 140)
MAGENTA = (255, 46, 166)
CYAN = (41, 230, 255)
GOLD = (255, 209, 102)
WHITE = (255, 255, 255)


def lerp(a, b, t):
    return a + (b - a) * t


def clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def smoothstep(a, b, x):
    t = clamp((x - a) / (b - a))
    return t * t * (3 - 2 * t)


def mix(c1, c2, t):
    return tuple(int(round(lerp(a, b, t))) for a, b in zip(c1, c2))


# ---------------------------------------------------------------- background
def make_background():
    """Static nebula sky: vertical gradient + soft radial colour clouds."""
    rng = np.random.default_rng(1984)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    t = yy / H
    base = np.zeros((H, W, 3), dtype=np.float32)
    stops = [(0.0, DEEP), (0.35, INDIGO), (0.65, VIOLET), (1.0, (58, 10, 60))]
    for i in range(len(stops) - 1):
        t0, c0 = stops[i]
        t1, c1 = stops[i + 1]
        m = (t >= t0) & (t <= t1)
        f = np.clip((t - t0) / (t1 - t0), 0, 1)[..., None]
        for ch in range(3):
            base[..., ch] = np.where(
                m, c0[ch] + (c1[ch] - c0[ch]) * f[..., 0], base[..., ch])
    # soft nebula clouds (radial gaussian blobs)
    clouds = [
        (0.22, 0.30, 320, MAGENTA, 0.55),
        (0.78, 0.22, 300, CYAN, 0.42),
        (0.55, 0.62, 380, VIOLET, 0.60),
        (0.30, 0.80, 260, (255, 110, 80), 0.35),
        (0.85, 0.72, 240, GOLD, 0.30),
        (0.50, 0.08, 220, CYAN, 0.35),
    ]
    for cx, cy, r, col, amp in clouds:
        d2 = ((xx - cx * W) ** 2 + (yy - cy * H) ** 2) / (r * r)
        g = np.exp(-d2 * 2.2)[..., None]
        for ch in range(3):
            base[..., ch] += (col[ch] - base[..., ch]) * g[..., 0] * amp
    # fine grain so gradients band less
    base += rng.normal(0, 3.0, base.shape)
    return np.clip(base, 0, 255).astype(np.uint8)


BG = make_background()

# stars: fixed positions, twinkle by phase
_rng = random.Random(7)
STARS = []
for _ in range(420):
    STARS.append(( _rng.uniform(0, W), _rng.uniform(0, H),
                   _rng.uniform(0.5, 2.2), _rng.uniform(0, 6.28),
                   _rng.uniform(0.4, 2.2),
                   _rng.choice([WHITE, WHITE, (200, 230, 255), GOLD])))

# vignette, precomputed once
_vy, _vx = np.mgrid[0:H, 0:W].astype(np.float32)
_vd = np.sqrt((( _vx - W / 2) / (W * 0.72)) ** 2 + ((_vy - H / 2) / (H * 0.72)) ** 2)
VIGNETTE = np.clip(1.0 - 0.42 * np.clip(_vd - 0.55, 0, 1) ** 2, 0, 1)


def radial_glow_sprite(size, colour, core=(255, 255, 255)):
    """Soft radial glow disc, RGBA, used for portal light / orbs."""
    s = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(s)
    steps = 24
    for i in range(steps, 0, -1):
        r = size * 0.5 * i / steps
        a = int(10 + 150 * (1 - i / steps) ** 2)
        c = mix(colour, core, (1 - i / steps) ** 2)
        d.ellipse([size / 2 - r, size / 2 - r, size / 2 + r, size / 2 + r],
                  fill=c + (a,))
    return s


GLOW_MAGENTA = radial_glow_sprite(256, MAGENTA)
GLOW_CYAN = radial_glow_sprite(256, CYAN)
GLOW_GOLD = radial_glow_sprite(256, GOLD)


# ---------------------------------------------------------------- runes
# Original geometric rune glyphs, each a list of polylines in a unit square.
RUNES = [
    [(0.5, 0.08), (0.5, 0.92)],                       # stave
    [(0.2, 0.2), (0.8, 0.2), (0.5, 0.85), (0.2, 0.2)],
    [(0.5, 0.1), (0.85, 0.5), (0.5, 0.9), (0.15, 0.5), (0.5, 0.1)],
    [(0.15, 0.85), (0.5, 0.15), (0.85, 0.85)],
    [(0.2, 0.2), (0.8, 0.8)],                         # cross strokes
    [(0.8, 0.2), (0.2, 0.8)],
    [(0.5, 0.1), (0.5, 0.9), (0.2, 0.65), (0.8, 0.65)],
    [(0.2, 0.3), (0.8, 0.3), (0.8, 0.7), (0.2, 0.7), (0.2, 0.3)],
    [(0.5, 0.1), (0.9, 0.9), (0.1, 0.9), (0.5, 0.1)],
    [(0.15, 0.5), (0.5, 0.15), (0.85, 0.5), (0.5, 0.85), (0.15, 0.5)],
    [(0.2, 0.8), (0.5, 0.2), (0.8, 0.8), (0.35, 0.55), (0.65, 0.55)],
    [(0.5, 0.1), (0.75, 0.4), (0.5, 0.9), (0.25, 0.4), (0.5, 0.1)],
]


def draw_rune(draw, cx, cy, size, glyph, colour, width):
    pts = [(cx + (x - 0.5) * size, cy + (y - 0.5) * size) for (x, y) in glyph]
    draw.line(pts, fill=colour, width=width, joint="curve")
    # centre dot for some glyphs
    if len(glyph) > 3:
        r = max(2, size * 0.05)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=colour)


# ---------------------------------------------------------------- chrome polyhedron
OCT_VERTS = [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)]
OCT_FACES = [(0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4),
             (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5)]


def rot(v, ax, ay):
    x, y, z = v
    cx, sx = math.cos(ax), math.sin(ax)
    y, z = y * cx - z * sx, y * sx + z * cx
    cy, sy = math.cos(ay), math.sin(ay)
    x, z = x * cy + z * sy, -x * sy + z * cy
    return (x, y, z)


def draw_polyhedron(layer, cx, cy, size, t):
    """Rotating chrome octahedron with shaded faces and bright edges."""
    ax, ay = 0.45 * t, 0.62 * t
    verts = [rot(v, ax, ay) for v in OCT_VERTS]
    proj = [(cx + x * size, cy - y * size * 0.82) for (x, y, z) in verts]
    faces = []
    for f in OCT_FACES:
        vs = [verts[i] for i in f]
        # face normal z (light from viewer/top-left)
        ux, uy, uz = (vs[1][0] - vs[0][0], vs[1][1] - vs[0][1], vs[1][2] - vs[0][2])
        vx, vy, vz = (vs[2][0] - vs[0][0], vs[2][1] - vs[0][1], vs[2][2] - vs[0][2])
        nz = ux * vy - uy * vx
        bright = clamp(0.30 + 0.55 * abs(nz) + 0.25 * nz)
        faces.append((nz, f, bright))
    faces.sort(key=lambda item: item[0])  # painter's order
    d = ImageDraw.Draw(layer)
    for _, f, bright in faces:
        pts = [proj[i] for i in f]
        base = mix((70, 80, 120), (235, 245, 255), bright)
        tint = CYAN if bright > 0.55 else MAGENTA
        col = mix(base, tint, 0.28)
        d.polygon(pts, fill=col)
    for _, f, _ in faces:
        pts = [proj[i] for i in f] + [proj[f[0]]]
        d.line(pts, fill=(255, 255, 255), width=2)


# ---------------------------------------------------------------- traveller
def draw_traveller(layer, cx, base_y, scale, rim, t, in_portal=0.0):
    """Hooded traveller silhouette (original vector figure), staff in hand."""
    d = ImageDraw.Draw(layer)
    s = scale
    # cloak: tapered silhouette, shoulders -> flared hem
    cloak = [
        (cx - 26 * s, base_y - 150 * s),
        (cx - 40 * s, base_y - 118 * s),
        (cx - 52 * s, base_y - 40 * s),
        (cx - 58 * s, base_y),
        (cx + 58 * s, base_y),
        (cx + 52 * s, base_y - 40 * s),
        (cx + 40 * s, base_y - 118 * s),
        (cx + 26 * s, base_y - 150 * s),
    ]
    # hood: rounded peak over the head
    hood = [
        (cx - 26 * s, base_y - 148 * s),
        (cx - 24 * s, base_y - 196 * s),
        (cx - 10 * s, base_y - 216 * s),
        (cx + 4 * s, base_y - 218 * s),
        (cx + 18 * s, base_y - 200 * s),
        (cx + 24 * s, base_y - 168 * s),
        (cx + 26 * s, base_y - 148 * s),
    ]
    body = (18, 8, 42)  # near-black violet silhouette
    if in_portal > 0:
        body = mix(body, (240, 200, 255), in_portal * 0.55)
    d.polygon(cloak, fill=body)
    d.polygon(hood, fill=body)
    # face shadow with two faint glowing eyes
    d.ellipse([cx - 13 * s, base_y - 196 * s, cx + 15 * s, base_y - 168 * s],
              fill=(8, 3, 20))
    eye_y = base_y - 182 * s
    for ex in (-6, 6):
        d.ellipse([cx + ex * s - 2.2 * s, eye_y - 2.2 * s,
                   cx + ex * s + 2.2 * s, eye_y + 2.2 * s],
                  fill=(150, 240, 255))
    # staff: slim rod at the traveller's right, orb on top
    sx = cx + 52 * s
    d.line([(sx, base_y - 8 * s), (sx, base_y - 205 * s)],
           fill=body, width=max(3, int(5 * s)))
    # rim light on the cloak's lit edge
    d.line([(cx - 40 * s, base_y - 118 * s), (cx - 52 * s, base_y - 40 * s),
            (cx - 58 * s, base_y)], fill=rim, width=max(2, int(3 * s)))
    d.line([(cx - 24 * s, base_y - 196 * s), (cx - 10 * s, base_y - 216 * s)],
           fill=rim, width=max(2, int(3 * s)))
    return (sx, base_y - 205 * s)  # orb position


# ---------------------------------------------------------------- scene choreography
# Per-segment keyframes (t seconds -> dict of scene parameters).
# Traveller walks from the left, meets the runes, approaches the portal,
# and steps into the light in the final seconds.
SEG = [
    # t,   trav_x, trav_y, trav_s, portal_r, portal_cy, poly_s, poly_y, rune_on, zoom, focus
    (0.0,  250, 1010, 0.95, 120, 560, 60, 300, 0.0, 1.00, (360, 640)),
    (5.6,  300, 1005, 1.00, 150, 560, 90, 320, 0.0, 1.00, (360, 640)),
    (11.2, 360, 1000, 1.05, 175, 560, 110, 330, 0.5, 1.00, (360, 640)),
    (16.9, 400, 1000, 1.10, 190, 560, 150, 360, 1.0, 1.05, (380, 620)),
    (22.5, 420, 995, 1.15, 230, 560, 130, 340, 1.0, 1.05, (390, 620)),
    (28.1, 380, 1000, 1.45, 260, 560, 120, 330, 1.0, 1.35, (380, 900)),
    (33.8, 360, 990, 1.25, 310, 560, 110, 320, 1.0, 1.10, (360, 640)),
    (39.4, 360, 900, 1.10, 380, 560, 90, 300, 1.0, 1.05, (360, 560)),
    (45.0, 360, 700, 0.85, 460, 560, 70, 280, 1.0, 1.00, (360, 560)),
]
SEG_KEYS = ["trav_x", "trav_y", "trav_s", "portal_r", "portal_cy",
            "poly_s", "poly_y", "rune_on", "zoom"]


def scene_at(t):
    for i in range(len(SEG) - 1):
        if SEG[i][0] <= t <= SEG[i + 1][0]:
            a, b = SEG[i], SEG[i + 1]
            f = smoothstep(a[0], b[0], t)
            p = {}
            for j, k in enumerate(SEG_KEYS):
                p[k] = lerp(a[1 + j], b[1 + j], f)
            p["focus"] = (lerp(a[-1][0], b[-1][0], f),
                          lerp(a[-1][1], b[-1][1], f))
            return p
    p = {}
    last = SEG[-1]
    for j, k in enumerate(SEG_KEYS):
        p[k] = last[1 + j]
    p["focus"] = last[-1]
    return p


def render_frame(idx, out_dir):
    t = idx / FPS
    p = scene_at(t)
    zoom = p["zoom"]
    fx, fy = p["focus"]

    # --- background with slow camera zoom around the focus point
    bg = Image.fromarray(BG)
    cw, ch = int(W / zoom), int(H / zoom)
    cx0 = int(clamp(fx - cw / 2, 0, W - cw))
    cy0 = int(clamp(fy - ch / 2, 0, H - ch))
    frame = bg.crop((cx0, cy0, cx0 + cw, cy0 + ch)).resize((W, H), Image.BILINEAR)

    def zx(x):
        return fx + (x - fx) * zoom

    def zy(y):
        return fy + (y - fy) * zoom

    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)

    # --- stars (twinkle)
    for sx, sy, r, ph, sp, col in STARS:
        a = int(90 + 140 * (0.5 + 0.5 * math.sin(t * sp + ph)))
        od.ellipse([sx - r, sy - r, sx + r, sy + r], fill=col + (a,))

    # --- portal: glowing ring + inner light, grows through the video
    pr = p["portal_r"] * zoom
    pcx, pcy = zx(360), zy(p["portal_cy"])
    glow = GLOW_MAGENTA.resize((int(pr * 3.2), int(pr * 3.2)))
    frame.paste(glow, (int(pcx - pr * 1.6), int(pcy - pr * 1.6)), glow)
    inner = GLOW_CYAN.resize((int(pr * 1.7), int(pr * 1.7)))
    frame.paste(inner, (int(pcx - pr * 0.85), int(pcy - pr * 0.85)), inner)
    for k, wdt, col in ((1.00, 5, (255, 255, 255)), (1.07, 3, MAGENTA),
                        (0.93, 3, CYAN)):
        rr = pr * k
        od.ellipse([pcx - rr, pcy - rr * 1.25, pcx + rr, pcy + rr * 1.25],
                   outline=col + (235,), width=wdt)

    # --- chrome polyhedron, drifting slowly
    poly_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw_polyhedron(poly_layer, zx(360 + 40 * math.sin(t * 0.11)),
                    zy(p["poly_y"]), p["poly_s"] * zoom, t)
    overlay = Image.alpha_composite(overlay, poly_layer)

    # --- rune ring: glyphs ignite one by one around the traveller
    # (drawn on their own layer: ImageDraw objects do not follow a
    # reassigned overlay, so the ring must be composited explicitly)
    n = len(RUNES)
    ring_cx, ring_cy = zx(p["trav_x"]), zy(p["trav_y"] - 190 * p["trav_s"])
    ring_r = 190 * p["trav_s"] * zoom
    rune_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rune_layer)
    for i, glyph in enumerate(RUNES):
        ignite = smoothstep(11.0 + i * 0.9, 13.5 + i * 0.9, t) * p["rune_on"]
        if ignite <= 0:
            continue
        ang = -math.pi / 2 + i * 2 * math.pi / n + t * 0.12
        rx = ring_cx + ring_r * math.cos(ang)
        ry = ring_cy + ring_r * 0.62 * math.sin(ang)
        col = mix(CYAN, GOLD, (i % 3) / 2)
        a = int(230 * ignite)
        draw_rune(rd, rx, ry, 44 * zoom, glyph, col + (a,), 3)
    overlay = Image.alpha_composite(overlay, rune_layer)
    # rune glow halo behind the ring
    if p["rune_on"] > 0:
        halo = GLOW_CYAN.resize((int(ring_r * 2.6), int(ring_r * 2.6)))
        halo.putalpha(halo.split()[3].point(lambda v: int(v * 0.35 * p["rune_on"])))
        frame.paste(halo, (int(ring_cx - ring_r * 1.3),
                           int(ring_cy - ring_r * 1.3)), halo)

    # --- traveller (steps into the portal in the final seconds)
    in_portal = smoothstep(40.5, 44.5, t)
    trav_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    orb = draw_traveller(trav_layer, zx(p["trav_x"]), zy(p["trav_y"]),
                         p["trav_s"] * zoom,
                         MAGENTA if t < 28 else CYAN, t, in_portal)
    overlay = Image.alpha_composite(overlay, trav_layer)
    # staff orb glow, pulsing
    pulse = 1.0 + 0.25 * math.sin(t * 2.4)
    orb_glow = GLOW_GOLD.resize((int(90 * pulse), int(90 * pulse)))
    frame.paste(orb_glow, (int(orb[0] - 45 * pulse), int(orb[1] - 45 * pulse)),
                orb_glow)

    # --- composite overlay, vignette, grain
    frame = Image.alpha_composite(frame.convert("RGBA"), overlay).convert("RGB")
    arr = np.asarray(frame).astype(np.float32)
    arr *= VIGNETTE[..., None]
    arr += np.random.default_rng(idx).normal(0, 2.0, arr.shape)
    frame = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    frame.save(os.path.join(out_dir, "frame_%04d.png" % idx), optimize=True)


# ---------------------------------------------------------------- audio
NOTE_FREQ = {
    "E2": 82.41, "A2": 110.00, "B2": 123.47, "C3": 130.81, "D3": 146.83, "E3": 164.81,
    "F2": 87.31, "F3": 174.61, "G2": 98.00, "G3": 196.00, "A3": 220.00,
    "B3": 246.94, "C4": 261.63, "E4": 329.63, "G4": 392.00,
}
# 45 s pad: four chords, ~11.25 s each, slow attack/release crossfades.
CHORDS = [
    (0.00, ["A2", "C3", "E3", "B3", "E4"]),   # Am9
    (11.25, ["F2", "A2", "C3", "E3", "A3"]),  # Fmaj7
    (22.50, ["C3", "E3", "G3", "B3", "G4"]),  # Cmaj7
    (33.75, ["E2", "G2", "B2", "D3", "B3"]),  # Em7
]


def synth_pad(path, duration=DURATION, sr=44100):
    n = int(duration * sr)
    mixdown = np.zeros(n, dtype=np.float64)
    tt = np.arange(n) / sr
    for ci, (start, notes) in enumerate(CHORDS):
        end = CHORDS[ci + 1][0] if ci + 1 < len(CHORDS) else duration
        seg = np.zeros(n)
        for note in notes:
            f = NOTE_FREQ[note]
            # detuned pair + soft harmonics, slow shimmer LFO
            for det, amp in ((0.0, 1.0), (0.003, 0.6), (-0.003, 0.6)):
                seg += amp * np.sin(2 * np.pi * f * (1 + det) * tt)
            seg += 0.22 * np.sin(2 * np.pi * f * 2 * tt)
            seg += 0.08 * np.sin(2 * np.pi * f * 3 * tt)
        seg *= 0.16
        # slow attack / release envelope with 2 s crossfades
        env = np.ones(n)
        env = np.minimum(env, np.clip((tt - start) / 2.5, 0, 1))
        env = np.minimum(env, np.clip((end - tt) / 2.5, 0, 1))
        # gentle 0.07 Hz swell
        env *= 0.85 + 0.15 * np.sin(2 * np.pi * 0.07 * tt + ci)
        mixdown += seg * env
    # simple echo "space": two feedback-delayed copies
    for delay, gain in ((0.31, 0.28), (0.53, 0.16)):
        d = int(delay * sr)
        mixdown[d:] += mixdown[:-d] * gain
    # soft sub root underneath
    mixdown += 0.10 * np.sin(2 * np.pi * 55.0 * tt)
    peak = np.max(np.abs(mixdown))
    mixdown = mixdown / peak * 0.55
    # stereo: slight width via 12 ms Haas delay on the right channel
    d = int(0.012 * sr)
    right = np.roll(mixdown, d)
    right[:d] = 0
    stereo = np.stack([mixdown, right], axis=1)
    pcm = (np.clip(stereo, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return path


# ---------------------------------------------------------------- build
def run(cmd, **kw):
    print("+", " ".join(cmd))
    subprocess.run(cmd, check=True, **kw)


def build_sheet():
    """Exactly the kit's commands, run from this directory."""
    run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", "video.mp4"], stdout=open("duration.txt", "w"))
    d = open("duration.txt").read().strip()
    for i in range(8):
        t = (i + 0.5) * float(d) / 8
        run(["ffmpeg", "-v", "error", "-y", "-ss", "%.3f" % t, "-i", "video.mp4",
             "-frames:v", "1", "-vf",
             "scale=248:441:force_original_aspect_ratio=decrease,"
             "pad=248:441:(ow-iw)/2:(oh-ih)/2:black",
             "still-%d.png" % i])
    run(["ffmpeg", "-v", "error", "-y", "-i", "still-%d.png",
         "-vf", "tile=4x2:padding=4:color=black", "-frames:v", "1",
         "-q:v", "3", "keyframes.jpg"])
    for i in range(8):
        os.remove("still-%d.png" % i)
    os.remove("duration.txt")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames-only", action="store_true")
    args = ap.parse_args()
    os.chdir(HERE)
    frames_dir = os.path.join(HERE, "frames")
    os.makedirs(frames_dir, exist_ok=True)
    print("rendering %d frames ..." % NFRAMES)
    for idx in range(NFRAMES):
        render_frame(idx, frames_dir)
        if idx % 120 == 0:
            print("  frame %d/%d (t=%.1fs)" % (idx, NFRAMES, idx / FPS))
    print("synthesising pad audio ...")
    synth_pad(os.path.join(HERE, "pad.wav"))
    if args.frames_only:
        return
    print("encoding video.mp4 ...")
    run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS),
         "-i", os.path.join(frames_dir, "frame_%04d.png"),
         "-i", "pad.wav", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-crf", "20", "-preset", "medium", "-c:a", "aac", "-b:a", "160k",
         "-movflags", "+faststart", "-shortest", "video.mp4"])
    print("building keyframes.jpg with the kit commands ...")
    build_sheet()
    print("done.")


if __name__ == "__main__":
    main()
