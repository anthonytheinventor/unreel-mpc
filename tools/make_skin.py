#!/usr/bin/env python3
"""make_skin.py - draws the Coercivity tape machine and writes the hand-made MPC skin.

    python plugins/Coercivity/tools/make_skin.py [--preview DIR]

Reads   build/params.json        (written by tools/build.py; run a build first)
        src/Coercivity.cpp       (the film strips' frame counts, kReelFrames and kMeterFrames)
        tools/fonts/*.ttf        (D-DIN, for the engraved lettering)
Writes  skins/TUI.json, skins/Q-Links.json and every PNG they use (the folder is emptied first)
        DIR/*.png                (1280 x 800 previews of each page; default build/preview)

tools/build.py copies skins/ into the plugin folder as "Plugin Skins/" unchanged. The output is
deterministic: the same inputs give the same files, byte for byte.

The look: a studio tape machine seen from the front. A brushed silver deck plate on top carries
the mechanics (two reels, the tape path, the head block, capstan and pinch roller, two level
meters, the name badge); a graphite console panel below carries every control (pointer knobs
with engraved scales, lamp keys, engraved block titles). Page 1 shows the whole machine; the
other pages zoom the deck plate onto the part their controls belong to.

The MPC draws live text only in Titillium Web, Roboto or Nexa, so the engraved lettering (block
titles, knob captions, scale numerals, the badge) is baked into the pictures in D-DIN (Datto,
SIL Open Font License 1.1; the font files and the license are in tools/fonts/). Value read-outs
and key captions are live text in Roboto.

Moving parts follow display-only parameters the plugin updates (see notifierMain in
src/Coercivity.cpp):
    Reel (46)        frame k turns both reels k * 120 / kReelFrames degrees counterclockwise,
                     the way they turn in play on this tape path (three spokes, so it loops)
    Level In (47),   frame k puts the needle at -20 + 0.5 k VU on the printed scale; the scale
    Level Out (48)   is a real VU meter's (needle angle proportional to voltage)
    Azimuth (25)     the PLAY head leans with the azimuth setting

A stage's knobs dim while its stage switch is off: each one has a lit and a dim look, picked by
IndexedEnabling on the switch, and a dim picture of its slot (caption and scale) is laid over the
page under the control.
"""

import argparse
import json
import math
import os
import re
import sys
from contextlib import contextmanager

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
SDK = os.path.dirname(os.path.dirname(PROJECT))
sys.path.insert(0, os.path.join(SDK, "tools"))
import gen_ui as G  # noqa: E402  (the SDK's generator: reused for its JSON building blocks)

SKINS = os.path.join(PROJECT, "skins")
PARAMS = os.path.join(PROJECT, "build", "params.json")
SOURCE = os.path.join(PROJECT, "src", "Coercivity.cpp")
FONT_DIR = os.path.join(HERE, "fonts")

NAME = "COERCIVITY"                # the badge; a rename is this constant and a regenerated skin
SUBLINE = "\u00bc-INCH 2-TRACK"

# --------------------------------------------------------------------------------------------
# Geometry (MPC tab area is 1280 x 628). S: everything is drawn at twice the size and scaled down.
# --------------------------------------------------------------------------------------------
W, H = 1280, 628
S = 2
CELL, BLOCK_W = 136, 544
BLOCK_X = [80, 656]
SLOT_H = 150
KNOB = 92                          # knob film-strip frame
KNOB_FRAMES = 65                   # odd, so the middle frame is exactly the center of a bipolar knob
KNOB_POS = (22, 16)                # inside the slot: knob centered at (68, 62)
VALUE_BOX = (2, 129, 132, 22)      # live value read-out, centered at y 140
SWEEP = 135.0                      # the pointer turns -135 .. +135 degrees
KEY_W, KEY_H = 86, 72              # a key's cap; its picture has a margin for the lamp's glow
KEY_PAD = (2, 3)
KEY_IMG = (KEY_W + 2 * KEY_PAD[0], KEY_H + 2 * KEY_PAD[1])     # 90 x 78
KEY_IN_SLOT = (25, 26)             # a key's cap inside a 136 x 150 slot
DIM_UP = 8                         # a dim picture reaches this far above its slot (a bipolar scale's center mark)
DIM_LEVEL = 0.38                   # how much of the lit look a dimmed control keeps

# Page 1 (DECK) and pages 2 to 4: deck plate, console panel, block title and slot rows
PLATE_1, PANEL_1 = (40, 8, 1240, 262), (40, 270, 1240, 620)
PLATE_N, PANEL_N = (40, 8, 1240, 206), (40, 214, 1240, 620)
ROWS_1 = [(289, 300)]              # (title center y, slot y)
ROWS_N = [(236, 248), (424, 436)]
DECK_KEY_Y, DECK_KEY_TITLE = 492, 474
DECK_LEFT_KEYS = [80 + 91 * i for i in range(6)]   # Mode x3, then Tape, Loss, Wow/Flutter
# The Q-Link group rectangles: each encloses its block's title and slots with even gaps.
RECTS_1 = ["70 279 564 180", "646 279 564 180", "70 466 564 112", "646 466 564 112"]
RECTS_N = ["70 228 564 178", "646 228 564 178", "70 416 564 178", "646 416 564 178"]

# --------------------------------------------------------------------------------------------
# Palette
# --------------------------------------------------------------------------------------------
PANEL = (0x24, 0x26, 0x29)         # graphite console panel
PANEL_HI = (0x34, 0x37, 0x3B)
PANEL_LO = (0x16, 0x17, 0x19)
PLATE = (0xC6, 0xC8, 0xCA)         # brushed silver deck plate
CREAM = (0xEE, 0xED, 0xE6)         # legends, live text, pointer line
MUTED = (0x8E, 0x92, 0x96)         # minor ticks, signal path
OXIDE = (0xB5, 0x52, 0x2D)         # the one accent
AMBER = (0xFF, 0xB2, 0x3E)         # stage key lamps, focus ring
AMBER_OFF = (0x3A, 0x2D, 0x1B)
WHITE_LAMP = (0xF6, 0xF0, 0xDE)    # Mode key lamps
WHITE_OFF = (0x3E, 0x3E, 0x3A)
TAPE = (0x46, 0x2C, 0x20)
VU_FACE = (0xF0, 0xE6, 0xC4)
VU_RED = (0xC2, 0x3B, 0x22)
KNOB_BODY = (0x14, 0x17, 0x18)
CAP_METAL = (0xCE, 0xC9, 0xBD)     # turned aluminum knob cap
GROUND = (0x0C, 0x0E, 0x0F)        # behind both plates
REEL_METAL = (206, 207, 205)
KEY_TOP, KEY_BOTTOM = (74, 78, 83), (42, 45, 49)
RULE_HI, RULE_LO = (78, 82, 88), (12, 13, 15)


def blend_col(a, b, t):
    return tuple(int(round(x + (y - x) * t)) for x, y in zip(a, b))


CAPTION_OFF = (178, 181, 184)      # a key's caption while it is off
DIM_TEXT = blend_col(PANEL, CREAM, DIM_LEVEL)   # read-outs and key captions of a stage that is off


def argb(rgb, a=255):
    return "%02x%02x%02x%02x" % ((a,) + tuple(rgb))


ARGB_GROUND = argb(GROUND)
ARGB_OVERLAY = argb(PANEL_LO)
ARGB_FOCUS = argb(AMBER)
ARGB_FOCUS_FILL = argb(AMBER, 0x14)

# --------------------------------------------------------------------------------------------
# Parameters (the plugin's permanent indices) and pages
# --------------------------------------------------------------------------------------------
PARAM_NAMES = {
    0: "Output Gain", 1: "Input Gain", 2: "Dry/Wet", 3: "Input Filters", 4: "Low Cut", 5: "High Cut",
    6: "Cut Makeup", 7: "Tone", 8: "Bass", 9: "Treble", 10: "Transition", 11: "Compression",
    12: "Comp Amount", 13: "Comp Attack", 14: "Comp Release", 15: "Tape", 16: "Drive", 17: "Saturation",
    18: "Bias", 19: "Mode", 20: "Loss", 21: "Speed", 22: "Spacing", 23: "Thickness", 24: "Gap",
    25: "Azimuth", 26: "Wow/Flutter", 27: "Flutter Rate", 28: "Flutter Depth", 29: "Wow Rate",
    30: "Wow Depth", 31: "Wow Variance", 32: "Wow Drift", 33: "Degrade 0.1x", 34: "Degrade",
    35: "Deg Depth", 36: "Deg Amount", 37: "Deg Variance", 38: "Deg Envelope", 39: "Chew",
    40: "Chew Depth", 41: "Chew Freq", 42: "Chew Variance", 43: "Mid/Side", 44: "Balance",
    45: "Stereo Makeup", 46: "Reel", 47: "Level In", 48: "Level Out",
}
P_MODE, P_AZIMUTH, P_REEL, P_LEVEL_IN, P_LEVEL_OUT = 19, 25, 46, 47, 48
MODE_CHOICES = ["RK2", "RK4", "NR4"]

# Stage switch -> the controls that do nothing while it is off (src/Coercivity.cpp). Mid/Side is
# not one: Balance and Stereo Makeup act with it on or off.
STAGES = {
    15: ("Tape", [16, 17, 18]),
    20: ("Loss", [21, 22, 23, 24, 25]),
    26: ("WowFlutter", [27, 28, 29, 30, 31, 32]),
    7: ("Tone", [8, 9, 10]),
    11: ("Comp", [12, 13, 14]),
    39: ("Chew", [40, 41, 42]),
    34: ("Degrade", [35, 36, 37, 38, 33]),
    3: ("Filters", [4, 5, 6]),
}
GOVERNOR = {p: sw for sw, (_, ps) in STAGES.items() for p in ps}


def K(pid, caption, kind="uni"):
    """A knob. kind: uni (0 .. 10 scale), bi (center mark, - / + ends), speed (tape speed marks)."""
    return {"w": "knob", "pid": pid, "cap": caption, "kind": kind}


def B(pid, caption):
    """A lamp key (an on/off switch); the caption is live text on the key."""
    return {"w": "key", "pid": pid, "cap": caption}


