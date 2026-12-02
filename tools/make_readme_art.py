#!/usr/bin/env python3
"""make_readme_art.py - the pictures in README.md, drawn from the plugin's own skin files.

    python plugins/UNREEL/tools/make_readme_art.py

Reads   skins/ (the shipped skin) and build/params.json (run tools/build.py first)
Writes  docs/images/banner.png      the title banner: the deck plate and a tag line
        docs/images/deck.png, motion.png, loss.png, console.png, back.png   each page at its defaults
        docs/images/deck.gif        the DECK page with the reels turning and the meters moving
"""
import math
import os
import sys

from PIL import Image, ImageDraw, ImageFont

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_skin as M  # noqa: E402

OUT = os.path.join(M.PROJECT, "docs", "images")
PLATE_H = 262            # the deck plate on page 1, in tab-area pixels


def load_skin():
    return {f: Image.open(os.path.join(M.SKINS, f)).convert("RGBA")
            for f in os.listdir(M.SKINS) if f.endswith(".png")}


def page(images, params, pi, frames=None):
    return M.compose(M.PAGES[pi], images, params, None, frames)


def font(px, bold=True):
    return ImageFont.truetype(os.path.join(M.FONT_DIR, "D-DIN-Bold.ttf" if bold else "D-DIN.ttf"), px)


def tracked(d, center, s, f, fill, tracking):
    widths = [d.textlength(ch, font=f) for ch in s]
    x = center[0] - (sum(widths) + tracking * (len(s) - 1)) / 2
    for ch, w in zip(s, widths):
        d.text((x, center[1]), ch, font=f, fill=fill, anchor="lm")
        x += w + tracking


def banner(images, params):
    deck = page(images, params, 0, {M.P_REEL: M.REEL_FRAMES // 3, M.P_LEVEL_IN: 36, M.P_LEVEL_OUT: 40})
    W = deck.width
    band = 96
    img = Image.new("RGB", (W, PLATE_H + band), M.GROUND)
    img.paste(deck.crop((0, 0, W, PLATE_H)), (0, 0))
    d = ImageDraw.Draw(img)
    y0 = PLATE_H
    d.rectangle((0, y0, W, y0 + band), fill=M.PANEL_LO)
    d.line((W / 2 - 230, y0 + 22, W / 2 + 230, y0 + 22), fill=M.OXIDE, width=2)
    tracked(d, (W / 2, y0 + 50), "A MAGNETIC TAPE MODEL FOR AKAI MPC HARDWARE", font(24), M.CREAM, 5)
    tracked(d, (W / 2, y0 + 78), "HYSTERESIS  ·  HEAD LOSS  ·  WOW & FLUTTER  ·  CHEW  ·  DEGRADE",
            font(15, bold=False), M.MUTED, 3)
    return img


def vu_track(n, beats, base, peak, decay):
    """A VU reading per frame for a looping beat: a fast rise at each beat, then a slow fall,
    as a VU needle's ballistics draw it. Returns strip frame numbers."""
    out = []
    for i in range(n):
        since = min((i - b) % n for b in beats)
        vu = base + (peak - base) * math.exp(-since / decay) * min(1.0, (since + 1) / 2.0)
        out.append(min(max(int(round((vu - M.VU_MIN) / M.VU_STEP)), 0), M.METER_FRAMES - 1))
    return out


def deck_gif(images, params):
    n = 2 * M.REEL_FRAMES                 # two spoke-to-spoke steps: the loop is seamless
    beats = [0, n // 4, n // 2, 3 * n // 4]
    vin = vu_track(n, beats, -9.0, 0.5, 5.0)
    vout = vu_track(n, [b + 1 for b in beats], -7.5, 1.5, 6.5)
    w = 860
    frames = []
    for i in range(n):
        f = page(images, params, 0, {M.P_REEL: i % M.REEL_FRAMES, M.P_LEVEL_IN: vin[i], M.P_LEVEL_OUT: vout[i]})
        f = f.resize((w, round(f.height * w / f.width)), Image.LANCZOS)
        frames.append(f)
    pal = frames[0].quantize(colors=255, method=Image.Quantize.MEDIANCUT)
    q = [f.quantize(palette=pal, dither=Image.Dither.NONE) for f in frames]
    path = os.path.join(OUT, "deck.gif")
    q[0].save(path, save_all=True, append_images=q[1:], duration=50, loop=0, optimize=True)
    return path


def main():
    params = M.load_params()
    images = load_skin()
    os.makedirs(OUT, exist_ok=True)
    banner(images, params).save(os.path.join(OUT, "banner.png"), optimize=True)
    for pi, p in enumerate(M.PAGES):
        page(images, params, pi).save(os.path.join(OUT, p["name"].lower() + ".png"), optimize=True)
    deck_gif(images, params)
    for f in sorted(os.listdir(OUT)):
        print("  %-14s %6.0f KB" % (f, os.path.getsize(os.path.join(OUT, f)) / 1024.0))


if __name__ == "__main__":
    main()