# Each block is one Q-Link group: a row of four cells. None is a blank plate.
DECK_BLOCKS = [
    ("RECORD", [K(1, "INPUT"), K(16, "DRIVE"), K(17, "SATURATION"), K(18, "BIAS")]),
    ("REPRO", [K(30, "WOW"), K(28, "FLUTTER"), K(2, "DRY / WET"), K(0, "OUTPUT", "bi")]),
]
DECK_STAGE_KEYS = [B(15, "TAPE"), B(20, "LOSS"), B(26, "WOW/FLUT")]
DECK_RIGHT_KEYS = [B(7, "TONE"), B(11, "COMP"), B(39, "CHEW"), B(34, "DEGRADE")]
PAGES = [
    {"name": "DECK", "view": None},
    {"name": "MOTION", "view": (2.0, (800, 223)), "blocks": [
        ("FLUTTER", [B(26, "WOW/FLUT"), K(28, "DEPTH"), K(27, "RATE"), None]),
        ("WOW", [K(30, "DEPTH"), K(29, "RATE"), K(31, "VARIANCE"), K(32, "DRIFT")]),
        ("CHEW", [B(39, "CHEW"), K(40, "DEPTH"), K(41, "FREQUENCY"), K(42, "VARIANCE")]),
        ("SIGNAL PATH", "flow"),
    ]},
    {"name": "LOSS", "view": (2.0, (640, 223)), "blocks": [
        ("HEAD LOSS", [B(20, "LOSS"), K(21, "SPEED", "speed"), K(24, "GAP"), K(25, "AZIMUTH", "bi")]),
        ("TAPE CONTACT", [K(22, "SPACING"), K(23, "THICKNESS"), None, None]),
        ("DEGRADE", [B(34, "DEGRADE"), K(35, "DEPTH"), K(36, "AMOUNT"), K(37, "VARIANCE")]),
        ("DEGRADE", [K(38, "ENVELOPE"), B(33, "0.1X"), None, None]),
    ]},
    {"name": "CONSOLE", "view": (1.5, (520, 118)), "blocks": [
        ("INPUT FILTERS", [B(3, "FILTERS"), K(4, "LOW CUT"), K(5, "HIGH CUT"), B(6, "MAKEUP")]),
        ("TONE", [B(7, "TONE"), K(8, "BASS", "bi"), K(9, "TREBLE", "bi"), K(10, "TRANSITION")]),
        ("COMPRESSOR", [B(11, "COMP"), K(12, "AMOUNT"), K(13, "ATTACK"), K(14, "RELEASE")]),
        ("STEREO", [B(43, "MID/SIDE"), K(44, "BALANCE", "bi"), B(45, "MAKEUP"), None]),
    ]},
]
FLOW = ["IN", "FILTERS", "M/S", "TONE", "COMP", "TAPE", "CHEW", "DEGRADE", "WOW/FLUT", "LOSS", "OUT"]
QLINK_FIRST = [13, 9, 5, 1]        # "RowTopDown": banks 13-16, 9-12, 5-8, 1-4 = blocks in reading order

# Tape speed marks on the Speed knob (1 .. 50 ips, the plugin's skew)
SPEED_RANGE, SPEED_SKEW = (1.0, 50.0), 0.553294778
SPEED_MARKS = [(3.75, "3\u00be"), (7.5, "7\u00bd"), (15.0, "15"), (30.0, "30")]


def speed_norm(ips):
    lo, hi = SPEED_RANGE
    return ((ips - lo) / (hi - lo)) ** SPEED_SKEW


# The PLAY head's lean: Azimuth runs -75 .. +75 degrees; the head is drawn leaning by that angle
# times HEAD_LEAN, in HEAD_FRAMES steps (odd, so the middle frame is upright).
AZIMUTH_RANGE = 75.0
HEAD_LEAN = 0.2   # +-15 degrees at the ends: visible, still a head (2026-11-30)
HEAD_FRAMES = 31


def plugin_frames():
    """kReelFrames and kMeterFrames from the plugin's source, so the skin and the plugin agree."""
    with open(SOURCE, "r", encoding="utf-8") as fh:
        k = {m.group(1): int(m.group(2)) for m in re.finditer(r"constexpr int (k\w+)\s*=\s*(\d+);", fh.read())}
    for name in ("kReelFrames", "kMeterFrames"):
        if name not in k:
            sys.exit("make_skin: %s not found in %s" % (name, SOURCE))
    return k["kReelFrames"], k["kMeterFrames"]


REEL_FRAMES, METER_FRAMES = plugin_frames()
REEL_STEP = 120.0 / REEL_FRAMES    # degrees per frame
VU_MIN, VU_STEP = -20.0, 0.5       # frame k = -20 + 0.5 k VU

# --------------------------------------------------------------------------------------------
# Fonts and drawing helpers
# --------------------------------------------------------------------------------------------
_fonts = {}


def ddin(px, bold=True):
    key = ("b" if bold else "r", px)
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(os.path.join(FONT_DIR, "D-DIN-Bold.ttf" if bold else "D-DIN.ttf"), int(round(px * S)))
    return _fonts[key]


def sc(v):
    return int(round(v * S))


@contextmanager
def blend(img):
    """Draw translucent shapes onto an RGBA picture (a plain ImageDraw would overwrite its alpha)."""
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    yield ImageDraw.Draw(layer)
    img.alpha_composite(layer)


def text(d, xy, s, f, fill, anchor="mm", tracking=0.0, shadow=None):
    """Text with letter spacing (tracking in final px). xy in final px."""
    fill = tuple(fill) + ((255,) if len(fill) == 3 else ())
    x, y = sc(xy[0]), sc(xy[1])
    if tracking:
        widths = [d.textlength(ch, font=f) for ch in s]
        total = sum(widths) + sc(tracking) * (len(s) - 1)
        if anchor[0] == "m":
            x -= total / 2
        elif anchor[0] == "r":
            x -= total
        for ch, wch in zip(s, widths):
            if shadow:
                d.text((x, y + S), ch, font=f, fill=shadow, anchor="l" + anchor[1])
            d.text((x, y), ch, font=f, fill=fill, anchor="l" + anchor[1])
            x += wch + sc(tracking)
    else:
        if shadow:
            d.text((x, y + S), s, font=f, fill=shadow, anchor=anchor)
        d.text((x, y), s, font=f, fill=fill, anchor=anchor)


def text_w(d, s, f, tracking=0.0):
    return (sum(d.textlength(ch, font=f) for ch in s) + sc(tracking) * (len(s) - 1)) / S


def down(img):
    """A 2x picture to final size."""
    return img.resize((img.width // S, img.height // S), Image.LANCZOS)


def rmask_px(size, r):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), r, fill=255)
    return m


# ---------------------------------------------------------------- textures
def brushed(w, h, base, amount=10.0, seed=1):
    """Horizontally brushed metal, w x h final pixels."""
    rng = np.random.default_rng(seed)
    ws, hs = sc(w), sc(h)
    n = rng.normal(0, 1, (hs, ws + 400))
    c = np.cumsum(n, axis=1)
    streak = (c[:, 400:] - c[:, :-400]) / 20.0
    fine = rng.normal(0, 1, (hs, 1)) * 0.6
    y = np.linspace(0, 1, hs)[:, None]
    shade = 12.0 * (0.5 - y) + 6.0 * np.sin(y * 3.0 + 0.4)
    lum = (streak + fine) * amount / 2.0 + shade
    a = np.clip(np.array(base, float)[None, None, :] + lum[:, :, None], 0, 255).astype(np.uint8)
    return Image.fromarray(a, "RGB")


def painted(w, h, base, seed=2):
    rng = np.random.default_rng(seed)
    ws, hs = sc(w), sc(h)
    y = np.linspace(0, 1, hs)[:, None]
    lum = rng.normal(0, 1.6, (hs, ws)) + 7.0 * (0.45 - y)
    a = np.clip(np.array(base, float)[None, None, :] + lum[:, :, None], 0, 255).astype(np.uint8)
    return Image.fromarray(a, "RGB").filter(ImageFilter.GaussianBlur(0.6))


def plate_onto(img, box, tex, r=8):
    x0, y0, x1, y1 = box
    m = rmask_px((sc(x1 - x0), sc(y1 - y0)), sc(r))
    sh = Image.new("L", img.size, 0)
    sh.paste(m.point(lambda v: int(v * 0.6)), (sc(x0 + 1), sc(y0 + 4)))
    sh = sh.filter(ImageFilter.GaussianBlur(sc(5)))
    img.paste((0, 0, 0, 255), (0, 0), sh)
    img.paste(tex.convert("RGBA").crop((0, 0, sc(x1 - x0), sc(y1 - y0))), (sc(x0), sc(y0)), m)
    with blend(img) as d:
        d.rounded_rectangle((sc(x0) + S, sc(y0) + S, sc(x1) - 1, sc(y1) - 1), sc(r), outline=(0, 0, 0, 70), width=S)
    with blend(img) as d:
        d.rounded_rectangle((sc(x0), sc(y0), sc(x1) - 1, sc(y1) - 1), sc(r), outline=(255, 255, 255, 50), width=S)


def screw(d, x, y, r=5.0, k=1.0):
    r *= k
    d.ellipse((sc(x - r), sc(y - r), sc(x + r), sc(y + r)), fill=(124, 126, 129, 255), outline=(60, 61, 64, 255), width=max(1, S // 2))
    d.ellipse((sc(x - r * .7), sc(y - r * .8), sc(x + r * .5), sc(y + r * .3)), fill=(172, 174, 177, 255))
    a = 0.6 + (x * 0.013 + y * 0.007) % 2.0
    d.line((sc(x - r * .7 * math.cos(a)), sc(y - r * .7 * math.sin(a)), sc(x + r * .7 * math.cos(a)), sc(y + r * .7 * math.sin(a))),
           fill=(48, 49, 52, 255), width=max(2, sc(r * .22)))


# ---------------------------------------------------------------- metal discs (numpy)
def polar(R):
    n = 2 * R
    yy, xx = np.mgrid[0:n, 0:n]
    dx, dy = xx - R + 0.5, yy - R + 0.5
    return np.hypot(dx, dy), np.arctan2(dy, dx)


def metal_disc(R, tint=REEL_METAL, seed=3, contrast=1.0):
    """A lathe-turned disc of radius R (drawing px): fixed light, ring grain. RGBA."""
    r, th = polar(R)
    rng = np.random.default_rng(seed)
    rings = np.cumsum(rng.normal(0, 1, R + 2))
    kn = min(25, len(rings))
    rings = (rings - np.convolve(rings, np.ones(kn) / kn, "same")) * 2.2
    grain = rings[np.clip(r.astype(int), 0, R + 1)]
    lum = (-34 + 62 * (np.cos(2 * (th - 0.9)) * 0.5 + 0.5) ** 2 + 20 * (np.cos(4 * (th + 0.3)) * 0.5 + 0.5) ** 3) * contrast + grain
    rgb = np.clip(np.array(tint, float)[None, None, :] + lum[:, :, None], 0, 255)
    a = np.clip((R - r) * 1.0, 0, 1) * 255
    return Image.fromarray(np.dstack([rgb, a]).astype(np.uint8), "RGBA")


_reel_base = {}


def reel_top(R, angle):
    """The turning part of a reel: flange with three windows, and the hub. R in drawing px. RGBA,
    windows transparent. The light stays put; only the windows, holes and spokes turn."""
    n = 2 * R
    if R not in _reel_base:
        _reel_base[R] = (metal_disc(R, seed=5), metal_disc(int(0.33 * R), tint=(224, 224, 220), seed=9, contrast=0.8))
    img = _reel_base[R][0].copy()
    d = ImageDraw.Draw(img)
    d.ellipse((1, 1, n - 2, n - 2), outline=(94, 95, 96, 255), width=max(2, R // 60))
    d.ellipse((R * 0.035, R * 0.035, n - R * 0.035, n - R * 0.035), outline=(228, 229, 228, 255), width=max(1, R // 110))
    cut = Image.new("L", (n, n), 0)
    dc = ImageDraw.Draw(cut)
    r1, r2 = 0.47 * R, 0.86 * R
    rm, wd = (r1 + r2) / 2, (r2 - r1)
    for k in range(3):
        a0 = angle + 120 * k - 33
        a1 = angle + 120 * k + 33
        dc.arc((R - rm - wd / 2, R - rm - wd / 2, R + rm + wd / 2, R + rm + wd / 2), a0, a1, fill=255, width=int(wd))
        for a in (a0, a1):
            px, py = R + rm * math.cos(math.radians(a)), R + rm * math.sin(math.radians(a))
            dc.ellipse((px - wd / 2, py - wd / 2, px + wd / 2, py + wd / 2), fill=255)
    edge = cut.filter(ImageFilter.MaxFilter(2 * max(1, R // 70) + 1))
    img.paste((84, 85, 86, 255), (0, 0), ImageChops.subtract(edge, cut))      # rolled window edge
    img.putalpha(ImageChops.subtract(img.getchannel("A"), cut))
    hr = int(0.33 * R)
    hub = _reel_base[R][1].copy()
    hd = ImageDraw.Draw(hub)
    hd.ellipse((0, 0, 2 * hr - 1, 2 * hr - 1), outline=(86, 87, 88, 255), width=max(2, R // 70))
    for k in range(3):
        a = math.radians(angle + 60 + 120 * k)
        px, py = hr + 0.62 * hr * math.cos(a), hr + 0.62 * hr * math.sin(a)
        q = 0.14 * hr
        hd.ellipse((px - q, py - q, px + q, py + q), fill=(40, 40, 40, 255), outline=(118, 119, 120, 255), width=max(1, R // 110))
    q = 0.26 * hr
    hd.ellipse((hr - q, hr - q, hr + q, hr + q), fill=(34, 34, 35, 255), outline=(138, 139, 140, 255), width=max(2, R // 80))
    for k in range(3):
        a = math.radians(angle + 120 * k)
        hd.line((hr + 0.2 * q * math.cos(a), hr + 0.2 * q * math.sin(a), hr + 1.5 * q * math.cos(a), hr + 1.5 * q * math.sin(a)),
                fill=(34, 34, 35, 255), width=max(2, int(q * 0.42)))
    img.alpha_composite(hub, (R - hr, R - hr))
    return img


def pack_disc(R, pr):
    """What shows through the windows: the tape pack (radius pr) on the dark turntable."""
    n = 2 * R
    r, th = polar(R)
    rng = np.random.default_rng(11)
    rings = rng.normal(0, 1, R + 2) * 5
    g = rings[np.clip(r.astype(int), 0, R + 1)] + 14 * (np.cos(2 * (th - 0.9)) * 0.5 + 0.5) ** 3
    tape = np.clip(np.array(TAPE, float)[None, None, :] + g[:, :, None], 0, 255)
    under = np.full((n, n, 3), (42, 42, 43), float) + (10 * (np.cos(th - 2.2)))[:, :, None]
    rgb = np.where((r < pr)[:, :, None], tape, under)
    edge = np.abs(r - pr) < max(1.0, R / 120)
    rgb[edge] = (30, 20, 15)
    a = np.clip((R * 0.9 - r), 0, 1) * 255
    return Image.fromarray(np.dstack([np.clip(rgb, 0, 255), a]).astype(np.uint8), "RGBA")


def tangent(c1, r1, c2, r2):
    """The outer tangent of two circles that runs along their lower side (a belt under both)."""
    dx, dy = c2[0] - c1[0], c2[1] - c1[1]
    dist = math.hypot(dx, dy)
    a = math.atan2(dy, dx)
    b = math.acos((r1 - r2) / dist)
    best = None
    for sgn in (1, -1):
        nrm = a + sgn * b
        p1 = (c1[0] + r1 * math.cos(nrm), c1[1] + r1 * math.sin(nrm))
        p2 = (c2[0] + r2 * math.cos(nrm), c2[1] + r2 * math.sin(nrm))
        if best is None or p1[1] + p2[1] > best[0][1] + best[1][1]:
            best = (p1, p2)
    return best


# --------------------------------------------------------------------------------------------
# The machine. Scene coordinates are page 1's; a View maps them onto a page's deck plate.
# --------------------------------------------------------------------------------------------
REEL_L, REEL_R, REEL_RAD = (196, 134), (1084, 134), 112
PACK_L, PACK_R = 94, 62
ROLL_L, ROLL_R, ROLL_RAD = (352, 226), (928, 226), 13
TAPE_Y = 240
HEADS = [(572, "ERASE"), (640, "RECORD"), (708, "PLAY")]
HOUSING = (532, 184, 748, 220)
HEAD_BOTTOM = TAPE_Y - 2
PINCH, PINCH_RAD = (836, 215), 23
CAPSTAN = (836, 248)
METERS = [((521, 122), "INPUT", P_LEVEL_IN), ((759, 122), "OUTPUT", P_LEVEL_OUT)]
METER_W, METER_H, METER_BEZEL = 150, 96, 7
BADGE = (515, 18, 250, 44)         # page 1 only: x, y, w, h


class View:
    """Maps the scene onto a plate: zoom k about a scene point. X, Y, K give drawing px (S x);
    x1, y1 give final px."""

    def __init__(self, k, focus, center):
        self.k, self.f, self.c = k, focus, center

    def x1(self, x):
        return self.c[0] + (x - self.f[0]) * self.k

    def y1(self, y):
        return self.c[1] + (y - self.f[1]) * self.k

    def X(self, x):
        return sc(self.x1(x))

    def Y(self, y):
        return sc(self.y1(y))

    def K(self, r):
        return sc(r * self.k)


def page_view(page):
    plate = PLATE_1 if page["view"] is None else PLATE_N
    pc = ((plate[0] + plate[2]) / 2, (plate[1] + plate[3]) / 2)
    if page["view"] is None:
        return plate, View(1.0, pc, pc)
    k, focus = page["view"]
    return plate, View(k, focus, pc)


def plate_inner(plate):
    return (plate[0] + 1, plate[1] + 1, plate[2] - 1, plate[3] - 1)


def plate_clip(size, plate):
    clip = Image.new("L", size, 0)
    x0, y0, x1, y1 = plate
    ImageDraw.Draw(clip).rounded_rectangle((sc(x0) + S, sc(y0) + S, sc(x1) - S - 1, sc(y1) - S - 1), sc(8), fill=255)
    return clip


def meter_face(v, center):
    """A meter's face box in final px (ints), from its center in the scene."""
    cx, cy = center
    m = METER_BEZEL * v.k
    return (int(round(v.x1(cx - METER_W / 2) + m)), int(round(v.y1(cy - METER_H / 2) + m)),
            int(round(v.x1(cx + METER_W / 2) - m)), int(round(v.y1(cy + METER_H / 2) - m)))


def meter_geometry(face):
    """Needle pivot (below the face, hidden by the cover), scale radius and the cover's top, in drawing px."""
    fx0, fy0, fx1, fy1 = [sc(c) for c in face]
    fh = fy1 - fy0
    return ((fx0 + fx1) / 2, fy1 + fh * 0.22), fh * 0.90, fy1 - fh * 0.15


def vu_fraction(vu):
    """Where a VU reading sits on the scale: a VU meter's needle follows voltage, +3 VU at full scale."""
    return 10 ** ((vu - 3.0) / 20.0)


def vu_angle(vu):
    """Needle angle in degrees from straight up (rest at -46, full scale at +46)."""
    return -46.0 + 92.0 * vu_fraction(vu)


def draw_meter(img, v, center, caption):
    """A level meter without its needle: bezel, cream face, VU scale, caption and cover."""
    face = meter_face(v, center)
    fx0, fy0, fx1, fy1 = [sc(c) for c in face]
    cx, cy = center
    d = ImageDraw.Draw(img, "RGBA")
    d.rounded_rectangle((v.X(cx - METER_W / 2), v.Y(cy - METER_H / 2), v.X(cx + METER_W / 2), v.Y(cy + METER_H / 2)),
                        v.K(7), fill=KNOB_BODY + (255,), outline=(72, 74, 76, 255), width=max(1, v.K(1)))
    fw, fh = fx1 - fx0, fy1 - fy0
    gy, gx = np.mgrid[0:fh, 0:fw]
    glow = 1.0 - 0.28 * np.hypot((gx / fw - 0.5) * 1.2, gy / fh - 1.05) ** 1.5
    fa = np.clip(np.array(VU_FACE, float)[None, None, :] * glow[:, :, None] * 1.12, 0, 255).astype(np.uint8)
    img.paste(Image.fromarray(fa, "RGB").convert("RGBA"), (fx0, fy0), rmask_px((fw, fh), v.K(3)))
    (px, py), rad, cover = meter_geometry(face)

    def at(vu, r):
        a = math.radians(vu_angle(vu) - 90)
        return (px + r * math.cos(a), py + r * math.sin(a))

    lw = max(2, v.K(1.4))
    ink = (30, 28, 24, 255)
    a_lo, a_zero, a_hi = vu_angle(-20) - 90, vu_angle(0) - 90, vu_angle(3) - 90
    d.arc((px - rad, py - rad, px + rad, py + rad), a_lo, a_zero, fill=ink, width=lw)
    rr = rad + v.K(2.2)
    d.arc((px - rr, py - rr, px + rr, py + rr), a_zero, a_hi, fill=VU_RED + (255,), width=max(3, v.K(3.4)))
    f = ddin(7.5 * v.k, bold=False)
    labels = {-20: "20", -10: "10", -7: "7", -5: "5", -3: "3", 0: "0", 3: "3"}
    for vu in (-20, -10, -7, -5, -3, -2, -1, 0, 1, 2, 3):
        col = VU_RED + (255,) if vu > 0 else ink
        major = vu in labels
        d.line(at(vu, rad) + at(vu, rad + v.K(5 if major else 3.5)), fill=col, width=lw)
        if major:
            d.text(at(vu, rad + v.K(11.5)), labels[vu], font=f, fill=col, anchor="mm")
    d.text(((fx0 + fx1) / 2, fy0 + fh * 0.66), caption, font=ddin(8.5 * v.k), fill=ink, anchor="mm")
    d.rounded_rectangle((fx0, cover, fx1, fy1), v.K(2), fill=KNOB_BODY + (255,))


def needle_frame(face, k, vu):
    """One frame of a meter's needle strip (final size): the needle at `vu`, cut at the cover, and
    the glass's highlight over it. Transparent elsewhere, so the face shows through."""
    fx0, fy0, fx1, fy1 = [sc(c) for c in face]
    fw, fh = fx1 - fx0, fy1 - fy0
    (px, py), rad, cover = meter_geometry(face)
    px, py, cover = px - fx0, py - fy0, cover - fy0
    img = Image.new("RGBA", (fw, fh), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    a = math.radians(vu_angle(vu) - 90)
    r0, r1 = fh * 0.34, rad + sc(3 * k)
    d.line((px + r0 * math.cos(a), py + r0 * math.sin(a), px + r1 * math.cos(a), py + r1 * math.sin(a)),
           fill=(20, 20, 20, 255), width=max(2, sc(1.5 * k)))
    cut = Image.new("L", img.size, 0)
    ImageDraw.Draw(cut).rectangle((0, 0, fw, int(cover) - 1), fill=255)
    img.putalpha(ImageChops.multiply(img.getchannel("A"), cut))
    with blend(img) as dg:
        dg.polygon([(0, 0), (fw * 0.62, 0), (fw * 0.40, fh), (0, fh)], fill=(255, 255, 255, 26))
    img.putalpha(ImageChops.multiply(img.getchannel("A"), rmask_px((fw, fh), sc(3 * k))))
    return down(img)


def head_body(v, lean=0.0, hx=HEADS[2][0]):
    """A head (by default the PLAY head), leaning `lean` degrees about the point where it meets the
    tape, as an RGBA layer in drawing px with its offset: (image, (x, y)). Its top is hidden by
    the housing, or cut off by the strip's box."""
    top = HOUSING[3] - 16                # starts inside the housing, so a lean never shows its top
    w, h = v.K(30), v.Y(HEAD_BOTTOM) - v.Y(top)
    grad = np.linspace(0, 1, w)[None, :]
    lum = 150 + 80 * np.exp(-((grad - 0.32) / 0.16) ** 2) - 40 * grad
    arr = np.repeat(np.clip(lum, 0, 255), h, axis=0)
    head = Image.fromarray(np.dstack([arr, arr * 0.99, arr * 0.97]).astype(np.uint8), "RGB").convert("RGBA")
    head.putalpha(rmask_px(head.size, v.K(4)))
    d = ImageDraw.Draw(head)
    d.rounded_rectangle((0, 0, w - 1, h - 1), v.K(4), outline=(70, 70, 70, 255), width=max(1, v.K(0.8)))
    d.line((w / 2, v.Y(226) - v.Y(top), w / 2, h), fill=(40, 40, 40, 255), width=max(1, v.K(0.9)))      # the gap
    # a canvas wide and tall enough to lean in, pivot at its center
    side = 2 * h + 2 * w
    can = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    can.alpha_composite(head, (side // 2 - w // 2, side // 2 - h))
    if lean:
        can = can.rotate(-lean, resample=Image.BICUBIC, center=(side / 2, side / 2))
    return can, (v.X(hx) - side // 2, v.Y(HEAD_BOTTOM) - side // 2)


def head_box(v):
    """The PLAY head strip's box in final px: between the housing and the tape, wide enough for the lean."""
    hx = HEADS[2][0]
    return (int(round(v.x1(hx - 44))), int(round(v.y1(HOUSING[3]) + 1)), int(round(v.x1(hx + 44))), int(round(v.y1(TAPE_Y - 1))))


def head_frame(v, lean):
    x0, y0, x1, y1 = head_box(v)
    can, (ox, oy) = head_body(v, lean)
    out = Image.new("RGBA", (sc(x1 - x0), sc(y1 - y0)), (0, 0, 0, 0))
    out.alpha_composite(can, (ox - sc(x0), oy - sc(y0)))
    return down(out)


def visible(box, plate):
    """box (x0, y0, x1, y1) clipped to the plate's inside, or None if nothing of it shows."""
    ix0, iy0, ix1, iy1 = plate_inner(plate)
    b = (max(box[0], ix0), max(box[1], iy0), min(box[2], ix1), min(box[3], iy1))
    return b if b[0] < b[2] and b[1] < b[3] else None


def deck_scene(img, plate, v, moving):
    """Draws the machine onto img (drawing px), clipped to the plate. moving: which of the moving
    parts have their own film strips (and so are left out here): 'reels', 'meters', 'head'."""
    full = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sh = Image.new("L", img.size, 0)
    ds = ImageDraw.Draw(sh)
    off = v.K(5)
    for (cx, cy), r in ((REEL_L, REEL_RAD), (REEL_R, REEL_RAD), (ROLL_L, ROLL_RAD), (ROLL_R, ROLL_RAD), (PINCH, PINCH_RAD)):
        ds.ellipse((v.X(cx) - v.K(r) + off // 2, v.Y(cy) - v.K(r) + off, v.X(cx) + v.K(r) + off // 2, v.Y(cy) + v.K(r) + off), fill=150)
    ds.rounded_rectangle((v.X(532), v.Y(186) + off, v.X(748), v.Y(236) + off), v.K(6), fill=150)
    full.paste((0, 0, 0, 255), (0, 0), sh.filter(ImageFilter.GaussianBlur(v.K(5))))
    d = ImageDraw.Draw(full, "RGBA")
    tw = max(3, v.K(3.2))

    def tape_line(p, q):
        d.line((v.X(p[0]), v.Y(p[1]), v.X(q[0]), v.Y(q[1])), fill=TAPE + (255,), width=tw)
        d.line((v.X(p[0]), v.Y(p[1]) - tw // 2, v.X(q[0]), v.Y(q[1]) - tw // 2), fill=(120, 84, 62, 255), width=max(1, tw // 4))

    for (cx, cy), pr in ((REEL_L, PACK_L), (REEL_R, PACK_R)):
        R = v.K(REEL_RAD)
        full.alpha_composite(pack_disc(R, v.K(pr)), (v.X(cx) - R, v.Y(cy) - R))
    tape_line(*tangent(REEL_L, PACK_L, ROLL_L, ROLL_RAD))
    tape_line(*tangent(ROLL_R, ROLL_RAD, REEL_R, PACK_R))
    if "reels" not in moving:
        for (cx, cy) in (REEL_L, REEL_R):
            R = v.K(REEL_RAD)
            full.alpha_composite(reel_top(R, 0.0), (v.X(cx) - R, v.Y(cy) - R))
    d = ImageDraw.Draw(full, "RGBA")
    tape_line((ROLL_L[0], TAPE_Y - 1), (ROLL_R[0], TAPE_Y - 1))
    for cx, cy in (ROLL_L, ROLL_R):
        R = v.K(ROLL_RAD)
        full.alpha_composite(metal_disc(R, seed=21), (v.X(cx) - R, v.Y(cy) - R))
        d.ellipse((v.X(cx) - R, v.Y(cy) - R, v.X(cx) + R, v.Y(cy) + R), outline=(80, 80, 80, 255), width=max(1, v.K(1)))
        q = v.K(4)
        d.ellipse((v.X(cx) - q, v.Y(cy) - q, v.X(cx) + q, v.Y(cy) + q), fill=(46, 46, 46, 255))
    # head block: painted housing, three heads whose faces meet the tape
    hx0, hy0, hx1, hy1 = HOUSING
    for hx, lab in HEADS:
        if lab == "PLAY" and "head" in moving:
            continue
        can, (ox, oy) = head_body(v, hx=hx)
        full.alpha_composite(can, (ox, oy))
    hb = painted(hx1 - hx0, hy1 - hy0, (44, 46, 50), seed=31).resize((v.X(hx1) - v.X(hx0), v.Y(hy1) - v.Y(hy0)))
    full.paste(hb, (v.X(hx0), v.Y(hy0)), rmask_px(hb.size, v.K(5)))
    d.rounded_rectangle((v.X(hx0), v.Y(hy0), v.X(hx1), v.Y(hy1)), v.K(5), outline=(96, 100, 106, 255), width=max(1, v.K(0.8)))
    f = ddin(8.6 * v.k)
    for hx, lab in HEADS:
        d.text((v.X(hx), v.Y(203)), lab, font=f, fill=CREAM + (255,), anchor="mm")
    for sx in (hx0 + 10, hx1 - 10):
        screw(d, v.c[0] + (sx - v.f[0]) * v.k, v.c[1] + (193 - v.f[1]) * v.k, 3.4, v.k)
    # capstan and pinch roller
    R = v.K(PINCH_RAD)
    px, py = v.X(PINCH[0]), v.Y(PINCH[1])
    d.ellipse((px - R, py - R, px + R, py + R), fill=(26, 26, 27, 255), outline=(60, 60, 60, 255), width=max(1, v.K(1)))
    d.ellipse((px - R * .82, py - R * .86, px + R * .7, py + R * .6), outline=(58, 58, 60, 255), width=max(1, v.K(1.2)))
    r2 = int(R * 0.46)
    full.alpha_composite(metal_disc(r2, seed=23), (px - r2, py - r2))
    q = int(R * 0.14)
    d.ellipse((px - q, py - q, px + q, py + q), fill=(40, 40, 40, 255))
    R = v.K(6.5)
    cx, cy = v.X(CAPSTAN[0]), v.Y(CAPSTAN[1])
    full.alpha_composite(metal_disc(R, tint=(226, 226, 224), seed=25), (cx - R, cy - R))
    d.ellipse((cx - R, cy - R, cx + R, cy + R), outline=(70, 70, 70, 255), width=max(1, v.K(0.8)))
    for center, caption, _ in METERS:
        if visible(meter_face(v, center), plate):
            draw_meter(full, v, center, caption)
    full.putalpha(ImageChops.multiply(full.getchannel("A"), plate_clip(img.size, plate)))
    img.alpha_composite(full)


def reel_frames(v, plate, center, k_frames):
    """The film strip frames of one reel as seen on a plate: [(RGBA frame)], and the box (final px)."""
    R1 = REEL_RAD * v.k
    cx, cy = v.x1(center[0]), v.y1(center[1])
    box = visible((int(round(cx - R1)), int(round(cy - R1)), int(round(cx + R1)), int(round(cy + R1))), plate)
    if box is None:
        return None, None
    x0, y0, x1, y1 = box
    R = v.K(REEL_RAD)
    clip = plate_clip((sc(W), sc(H)), plate).crop((sc(x0), sc(y0), sc(x1), sc(y1)))
    frames = []
    for k in range(k_frames):
        top = reel_top(R, -REEL_STEP * k)       # counterclockwise as the frames advance
        can = Image.new("RGBA", (sc(x1 - x0), sc(y1 - y0)), (0, 0, 0, 0))
        can.alpha_composite(top.crop((sc(x0) - (sc(cx) - R), sc(y0) - (sc(cy) - R),
                                      sc(x1) - (sc(cx) - R), sc(y1) - (sc(cy) - R))))
        can.putalpha(ImageChops.multiply(can.getchannel("A"), clip))
        frames.append(down(can))
    return frames, box


def stack(frames):
    w, h = frames[0].size
    out = Image.new("RGBA", (w, h * len(frames)), (0, 0, 0, 0))
    for i, f in enumerate(frames):
        out.paste(f, (0, i * h))
    return out


def frame_of(strip, k, frames):
    h = strip.height // frames
    return strip.crop((0, k * h, strip.width, (k + 1) * h))


def nameplate():
    """The name badge (its own picture): a black anodized strip, cream lettering, an oxide rule."""
    w, h = BADGE[2], BADGE[3]
    img = Image.new("RGBA", (sc(w), sc(h)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle((0, 0, sc(w) - 1, sc(h) - 1), fill=(22, 24, 26, 255), outline=(72, 74, 78, 255), width=S)
    cx, cy = w / 2, h / 2
    text(d, (cx, cy - h * 0.10), NAME, ddin(22), CREAM, tracking=6)
    d.rectangle((sc(cx - w * 0.40), sc(cy + h * 0.22), sc(cx + w * 0.40), sc(cy + h * 0.22) + S), fill=OXIDE + (255,))
    text(d, (cx, cy + h * 0.37), SUBLINE, ddin(9, bold=False), MUTED, tracking=3)
    return down(img)


# --------------------------------------------------------------------------------------------
# Controls
# --------------------------------------------------------------------------------------------
CAP = metal_disc(160, tint=CAP_METAL, seed=41)


def knob_frame(t, size=KNOB, q=4):
    """One film-strip frame: a skirted pointer knob. Only the pointer and the grip marks turn."""
    n = size * q
    c = n / 2
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    sh = Image.new("L", (n, n), 0)
    ImageDraw.Draw(sh).ellipse((c - 0.44 * n, c - 0.40 * n, c + 0.46 * n, c + 0.50 * n), fill=170)
    img.paste((0, 0, 0, 255), (0, 0), sh.filter(ImageFilter.GaussianBlur(n * 0.03)))
    d = ImageDraw.Draw(img, "RGBA")
    R = 0.455 * n
    d.ellipse((c - R, c - R, c + R, c + R), fill=KNOB_BODY + (255,), outline=(76, 79, 82, 255), width=int(q * 1.2))
    d.ellipse((c - R * .93, c - R * .93, c + R * .93, c + R * .93), outline=(8, 9, 9, 255), width=int(q * 1.5))
    a = math.radians(-SWEEP + 2 * SWEEP * t - 90)
    for k in range(1, 20):
        b = a + k * 2 * math.pi / 20
        d.line((c + R * .74 * math.cos(b), c + R * .74 * math.sin(b), c + R * .90 * math.cos(b), c + R * .90 * math.sin(b)),
               fill=(54, 57, 60, 255), width=int(q * 1.6))
    d.line((c + R * .60 * math.cos(a), c + R * .60 * math.sin(a), c + R * .95 * math.cos(a), c + R * .95 * math.sin(a)),
           fill=CREAM + (255,), width=int(q * 4.2))
    cr = int(R * 0.62)
    img.alpha_composite(CAP.resize((2 * cr, 2 * cr), Image.LANCZOS), (int(c - cr), int(c - cr)))
    d.ellipse((c - cr, c - cr, c + cr, c + cr), outline=(70, 68, 62, 255), width=int(q * 1.0))
    d.line((c + cr * .30 * math.cos(a), c + cr * .30 * math.sin(a), c + cr * .92 * math.cos(a), c + cr * .92 * math.sin(a)),
           fill=OXIDE + (255,), width=int(q * 3.0))
    return img.resize((size, size), Image.LANCZOS)


def faded(im):
    """A transparent picture at DIM_LEVEL: over the panel it reads as dimmed."""
    im = im.copy()
    im.putalpha(im.getchannel("A").point(lambda v: int(round(v * DIM_LEVEL))))
    return im


def key_image(on, lamp=AMBER, q=3):
    """A transport-style key: a dark cap with a lamp window along the top. The caption is live text."""
    px, py = KEY_PAD
    n = (KEY_IMG[0] * q, KEY_IMG[1] * q)
    img = Image.new("RGBA", n, (0, 0, 0, 0))
    x0, y0, x1, y1 = px * q, py * q, (px + KEY_W) * q, (py + KEY_H) * q
    if on:
        gl = Image.new("L", n, 0)
        ImageDraw.Draw(gl).rounded_rectangle((x0 + 8 * q, y0 + 4 * q, x1 - 8 * q, y0 + 22 * q), 4 * q, fill=140)
        img.paste(lamp + (255,), (0, 0), gl.filter(ImageFilter.GaussianBlur(4 * q)))
    with blend(img) as dg:
        dg.rounded_rectangle((x0, y0 + q, x1, y1 + 2 * q), 6 * q, fill=(4, 5, 6, 200))
    d = ImageDraw.Draw(img, "RGBA")
    cap = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
    dc = ImageDraw.Draw(cap)
    for i in range(cap.height):
        dc.line((0, i, cap.width, i), fill=blend_col(KEY_TOP, KEY_BOTTOM, i / cap.height) + (255,))
    img.paste(cap, (x0, y0), rmask_px(cap.size, 6 * q))
    d.rounded_rectangle((x0, y0, x1 - 1, y1 - 1), 6 * q, outline=(14, 15, 17, 255), width=2 * q)
    d.rounded_rectangle((x0 + 2 * q, y0 + 2 * q, x1 - 2 * q - 1, y1 - 2 * q - 1), 5 * q, outline=(90, 94, 99, 255), width=q)
    lx0, ly0, lx1, ly1 = x0 + 10 * q, y0 + 9 * q, x1 - 10 * q, y0 + 21 * q
    if on:
        d.rounded_rectangle((lx0, ly0, lx1, ly1), 3 * q, fill=lamp + (255,))
        with blend(img) as dg:
            dg.rounded_rectangle((lx0 + 3 * q, ly0 + 2 * q, lx1 - 3 * q, ly0 + 5 * q), 2 * q, fill=(255, 255, 255, 110))
    else:
        off = AMBER_OFF if lamp == AMBER else WHITE_OFF
        d.rounded_rectangle((lx0, ly0, lx1, ly1), 3 * q, fill=off + (255,), outline=(10, 10, 10, 255), width=q)
    return img.resize(KEY_IMG, Image.LANCZOS)


def blank_plate():
    """An unused position: a small screwed-on blanking plate, as a picture the size of a slot."""
    img = Image.new("RGBA", (sc(CELL), sc(SLOT_H)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    bx0, by0, bx1, by1 = 34, 30, CELL - 34, 96
    with blend(img) as dg:
        dg.rounded_rectangle((sc(bx0), sc(by0) + S, sc(bx1), sc(by1) + 2 * S), sc(4), fill=(0, 0, 0, 90))
    d.rounded_rectangle((sc(bx0), sc(by0), sc(bx1), sc(by1)), sc(4), fill=PANEL_HI + (255,), outline=PANEL_LO + (255,), width=S)
    screw(d, (bx0 + bx1) / 2, by0 + 10, 3.2)
    screw(d, (bx0 + bx1) / 2, by1 - 10, 3.2)
    return down(img)


def scale_ring(d, cx, cy, kind):
    """The engraved scale around a knob (baked into the page). cx, cy in final px."""
    f = ddin(11, bold=False)
    for i in range(11):
        a = math.radians(-SWEEP + 2 * SWEEP * i / 10 - 90)
        major = i in (0, 5, 10)
        r0, r1 = 51, (58 if major else 55)
        d.line((sc(cx + r0 * math.cos(a)), sc(cy + r0 * math.sin(a)), sc(cx + r1 * math.cos(a)), sc(cy + r1 * math.sin(a))),
               fill=(CREAM if major else MUTED) + (255,), width=sc(1.6 if major else 1.2))
    if kind == "speed":
        for ips, lab in SPEED_MARKS:
            a = math.radians(-SWEEP + 2 * SWEEP * speed_norm(ips) - 90)
            d.line((sc(cx + 51 * math.cos(a)), sc(cy + 51 * math.sin(a)), sc(cx + 59 * math.cos(a)), sc(cy + 59 * math.sin(a))),
                   fill=OXIDE + (255,), width=sc(2))
            text(d, (cx + 67 * math.cos(a), cy + 67 * math.sin(a)), lab, f, CREAM)
        return
    ends = ("0", "10") if kind == "uni" else ("\u2013", "+")
    for t, lab in ((0.0, ends[0]), (1.0, ends[1])):
        a = math.radians(-SWEEP + 2 * SWEEP * t - 90)
        text(d, (cx + 66 * math.cos(a), cy + 66 * math.sin(a) + 1), lab, f, MUTED)
    if kind == "bi":
        d.polygon([(sc(cx), sc(cy - 60)), (sc(cx - 4), sc(cy - 67)), (sc(cx + 4), sc(cy - 67))], fill=OXIDE + (255,))


def header(d, x, y, w, title):
    """An engraved block title with a rule either side."""
    f = ddin(15)
    tw = text_w(d, title, f, 2.0)
    text(d, (x + w / 2, y), title, f, CREAM, tracking=2.0, shadow=(0, 0, 0, 160))
    for a, b in ((x + 6, x + w / 2 - tw / 2 - 12), (x + w / 2 + tw / 2 + 12, x + w - 6)):
        if b > a:
            d.line((sc(a), sc(y), sc(b), sc(y)), fill=RULE_HI + (255,), width=S)
            d.line((sc(a), sc(y) + S, sc(b), sc(y) + S), fill=RULE_LO + (255,), width=S)


def flow_block(d, x, y):
    """MOTION's fourth block carries no controls: the signal path, engraved."""
    f = ddin(12.5)
    for r, row in enumerate([FLOW[:6], FLOW[6:]]):
        yy = y + 44 + r * 50
        ws = [text_w(d, s, f, 0.8) + 20 for s in row]
        gap = 16
        xx = x + (BLOCK_W - (sum(ws) + gap * (len(row) - 1))) / 2
        for i, (s, wbox) in enumerate(zip(row, ws)):
            hot = s == "TAPE"
            d.rounded_rectangle((sc(xx), sc(yy - 14), sc(xx + wbox), sc(yy + 14)), sc(4),
                                outline=(OXIDE if hot else MUTED) + (255,), width=S)
            text(d, (xx + wbox / 2, yy), s, f, CREAM if hot else MUTED, tracking=0.8)
            if i < len(row) - 1:
                ax = xx + wbox + 3
                d.line((sc(ax), sc(yy), sc(ax + gap - 6), sc(yy)), fill=MUTED + (255,), width=S)
                d.polygon([(sc(ax + gap - 3), sc(yy)), (sc(ax + gap - 8), sc(yy - 3.5)), (sc(ax + gap - 8), sc(yy + 3.5))], fill=MUTED + (255,))
            xx += wbox + gap
    text(d, (x + BLOCK_W / 2, y + 132), "EVERY STAGE HAS ITS OWN SWITCH", ddin(11), MUTED, tracking=1.6)


# --------------------------------------------------------------------------------------------
# Page layout: every control with its place
# --------------------------------------------------------------------------------------------
def layout(page):
    """The page's controls: dicts with the cell (w, pid, cap, kind), the slot box (x, y, w, h), the
    Q-Link group (0..3) and its position in the group; keys also carry their cap's box. Blank
    plates come as {"w": "blank"}; the Mode keys as one {"w": "mode"}."""
    out = []
    if page["view"] is None:
        for b, (title, cells) in enumerate(DECK_BLOCKS):
            for i, cell in enumerate(cells):
                out.append(dict(cell, box=(BLOCK_X[b] + i * CELL, ROWS_1[0][1], CELL, SLOT_H), group=b, pos=i))
        ky = DECK_KEY_Y
        out.append({"w": "mode", "pid": P_MODE, "box": (DECK_LEFT_KEYS[0] - KEY_PAD[0], ky - KEY_PAD[1], 2 * 91 + KEY_IMG[0], KEY_IMG[1]),
                    "group": 2, "pos": 0, "keys": [(DECK_LEFT_KEYS[i], ky) for i in range(3)]})
        for i, cell in enumerate(DECK_STAGE_KEYS):
            kx = DECK_LEFT_KEYS[3 + i]
            out.append(dict(cell, box=(kx - KEY_PAD[0], ky - KEY_PAD[1]) + KEY_IMG, group=2, pos=1 + i, key=(kx, ky)))
        for i, cell in enumerate(DECK_RIGHT_KEYS):
            x = BLOCK_X[1] + i * CELL
            out.append(dict(cell, box=(x, ky - KEY_PAD[1], CELL, KEY_IMG[1]), group=3, pos=i, key=(x + KEY_IN_SLOT[0], ky)))
        return out
    for b, (title, cells) in enumerate(page["blocks"]):
        if cells == "flow":
            continue
        x0, y = BLOCK_X[b % 2], ROWS_N[b // 2][1]
        for i, cell in enumerate(cells):
            box = (x0 + i * CELL, y, CELL, SLOT_H)
            if cell is None:
                out.append({"w": "blank", "box": box, "group": b, "pos": i})
            elif cell["w"] == "key":
                out.append(dict(cell, box=box, group=b, pos=i, key=(box[0] + KEY_IN_SLOT[0], y + KEY_IN_SLOT[1])))
            else:
                out.append(dict(cell, box=box, group=b, pos=i))
    return out


def knob_center(c):
    x, y = c["box"][:2]
    return x + KNOB_POS[0] + KNOB / 2, y + KNOB_POS[1] + KNOB / 2


def dim_box(c):
    x, y, w, h = c["box"]
    return (x, y - DIM_UP, w, h + DIM_UP)


def moving_parts(page):
    """What moves on this page: [(kind, strip key, box (final px), parameter)] and the set of kinds."""
    plate, v = page_view(page)
    parts = []
    for center in (REEL_L, REEL_R):
        R1 = REEL_RAD * v.k
        cx, cy = v.x1(center[0]), v.y1(center[1])
        full = (int(round(cx - R1)), int(round(cy - R1)), int(round(cx + R1)), int(round(cy + R1)))
        box = visible(full, plate)
        if box:
            rel = (box[0] - full[0], box[1] - full[1], box[2] - full[0], box[3] - full[1])
            parts.append(("reels", ("reel", v.k, rel), box, P_REEL, center))
    for center, _, pid in METERS:
        face = meter_face(v, center)
        box = visible(face, plate)
        if box:
            if box != face:
                sys.exit("make_skin: a meter is cut by the edge of the %s page's plate; move it or the view" % page["name"])
            parts.append(("meters", ("needle", v.k, face[2] - face[0], face[3] - face[1]), face, pid, center))
    hb = head_box(v)
    hbv = visible(hb, plate)
    if hbv:
        if hbv != hb:
            sys.exit("make_skin: the PLAY head is cut by the edge of the %s page's plate" % page["name"])
        parts.append(("head", ("head", v.k), hb, P_AZIMUTH, None))
    return parts


def draw_page(page, with_deco=True):
    """The page background in drawing px (RGBA). with_deco False leaves out every knob's scale and
    caption (the bare panel the dim pictures are made from)."""
    first = page["view"] is None
    plate, v = page_view(page)
    panel = PANEL_1 if first else PANEL_N
    pi = [p["name"] for p in PAGES].index(page["name"])
    img = Image.new("RGBA", (sc(W), sc(H)), GROUND + (255,))
    plate_onto(img, plate, brushed(plate[2] - plate[0], plate[3] - plate[1], PLATE, seed=100 + pi))
    plate_onto(img, panel, painted(panel[2] - panel[0], panel[3] - panel[1], PANEL, seed=200 + pi))
    d = ImageDraw.Draw(img, "RGBA")
    for box in (plate, panel):
        for sx in (box[0] + 14, box[2] - 14):
            for sy in (box[1] + 14, box[3] - 14):
                screw(d, sx, sy, 4.6)
    deck_scene(img, plate, v, {k for k, *_ in moving_parts(page)})
    d = ImageDraw.Draw(img, "RGBA")
    if first:
        bx, by, bw, bh = BADGE
        with blend(img) as dg:
            dg.rectangle((sc(bx) + S, sc(by) + 2 * S, sc(bx + bw) + S, sc(by + bh) + 2 * S), fill=(0, 0, 0, 70))
        for b, (title, _) in enumerate(DECK_BLOCKS):
            header(d, BLOCK_X[b], ROWS_1[0][0], BLOCK_W, title)
        left = DECK_LEFT_KEYS
        header(d, left[0], DECK_KEY_TITLE, left[2] + KEY_W - left[0], "MODE")
        header(d, left[3], DECK_KEY_TITLE, left[5] + KEY_W - left[3], "STAGES")
        header(d, BLOCK_X[1], DECK_KEY_TITLE, BLOCK_W, "STAGES")
        text(d, (640, 596), "   \u203a   ".join(FLOW), ddin(11.5), MUTED, tracking=1.2)
    else:
        for b, (title, cells) in enumerate(page["blocks"]):
            x, (hy, sy) = BLOCK_X[b % 2], ROWS_N[b // 2]
            header(d, x, hy, BLOCK_W, title)
            if cells == "flow":
                flow_block(d, x, sy)
    if with_deco:
        for c in layout(page):
            if c["w"] == "knob":
                cx, cy = knob_center(c)
                scale_ring(d, cx, cy, c["kind"])
                text(d, (cx, c["box"][1] + 121), c["cap"], ddin(15), CREAM, tracking=1.4, shadow=(0, 0, 0, 150))
    return img


# --------------------------------------------------------------------------------------------
# TUI.json and Q-Links.json
# --------------------------------------------------------------------------------------------
def on_handle(pid, on=True, steps=2, step=None):
    return "IndexedEnabling/%d/%d/Parameter %d" % (step if step is not None else (1 if on else 0), steps, pid)


def label_data(label_type, color, height, style="Regular", text_=None):
    pairs = [("version", 1),
             ("textStyle", G.obj(("version", 1),
                                 ("font", G.obj(("version", 1), ("name", "Roboto"), ("style", style), ("height", float(height)))),
                                 ("colour", color), ("justification", "horizontallyCentred verticallyCentred"),
                                 ("case", "Original"))),
             ("type", label_type), ("handleName", "Data" if label_type != "Text" else "Invalid")]
    if text_ is not None:
        pairs.append(("text", text_))
    return G.Obj(pairs)


def focus_entry(w, h):
    data = G.obj(("version", 1), ("backgroundColour", ARGB_FOCUS_FILL), ("outlineColour", ARGB_FOCUS),
                 ("backgroundInset", 2.0), ("outlineThickness", 2.0))
    return G.entry("focus", "Focus", data, "0 0 %d %d" % (w, h), "No", "Show", "WhenFocussed")


def image_entry(name, image, box, invalidating=None):
    data = G.obj(("version", 2), ("imageType", "Regular"), ("colour", "0"), ("image", image))
    return G.entry(name, "Image", data, "%d %d %d %d" % box, "No", "Show", "Always", invalidating=invalidating)


def film_entry(name, image, frames, pid, box):
    """A picture whose frame follows a parameter (display only, not touchable)."""
    data = G.obj(("version", 2), ("imageType", "FilmStrip"), ("colour", "0"), ("image", image),
                 ("numFrames", frames), ("handleName", "Parameter %d" % pid))
    return G.entry(name, "Image", data, "%d %d %d %d" % box, "No", "Show", "Always")


def knob_def(bipolar, switch=None):
    """A knob slot: focus ring, the film-strip knob and the live read-out. With a stage switch, a
    lit knob and read-out valid while it is on and a dim pair valid while it is off."""
    kb = "%d %d %d %d" % (KNOB_POS[0], KNOB_POS[1], KNOB, KNOB)
    vb = "%d %d %d %d" % VALUE_BOX
    children = [focus_entry(CELL, SLOT_H)]
    looks = [("", "knob.png", CREAM, None)] if switch is None else \
        [("", "knob.png", CREAM, [on_handle(switch)]), (" dim", "knob_dim.png", DIM_TEXT, [on_handle(switch, False)])]
    for suffix, strip, _, inv in looks:
        children.append(G.entry("knob" + suffix, "Knob", G.knob_filmstrip_data(strip, KNOB_FRAMES), kb, "No", "Show", "Always",
                                invalidating=inv))
    for suffix, _, color, inv in looks:
        children.append(G.entry("value" + suffix, "Label", label_data("Value", argb(color), 17.0, "Medium"), vb,
                                "No", "Show", "Always", invalidating=inv))
    return G.component_definition(G.control_actions("knob overlay bipolar" if bipolar else "knob overlay"), children, "00000000")


def key_def(w, h, bx, switch=None):
    """A lamp key slot (w x h) with its button at x bx: lit while the parameter is on. With a stage
    switch, a faded pair of pictures while that is off."""
    children = [focus_entry(w, h)]
    looks = [("", "", None)] if switch is None else [("", "", [on_handle(switch)]), (" dim", "_dim", [on_handle(switch, False)])]
    by = (h - KEY_IMG[1]) // 2 if h < SLOT_H else KEY_IN_SLOT[1] - KEY_PAD[1]
    for suffix, f, inv in looks:
        children.append(G.entry("key" + suffix, "Button", G.button_data("key_on%s.png" % f, "key_off%s.png" % f, 1, 1),
                                "%d %d %d %d" % ((bx, by) + KEY_IMG), "No", "Show", "Always", invalidating=inv))
    return G.component_definition(G.control_actions("menu overlay", double_click=False), children, "00000000")


def mode_def(w, h):
    children = [focus_entry(w, h)]
    for i in range(len(MODE_CHOICES)):
        children.append(G.entry("mode %d" % i, "Button", G.button_data("key_mode_on.png", "key_mode_off.png", i, len(MODE_CHOICES)),
                                "%d 0 %d %d" % ((91 * i,) + KEY_IMG), "No", "Show", "Always"))
    return G.component_definition(G.control_actions("menu overlay", double_click=False), children, "00000000")


def caption_entries(name, text_, box, states):
    """A key's live caption: one label per state, each valid only in its state (states: [(color,
    handles)]), so the caption is bright while the key is on."""
    out = []
    for k, (color, inv) in enumerate(states):
        out.append(G.entry("%s %d" % (name, k), "Label", label_data("Text", argb(color), 14.5, "Bold", text_),
                           "%d %d %d %d" % box, "No", "Show", "Always", invalidating=inv))
    return out


def key_caption_states(pid):
    sw = GOVERNOR.get(pid)
    if sw is None:
        return [(CREAM, [on_handle(pid)]), (CAPTION_OFF, [on_handle(pid, False)])]
    return [(CREAM, [on_handle(sw), on_handle(pid)]), (CAPTION_OFF, [on_handle(sw), on_handle(pid, False)]),
            (DIM_TEXT, [on_handle(sw, False)])]


def mode_caption_states(i):
    n = len(MODE_CHOICES)
    others = [s for s in range(n) if s != i]
    return [(CREAM, [on_handle(P_MODE, steps=n, step=i)])] + [(CAPTION_OFF, [on_handle(P_MODE, steps=n, step=s)]) for s in others]


_strip_names = {}


def strip_file(key):
    """A moving part's film strip: named after the first page it is seen on (several pages may share
    one, when the part is the same size and equally cut by the plate)."""
    if not _strip_names:
        for page in PAGES:
            for _, k, *_ in moving_parts(page):
                if k not in _strip_names:
                    tag = "" if page["view"] is None else "_" + page["name"].lower()
                    _strip_names[k] = "%s%s.png" % (k[0], tag)
    return _strip_names[key]


STRIP_FRAMES = {"reel": REEL_FRAMES, "needle": METER_FRAMES, "head": HEAD_FRAMES}


def build_tui():
    defs = {}
    tabs = []
    referenced = set()
    for ti, page in enumerate(PAGES):
        first = page["view"] is None
        children = [image_entry("background", "bg_%s.png" % page["name"].lower(), (0, 0, W, H))]
        for kind, key, box, pid, _ in moving_parts(page):
            children.append(film_entry(kind, strip_file(key), STRIP_FRAMES[key[0]], pid,
                                       (box[0], box[1], box[2] - box[0], box[3] - box[1])))
        if first:
            children.append(image_entry("badge", "nameplate.png", BADGE))
        cells = layout(page)
        for c in cells:
            if c["w"] == "blank":
                children.append(image_entry("blank", "blank.png", c["box"]))
        for c in cells:
            if c["w"] == "knob" and c["pid"] in GOVERNOR:
                children.append(image_entry("dim %d" % c["pid"], dim_file(page, c), dim_box(c),
                                            invalidating=[on_handle(GOVERNOR[c["pid"]], False)]))
        labels = []
        for c in cells:
            if c["w"] == "blank":
                continue
            pid = c["pid"]
            referenced.add(pid)
            x, y, w, h = c["box"]
            sw = GOVERNOR.get(pid)
            if c["w"] == "knob":
                bi = c["kind"] == "bi"
                dname = ("cvKnobBi" if bi else "cvKnob") + (" dim %s" % STAGES[sw][0] if sw is not None else "")
                defs.setdefault(dname, knob_def(bi, sw))
            elif c["w"] == "mode":
                dname = "cvMode"
                defs.setdefault(dname, mode_def(w, h))
                for i, (kx, ky) in enumerate(c["keys"]):
                    labels += caption_entries("caption %s" % MODE_CHOICES[i], MODE_CHOICES[i], (kx, ky + 34, KEY_W, 26),
                                              mode_caption_states(i))
            else:
                bx = c["key"][0] - KEY_PAD[0] - x
                dname = "cvKey %dx%d" % (w, h) + (" dim %s" % STAGES[sw][0] if sw is not None else "")
                defs.setdefault(dname, key_def(w, h, bx, sw))
                kx, ky = c["key"]
                labels += caption_entries("caption %s" % c["cap"], c["cap"], (kx, ky + 34, KEY_W, 26), key_caption_states(pid))
            children.append(G.entry(PARAM_NAMES[pid], dname, G.obj(("version", 1), ("handleName", "Data")), "%d %d %d %d" % c["box"],
                                    "Yes", "Hide", "Always", remap=[("Data", "Parameter %d" % pid)]))
        children += labels
        rects = list(RECTS_1 if first else RECTS_N)
        groups_used = {c["group"] for c in cells if c["w"] != "blank"}
        rects = [r if g in groups_used else "0 0 0 0" for g, r in enumerate(rects)]
        tabs.append(G.obj(("version", 1), ("tabName", page["name"]), ("fnKeyIndex", ti), ("fnKeySubIndex", 0),
                          ("componentDefinition", G.component_definition([], children, ARGB_GROUND)),
                          ("qlinkBoundsData", rects)))
    deflist = [(k, defs[k]) for k in sorted(defs)]
    deflist.append(("knob overlay", G.overlay_component("KnobOverlay", G.knob_overlay_data(False), ARGB_OVERLAY)))
    deflist.append(("knob overlay bipolar", G.overlay_component("KnobOverlay", G.knob_overlay_data(True), ARGB_OVERLAY)))
    deflist.append(("menu overlay", G.overlay_component("MenuOverlay", G.menu_overlay_data(), ARGB_OVERLAY)))
    discrete = sorted(p for p in referenced if p == P_MODE or p in STAGES or p in (6, 33, 43, 45))
    replacements = [G.obj(("key", "Parameter %d" % p), ("value", MODE_CHOICES if p == P_MODE else ["Off", "On"])) for p in discrete]
    page_data = G.obj(
        ("version", 1),
        ("componentDefinitions", G.obj(("version", 2), ("importFiles", []),
                                       ("localComponentDefinitions", [G.obj(("key", k), ("value", v)) for k, v in deflist]))),
        ("replacementStrings", replacements),
        ("info", G.obj(("version", 1), ("type", "CompleteDescription"))),
        ("tabs", tabs))
    return G.obj(("pageData", page_data))


def qlink_map(page):
    assigned = {}
    for c in layout(page):
        if c["w"] != "blank":
            assigned[QLINK_FIRST[c["group"]] + c["pos"]] = c["pid"]
    return assigned


def build_qlinks():
    entries = []
    for ti, page in enumerate(PAGES):
        assigned = qlink_map(page)
        qmap = G.Obj(("Q-Link %d" % q, assigned.get(q, -1)) for q in range(1, 17))
        entries.append(G.obj(("Tab", ti + 1), ("SubTab", 1), ("Bank Direction", "RowTopDown"), ("Q-Links", qmap)))
    deck = qlink_map(PAGES[0])
    program = G.Obj(("Q-Link %d" % q, deck.get(q, -1)) for q in range(1, 17))
    return G.obj(("version", 4),
                 ("info", G.obj(("version", 1), ("type", "CompleteDescription"))),
                 ("Screen Mode Q-Links", G.obj(("version", 4), ("map", entries))),
                 ("Program Mode Q-Links", program))


def dim_file(page, c):
    return "dim_%s_%d.png" % (page["name"].lower(), c["pid"])


# --------------------------------------------------------------------------------------------
# Previews: a page as the MPC would roughly draw it (header and tab bar are a plain stand-in)
# --------------------------------------------------------------------------------------------
def preview_font(px, weight):
    for d in (os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Windows\Fonts"), r"C:\Windows\Fonts"):
        p = os.path.join(d, "Roboto-%s.ttf" % weight)
        if os.path.exists(p):
            return ImageFont.truetype(p, px)
    return ImageFont.load_default()


def compose(page, images, params, values=None, frames=None):
    """values: pid -> normalized value (default: params.json's defaults); frames: pid -> strip frame
    for the display parameters (default 0, the head upright)."""
    values = dict(values or {})
    frames = dict(frames or {})

    def val(pid):
        return values.get(pid, params[pid]["default"])

    def on(pid):
        return val(pid) >= 0.5

    img = images["bg_%s.png" % page["name"].lower()].convert("RGBA")
    for kind, key, box, pid, _ in moving_parts(page):
        n = STRIP_FRAMES[key[0]]
        k = frames.get(pid, int(round(val(pid) * (n - 1))) if kind == "head" else 0)
        img.alpha_composite(frame_of(images[strip_file(key)], k, n), box[:2])
    if page["view"] is None:
        img.alpha_composite(images["nameplate.png"], BADGE[:2])
    cells = layout(page)
    for c in cells:
        if c["w"] == "blank":
            img.alpha_composite(images["blank.png"], c["box"][:2])
        elif c["w"] == "knob" and c["pid"] in GOVERNOR and not on(GOVERNOR[c["pid"]]):
            img.alpha_composite(images[dim_file(page, c)].convert("RGBA"), dim_box(c)[:2])
    d = ImageDraw.Draw(img)
    vf, kf = preview_font(17, "Medium"), preview_font(15, "Bold")
    for c in cells:
        if c["w"] == "blank":
            continue
        pid = c["pid"]
        sw = GOVERNOR.get(pid)
        dim = sw is not None and not on(sw)
        x, y = c["box"][:2]
        if c["w"] == "knob":
            strip = images["knob_dim.png" if dim else "knob.png"]
            img.alpha_composite(frame_of(strip, int(round(val(pid) * (KNOB_FRAMES - 1))), KNOB_FRAMES), (x + KNOB_POS[0], y + KNOB_POS[1]))
            p = params[pid]
            s = p["text"] if "text" in p else p["display"] + (" " + p["label"] if p["label"] else "")
            d.text((x + VALUE_BOX[0] + VALUE_BOX[2] / 2, y + VALUE_BOX[1] + VALUE_BOX[3] / 2), s, font=vf,
                   fill=DIM_TEXT if dim else CREAM, anchor="mm")
        elif c["w"] == "mode":
            cur = int(round(val(pid) * (len(MODE_CHOICES) - 1)))
            for i, (kx, ky) in enumerate(c["keys"]):
                img.alpha_composite(images["key_mode_on.png" if i == cur else "key_mode_off.png"], (kx - KEY_PAD[0], ky - KEY_PAD[1]))
                d.text((kx + KEY_W / 2, ky + 47), MODE_CHOICES[i], font=kf, fill=CREAM if i == cur else CAPTION_OFF, anchor="mm")
        else:
            kx, ky = c["key"]
            img.alpha_composite(images["key_%s%s.png" % ("on" if on(pid) else "off", "_dim" if dim else "")], (kx - KEY_PAD[0], ky - KEY_PAD[1]))
            d.text((kx + KEY_W / 2, ky + 47), c["cap"], font=kf, fill=DIM_TEXT if dim else CREAM if on(pid) else CAPTION_OFF, anchor="mm")
    return img.convert("RGB")


def with_chrome(tab, pi):
    """The whole 1280 x 800 screen. The bars are a plain stand-in for the MPC's own."""
    scr = Image.new("RGB", (1280, 800), (24, 24, 25))
    d = ImageDraw.Draw(scr)
    f = preview_font(22, "Medium")
    d.rectangle((0, 0, 1280, 109), fill=(30, 30, 31))
    d.text((24, 40), "Coercivity", font=f, fill=(210, 210, 210))
    d.text((1256, 40), "MPC header (stand-in)", font=f, fill=(90, 90, 92), anchor="ra")
    scr.paste(tab, (0, 110))
    d.rectangle((0, 738, 1280, 800), fill=(30, 30, 31))
    for i in range(6):
        x0 = 8 + i * 212
        sel = i == pi
        d.rectangle((x0, 746, x0 + 204, 792), fill=(70, 70, 72) if sel else (44, 44, 46))
        if i < len(PAGES):
            d.text((x0 + 102, 769), PAGES[i]["name"], font=f, fill=(255, 255, 255) if sel else (170, 170, 170), anchor="mm")
    return scr


# --------------------------------------------------------------------------------------------
def load_params():
    if not os.path.isfile(PARAMS):
        sys.exit("make_skin: %s not found. Run tools/build.py on the plugin first." % PARAMS)
    with open(PARAMS, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    params = {p["index"]: p for p in data["params"]}
    for i, name in PARAM_NAMES.items():
        if i not in params or params[i]["name"] != name:
            sys.exit('make_skin: parameter %d should be "%s" but params.json says %s'
                     % (i, name, json.dumps(params.get(i, {}).get("name"))))
    for i in (P_REEL, P_LEVEL_IN, P_LEVEL_OUT):
        if params[i]["automatable"]:
            sys.exit("make_skin: display parameter %d (%s) should not be automatable" % (i, PARAM_NAMES[i]))
    return params


def check_pages():
    shown = set()
    for page in PAGES:
        pids = [c["pid"] for c in layout(page) if c["w"] != "blank"]
        if len(pids) != len(set(pids)):
            sys.exit("make_skin: page %s shows a parameter twice" % page["name"])
        shown.update(pids)
    missing = sorted(set(range(46)) - shown)
    if missing:
        sys.exit("make_skin: parameters not on any page: " + ", ".join(PARAM_NAMES[p] for p in missing))


def main():
    ap = argparse.ArgumentParser(description="Draws the Coercivity skin.")
    ap.add_argument("--preview", default=os.path.join(PROJECT, "build", "preview"), help="folder for the preview pictures")
    args = ap.parse_args()
    params = load_params()
    check_pages()
    os.makedirs(SKINS, exist_ok=True)
    os.makedirs(args.preview, exist_ok=True)
    for f in os.listdir(SKINS):
        if f.lower().endswith((".png", ".json")):
            os.remove(os.path.join(SKINS, f))

    images = {}
    knob = stack([knob_frame(k / (KNOB_FRAMES - 1)) for k in range(KNOB_FRAMES)])
    images["knob.png"] = knob
    images["knob_dim.png"] = faded(knob)
    images["key_on.png"] = key_image(True)
    images["key_off.png"] = key_image(False)
    images["key_on_dim.png"] = faded(images["key_on.png"])
    images["key_off_dim.png"] = faded(images["key_off.png"])
    images["key_mode_on.png"] = key_image(True, WHITE_LAMP)
    images["key_mode_off.png"] = key_image(False, WHITE_LAMP)
    images["blank.png"] = blank_plate()
    images["nameplate.png"] = nameplate()

    for page in PAGES:
        plate, v = page_view(page)
        for kind, key, box, pid, center in moving_parts(page):
            fname = strip_file(key)
            if fname in images:
                continue
            if kind == "reels":
                frames, _ = reel_frames(v, plate, center, REEL_FRAMES)
            elif kind == "meters":
                frames = [needle_frame(box, v.k, VU_MIN + VU_STEP * k) for k in range(METER_FRAMES)]
            else:
                frames = [head_frame(v, HEAD_LEAN * AZIMUTH_RANGE * (2.0 * k / (HEAD_FRAMES - 1) - 1.0)) for k in range(HEAD_FRAMES)]
            images[fname] = stack(frames)
        lit = draw_page(page)
        bare = down(draw_page(page, with_deco=False))
        lit = down(lit)
        images["bg_%s.png" % page["name"].lower()] = lit.convert("RGB")
        for c in layout(page):
            if c["w"] == "knob" and c["pid"] in GOVERNOR:
                x, y, w, h = dim_box(c)
                images[dim_file(page, c)] = Image.blend(bare.crop((x, y, x + w, y + h)), lit.crop((x, y, x + w, y + h)), DIM_LEVEL).convert("RGB")

    for fname in sorted(images):
        images[fname].save(os.path.join(SKINS, fname), optimize=True)
    with open(os.path.join(SKINS, "TUI.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write(G.dump_json(build_tui()) + "\n")
    with open(os.path.join(SKINS, "Q-Links.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write(G.dump_json(build_qlinks()) + "\n")

    # previews: each page at the plugin's defaults; page 1 with stages off; page 1 and 4 with the
    # reels and meters moving; page 3 with the head leaning
    shots = []
    for pi, page in enumerate(PAGES):
        shots.append(("page_%d_%s" % (pi + 1, page["name"].lower()), pi, {}, {}))
    shots.append(("page_1_deck_stages_off", 0, {15: 0.0, 26: 0.0, 7: 0.0}, {}))
    moving = {P_REEL: REEL_FRAMES // 3, P_LEVEL_IN: 38, P_LEVEL_OUT: 41}
    shots.append(("page_1_deck_moving", 0, {}, moving))
    shots.append(("page_4_console_moving", 3, {}, moving))
    lean = dict(params)
    lean[P_AZIMUTH] = dict(params[P_AZIMUTH], text="22.5 deg")
    for name, pi, vals, frames in shots:
        with_chrome(compose(PAGES[pi], images, params, vals, frames), pi).save(os.path.join(args.preview, name + ".png"))
    with_chrome(compose(PAGES[2], images, lean, {P_AZIMUTH: 0.65}), 2).save(os.path.join(args.preview, "page_3_loss_azimuth.png"))

    files = sorted(os.listdir(SKINS))
    total = sum(os.path.getsize(os.path.join(SKINS, f)) for f in files)
    print("make_skin: wrote %d files to %s (%.0f KB); previews in %s" % (len(files), SKINS, total / 1024.0, args.preview))


if __name__ == "__main__":
    main()
