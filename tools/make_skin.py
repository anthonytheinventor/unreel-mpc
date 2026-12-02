#!/usr/bin/env python3
"""make_skin.py - draws the UNREEL tape machine and writes the hand-made MPC skin.

    python plugins/UNREEL/tools/make_skin.py [--preview DIR]

Reads   build/params.json        (written by tools/build.py; run a build first)
        src/Unreel.cpp       (the film strips' frame counts, kReelFrames and kMeterFrames)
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

Everything is drawn to read as photographed hardware: one key light from the upper left, parts
modeled as height maps and shaded from it (see shade and relief), each part's shadow thrown down
and to the right, and seeded procedural textures (brushed aluminum, powder coat, turned metal).
No picture comes from outside this script.

The MPC draws live text only in Titillium Web, Roboto or Nexa, so the engraved lettering (block
titles, knob captions, scale numerals, the badge, every key's caption) is baked into the pictures
in D-DIN (Datto, SIL Open Font License 1.1; the font files and the license are in tools/fonts/).
Each key has its own pictures with its caption printed on the cap. The value read-outs are the
only live text: Value labels in Roboto Regular. The skin uses only constructs proven on an MPC
One+ (3.10.1) by the VHS Vibes, French 36 and CHIMERA MPC skins: no fixed-text labels, no
Max[...] / Min[...] handles.

Moving parts follow display-only parameters the plugin updates (see notifierMain in
src/Unreel.cpp):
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
SOURCE = os.path.join(PROJECT, "src", "Unreel.cpp")
FONT_DIR = os.path.join(HERE, "fonts")

NAME = "UNREEL"                # the badge; a rename is this constant and a regenerated skin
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
DECK_LEFT_KEYS = [80 + 91 * i for i in range(6)]   # the first three places held the Mode keys; then Tape, Loss, Wow/Flutter
# The four Mode keys share the span three full-size keys took (x 80 to 348): 64 px caps, 4 px apart.
MODE_KEY_W = 64
MODE_STEP = MODE_KEY_W + 4
MODE_KEY_IMG = (MODE_KEY_W + 2 * KEY_PAD[0], KEY_IMG[1])          # 68 x 78
# The Q-Link group rectangles: each encloses its block's title and slots with even gaps.
RECTS_1 = ["70 279 564 180", "646 279 564 180", "70 466 564 112", "646 466 564 112"]
RECTS_N = ["70 228 564 178", "646 228 564 178", "70 416 564 178", "646 416 564 178"]

# The BACK page: the machine's rear panel, seen from behind. One painted steel panel set back into
# the cabinet; cooling slots along the top, the credits plate, the line connectors and the remote
# socket, the mains inlet and fuse; the OVERSAMPLING switches in a silkscreened box at the lower
# left, and beside it the METER CAL switch in a box of its own (one Q-Link group: Q-Links 5, 6 and 7).
BACK_PANEL = (40, 8, 1240, 620)
BACK_RATING = (84, 118, 616, 294)          # the credits plate
BACK_OS_BOX = (84, 326, 430, 602)          # the silkscreened OVERSAMPLING box
BACK_METER_BOX = (442, 326, 616, 602)      # the silkscreened METER CAL box
BACK_SWITCHES = [(49, 172, 480, "FILTER", "LINEAR PHASE", "MIN PHASE"),
                 (52, 342, 480, "RATE", "4X", "2X")]   # pid, center x, y, caption, up, down
# The three-position METER CAL switch: pid, center x, y, caption, and its labels down, center, up
# (the film strip's frames 0, 1, 2: the lever down is -18 dBFS, up is -12 dBFS).
BACK_METER = (53, 529, 480, "0 VU =", ("-18 dBFS", "-14", "-12 dBFS"))
TOG_IMG = (140, 224)                       # a toggle's picture, as the MPC draws it; the nut's center in its middle
TOG_SCALE = 1.22                           # modeled on a smaller grid, drawn this much larger
BACK_CAPTION_UP = 132                      # a switch's caption this far above its center
BACK_LABEL_OFF = 100                       # its two position labels this far above and below
BACK_TOUCH = (160, 256, 144)               # a switch's touch box: w, h, and the switch's center from its top
RECT_BACK = ["0 0 0 0", "0 0 0 0", "%d %d %d %d" % (BACK_OS_BOX[0] - 10, BACK_OS_BOX[1] - 10,
                                                     BACK_METER_BOX[2] - BACK_OS_BOX[0] + 20, BACK_OS_BOX[3] - BACK_OS_BOX[1] + 20), "0 0 0 0"]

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
    45: "Stereo Makeup", 46: "Reel", 47: "Level In", 48: "Level Out", 49: "Oversampling",
    50: "Flutter Sync", 51: "Wow Sync", 52: "OS Factor", 53: "Meter Cal",
}
STEP_ENDS = {50: ("FREE", "1/1"), 51: ("FREE", "8 BARS")}
# Choice parameters' entries, for the menu overlay and the Q-Link knob's steps (src/Unreel.cpp)
CHOICES = {
    19: None,   # MODE_CHOICES, below
    49: ["Min Phase", "Linear Phase"],
    52: ["2x", "4x"],
    53: ["-18 dBFS", "-14 dBFS", "-12 dBFS"],
    50: ["Free", "Tape", "1/8T", "1/8", "1/4T", "1/4", "1/2T", "1/2", "1/1T", "1/1"],
    51: ["Free", "Tape", "1 Bar T", "1 Bar", "2 Bars T", "2 Bars", "4 Bars T", "4 Bars", "8 Bars T", "8 Bars"],
}
P_MODE, P_AZIMUTH, P_REEL, P_LEVEL_IN, P_LEVEL_OUT = 19, 25, 46, 47, 48
P_OS_MODE, P_OS_FACTOR, P_METER_CAL = 49, 52, 53
MODE_CHOICES = ["RK2", "RK4", "NR4", "STN"]
MODE_KEYS_X = [DECK_LEFT_KEYS[0] + MODE_STEP * i for i in range(len(MODE_CHOICES))]
assert MODE_KEYS_X[-1] + MODE_KEY_W == DECK_LEFT_KEYS[2] + KEY_W, "the Mode keys must fill the span of the first three key places"

# Stage switch -> the controls that do nothing while it is off (src/Unreel.cpp). Mid/Side is
# not one: Balance and Stereo Makeup act with it on or off.
STAGES = {
    15: ("Tape", [16, 17, 18]),
    20: ("Loss", [21, 22, 23, 24, 25]),
    26: ("WowFlutter", [27, 28, 29, 30, 31, 32, 50, 51]),
    7: ("Tone", [8, 9, 10]),
    11: ("Comp", [12, 13, 14]),
    39: ("Chew", [40, 41, 42]),
    34: ("Degrade", [35, 36, 37, 38, 33]),
    3: ("Filters", [4, 5, 6]),
}
GOVERNOR = {p: sw for sw, (_, ps) in STAGES.items() for p in ps}


def K(pid, caption, kind="uni"):
    """A knob. kind: uni (0 .. 10 scale), bi (center mark, - / + ends), speed (tape speed marks),
    steps (a choice: one tick per entry, the first and last named; the menu overlay on a double tap)."""
    return {"w": "knob", "pid": pid, "cap": caption, "kind": kind}


def B(pid, caption):
    """A lamp key (an on/off switch); the caption is printed on the key's pictures."""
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
        ("SYNC", [K(50, "FLUTTER", "steps"), K(51, "WOW", "steps"), None, None]),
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
    {"name": "BACK", "view": "back"},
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


# ---------------------------------------------------------------- light, relief and shadows
# One key light for every picture: from the upper left, a little toward the viewer. Parts are
# modeled as height maps and shaded from it, so bevels, rims and recesses all agree, and every
# part throws its shadow down and to the right.
_l = np.array((-0.46, -0.62, 0.64))
LIGHT = _l / np.linalg.norm(_l)
_hv = LIGHT + np.array((0.0, 0.0, 1.0))
HALF = _hv / np.linalg.norm(_hv)
LIGHT_XY = LIGHT[:2] / np.linalg.norm(LIGHT[:2])
_f = np.array((0.55, 0.62, 0.56))
FILL = _f / np.linalg.norm(_f)


def _box(a, r, axis):
    pad = [(0, 0)] * a.ndim
    pad[axis] = (r + 1, r)
    c = np.cumsum(np.pad(a, pad, mode="edge"), axis=axis)
    n = a.shape[axis]
    return (np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis) - np.take(c, np.arange(n), axis=axis)) / (2 * r + 1)


def gblur(a, sigma):
    """A Gaussian blur of a float array (three box passes each way)."""
    if sigma < 0.7:
        return a
    r = max(1, int(round(sigma - 0.5)))
    for axis in (0, 1):
        for _ in range(3):
            a = _box(a, r, axis)
    return a


def as_arr(mask):
    return np.asarray(mask, dtype=np.float64) / 255.0


def rgba(rgb, alpha):
    """Float arrays (rgb 0..255, alpha 0..1) to an RGBA picture."""
    return Image.fromarray(np.dstack([np.clip(rgb, 0, 255), np.clip(alpha, 0, 1) * 255.0]).astype(np.uint8), "RGBA")


def shade(h, amb=0.42, gloss=0.0, shin=24.0, fill=0.0):
    """Lights a height map (heights in pixels). Returns (diffuse factor, 1.0 on a level surface;
    specular amount to add, 0.0 on a level surface). fill: the strength of the room's light coming
    back from the lower right, which keeps the side away from the key light from going black."""
    gy, gx = np.gradient(h)
    nz = 1.0 / np.sqrt(1.0 + gx * gx + gy * gy)
    nx, ny = -gx * nz, -gy * nz
    dif = amb + (1.0 - amb) * np.clip(nx * LIGHT[0] + ny * LIGHT[1] + nz * LIGHT[2], 0.0, None) / LIGHT[2]
    if fill:
        dif = dif + fill * np.clip(nx * FILL[0] + ny * FILL[1] + nz * FILL[2] - FILL[2], 0.0, None)
    if not gloss:
        return dif, 0.0
    spec = np.clip(nx * HALF[0] + ny * HALF[1] + nz * HALF[2], 0.0, 1.0) ** shin - HALF[2] ** shin
    return dif, gloss * spec


def relief(mask, width, depth=None, convex=False):
    """A height map from a mask (float, 0..1): level inside, falling to 0 at the edge over about
    `width` pixels. convex rounds the edge over instead of chamfering it."""
    t = np.clip(2.0 * gblur(mask, max(0.75, width * 0.5)) - 1.0, 0.0, 1.0)
    if convex:
        t = 1.0 - (1.0 - t) ** 2
    return t * (width if depth is None else depth)


def cast(img, mask, dx, dy, blur, opacity):
    """The soft shadow of `mask` (an L picture the size of img), thrown dx, dy."""
    sh = Image.new("L", img.size, 0)
    sh.paste(mask, (int(round(dx)), int(round(dy))))
    sh = sh.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * opacity))
    img.paste((0, 0, 0, 255), (0, 0), sh)


def mottle(rng, hs, ws, cell):
    """Slow, cloudy variation: coarse noise scaled up smoothly."""
    small = rng.normal(0, 1, (max(2, hs // cell + 2), max(2, ws // cell + 2))).astype(np.float32)
    return np.asarray(Image.fromarray(small).resize((ws, hs), Image.BICUBIC), dtype=np.float64)


# ---------------------------------------------------------------- textures
def brushed(w, h, base, amount=10.0, seed=1, sheen=1.0):
    """Horizontally brushed metal, w x h final pixels: scratches of several lengths, and the broad
    upright bands of light a brushed surface shows (it scatters light across the grain)."""
    rng = np.random.default_rng(seed)
    ws, hs = sc(w), sc(h)
    lum = np.zeros((hs, ws))
    for length, gain in ((36, 0.55), (240, 1.0), (1000, 0.8)):
        c = np.cumsum(rng.normal(0, 1, (hs, ws + length)), axis=1)
        lum += (c[:, length:] - c[:, :-length]) / math.sqrt(length) * gain
    lum += rng.normal(0, 1, (hs, 1)) * 0.8
    x = np.linspace(0, 1, ws)[None, :]
    y = np.linspace(0, 1, hs)[:, None]
    band = np.exp(-((x - 0.24) / 0.20) ** 2) + 0.45 * np.exp(-((x - 0.79) / 0.13) ** 2)
    light = sheen * (19.0 * band - 9.0 + 8.0 * (0.5 - y)) + mottle(rng, hs, ws, 90) * 1.6
    lum = lum * amount * 0.36 * (0.8 + 0.5 * sheen * band) + light
    a = np.clip(np.array(base, float)[None, None, :] + lum[:, :, None], 0, 255).astype(np.uint8)
    return Image.fromarray(a, "RGB")


def painted(w, h, base, seed=2, grain=1.0, falloff=0.11):
    """A powder-coated surface: fine orange-peel grain lit by the key light, brighter toward it."""
    rng = np.random.default_rng(seed)
    ws, hs = sc(w), sc(h)
    dif, spec = shade(gblur(rng.normal(0, 1, (hs, ws)), 1.0) * 0.42 * grain, amb=0.5, gloss=0.06, shin=8.0)
    x = np.linspace(0, 1, ws)[None, :]
    y = np.linspace(0, 1, hs)[:, None]
    fall = 1.0 + 2.0 * falloff * (0.5 - (0.55 * x + 0.45 * y))
    lum = (dif * fall)[:, :, None] * np.array(base, float)[None, None, :] + (255.0 * spec + mottle(rng, hs, ws, 70) * 1.1)[:, :, None]
    return Image.fromarray(np.clip(lum, 0, 255).astype(np.uint8), "RGB")


def plate_onto(img, box, tex, r=8, bevel=2.5, gloss=0.4):
    """Mounts a plate: its shadow on the ground, and a chamfered edge that catches the light."""
    x0, y0, x1, y1 = box
    size = (sc(x1 - x0), sc(y1 - y0))
    m = rmask_px(size, sc(r))
    full = Image.new("L", img.size, 0)
    full.paste(m, (sc(x0), sc(y0)))
    cast(img, full, sc(2), sc(4), sc(5), 0.75)
    dif, spec = shade(relief(as_arr(m), sc(bevel), depth=sc(bevel) * 0.8), amb=0.35, gloss=gloss, shin=12.0)
    a = np.asarray(tex.crop((0, 0) + size), dtype=np.float64) * dif[:, :, None] + (255.0 * spec)[:, :, None]
    img.paste(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGB"), (sc(x0), sc(y0)), m)


_screws = {}


def screw_img(r, a):
    """A slotted pan-head screw of radius r (drawing px), slot at angle a, in its countersink."""
    key = (round(r, 2), round(a, 3))
    if key not in _screws:
        n = int(r * 2.8) + 6
        yy, xx = np.mgrid[0:n, 0:n]
        dx, dy = xx - n / 2 + 0.5, yy - n / 2 + 0.5
        rr = np.hypot(dx, dy)
        head = np.clip(r - rr + 0.5, 0, 1)
        rs = 1.9 * r
        z = np.sqrt(np.clip(rs * rs - rr * rr, 0, None)) - math.sqrt(rs * rs - r * r)
        across = np.abs(-dx * math.sin(a) + dy * math.cos(a))
        slot = np.clip((0.19 * r - across) / max(0.6, 0.08 * r), 0, 1)
        dif, spec = shade(np.clip(z, 0, None) - 0.45 * r * slot, amb=0.32, gloss=0.85, shin=16.0)
        rgb = np.array((176, 178, 180), float)[None, None, :] * (dif * (1.0 - 0.62 * slot))[:, :, None] + (255.0 * spec)[:, :, None]
        sink = np.clip(1.0 - (rr - r) / (0.42 * r), 0, 1) * 0.6          # the dark countersink around the head
        _screws[key] = rgba(rgb * head[:, :, None], head + (1.0 - head) * sink)
    return _screws[key]


def screw(img, x, y, r=5.0, k=1.0):
    """A screw at x, y (final px). Each one is turned differently, as fitted by hand."""
    a = 0.6 + (x * 0.013 + y * 0.007) % 2.0
    s = screw_img(sc(r * k), a)
    img.alpha_composite(s, (int(round(sc(x) - s.width / 2)), int(round(sc(y) - s.height / 2))))


# ---------------------------------------------------------------- metal discs (numpy)
_polar = {}


def polar(R):
    if R not in _polar:
        n = 2 * R
        yy, xx = np.mgrid[0:n, 0:n]
        dx, dy = xx - R + 0.5, yy - R + 0.5
        _polar[R] = (np.hypot(dx, dy), np.arctan2(dy, dx))
    return _polar[R]


def metal_disc(R, tint=REEL_METAL, seed=3, contrast=1.0, rim=0.0):
    """A lathe-turned disc of radius R (drawing px). Turned metal scatters light across its ring
    grain, so the highlights are two fans toward and away from the light; each ring catches it at
    a slightly different angle. rim: the width of a chamfered edge. RGBA."""
    r, th = polar(R)
    rng = np.random.default_rng(seed)
    rings = np.cumsum(rng.normal(0, 1, R + 2))
    kn = min(25, len(rings))
    rings = (rings - np.convolve(rings, np.ones(kn) / kn, "same")) * 2.0 + rng.normal(0, 1, R + 2) * 1.5
    jit = np.convolve(rng.normal(0, 1, R + 2), np.ones(3) / 3, "same") * 0.07
    ri = np.clip(r.astype(int), 0, R + 1)
    t = th + jit[ri]
    lobe = (np.cos(2 * (t - 0.93)) * 0.5 + 0.5) ** 2
    lum = (-34 + 64 * lobe + 18 * (np.cos(4 * (t + 0.3)) * 0.5 + 0.5) ** 3) * contrast + rings[ri] * (0.55 + 0.9 * lobe)
    if rim:
        e = np.clip((r - (R - rim)) / rim, 0, 1)
        facing = np.cos(th) * LIGHT_XY[0] + np.sin(th) * LIGHT_XY[1]
        lum = lum * (1.0 - 0.6 * e) + e * (16 + 84 * np.clip(facing, 0, 1) ** 1.5 + 78 * np.clip(facing, -1, 0))
    rgb = np.clip(np.array(tint, float)[None, None, :] + lum[:, :, None], 0, 255)
    return rgba(rgb, np.clip(R - r, 0, 1))


_reel_base = {}
_reel_cache = {}


def reel_parts(R):
    """What does not turn with a reel of radius R: the flange's and the hub's metal under the fixed
    light. (float RGBA arrays, and the hub's radius)"""
    if R not in _reel_base:
        r, th = polar(R)
        hr = int(0.33 * R)
        flange = np.asarray(metal_disc(R, seed=5, rim=max(2.0, R / 30.0)), dtype=np.float64).copy()
        lum = np.zeros_like(r)
        for rg in (0.925, 0.415):            # two turned grooves: a dark cut and its lit far wall
            lum += -30 * np.exp(-((r - rg * R) / (R * 0.006)) ** 2) + 20 * np.exp(-((r - rg * R - R * 0.010) / (R * 0.006)) ** 2)
        # the raised hub's shadow on the flange
        rs = np.hypot(r * np.cos(th) - R * 0.014, r * np.sin(th) - R * 0.022)
        sh = np.clip((hr * 1.05 - rs) / (R * 0.035), 0, 1) * 0.5
        flange[:, :, :3] = np.clip((flange[:, :, :3] + lum[:, :, None]) * (1.0 - sh)[:, :, None], 0, 255)
        hub = np.asarray(metal_disc(hr, tint=(226, 226, 222), seed=9, contrast=0.8, rim=max(2.0, hr / 8.0)), dtype=np.float64)
        _reel_base[R] = (flange, hub, hr)
    return _reel_base[R]


def reel_top(R, angle):
    """The turning part of a reel: flange with three windows, and the hub. R in drawing px. RGBA.
    The light stays put; only the windows, holes and spokes turn. The windows are see-through but
    for the shadow the flange throws onto the tape pack below it."""
    key = (R, round(angle % 120.0, 4))
    if key in _reel_cache:
        return _reel_cache[key]
    n = 2 * R
    flange, hub, hr = reel_parts(R)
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
    C = as_arr(cut.filter(ImageFilter.GaussianBlur(0.7)))
    disc = flange[:, :, 3] / 255.0
    F = disc * (1.0 - C)
    w = max(1.5, R / 50.0)
    dif, spec = shade(relief(1.0 - C, w, depth=w * 1.15), amb=0.35, gloss=0.55, shin=12.0)     # rolled window edges
    rgb = flange[:, :, :3] * dif[:, :, None] + (255.0 * spec)[:, :, None]
    sh = Image.new("L", (n, n), 0)
    sh.paste(Image.fromarray((F * 255).astype(np.uint8), "L"), (int(round(R * 0.022)), int(round(R * 0.036))))
    a_sh = 0.60 * as_arr(sh.filter(ImageFilter.GaussianBlur(max(1.0, R / 60.0)))) * disc
    alpha = F + (1.0 - F) * a_sh
    img = rgba(rgb * (F / np.maximum(alpha, 1e-6))[:, :, None], alpha)
    # the hub: three drive holes and the keyed spindle hole
    holes = Image.new("L", (2 * hr, 2 * hr), 0)
    hd = ImageDraw.Draw(holes)
    for k in range(3):
        a = math.radians(angle + 60 + 120 * k)
        px, py = hr + 0.62 * hr * math.cos(a), hr + 0.62 * hr * math.sin(a)
        q = 0.14 * hr
        hd.ellipse((px - q, py - q, px + q, py + q), fill=255)
    q = 0.26 * hr
    hd.ellipse((hr - q, hr - q, hr + q, hr + q), fill=255)
    for k in range(3):
        a = math.radians(angle + 120 * k)
        hd.line((hr + 0.2 * q * math.cos(a), hr + 0.2 * q * math.sin(a), hr + 1.5 * q * math.cos(a), hr + 1.5 * q * math.sin(a)),
                fill=255, width=max(2, int(q * 0.42)))
    Hm = as_arr(holes.filter(ImageFilter.GaussianBlur(0.7)))
    hw = max(1.2, hr / 26.0)
    dif, spec = shade(relief(1.0 - Hm, hw, depth=hw * 1.3), amb=0.33, gloss=0.55, shin=12.0)
    hs = Image.new("L", holes.size, 0)
    hs.paste(holes.point(lambda v: 255 - v), (int(round(hr * 0.05)), int(round(hr * 0.08))))
    deep = 20.0 + 34.0 * (1.0 - as_arr(hs.filter(ImageFilter.GaussianBlur(max(1.0, hr / 40.0)))))
    hrgb = (hub[:, :, :3] * dif[:, :, None] + (255.0 * spec)[:, :, None]) * (1.0 - Hm)[:, :, None] + (deep * Hm)[:, :, None]
    himg = rgba(hrgb, hub[:, :, 3] / 255.0)
    sr = max(2, int(q * 0.60))
    himg.alpha_composite(metal_disc(sr, tint=(232, 232, 230), seed=13, contrast=1.25, rim=max(1.0, sr / 3.0)), (hr - sr, hr - sr))
    img.alpha_composite(himg, (R - hr, R - hr))
    _reel_cache[key] = img
    return img


def pack_disc(R, pr):
    """What shows through the windows: the tape pack (radius pr), wound edge up, with the sheen of
    its layers; around it the deck in the reel's shadow (the picture is see-through black there)."""
    r, th = polar(R)
    rng = np.random.default_rng(11)
    ri = np.clip(r.astype(int), 0, R + 1)
    layers = rng.normal(0, 1, R + 2) * 3.4
    bands = np.cumsum(rng.normal(0, 1, R + 2))
    kn = min(31, len(bands))
    bands = (bands - np.convolve(bands, np.ones(kn) / kn, "same")) * 1.3      # where the wind was tighter or looser
    lobe = (np.cos(2 * (th - 0.93)) * 0.5 + 0.5) ** 3
    sheen = 58 * lobe + 12 * (np.cos(2 * (th + 0.6)) * 0.5 + 0.5) ** 4
    g = layers[ri] * (0.45 + 2.2 * lobe) + bands[ri]
    tape = np.array(TAPE, float)[None, None, :] * 0.70 + g[:, :, None] + sheen[:, :, None] * np.array((1.0, 0.93, 0.88))[None, None, :]
    edge = np.clip((r - (pr - R * 0.012)) / (R * 0.012), 0, 1)                # the outermost wraps turn away from the light
    tape *= (1.0 - 0.45 * edge)[:, :, None]
    inside = np.clip(pr - r + 0.5, 0, 1)
    # the pack's own shadow on the deck, on the side away from the light
    away = np.clip(-(np.cos(th) * LIGHT_XY[0] + np.sin(th) * LIGHT_XY[1]), 0, 1)
    near = np.exp(-np.clip(r - pr, 0, None) / (R * 0.05))
    under = 0.50 + 0.36 * near * (0.30 + 0.70 * away)
    alpha = (inside + (1.0 - inside) * under) * np.clip(R * 0.9 - r, 0, 1)
    return rgba(tape * (inside / np.maximum(inside + (1.0 - inside) * under, 1e-6))[:, :, None], alpha)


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
# The reels are 291 px across (130 % of the first design's 224) and stand out past the plate's
# edges: on page 1 they are drawn in front of the plate's edge, its corner screws and the top of
# the console panel (y 3.5 to 294.5: above the knob slots at y 300 and clear of OUTPUT's center
# mark at y 295), never over a control.
REEL_L, REEL_R, REEL_RAD = (166, 149), (1114, 149), 145.5
# The tape packs. The reels turn counterclockwise in play, so the tape leaves the supply pack
# (left) from its underside and must reach the left guide from above its lower edge to wrap it;
# with the reel's center 77 px above the guide that holds the pack's radius under about 89. Both
# packs sit just inside that, the tape wrapping each guide by 1 to 3 degrees.
PACK_L, PACK_R = 84, 81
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
    """A level meter without its needle: a molded bezel, the lamp-lit cream dial recessed in it with
    its printed VU scale, and the cover over the movement with its zero screw."""
    face = meter_face(v, center)
    fx0, fy0, fx1, fy1 = [sc(c) for c in face]
    cx, cy = center
    ox0, oy0 = v.X(cx - METER_W / 2), v.Y(cy - METER_H / 2)
    bw, bh = v.X(cx + METER_W / 2) - ox0, v.Y(cy + METER_H / 2) - oy0
    fw, fh = fx1 - fx0, fy1 - fy0
    outer = rmask_px((bw, bh), v.K(7))
    hole = Image.new("L", (bw, bh), 0)
    ImageDraw.Draw(hole).rounded_rectangle((fx0 - ox0, fy0 - oy0, fx1 - ox0 - 1, fy1 - oy0 - 1), v.K(3), fill=255)
    frame = as_arr(outer) * (1.0 - as_arr(hole))
    rng = np.random.default_rng(81)
    dif, spec = shade(relief(frame, v.K(3.0), depth=v.K(3.4), convex=True) + gblur(rng.normal(0, 1, frame.shape), 1.0) * 0.14,
                      amb=0.40, gloss=0.50, shin=10.0)
    rgb = np.array((27, 29, 31), float)[None, None, :] * dif[:, :, None] + (255.0 * spec)[:, :, None]
    img.alpha_composite(rgba(rgb, as_arr(outer)), (ox0, oy0))
    # the dial: lit from behind (brightest low in the middle, warmer toward the corners), in the
    # bezel's shadow along its top and left edges
    gy, gx = np.mgrid[0:fh, 0:fw].astype(np.float64)
    fall = np.hypot((gx / fw - 0.5) * 1.15, gy / fh - 0.70)
    glow = 1.10 - 0.34 * fall ** 1.5
    edge = v.K(2.6)
    inner = 0.42 * np.exp(-gy / edge) + 0.30 * np.exp(-gx / edge) + 0.10 * np.exp(-(fw - gx) / edge)
    lum = glow * (1.0 - inner)
    fa = np.array(VU_FACE, float)[None, None, :] * np.dstack([lum, lum * (0.985 + 0.015 * glow), lum * (0.86 + 0.13 * glow)])
    fa += rng.normal(0, 0.9, (fh, fw))[:, :, None]
    img.paste(Image.fromarray(np.clip(fa, 0, 255).astype(np.uint8), "RGB").convert("RGBA"), (fx0, fy0), rmask_px((fw, fh), v.K(3)))
    d = ImageDraw.Draw(img, "RGBA")
    (px, py), rad, cover = meter_geometry(face)

    def at(vu, r):
        a = math.radians(vu_angle(vu) - 90)
        return (px + r * math.cos(a), py + r * math.sin(a))

    lw = max(2, v.K(1.1))
    ink = (34, 30, 25, 255)
    red = VU_RED + (255,)
    a_lo, a_zero, a_hi = vu_angle(-20) - 90, vu_angle(0) - 90, vu_angle(3) - 90
    d.arc((px - rad, py - rad, px + rad, py + rad), a_lo, a_zero, fill=ink, width=lw)
    rr = rad + v.K(2.0)
    d.arc((px - rr, py - rr, px + rr, py + rr), a_zero, a_hi, fill=red, width=max(3, v.K(3.2)))
    f = ddin(7.5 * v.k, bold=False)
    labels = {-20: "20", -10: "10", -7: "7", -5: "5", -3: "3", 0: "0", 3: "3"}
    for vu in (-20, -10, -7, -6, -5, -4, -3, -2, -1, 0, 1, 2, 3):
        col = red if vu > 0 else ink
        major = vu in labels
        fine = vu in (-6, -4)
        d.line(at(vu, rad) + at(vu, rad + v.K(5 if major else 2.4 if fine else 3.5)), fill=col, width=max(1, lw // 2) if fine else lw)
        if major:
            d.text(at(vu, rad + v.K(11.5)), labels[vu], font=f, fill=col, anchor="mm")
    # the lower scale every VU dial carries (percent modulation): a hairline arc, a tick each 20 %
    r2 = rad - v.K(5.0)
    d.arc((px - r2, py - r2, px + r2, py + r2), -136.0, a_zero, fill=ink, width=max(1, v.K(0.6)))
    for pct in range(0, 101, 20):
        a = math.radians(-46.0 + 92.0 * (pct / 100.0) * vu_fraction(0.0) - 90)
        d.line((px + r2 * math.cos(a), py + r2 * math.sin(a), px + (r2 - v.K(2.6)) * math.cos(a), py + (r2 - v.K(2.6)) * math.sin(a)),
               fill=ink, width=max(1, v.K(0.7)))
    d.text(((fx0 + fx1) / 2, fy0 + fh * 0.66), caption, font=ddin(8.5 * v.k), fill=ink, anchor="mm")
    # the cover: black molding, lit along its top edge
    ch = fy1 - int(cover)
    gyc = np.mgrid[0:ch, 0:fw][0].astype(np.float64)
    cv = 24.0 + 46.0 * np.exp(-gyc / v.K(0.9)) + 5.0 * (1.0 - gyc / max(1, ch)) + rng.normal(0, 0.7, (ch, fw))
    cov = Image.fromarray(np.clip(np.dstack([cv, cv * 1.02, cv * 1.05]), 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    with blend(img) as dg:                                      # its shadow on the dial
        dg.rectangle((fx0, int(cover) - v.K(1.6), fx1 - 1, int(cover)), fill=(40, 30, 10, 70))
    img.paste(cov, (fx0, int(cover)), rmask_px((fw, fh), v.K(3)).crop((0, fh - ch, fw, fh)))
    screw(img, (face[0] + face[2]) / 2.0, (cover / S + face[3]) / 2.0, 2.3 * v.k)


def needle_frame(face, k, vu):
    """One frame of a meter's needle strip (final size): the needle at `vu` and its shadow on the
    dial, both cut at the cover, under the reflections in the glass. Transparent elsewhere, so
    the dial shows through."""
    fx0, fy0, fx1, fy1 = [sc(c) for c in face]
    fw, fh = fx1 - fx0, fy1 - fy0
    (px, py), rad, cover = meter_geometry(face)
    px, py, cover = px - fx0, py - fy0, cover - fy0
    a = math.radians(vu_angle(vu) - 90)
    r0, r1 = fh * 0.34, rad + sc(3 * k)
    line = (px + r0 * math.cos(a), py + r0 * math.sin(a), px + r1 * math.cos(a), py + r1 * math.sin(a))
    cut = Image.new("L", (fw, fh), 0)
    ImageDraw.Draw(cut).rectangle((0, 0, fw, int(cover) - 1), fill=255)
    nm = Image.new("L", (fw, fh), 0)
    ImageDraw.Draw(nm).line(line, fill=255, width=max(2, sc(1.15 * k)))
    nm = ImageChops.multiply(nm, cut)
    img = Image.new("RGBA", (fw, fh), (0, 0, 0, 0))
    sh = Image.new("L", (fw, fh), 0)
    sh.paste(nm, (sc(2.0 * k), sc(3.0 * k)))                    # the needle floats above the dial
    sh = ImageChops.multiply(sh.filter(ImageFilter.GaussianBlur(sc(0.9 * k))), cut)
    img.paste((38, 26, 8, 255), (0, 0), sh.point(lambda v: int(v * 0.60)))
    img.paste((16, 15, 14, 255), (0, 0), nm)
    gy, gx = np.mgrid[0:fh, 0:fw].astype(np.float64)
    t = (gx + 0.55 * gy) / fw
    glass = 0.13 * np.exp(-((t - 0.20) / 0.14) ** 2) + 0.07 * np.exp(-((t - 0.58) / 0.04) ** 2) + 0.10 * np.exp(-gy / (0.14 * fh))
    img.alpha_composite(rgba(np.full((fh, fw, 3), 255.0), glass))
    img.putalpha(ImageChops.multiply(img.getchannel("A"), rmask_px((fw, fh), sc(3 * k))))
    return down(img)


def head_body(v, lean=0.0, hx=HEADS[2][0]):
    """A head (by default the PLAY head) in its polished shielding can, leaning `lean` degrees about
    the point where it meets the tape, with its shadow on the deck, as an RGBA layer in drawing px
    with its offset: (image, (x, y)). Its top is hidden by the housing, or cut off by the strip's
    box."""
    top = HOUSING[3] - 16                # starts inside the housing, so a lean never shows its top
    w, h = v.K(30), v.Y(HEAD_BOTTOM) - v.Y(top)
    x = np.linspace(-1, 1, w)[None, :]
    y = np.arange(h, dtype=np.float64)[:, None]
    # a polished can is a mirror: the light as a bright stripe, the room as a dark one beside it
    lum = (150 + 88 * np.exp(-((x + 0.40) / 0.20) ** 2) + 26 * np.exp(-((x - 0.26) / 0.09) ** 2)
           - 66 * np.exp(-((x - 0.60) / 0.17) ** 2) - 80 * np.clip((np.abs(x) - 0.80) / 0.20, 0, 1) ** 1.5)
    lum = lum + np.random.default_rng(61).normal(0, 2.2, (1, w))
    arr = np.repeat(lum, h, axis=0)
    arr *= 0.42 + 0.58 * np.clip((y - v.K(15)) / v.K(9), 0, 1)          # the housing's shadow across its top
    arr *= 1.0 - 0.30 * np.clip((y - (h - v.K(3.5))) / v.K(3.5), 0, 1)   # rounding under toward the tape
    rgb = np.dstack([arr, arr * 0.99, arr * 0.965])
    # the pole pieces show in the face: a darker bronze-colored insert with the gap down its middle
    face_top = v.Y(226) - v.Y(top)
    ins = np.clip(1.0 - (np.abs(x) - 0.30) / 0.05, 0, 1) * np.clip((y - face_top) / max(1.0, v.K(0.8)), 0, 1)
    rgb = rgb * (1.0 - ins[:, :, None] * (1.0 - np.array((0.80, 0.74, 0.62))[None, None, :]))
    head = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    d = ImageDraw.Draw(head)
    d.line((w / 2, face_top + v.K(1.5), w / 2, h), fill=(34, 30, 26, 255), width=max(1, v.K(0.9)))      # the gap
    mask = rmask_px(head.size, v.K(4))
    head.putalpha(mask)
    # a canvas wide and tall enough to lean in, pivot at its center
    side = 2 * h + 2 * w
    can = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    at = (side // 2 - w // 2, side // 2 - h)
    shm = Image.new("L", (side, side), 0)
    shm.paste(mask, at)
    cast(can, shm, v.K(2.0), v.K(3.0), v.K(2.2), 0.5)
    can.alpha_composite(head, at)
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


def reel_area(plate, free):
    """Where a reel may show: the whole tab area on page 1 (free), else the plate's inside."""
    return (0, 0, W, H) if free else plate_inner(plate)


def reel_clip(size, plate, free):
    return Image.new("L", size, 255) if free else plate_clip(size, plate)


def visible(box, plate, area=None):
    """box (x0, y0, x1, y1) clipped to the plate's inside (or to area), or None if nothing of it shows."""
    ix0, iy0, ix1, iy1 = area or plate_inner(plate)
    b = (max(box[0], ix0), max(box[1], iy0), min(box[2], ix1), min(box[3], iy1))
    return b if b[0] < b[2] and b[1] < b[3] else None


def hole_img(r):
    """A blind hole of radius r (drawing px): dark, its far wall catching a little light."""
    n = 2 * int(r + 2)
    yy, xx = np.mgrid[0:n, 0:n]
    dx, dy = xx - n / 2 + 0.5, yy - n / 2 + 0.5
    rr = np.hypot(dx, dy)
    lit = np.clip(-(dx * LIGHT_XY[0] + dy * LIGHT_XY[1]) / max(r, 1.0), -1, 1)
    lum = 30.0 + 58.0 * np.clip(lit, 0, 1) ** 2 * np.clip((rr - 0.45 * r) / (0.55 * r), 0, 1)
    return rgba(np.dstack([lum, lum, lum * 1.03]), np.clip(r - rr + 0.5, 0, 1))


def stamp(img, part, cx, cy):
    img.alpha_composite(part, (int(cx - part.width // 2), int(cy - part.height // 2)))


def guide_roller(full, cx, cy, R, seed):
    """A tape guide: a turned flange, the raised polished roller on it, the bore of its shaft."""
    stamp(full, metal_disc(R, tint=(168, 169, 170), seed=seed, contrast=0.9, rim=max(2.0, R * 0.16)), cx, cy)
    rt = max(2, int(R * 0.70))
    ring = Image.new("L", full.size, 0)
    ImageDraw.Draw(ring).ellipse((cx - rt, cy - rt, cx + rt, cy + rt), fill=255)
    cast(full, ring, R * 0.07, R * 0.11, max(1.0, R * 0.08), 0.5)
    stamp(full, metal_disc(rt, tint=(218, 219, 218), seed=seed + 1, contrast=1.1, rim=max(1.5, rt * 0.14)), cx, cy)
    stamp(full, hole_img(max(2.0, R * 0.26)), cx, cy)


def pinch_roller(full, cx, cy, R):
    """The pinch roller: a matte rubber tire, rounded over at its edge, on a turned metal hub."""
    r, th = polar(R)
    p = r / R
    z = R * 0.42 * np.sqrt(np.clip(1.0 - np.clip((p - 0.74) / 0.26, 0, 1) ** 2, 0, 1))
    z = z - R * 0.05 * np.clip((0.56 - p) / 0.06, 0, 1)                      # the hub sits in a shallow recess
    rng = np.random.default_rng(23)
    dif, spec = shade(z + gblur(rng.normal(0, 1, r.shape), 1.2) * 0.35, amb=0.45, gloss=0.16, shin=5.0, fill=0.7)
    rgb = np.array((31, 31, 33), float)[None, None, :] * dif[:, :, None] + (255.0 * spec)[:, :, None]
    full.alpha_composite(rgba(rgb, np.clip(R - r, 0, 1)), (cx - R, cy - R))
    r2 = int(R * 0.46)
    stamp(full, metal_disc(r2, seed=23, rim=max(1.5, r2 * 0.12)), cx, cy)
    stamp(full, hole_img(max(2.0, R * 0.14)), cx, cy)


def capstan(full, cx, cy, R):
    """The capstan: the polished end of a steel shaft."""
    stamp(full, metal_disc(R, tint=(214, 214, 212), seed=25, contrast=1.3, rim=max(1.5, R * 0.3)), cx, cy)
    r, th = polar(R)
    hot = np.exp(-((r * np.cos(th) + 0.28 * R) ** 2 + (r * np.sin(th) + 0.34 * R) ** 2) / (0.22 * R) ** 2)
    full.alpha_composite(rgba(np.full(r.shape + (3,), 255.0), 0.8 * hot * np.clip(R - r, 0, 1)), (cx - R, cy - R))


def reel_underside(img, plate, v, free, panel):
    """What lies under the reels: each reel's cast shadow on whatever is below it, and the tape
    pack seen through its windows. On page 1 (free) the reels stand out past the plate, so the
    shadow falls on the plate, the console panel and, between and around them, on the ground,
    which lies lower: there it is thrown farther and spreads more. Elsewhere it is cut by the plate."""
    R = v.K(REEL_RAD)
    discs = Image.new("L", img.size, 0)
    for cx, cy in (REEL_L, REEL_R):
        ImageDraw.Draw(discs).ellipse((v.X(cx) - R, v.Y(cy) - R, v.X(cx) + R, v.Y(cy) + R), fill=255)
    near = Image.new("RGBA", img.size, (0, 0, 0, 0))
    cast(near, discs, v.K(4), v.K(7), v.K(6), 0.46)
    cast(near, discs, v.K(1), v.K(2), v.K(2), 0.42)
    far = Image.new("RGBA", img.size, (0, 0, 0, 0))
    cast(far, discs, v.K(6.5), v.K(11), v.K(9), 0.50)
    surface = plate_clip(img.size, plate)
    if free:
        surface = ImageChops.lighter(surface, plate_clip(img.size, panel))
    m = as_arr(surface)
    a = as_arr(near.getchannel("A")) * m + as_arr(far.getchannel("A")) * (1.0 - m)
    # under a reel the deck shows through the windows: pack_disc shades it there
    lit = Image.new("L", img.size, 255)
    for cx, cy in (REEL_L, REEL_R):
        r = R * 0.9
        ImageDraw.Draw(lit).ellipse((v.X(cx) - r, v.Y(cy) - r, v.X(cx) + r, v.Y(cy) + r), fill=0)
    layer = rgba(np.zeros(a.shape + (3,)), a * as_arr(lit))
    for (cx, cy), pr in ((REEL_L, PACK_L), (REEL_R, PACK_R)):
        layer.alpha_composite(pack_disc(R, v.K(pr)), (v.X(cx) - R, v.Y(cy) - R))
    layer.putalpha(ImageChops.multiply(layer.getchannel("A"), reel_clip(img.size, plate, free)))
    img.alpha_composite(layer)


def deck_scene(img, plate, v, moving, free=False, panel=None):
    """Draws the machine onto img (drawing px), clipped to the plate (the reels' underside to the
    tab area on page 1, free). moving: which of the moving parts have their own film strips (and
    so are left out here): 'reels', 'meters', 'head'."""
    reel_underside(img, plate, v, free, panel)
    full = Image.new("RGBA", img.size, (0, 0, 0, 0))
    tw = max(3, v.K(3.0))
    hx0, hy0, hx1, hy1 = HOUSING
    tape_runs = [tangent(REEL_L, PACK_L, ROLL_L, ROLL_RAD), tangent(ROLL_R, ROLL_RAD, REEL_R, PACK_R),
                 ((ROLL_L[0], TAPE_Y - 1), (ROLL_R[0], TAPE_Y - 1))]
    shown = [center for center, _, _ in METERS if visible(meter_face(v, center), plate)]

    # shadows on the deck: a long soft one from each tall part, a close one where a part meets the
    # plate, and the tape's (it runs a little above the deck)
    tall = Image.new("L", img.size, 0)
    low = Image.new("L", img.size, 0)
    thin = Image.new("L", img.size, 0)
    dt, dl, dn = ImageDraw.Draw(tall), ImageDraw.Draw(low), ImageDraw.Draw(thin)
    for (cx, cy), r in ((ROLL_L, ROLL_RAD), (ROLL_R, ROLL_RAD), (PINCH, PINCH_RAD)):
        dt.ellipse((v.X(cx) - v.K(r), v.Y(cy) - v.K(r), v.X(cx) + v.K(r), v.Y(cy) + v.K(r)), fill=255)
    dt.rounded_rectangle((v.X(hx0), v.Y(hy0), v.X(hx1), v.Y(hy1)), v.K(5), fill=255)
    dl.ellipse((v.X(CAPSTAN[0]) - v.K(6.5), v.Y(CAPSTAN[1]) - v.K(6.5), v.X(CAPSTAN[0]) + v.K(6.5), v.Y(CAPSTAN[1]) + v.K(6.5)), fill=255)
    for cx, cy in shown:
        dl.rounded_rectangle((v.X(cx - METER_W / 2), v.Y(cy - METER_H / 2), v.X(cx + METER_W / 2), v.Y(cy + METER_H / 2)), v.K(7), fill=255)
    for p, q in tape_runs:
        dn.line((v.X(p[0]), v.Y(p[1]), v.X(q[0]), v.Y(q[1])), fill=255, width=tw)
    cast(full, tall, v.K(4), v.K(7), v.K(6), 0.46)
    cast(full, tall, v.K(1), v.K(2), v.K(2), 0.42)
    cast(full, low, v.K(1.2), v.K(2.2), v.K(2.2), 0.55)
    cast(full, thin, v.K(1.5), v.K(3.5), v.K(1.6), 0.42)
    # under a reel the deck shows through the windows: reel_underside has shaded it there
    lit = Image.new("L", img.size, 255)
    for cx, cy in (REEL_L, REEL_R):
        r = v.K(REEL_RAD) * 0.9
        ImageDraw.Draw(lit).ellipse((v.X(cx) - r, v.Y(cy) - r, v.X(cx) + r, v.Y(cy) + r), fill=0)
    full.putalpha(ImageChops.multiply(full.getchannel("A"), lit))
    d = ImageDraw.Draw(full, "RGBA")

    def tape_line(p, q, aa=1):
        """Tape, seen edge on: dark oxide brown with a thin line of sheen along its upper edge.
        aa > 1 draws it that many times finer and scales it down: a run that is nearly level
        then reads as one smooth line instead of a staircase."""
        lines = ((0, blend_col(TAPE, (0, 0, 0), 0.25) + (255,), tw), (tw // 4, (96, 70, 56, 255), max(1, tw // 3)),
                 (tw // 3, (168, 146, 130, 200), max(1, tw // 6)))
        if aa == 1:
            for off, fill, width in lines:
                d.line((v.X(p[0]), v.Y(p[1]) - off, v.X(q[0]), v.Y(q[1]) - off), fill=fill, width=width)
            return
        x0, y0, x1, y1 = v.x1(p[0]) * S, v.y1(p[1]) * S, v.x1(q[0]) * S, v.y1(q[1]) * S
        bx0, by0 = int(math.floor(min(x0, x1))) - 2 * tw, int(math.floor(min(y0, y1))) - 2 * tw
        bx1, by1 = int(math.ceil(max(x0, x1))) + 2 * tw, int(math.ceil(max(y0, y1))) + 2 * tw
        lay = Image.new("RGBA", ((bx1 - bx0) * aa, (by1 - by0) * aa), (0, 0, 0, 0))
        dd = ImageDraw.Draw(lay, "RGBA")
        for off, fill, width in lines:
            dd.line(((x0 - bx0) * aa, (y0 - off - by0) * aa, (x1 - bx0) * aa, (y1 - off - by0) * aa), fill=fill, width=width * aa)
        full.alpha_composite(lay.resize((bx1 - bx0, by1 - by0), Image.BOX), (bx0, by0))

    tape_line(*tape_runs[0], aa=4)
    tape_line(*tape_runs[1], aa=4)
    if "reels" not in moving:
        for (cx, cy) in (REEL_L, REEL_R):
            R = v.K(REEL_RAD)
            full.alpha_composite(reel_top(R, 0.0), (v.X(cx) - R, v.Y(cy) - R))
    # head block: three heads whose faces meet the tape, under a die-cast housing
    for hx, lab in HEADS:
        if lab == "PLAY" and "head" in moving:
            continue
        can, (ox, oy) = head_body(v, hx=hx)
        bx0, by0, bx1, by1 = v.X(hx - 44), v.Y(top_of_heads()), v.X(hx + 44), v.Y(TAPE_Y - 1)       # as the strip's box cuts it
        full.alpha_composite(can.crop((bx0 - ox, by0 - oy, bx1 - ox, by1 - oy)), (bx0, by0))
    d = ImageDraw.Draw(full, "RGBA")
    tape_line(*tape_runs[2])
    for (cx, cy), (tx, ty) in ((ROLL_L, tape_runs[0][1]), (ROLL_R, tape_runs[1][0])):      # the wrap around each guide
        a = math.degrees(math.atan2(ty - cy, tx - cx))
        R = v.K(ROLL_RAD)
        d.arc((v.X(cx) - R - tw // 2, v.Y(cy) - R - tw // 2, v.X(cx) + R + tw // 2, v.Y(cy) + R + tw // 2), min(a, 90.0), max(a, 90.0),
              fill=blend_col(TAPE, (0, 0, 0), 0.25) + (255,), width=tw)
    for i, (cx, cy) in enumerate((ROLL_L, ROLL_R)):
        guide_roller(full, v.X(cx), v.Y(cy), v.K(ROLL_RAD), 21 + 4 * i)
    size = (v.X(hx1) - v.X(hx0), v.Y(hy1) - v.Y(hy0))
    hm = rmask_px(size, v.K(5))
    hb = np.asarray(painted((hx1 - hx0) * v.k + 2, (hy1 - hy0) * v.k + 2, (40, 42, 46), seed=31, grain=1.5, falloff=0.06).crop((0, 0) + size), dtype=np.float64)
    dif, spec = shade(relief(as_arr(hm), v.K(2.6), depth=v.K(2.6), convex=True), amb=0.36, gloss=0.42, shin=9.0)
    full.alpha_composite(rgba(hb * dif[:, :, None] + (255.0 * spec)[:, :, None], as_arr(hm)), (v.X(hx0), v.Y(hy0)))
    d = ImageDraw.Draw(full, "RGBA")
    f = ddin(8.6 * v.k)
    for hx, lab in HEADS:
        d.text((v.X(hx) - 1, v.Y(203) - 1), lab, font=f, fill=(0, 0, 0, 130), anchor="mm")
        d.text((v.X(hx), v.Y(203)), lab, font=f, fill=CREAM + (255,), anchor="mm")
    for sx in (hx0 + 10, hx1 - 10):
        screw(full, v.x1(sx), v.y1(193), 3.4, v.k)
    # capstan and pinch roller
    pinch_roller(full, v.X(PINCH[0]), v.Y(PINCH[1]), v.K(PINCH_RAD))
    capstan(full, v.X(CAPSTAN[0]), v.Y(CAPSTAN[1]), v.K(6.5))
    for center, caption, _ in METERS:
        if center in shown:
            draw_meter(full, v, center, caption)
    full.putalpha(ImageChops.multiply(full.getchannel("A"), plate_clip(img.size, plate)))
    img.alpha_composite(full)


def top_of_heads():
    return HOUSING[3] - 16


def reel_frames(v, plate, center, box, k_frames, free=False):
    """The film strip frames of one reel (or the piece of it in box, final px) as seen on a plate
    (on page 1, free, in front of it): [RGBA frame]. The whole visible reel is drawn and scaled
    down, then cut to box, so the pieces of a split reel meet exactly."""
    cx, cy = v.x1(center[0]), v.y1(center[1])
    R1 = REEL_RAD * v.k
    x0, y0, x1, y1 = visible((math.floor(cx - R1), math.floor(cy - R1), math.ceil(cx + R1), math.ceil(cy + R1)), plate, reel_area(plate, free))
    cut = (box[0] - x0, box[1] - y0, box[2] - x0, box[3] - y0)
    R = v.K(REEL_RAD)
    clip = reel_clip((sc(W), sc(H)), plate, free).crop((sc(x0), sc(y0), sc(x1), sc(y1)))
    frames = []
    for k in range(k_frames):
        top = reel_top(R, -REEL_STEP * k)       # counterclockwise as the frames advance
        can = Image.new("RGBA", (sc(x1 - x0), sc(y1 - y0)), (0, 0, 0, 0))
        can.alpha_composite(top.crop((sc(x0) - (sc(cx) - R), sc(y0) - (sc(cy) - R),
                                      sc(x1) - (sc(cx) - R), sc(y1) - (sc(cy) - R))))
        can.putalpha(ImageChops.multiply(can.getchannel("A"), clip))
        frames.append(down(can).crop(cut))
    return frames


def reel_pieces(box, cx, cy, R1, rects):
    """A page 1 reel's film strip box split where a Q-Link rectangle's top edge crosses it, so no
    rectangle cuts through a picture: the reel above that edge, and the rim below it, which the
    rectangle encloses. [(piece name, box)], final px."""
    for r in rects:
        rx, ry, rw, rh = (int(t) for t in r.split())
        if not (box[0] < rx + rw and rx < box[2] and box[1] < ry + rh and ry < box[3]):
            continue
        dy = ry - cy
        half = math.sqrt(max(0.0, R1 * R1 - dy * dy)) if dy > 0 else R1
        rim = (max(box[0], math.floor(cx - half) - 1), ry, min(box[2], math.ceil(cx + half) + 1), box[3])
        if not (ry > box[1] and rim[0] >= rx and rim[2] <= rx + rw and rim[3] <= ry + rh):
            sys.exit("make_skin: a reel crosses Q-Link rectangle %s in a way the skin cannot split" % r)
        return [("", (box[0], box[1], box[2], ry)), ("rim", rim)]
    return [("", box)]


def stack(frames):
    w, h = frames[0].size
    out = Image.new("RGBA", (w, h * len(frames)), (0, 0, 0, 0))
    for i, f in enumerate(frames):
        out.paste(f, (0, i * h))
    return out


def frame_of(strip, k, frames):
    h = strip.height // frames
    return strip.crop((0, k * h, strip.width, (k + 1) * h))


def engrave(img, layer, depth=1):
    """Lays paint-filled engraving (an RGBA layer) onto img: the cut's upper left wall is in shadow
    and its lower right wall catches the light, so the lettering sits in the surface."""
    a = layer.getchannel("A")
    dark = Image.new("L", img.size, 0)
    dark.paste(a, (-depth, -depth))
    lightm = Image.new("L", img.size, 0)
    lightm.paste(a, (depth, depth))
    img.paste((0, 0, 0, 255), (0, 0), dark.point(lambda v: int(v * 0.60)))
    img.paste((255, 255, 255, 255), (0, 0), ImageChops.subtract(lightm, a).point(lambda v: int(v * 0.16)))
    img.alpha_composite(layer)


def nameplate():
    """The name badge (its own picture): a black anodized strip with bright cut edges, riveted on;
    engraved cream lettering, an oxide rule."""
    w, h = BADGE[2], BADGE[3]
    ws, hs = sc(w), sc(h)
    tex = np.asarray(brushed(w, h, (25, 27, 29), amount=2.6, seed=51, sheen=0.22), dtype=np.float64)
    pad = sc(4)
    m = np.zeros((hs + 2 * pad, ws + 2 * pad))
    m[pad:-pad, pad:-pad] = 1.0
    dif, spec = shade(relief(m, sc(1.3), depth=sc(1.5))[pad:-pad, pad:-pad], amb=0.3, gloss=0.75, shin=8.0)
    img = Image.fromarray(np.clip(tex * dif[:, :, None] + (255.0 * spec)[:, :, None], 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer, "RGBA")
    cx, cy = w / 2, h / 2
    text(d, (cx, cy - h * 0.10), NAME, ddin(22), CREAM, tracking=6)
    d.rectangle((sc(cx - w * 0.40), sc(cy + h * 0.22), sc(cx + w * 0.40), sc(cy + h * 0.22) + S), fill=OXIDE + (255,))
    text(d, (cx, cy + h * 0.37), SUBLINE, ddin(9, bold=False), MUTED, tracking=3)
    engrave(img, layer)
    for x in (9, w - 9):
        screw(img, x, cy, 2.4)
    return down(img)


# --------------------------------------------------------------------------------------------
# Controls
# --------------------------------------------------------------------------------------------
CAP = metal_disc(160, tint=CAP_METAL, seed=41, contrast=1.05, rim=11.0)
KNOB_RADIUS = 0.455 * KNOB          # the skirt's radius in final px
SKIRT = (31, 34, 37)                # molded black skirt, as the light finds it (KNOB_BODY in its shade)


def knob_frame(t, size=KNOB, q=4):
    """One film-strip frame: a pointer knob, a molded black skirt with a fluted grip around a turned
    aluminum cap. The light stays put; only the pointer lines and the flutes turn."""
    n = size * q
    c = n / 2
    R = 0.455 * n
    yy, xx = np.mgrid[0:n, 0:n]
    dx, dy = xx - c + 0.5, yy - c + 0.5
    r, th = np.hypot(dx, dy), np.arctan2(dy, dx)
    p = r / R
    a = math.radians(-SWEEP + 2 * SWEEP * t - 90)
    cr = int(R * 0.62)
    # the skirt: a level shoulder, then a rounded fall to the panel, with twenty grip flutes
    z = 0.30 * (1.0 - np.clip((p - 0.68) / 0.32, 0, 1) ** 1.8)
    groove = np.clip((np.cos(20 * (th - a)) - 0.62) / 0.38, 0, 1)
    z = z - 0.045 * groove * np.clip((p - 0.72) / 0.05, 0, 1) * np.clip((0.985 - p) / 0.03, 0, 1)
    z = z - 0.05 * np.clip(1.0 - np.abs(p - 0.635) / 0.025, 0, 1)            # the seam around the cap
    dif, spec = shade(z * R, amb=0.36, gloss=0.50, shin=11.0, fill=1.1)
    rgb = np.array(SKIRT, float)[None, None, :] * dif[:, :, None] + (255.0 * spec)[:, :, None]
    # the cap stands proud of the skirt: its shadow falls on the shoulder
    sh = np.clip((cr * 1.0 - np.hypot(dx - R * 0.025, dy - R * 0.04)) / (R * 0.05), 0, 1)
    rgb *= (1.0 - 0.55 * sh)[:, :, None]
    alpha = np.clip(R - r, 0, 1)
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    foot = Image.new("L", (n, n), 0)
    ImageDraw.Draw(foot).ellipse((c - R, c - R, c + R, c + R), fill=255)
    cast(img, foot, n * 0.008, n * 0.016, n * 0.012, 0.75)               # where the knob meets the panel
    img.alpha_composite(rgba(rgb, alpha))
    # the pointer: a cream paint-filled line down the skirt
    line = Image.new("L", (n, n), 0)
    ImageDraw.Draw(line).line((c + R * .66 * math.cos(a), c + R * .66 * math.sin(a), c + R * .965 * math.cos(a), c + R * .965 * math.sin(a)),
                              fill=255, width=int(q * 3.4))
    paint = np.clip(0.80 + 0.20 * dif, 0.7, 1.08)
    img.alpha_composite(rgba(np.array(CREAM, float)[None, None, :] * paint[:, :, None], as_arr(line) * alpha))
    img.alpha_composite(CAP.resize((2 * cr, 2 * cr), Image.LANCZOS), (int(c - cr), int(c - cr)))
    d = ImageDraw.Draw(img, "RGBA")
    ends = (c + cr * .30 * math.cos(a), c + cr * .30 * math.sin(a), c + cr * .90 * math.cos(a), c + cr * .90 * math.sin(a))
    d.line(tuple(e - q * 0.5 for e in ends), fill=(40, 30, 24, 150), width=int(q * 3.0))      # the cut's shaded wall
    d.line(ends, fill=OXIDE + (255,), width=int(q * 2.6))
    return img.resize((size, size), Image.LANCZOS)


def faded(im):
    """A transparent picture at DIM_LEVEL: over the panel it reads as dimmed."""
    im = im.copy()
    im.putalpha(im.getchannel("A").point(lambda v: int(round(v * DIM_LEVEL))))
    return im


KEY_CAPTION_Y = 50                  # a caption's center line inside a key's picture (final px)
KEY_CAPTION_MAX = KEY_W - 16        # the widest a caption may be
KEY_CAPTION_PX = 15.0               # its size, unless it has to shrink to fit
_key_fonts = {}


def key_font(px, q):
    key = (px, q)
    if key not in _key_fonts:
        _key_fonts[key] = ImageFont.truetype(os.path.join(FONT_DIR, "D-DIN-Bold.ttf"), int(round(px * q)))
    return _key_fonts[key]


def key_caption(size, caption, color, dif, q, w=KEY_W):
    """A key's legend, paint-filled into the cap (an RGBA layer in drawing px at q x): D-DIN Bold,
    shrunk in half-pixel steps until it fits the cap. The paint takes a little of the cap's shading."""
    track = 0.7
    px = KEY_CAPTION_PX
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    while px > 9.0:
        f = key_font(px, q)
        widths = [probe.textlength(ch, font=f) for ch in caption]
        if (sum(widths) + track * q * (len(caption) - 1)) / q <= KEY_CAPTION_MAX - (KEY_W - w):
            break
        px -= 0.5
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    x = (KEY_PAD[0] + w / 2) * q - (sum(widths) + track * q * (len(caption) - 1)) / 2
    for ch, wch in zip(caption, widths):
        d.text((x, KEY_CAPTION_Y * q), ch, font=f, fill=255, anchor="lm")
        x += wch + track * q
    paint = np.clip(0.86 + 0.14 * dif, 0.78, 1.04)
    return rgba(np.array(color, float)[None, None, :] * paint[:, :, None], as_arr(m))


def key_image(on, lamp=AMBER, caption=None, color=CREAM, q=4, w=KEY_W):
    """A transport-style key: a molded dark cap with a lamp lens let into it along the top. Lit, the
    lens is hottest in the middle and its light spills onto the cap. The caption is printed into the
    cap below the lens (in the picture, so the MPC needs no live text for it). w: the cap's width
    (the Mode keys are narrower); the lens keeps its share of it."""
    px, py = KEY_PAD
    size = (w + 2 * px, KEY_IMG[1])
    n = (size[0] * q, size[1] * q)
    x0, y0, x1, y1 = px * q, py * q, (px + w) * q, (py + KEY_H) * q
    inset = 10 * w // KEY_W
    capm = Image.new("L", n, 0)
    ImageDraw.Draw(capm).rounded_rectangle((x0, y0, x1 - 1, y1 - 1), 6 * q, fill=255)
    lensm = Image.new("L", n, 0)
    lx0, ly0, lx1, ly1 = x0 + inset * q, y0 + 9 * q, x1 - inset * q, y0 + 21 * q
    ImageDraw.Draw(lensm).rounded_rectangle((lx0, ly0, lx1, ly1), 3 * q, fill=255)
    A, L = as_arr(capm), as_arr(lensm.filter(ImageFilter.GaussianBlur(0.4 * q)))
    img = Image.new("RGBA", n, (0, 0, 0, 0))
    cast(img, capm, 0.5 * q, 1.0 * q, 0.9 * q, 0.85)                       # the gap the key moves in
    rng = np.random.default_rng(71)
    z = relief(A, 4.5 * q, depth=3.0 * q, convex=True) - 1.6 * q * np.clip(2.0 * gblur(L, 0.8 * q) - 0.5, 0, 1)
    z = z + gblur(rng.normal(0, 1, A.shape), 1.0 * q) * 0.35 * q           # the molding's fine texture
    dif, spec = shade(z, amb=0.42, gloss=0.26, shin=7.0, fill=0.35)
    yv = np.linspace(0, 1, n[1])[:, None, None]
    alb = np.array(KEY_TOP, float)[None, None, :] * (1.0 - yv) + np.array(KEY_BOTTOM, float)[None, None, :] * yv
    rgb = alb * dif[:, :, None] + (255.0 * spec)[:, :, None]
    lampc = np.array(lamp, float)[None, None, :]
    inner = Image.new("L", n, 0)
    inner.paste(lensm.point(lambda v: 255 - v), (int(1.2 * q), int(1.6 * q)))
    shadow = as_arr(inner.filter(ImageFilter.GaussianBlur(1.0 * q)))        # the lens sits below the cap's surface
    gy = np.mgrid[0:n[1], 0:n[0]][0]
    streak = np.exp(-((gy - (ly0 + 3.2 * q)) / (1.3 * q)) ** 2)             # the room's light in the lens's face
    if on:
        core = np.clip(2.0 * gblur(L, 2.4 * q) - 0.9, 0, 1)
        lens = lampc * (0.80 + 0.20 * core)[:, :, None] + (255.0 - lampc) * (0.50 * core ** 2)[:, :, None]
        lens = lens * (1.0 - 0.22 * shadow)[:, :, None] + (22.0 * streak)[:, :, None]
        spill = (0.55 * gblur(L, 4.0 * q) + 0.38 * gblur(L, 11.0 * q)) * (1.0 - L)
        rgb = rgb + lampc * (0.62 * spill)[:, :, None]
    else:
        off = np.array(AMBER_OFF if lamp == AMBER else WHITE_OFF, float)[None, None, :]
        lens = off * (1.0 - 0.55 * shadow)[:, :, None] * 0.9 + (26.0 * streak * (1.0 - 0.5 * shadow))[:, :, None]
    rgb = rgb * (1.0 - L)[:, :, None] + lens * L[:, :, None]
    img.alpha_composite(rgba(rgb, A))
    if caption:
        engrave(img, key_caption(n, caption, color, dif, q, w), depth=max(1, q // 2))
    return img.resize(size, Image.LANCZOS)


def key_slug(caption):
    """A caption as a file-name part: WOW/FLUT -> wowflut, 0.1X -> 01x."""
    return re.sub(r"[^a-z0-9]", "", caption.lower())


def key_file(caption, state):
    """A key's picture. state: on, off, on_dim or off_dim."""
    return "key_%s_%s.png" % (key_slug(caption), state)


def key_pictures():
    """Every key's pictures, the caption printed on each: on (cream legend) and off (grey legend);
    where the key belongs to a stage, on_dim and off_dim too (the lit look at DIM_LEVEL, so the
    legend reads in DIM_TEXT either way). The Mode keys: one white-lamp pair per choice."""
    keys = {}
    for page in PAGES:
        for c in layout(page):
            if c["w"] == "key":
                keys[c["cap"]] = keys.get(c["cap"], False) or c["pid"] in GOVERNOR
    images = {}
    for cap in sorted(keys):
        on = key_image(True, caption=cap)
        images[key_file(cap, "on")] = on
        images[key_file(cap, "off")] = key_image(False, caption=cap, color=CAPTION_OFF)
        if keys[cap]:
            images[key_file(cap, "on_dim")] = faded(on)
            images[key_file(cap, "off_dim")] = faded(key_image(False, caption=cap))
    for cap in MODE_CHOICES:
        images[key_file(cap, "on")] = key_image(True, WHITE_LAMP, caption=cap, w=MODE_KEY_W)
        images[key_file(cap, "off")] = key_image(False, WHITE_LAMP, caption=cap, color=CAPTION_OFF, w=MODE_KEY_W)
    return images


BLANK_BOX = (34, 30, CELL - 34, 96)     # the blanking plate inside a slot


def blank_plate():
    """An unused position: a small screwed-on blanking plate, as a picture the size of a slot."""
    img = Image.new("RGBA", (sc(CELL), sc(SLOT_H)), (0, 0, 0, 0))
    bx0, by0, bx1, by1 = BLANK_BOX
    size = (sc(bx1 - bx0), sc(by1 - by0))
    m = rmask_px(size, sc(4))
    full = Image.new("L", img.size, 0)
    full.paste(m, (sc(bx0), sc(by0)))
    cast(img, full, sc(0.5), sc(1.0), sc(1.0), 0.7)
    tex = np.asarray(painted(bx1 - bx0, by1 - by0, blend_col(PANEL, PANEL_HI, 0.75), seed=61, falloff=0.05), dtype=np.float64)
    dif, spec = shade(relief(as_arr(m), sc(1.6), depth=sc(1.4)), amb=0.38, gloss=0.30, shin=9.0)
    img.alpha_composite(rgba(tex * dif[:, :, None] + (255.0 * spec)[:, :, None], as_arr(m)), (sc(bx0), sc(by0)))
    screw(img, (bx0 + bx1) / 2, by0 + 10, 3.2)
    screw(img, (bx0 + bx1) / 2, by1 - 10, 3.2)
    return down(img)


def scale_ring(d, cx, cy, kind, pid=None):
    """The engraved scale around a knob (baked into the page). cx, cy in final px."""
    f = ddin(11, bold=False)
    if kind == "steps":
        n = len(CHOICES[pid])
        for i in range(n):
            a = math.radians(-SWEEP + 2 * SWEEP * i / (n - 1) - 90)
            d.line((sc(cx + 51 * math.cos(a)), sc(cy + 51 * math.sin(a)), sc(cx + 58 * math.cos(a)), sc(cy + 58 * math.sin(a))),
                   fill=CREAM + (255,), width=sc(1.6))
        for t, lab in zip((0.0, 1.0), STEP_ENDS[pid]):
            a = math.radians(-SWEEP + 2 * SWEEP * t - 90)
            text(d, (cx + 66 * math.cos(a), cy + 66 * math.sin(a) + 1), lab, f, MUTED)
        return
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


def header(d, dl, x, y, w, title):
    """An engraved block title (onto the lettering layer dl) with a milled groove either side."""
    f = ddin(15)
    tw = text_w(dl, title, f, 2.0)
    text(dl, (x + w / 2, y), title, f, CREAM, tracking=2.0)
    for a, b in ((x + 6, x + w / 2 - tw / 2 - 12), (x + w / 2 + tw / 2 + 12, x + w - 6)):
        if b > a:
            d.line((sc(a), sc(y) - 1, sc(b), sc(y) - 1), fill=RULE_LO + (255,), width=S)
            d.line((sc(a), sc(y) + S - 1, sc(b), sc(y) + S - 1), fill=RULE_HI + (150,), width=1)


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
    if page["view"] == "back":
        for i, (pid, cx, cy, cap, up, down_) in enumerate(BACK_SWITCHES):
            out.append({"w": "toggle", "pid": pid, "cap": cap, "box": (cx - BACK_TOUCH[0] // 2, cy - BACK_TOUCH[2]) + BACK_TOUCH[:2],
                        "group": 2, "pos": i, "center": (cx, cy)})
        pid, cx, cy, cap, _ = BACK_METER
        out.append({"w": "toggle3", "pid": pid, "cap": cap, "box": (cx - BACK_TOUCH[0] // 2, cy - BACK_TOUCH[2]) + BACK_TOUCH[:2],
                    "group": 2, "pos": len(BACK_SWITCHES), "center": (cx, cy)})
        return out
    if page["view"] is None:
        for b, (title, cells) in enumerate(DECK_BLOCKS):
            for i, cell in enumerate(cells):
                out.append(dict(cell, box=(BLOCK_X[b] + i * CELL, ROWS_1[0][1], CELL, SLOT_H), group=b, pos=i))
        ky = DECK_KEY_Y
        out.append({"w": "mode", "pid": P_MODE, "box": (MODE_KEYS_X[0] - KEY_PAD[0], ky - KEY_PAD[1], MODE_KEYS_X[-1] - MODE_KEYS_X[0] + MODE_KEY_IMG[0], KEY_IMG[1]),
                    "group": 2, "pos": 0, "keys": [(x, ky) for x in MODE_KEYS_X], "kw": MODE_KEY_W})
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
    if page["view"] == "back":
        return []
    plate, v = page_view(page)
    parts = []
    for center in (REEL_L, REEL_R):
        R1 = REEL_RAD * v.k
        cx, cy = v.x1(center[0]), v.y1(center[1])
        full = (math.floor(cx - R1), math.floor(cy - R1), math.ceil(cx + R1), math.ceil(cy + R1))
        box = visible(full, plate, reel_area(plate, page["view"] is None))
        if box:
            for c in layout(page):
                x, y, w, h = c["box"]
                if box[0] < x + w and x < box[2] and box[1] < y + h and y < box[3]:
                    sys.exit("make_skin: a reel overlaps a control's box on the %s page" % page["name"])
            rects = RECTS_1 if page["view"] is None else RECTS_N
            for piece, pbox in reel_pieces(box, cx, cy, R1, rects):
                rel = (pbox[0] - full[0], pbox[1] - full[1], pbox[2] - full[0], pbox[3] - full[1])
                parts.append(("reels", ("reel", v.k, rel, piece), pbox, P_REEL, center))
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
    if page["view"] == "back":
        return draw_back(with_deco)
    first = page["view"] is None
    plate, v = page_view(page)
    panel = PANEL_1 if first else PANEL_N
    pi = [p["name"] for p in PAGES].index(page["name"])
    img = Image.new("RGBA", (sc(W), sc(H)), GROUND + (255,))
    plate_onto(img, plate, brushed(plate[2] - plate[0], plate[3] - plate[1], PLATE, seed=100 + pi), bevel=2.5, gloss=0.45)
    plate_onto(img, panel, painted(panel[2] - panel[0], panel[3] - panel[1], PANEL, seed=200 + pi), bevel=2.2, gloss=0.16)
    for box in (plate, panel):
        for sx in (box[0] + 14, box[2] - 14):
            for sy in (box[1] + 14, box[3] - 14):
                screw(img, sx, sy, 4.6)
    # the controls' shadows on the panel (the controls themselves are separate pictures)
    cells = layout(page)
    occ = Image.new("L", img.size, 0)
    do = ImageDraw.Draw(occ)
    for c in cells:
        x, y = c["box"][:2]
        if c["w"] == "knob":
            cx, cy = knob_center(c)
            do.ellipse((sc(cx - KNOB_RADIUS), sc(cy - KNOB_RADIUS), sc(cx + KNOB_RADIUS), sc(cy + KNOB_RADIUS)), fill=255)
        elif c["w"] == "blank":
            do.rounded_rectangle((sc(x + BLANK_BOX[0]), sc(y + BLANK_BOX[1]), sc(x + BLANK_BOX[2]), sc(y + BLANK_BOX[3])), sc(4), fill=120)
        else:
            for kx, ky in c.get("keys", [c.get("key")]):
                do.rounded_rectangle((sc(kx), sc(ky), sc(kx + c.get("kw", KEY_W)), sc(ky + KEY_H)), sc(6), fill=200)
    if first:
        bx, by, bw, bh = BADGE
        do.rectangle((sc(bx), sc(by), sc(bx + bw), sc(by + bh)), fill=150)
    cast(img, occ, sc(3), sc(5.5), sc(4.5), 0.44)
    cast(img, occ, sc(0.8), sc(1.6), sc(1.8), 0.42)
    d = ImageDraw.Draw(img, "RGBA")
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))       # everything engraved and paint-filled
    dl = ImageDraw.Draw(layer, "RGBA")
    if first:
        for b, (title, _) in enumerate(DECK_BLOCKS):
            header(d, dl, BLOCK_X[b], ROWS_1[0][0], BLOCK_W, title)
        left = DECK_LEFT_KEYS
        header(d, dl, MODE_KEYS_X[0], DECK_KEY_TITLE, MODE_KEYS_X[-1] + MODE_KEY_W - MODE_KEYS_X[0], "MODE")
        header(d, dl, left[3], DECK_KEY_TITLE, left[5] + KEY_W - left[3], "STAGES")
        header(d, dl, BLOCK_X[1], DECK_KEY_TITLE, BLOCK_W, "STAGES")
        text(dl, (640, 596), "   ›   ".join(FLOW), ddin(11.5), MUTED, tracking=1.2)
    else:
        for b, (title, cells_) in enumerate(page["blocks"]):
            x, (hy, sy) = BLOCK_X[b % 2], ROWS_N[b // 2]
            header(d, dl, x, hy, BLOCK_W, title)
            if cells_ == "flow":
                flow_block(dl, x, sy)
    if with_deco:
        for c in cells:
            if c["w"] == "knob":
                cx, cy = knob_center(c)
                scale_ring(dl, cx, cy, c["kind"], c["pid"])
                text(dl, (cx, c["box"][1] + 121), c["cap"], ddin(15), CREAM, tracking=1.4)
    engrave(img, layer)
    # the machine last: on page 1 the reels stand in front of the panel's top edge and titles
    deck_scene(img, plate, v, {k for k, *_ in moving_parts(page)}, free=first, panel=panel)
    return img


# --------------------------------------------------------------------------------------------
# The BACK page
# --------------------------------------------------------------------------------------------
# The rear of the machine as a photograph would show it: a painted steel panel set back into the
# vinyl-covered cabinet (the cabinet's edge shades its top and left), cooling slots with the
# chassis dimly visible behind them, die-cast and molded connectors, the credits plate riveted on,
# and screen-printed legends. The parts are modeled at BQ times the final size as height maps in
# final pixels, lit by the same key light as the front pages, and laid onto the page.
CHROME = (198, 200, 203)
NICKEL = (184, 184, 180)
ZINC = (152, 154, 153)                 # die-cast flanges, plated screws
BRASS = (196, 168, 100)
MOLDED = (25, 25, 27)                  # black molded parts
REAR_PAINT = (45, 47, 49)              # the rear panel's satin enamel
VINYL = (19, 19, 20)                   # the cabinet's covering
INK = (232, 228, 214)                  # screen-printing ink, a little yellowed
INK_DIM = blend_col(REAR_PAINT, INK, 0.74)
PLATE_INK = (24, 25, 27)               # the credits plate's paint-filled engraving
BQ = 4
_bfonts = {}


def bfont(px, bold=True):
    """D-DIN for lettering molded or stamped into a part (a part's own scale)."""
    key = (bold, px)
    if key not in _bfonts:
        _bfonts[key] = ImageFont.truetype(os.path.join(FONT_DIR, "D-DIN-Bold.ttf" if bold else "D-DIN.ttf"), int(round(px * BQ)))
    return _bfonts[key]


def plugin_version():
    """The version on the credits plate: plugin.json's, read at build time."""
    with open(os.path.join(PROJECT, "plugin.json"), "r", encoding="utf-8") as fh:
        return str(json.load(fh)["version"])


def smooth(v, a, b):
    t = np.clip((v - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def grid(w, h):
    """A w x h part's pixel centers in final px, the origin in its middle."""
    yy, xx = np.mgrid[0:int(round(h * BQ)), 0:int(round(w * BQ))]
    return (xx + 0.5) / BQ - w / 2.0, (yy + 0.5) / BQ - h / 2.0


def aa(d):
    """Coverage from a signed distance in final px (positive inside)."""
    return np.clip(d * BQ + 0.5, 0.0, 1.0)


def rbox(x, y, hw, hh, r):
    """The signed distance (positive inside) to a rounded box."""
    qx, qy = np.abs(x) - (hw - r), np.abs(y) - (hh - r)
    return r - (np.hypot(np.maximum(qx, 0.0), np.maximum(qy, 0.0)) + np.minimum(np.maximum(qx, qy), 0.0))


def rounded(d, width, height):
    """A raised part's height from its signed distance: level inside, its edge rounded over."""
    return height * (1.0 - (1.0 - np.clip(d / width, 0.0, 1.0)) ** 2)


def mirror(z):
    """What a polished part (height map in final px) mirrors of the room: the key light as a soft
    box up and to the left, a pale wall above, a dark floor below, the room behind the camera, and
    the dark panel where its surface turns away."""
    gy, gx = np.gradient(z * BQ)
    nz = 1.0 / np.sqrt(1.0 + gx * gx + gy * gy)
    nx, ny = -gx * nz, -gy * nz
    rx, ry, rz = 2.0 * nz * nx, 2.0 * nz * ny, 2.0 * nz * nz - 1.0
    up = -ry
    sky = smooth(up, -0.10, 0.22)
    lum = 0.10 + 0.50 * sky * (0.6 + 0.4 * np.clip(up, 0, 1)) + 0.30 * (1.0 - sky) * np.clip(-up, 0, 1) ** 0.5
    lum = lum + 0.22 * np.clip(rz, 0, 1) ** 3
    side = 0.70 * smooth(-rx, 0.25, 0.55) * (1.0 - smooth(-rx, 0.80, 0.97)) + 0.28 * smooth(rx, 0.80, 0.93) * (1.0 - smooth(rx, 0.95, 1.0))
    lum = lum + side * (0.45 + 0.55 * smooth(up, -0.6, 0.1))               # a window to the left, a rim of light on the right
    lum = lum * (1.0 - 0.42 * smooth(rx, 0.12, 0.40) * (1.0 - smooth(rx, 0.62, 0.80)))   # and the dark of the room between them
    lum = lum + 1.25 * np.exp((rx * LIGHT[0] + ry * LIGHT[1] + rz * LIGHT[2] - 1.0) / 0.035)
    return 0.07 + (lum - 0.07) * smooth(rz, -0.98, -0.40)


def metal(z, tint, polish=0.5, gloss=0.6, shin=18.0, amb=0.34):
    """A metal part's color from its height map (final px): polish 0 is matte, 1 a mirror."""
    dif, spec = shade(z * BQ, amb=amb, gloss=gloss, shin=shin, fill=0.35)
    lum = (1.0 - polish) * dif + polish * 2.0 * mirror(z)
    return np.array(tint, float)[None, None, :] * lum[:, :, None] + (255.0 * spec)[:, :, None]


def molded(z, tint=MOLDED, gloss=0.35, shin=14.0):
    """Black molded plastic: mostly its own dark color, a soft highlight toward the light."""
    dif, spec = shade(z * BQ, amb=0.45, gloss=gloss, shin=shin, fill=0.5)
    return np.array(tint, float)[None, None, :] * dif[:, :, None] + (255.0 * spec)[:, :, None]


def lay(img, part, cx, cy):
    """Lays a part modeled at BQ onto the page, its middle at cx, cy (final px)."""
    p = part.resize((part.width * S // BQ, part.height * S // BQ), Image.LANCZOS)
    img.alpha_composite(p, (int(round(sc(cx) - p.width / 2)), int(round(sc(cy) - p.height / 2))))


def drop(img, cover, cx, cy, dx=1.5, dy=2.5, blur=2.5, opacity=0.6):
    """The shadow a part (its coverage at BQ, its middle at cx, cy) throws dx, dy (final px)."""
    m = Image.fromarray((np.clip(cover, 0, 1) * 255).astype(np.uint8), "L")
    m = m.resize((m.width * S // BQ, m.height * S // BQ), Image.LANCZOS)
    pad = sc(blur * 3 + max(abs(dx), abs(dy)) + 2)
    big = Image.new("L", (m.width + 2 * pad, m.height + 2 * pad), 0)
    big.paste(m, (pad + sc(dx), pad + sc(dy)))
    big = big.filter(ImageFilter.GaussianBlur(sc(blur))).point(lambda v: int(v * opacity))
    black = Image.new("RGBA", big.size, (0, 0, 0, 255))
    black.putalpha(big)
    img.alpha_composite(black, (int(round(sc(cx) - big.width / 2)), int(round(sc(cy) - big.height / 2))))


def over(base, rgb, cover):
    """Lays rgb over base (float arrays) where cover says."""
    return base * (1.0 - cover[:, :, None]) + rgb * cover[:, :, None]


_heads = {}


def head_img(r, a, tint, cross=True):
    """A pan-head Phillips screw of radius r (final px), its cross turned to a; without the cross,
    a dome-head rivet. Returns the picture and its coverage, at BQ."""
    key = (round(r, 2), round(a, 3), tint, cross)
    if key not in _heads:
        n = 2 * int(math.ceil(r)) + 4
        x, y = grid(n, n)
        rr = np.hypot(x, y)
        rs = 1.5 * r
        z = np.sqrt(np.clip(rs * rs - rr * rr, 0, None)) - math.sqrt(rs * rs - r * r)
        rec = np.zeros_like(z)
        if cross:
            u, v = x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a)
            hw, ln = 0.16 * r, 0.68 * r
            d = np.maximum(np.minimum(hw - np.abs(v), ln - np.abs(u)), np.minimum(hw - np.abs(u), ln - np.abs(v)))
            rec = np.clip(d / (0.14 * r) + 0.5, 0, 1)
            z = z - rec * 0.55 * r * (1.0 - 0.5 * np.clip(rr / ln, 0, 1))
        rgb = metal(z, tint, polish=0.30, gloss=0.8, shin=16.0) * (1.0 - 0.62 * rec)[:, :, None]
        cover = aa(r - rr)
        _heads[key] = (rgba(rgb, cover), cover)
    return _heads[key]


def bolt(img, x, y, r=5.0, tint=ZINC, cross=True):
    """A screw (or rivet) on the page at x, y (final px), each turned differently."""
    a = (x * 0.0131 + y * 0.0077) % (math.pi / 2)
    part, cover = head_img(r, a, tint, cross)
    drop(img, cover, x, y, 0.9, 1.5, 1.2, 0.7)
    lay(img, part, x, y)


def chassis_inside(ws, hs):
    """What shows through the cooling slots, out of focus and in the dark: the mains transformer,
    the filter capacitors, a circuit board, the wiring loom and the capstan motor."""
    rng = np.random.default_rng(431)
    im = Image.new("RGB", (ws, hs), (7, 7, 8))
    d = ImageDraw.Draw(im)
    u = hs / 100.0
    d.rectangle((0.09 * ws, 8 * u, 0.235 * ws, hs), fill=(58, 52, 47))                      # laminated core
    for k in range(int(0.09 * ws), int(0.235 * ws), 5):
        d.line((k, 8 * u, k, hs), fill=(40, 36, 33), width=1)
    d.rounded_rectangle((0.115 * ws, 34 * u, 0.21 * ws, hs + 20), 14 * u, fill=(120, 70, 34))   # its winding
    for cxn in (0.30, 0.34, 0.38):                                                           # capacitor cans
        d.rounded_rectangle((cxn * ws - 26 * u, 26 * u, cxn * ws + 26 * u, hs + 20), 8 * u, fill=(34, 52, 92))
        d.rectangle((cxn * ws - 14 * u, 30 * u, cxn * ws - 6 * u, hs), fill=(86, 110, 160))
    d.rectangle((0.44 * ws, 62 * u, 0.80 * ws, hs), fill=(24, 58, 40))                       # circuit board
    for _ in range(46):
        px = rng.uniform(0.45, 0.79) * ws
        wd, ht = rng.uniform(8, 26) * u, rng.uniform(10, 40) * u
        col = [(134, 104, 62), (158, 72, 24), (14, 14, 15), (150, 150, 146), (120, 30, 24)][int(rng.integers(0, 5))]
        d.rectangle((px, 62 * u - ht, px + wd, 64 * u), fill=col)
    for col, y0 in (((132, 26, 22), 30), ((150, 126, 36), 44), ((170, 170, 160), 22), ((30, 62, 128), 52)):   # the loom
        pts = [(ws * (0.20 + 0.72 * k / 60.0), u * (y0 + 9.0 * math.sin(k * 0.55 + y0) + 4.0 * math.sin(k * 0.21))) for k in range(61)]
        d.line(pts, fill=col, width=max(2, int(4 * u)))
    mx = 0.885 * ws                                                                          # the motor
    d.ellipse((mx - 76 * u, 12 * u, mx + 76 * u, 164 * u), fill=(104, 106, 108))
    d.ellipse((mx - 52 * u, 36 * u, mx + 52 * u, 140 * u), fill=(54, 55, 57))
    d.ellipse((mx - 20 * u, 68 * u, mx + 20 * u, 108 * u), fill=(140, 142, 144))
    a = np.asarray(im.filter(ImageFilter.GaussianBlur(sc(2.2))), dtype=np.float64)
    return (0.5 * a + 0.5 * a.mean(axis=2, keepdims=True)) * 0.52


def vent_slots(img, x0, x1, y0, y1, pitch=17, w=7):
    """Cooling slots punched through the panel. Each shows the steel's thickness as a lit wall on
    its lower right, a pressed edge, dust on its bottom ledge and the dark chassis behind."""
    pad = 12
    box = (sc(x0 - pad), sc(y0 - pad), sc(x1 + pad), sc(y1 + pad))
    reg = np.asarray(img.crop(box).convert("RGB"), dtype=np.float64)
    hs, ws = reg.shape[:2]
    rng = np.random.default_rng(433)
    yy, xx = np.mgrid[0:hs, 0:ws]
    x, y = (xx + 0.5) / S + x0 - pad, (yy + 0.5) / S + y0 - pad
    n = int((x1 - x0 - w) // pitch) + 1
    xs = x0 + (x1 - x0 - ((n - 1) * pitch + w)) / 2.0 + w / 2.0          # the row is centered

    def hole(x, y):
        dx = x - (xs + np.clip(np.round((x - xs) / pitch), 0, n - 1) * pitch)
        dy = np.maximum(np.abs(y - (y0 + y1) / 2.0) - ((y1 - y0) / 2.0 - w / 2.0), 0.0)
        return w / 2.0 - np.hypot(dx, dy)

    d = hole(x, y)
    m = np.clip(d * S + 0.5, 0, 1)
    # dust the air has left around the slots, and the pressed edge
    halo = np.clip(1.0 - np.abs(np.clip(-d, 0, None) - 1.5) / 5.0, 0, 1) * (0.5 + 0.5 * np.clip(mottle(rng, hs, ws, 9) * 0.8 + 0.5, 0, 1))
    reg = reg + (np.array((122, 116, 106), float)[None, None, :] - reg) * (0.10 * halo * smooth(y, y0 - 4, y1 + 6))[:, :, None]
    dif, spec = shade(relief(1.0 - m, sc(1.3), depth=sc(1.0), convex=True), amb=0.42, gloss=0.30, shin=10.0)
    reg = reg * dif[:, :, None] + (255.0 * spec)[:, :, None]
    # the steel's thickness: the hole's far side sits up and to the left of its near side
    t = 1.8
    floor = np.clip(hole(x + t, y + t) * S + 0.5, 0, 1) * m
    lit = gblur(np.clip(hole(x - 2.5, y - 4.0) * S + 0.5, 0, 1), sc(1.3))    # where the light gets in
    inside = chassis_inside(ws, hs) * (0.22 + 0.78 * lit)[:, :, None]
    ledge = smooth(y, y1 - w * 0.75, y1 - 0.5)                                # the bottom of the slot faces up
    grain = gblur(rng.normal(0, 1, (hs, ws)), 0.8) * 3.0
    wall = np.array(REAR_PAINT, float)[None, None, :] * (1.65 + 0.20 * grain + 0.45 * ledge)[:, :, None]
    wall = wall + (np.array((150, 144, 132), float)[None, None, :] - wall) * (0.30 * ledge * np.clip(0.6 + grain, 0, 1))[:, :, None]
    cavity = over(wall, inside, floor / np.maximum(m, 1e-6))
    out = over(reg, cavity, m)
    img.paste(Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB"), box[:2])


def rear_paint(w, h):
    """The rear panel's enamel, w x h final px, as a float array: fine orange peel, slow unevenness
    of the coat, the soft sheen of the room on it, fine scratches and scuffs, and dust that has
    settled along the bottom of the recess and in its corners."""
    rng = np.random.default_rng(402)
    ws, hs = sc(w), sc(h)
    tex = np.asarray(painted(w, h, REAR_PAINT, seed=401, grain=0.7, falloff=0.17), dtype=np.float64)
    x = np.linspace(0, 1, ws)[None, :]
    y = np.linspace(0, 1, hs)[:, None]
    tex = tex + (mottle(rng, hs, ws, 300) * 2.4 + mottle(rng, hs, ws, 50) * 1.0)[:, :, None]
    sheen = np.exp(-(((x - 0.36) / 0.30) ** 2 + ((y - 0.30) / 0.55) ** 2))
    tex = tex + sheen[:, :, None] * np.array((7.0, 7.5, 8.5))[None, None, :]
    # scratches: a hard thing dragged across the paint leaves a pale hairline; rubber leaves a dark smear
    marks = Image.new("L", (ws, hs), 0)
    dm = ImageDraw.Draw(marks)
    for _ in range(22):
        px, py = rng.uniform(0.03, 0.97) * ws, rng.uniform(0.16, 0.97) * hs
        a, ln, bend = rng.uniform(0, math.pi), rng.uniform(16, 150), rng.uniform(-0.5, 0.5)
        pts = [(px + ln * k / 12.0 * math.cos(a + bend * k / 12.0), py + ln * k / 12.0 * math.sin(a + bend * k / 12.0)) for k in range(13)]
        dm.line(pts, fill=int(rng.uniform(50, 170)), width=1)
    tex = tex + (as_arr(marks.filter(ImageFilter.GaussianBlur(0.7))) * 26.0)[:, :, None]
    smear = Image.new("L", (ws, hs), 0)
    dsm = ImageDraw.Draw(smear)
    for _ in range(5):
        px, py = rng.uniform(0.1, 0.9) * ws, rng.uniform(0.2, 0.95) * hs
        a, ln = rng.uniform(-0.4, 0.4), rng.uniform(60, 180)
        dsm.line((px, py, px + ln * math.cos(a), py + ln * math.sin(a)), fill=int(rng.uniform(90, 200)), width=int(rng.uniform(5, 12)))
    tex = tex * (1.0 - 0.10 * as_arr(smear.filter(ImageFilter.GaussianBlur(sc(3.0)))))[:, :, None]
    # dust
    xp, yp = x * w, y * h
    edge = np.minimum(np.minimum(xp, w - xp), yp + 30.0)
    settle = 1.2 * np.exp(-(h - yp) / 7.0) + 0.55 * np.exp(-(h - yp) / 30.0) * np.exp(-edge / 40.0) + 0.30 * np.exp(-edge / 5.0)
    haze = np.clip(settle * (0.65 + 0.35 * np.clip(mottle(rng, hs, ws, 9) + 0.4, 0, 1.6)), 0, 1)
    tex = tex + (np.array((126, 120, 110), float)[None, None, :] - tex) * (0.30 * haze)[:, :, None]
    n = 5200
    sx, sy = rng.integers(1, ws - 2, n), rng.integers(1, hs - 2, n)
    keep = rng.random(n) < 0.10 + 0.9 * haze[sy, sx]
    amt = rng.uniform(8, 42, n) * keep
    np.add.at(tex, (sy, sx), amt[:, None] * np.array((1.0, 0.97, 0.9))[None, :])
    np.add.at(tex, (sy, sx + 1), 0.5 * amt[:, None] * np.array((1.0, 0.97, 0.9))[None, :])
    return tex


def cabinet(img):
    """The cabinet, covered in black vinyl, and the rear panel set back into it: the cabinet's edge
    shades the panel along its top and left, and the opening's far wall catches the light."""
    x0, y0, x1, y1 = BACK_PANEL
    ws, hs = img.size
    rng = np.random.default_rng(411)
    m = Image.new("L", (ws, hs), 0)
    ImageDraw.Draw(m).rounded_rectangle((sc(x0), sc(y0), sc(x1) - 1, sc(y1) - 1), sc(5), fill=255)
    M = as_arr(m)
    pebble = gblur(rng.normal(0, 1, (hs, ws)), 1.5) * 1.5
    dif, spec = shade(pebble + relief(1.0 - M, sc(3.2), depth=sc(3.0), convex=True), amb=0.40, gloss=0.22, shin=9.0, fill=0.3)
    out = np.array(VINYL, float)[None, None, :] * dif[:, :, None] + (255.0 * spec)[:, :, None]
    panel = np.zeros((hs, ws, 3))
    panel[sc(y0):sc(y1), sc(x0):sc(x1)] = rear_paint(x1 - x0, y1 - y0)
    # the opening's wall on the lower right, lit; then the cabinet's shadow on the panel
    def moved(dx, dy):
        sh = Image.new("L", (ws, hs), 0)
        sh.paste(m, (sc(dx), sc(dy)))
        return as_arr(sh)
    far = M * (1.0 - moved(-2.2, -2.2))
    yl = (np.arange(hs)[:, None] + 0.5) / S
    ledge = smooth(yl, y1 - 4.0, y1 - 1.5) * np.clip(0.55 + mottle(rng, hs, ws, 14) * 0.5, 0, 1)          # dust lies on the bottom wall
    wall = np.array(VINYL, float)[None, None, :] * (3.0 + 0.5 * gblur(rng.normal(0, 1, (hs, ws)), 1.0))[:, :, None]
    wall = wall + (np.array((138, 132, 120), float)[None, None, :] - wall) * (0.55 * ledge)[:, :, None]
    shadow = M * (1.0 - gblur(moved(5.0, 7.0), sc(4.5)))
    close = M * (1.0 - gblur(M, sc(3.0))) * 2.0
    panel = panel * (1.0 - 0.70 * np.clip(shadow, 0, 1) - 0.16 * np.clip(close, 0, 1))[:, :, None]
    out = over(out, over(panel, wall, far / np.maximum(M, 1e-6)), M)
    img.paste(Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB"), (0, 0))


def xlr(img, cx, cy, male):
    """A three-pin audio connector in its die-cast flange, two screws on the diagonal. Female (the
    inputs): the rubber insert with its three numbered contacts and keyway, the gap the plug's shell
    enters, the latch's push tab. Male (the outputs): the shell, and three pins standing on its
    floor in the shell's shadow."""
    w, h = 76, 92
    x, y = grid(w, h)
    r, th = np.hypot(x, y), np.arctan2(y, x)
    rng = np.random.default_rng(int(cx))
    dfl = rbox(x, y, 31.0, 37.0, 6.0)
    fl = aa(dfl)
    drop(img, fl, cx, cy, 2.2, 3.4, 3.0, 0.55)
    drop(img, fl, cx, cy, 0.6, 1.0, 0.9, 0.55)
    R0 = 24.6
    z = rounded(dfl, 1.5, 2.2) + 1.4 * np.clip(1.0 - ((r - R0 - 1.8) / 2.8) ** 2, 0, 1)
    rgb = metal(z, ZINC, polish=0.16, gloss=0.40, shin=9.0) * (1.0 + 0.035 * gblur(rng.normal(0, 1, z.shape), 1.2) * 3.0)[:, :, None]
    facing = -(np.cos(th) * LIGHT_XY[0] + np.sin(th) * LIGHT_XY[1])       # +1 on the wall that faces the light
    op = aa(R0 - r)
    if male:
        Rf = 20.0
        t = np.clip((r - Rf) / (R0 - Rf), 0, 1)
        wl = 0.13 + 0.80 * np.clip(facing, 0, 1) ** 1.4 * (0.45 + 0.55 * t) + 0.10 * np.clip(-facing, 0, 1) * t
        wl = wl + 0.5 * np.exp(-((th - 0.93) / 0.16) ** 2) * t                # the streak a turned bore shows
        cav = np.array(NICKEL, float)[None, None, :] * wl[:, :, None]
        latch = aa(rbox(x, y + (R0 + Rf) / 2.0, 3.2, 1.6, 0.4))               # the latch's window in the shell
        cav = cav * (1.0 - 0.85 * latch)[:, :, None]
        inlight = smooth(Rf - np.hypot(x - 4.5, y - 6.5), -2.5, 2.5)
        floor = np.array((34, 35, 37), float)[None, None, :] * (0.28 + 0.72 * inlight)[:, :, None]
        pins = [(-7.4, -4.4), (7.4, -4.4), (0.0, 7.8)]
        for px, py in pins:                                                   # each pin's shadow on the floor
            seg = np.clip(((x - px * 0.84) * 0.6 + (y - py * 0.84) * 0.8) / 7.0, 0, 1)
            dsh = 2.3 - np.hypot(x - px * 0.84 - 0.6 * 7.0 * seg, y - py * 0.84 - 0.8 * 7.0 * seg)
            floor = floor * (1.0 - 0.75 * smooth(dsh, -1.2, 0.8))[:, :, None]
        cav = over(cav, floor, aa(Rf - r))
        for px, py in pins:                                                   # the pin: seen along its length, its tip toward us
            for k in np.linspace(0.84, 0.97, 9):
                dp = 2.25 * (0.9 + 0.1 * k / 0.97) - np.hypot(x - px * k, y - py * k)
                side = 0.30 + 0.5 * (k - 0.84) / 0.13
                cav = over(cav, np.array(NICKEL, float)[None, None, :] * side * np.ones_like(z)[:, :, None], aa(dp))
            dp = 2.5 - np.hypot(x - px * 0.97, y - py * 0.97)
            ztip = np.sqrt(np.clip(3.4 ** 2 - (x - px * 0.97) ** 2 - (y - py * 0.97) ** 2, 0, None))
            cav = over(cav, metal(ztip, NICKEL, polish=0.55, gloss=0.9, shin=20.0), aa(dp))
    else:
        Ri = 20.0
        t = np.clip((r - Ri) / (R0 - Ri), 0, 1)
        cav = np.array(NICKEL, float)[None, None, :] * (0.03 + 0.42 * np.clip(facing, 0, 1) ** 2 * t ** 1.5)[:, :, None]
        holes = [(-7.6, -4.6), (7.6, -4.6), (0.0, 8.0)]
        zi = rounded(Ri - r, 1.3, 1.3)
        hol = np.zeros_like(z)
        for px, py in holes:
            dh = 3.0 - np.hypot(x - px, y - py)
            zi = zi - 2.2 * smooth(dh, -0.9, 0.4)
            hol = np.maximum(hol, aa(dh - 0.5))
        key = aa(rbox(x, y + Ri - 1.5, 2.7, 3.4, 0.5))
        zi = zi - 2.0 * key
        ins = molded(zi, (38, 39, 41), gloss=0.16, shin=7.0)
        ins = ins * (1.0 + 0.05 * gblur(rng.normal(0, 1, z.shape), 1.0) * 3.0)[:, :, None]
        for px, py in holes:                                                  # the contact down in its hole
            glint = np.clip(2.1 - np.hypot(x - px - 0.9, y - py - 1.0), 0, 1) * hol
            ins = over(ins, np.array((10, 10, 10), float)[None, None, :] + glint[:, :, None] * np.array(BRASS, float)[None, None, :] * 0.42, hol)
        ins = ins * (1.0 - 0.85 * key)[:, :, None]
        cav = over(cav, ins, aa(Ri - r))
    rgb = over(rgb, cav, op)
    if not male:                                                              # the push tab, in its slot
        dt = rbox(x, y + 31.0, 6.6, 3.3, 1.2)
        rgb = rgb * (1.0 - 0.8 * aa(dt + 0.9))[:, :, None]
        rgb = over(rgb, metal(rounded(dt, 1.6, 1.8), NICKEL, polish=0.45, gloss=0.8, shin=14.0), aa(dt))
    part = rgba(rgb, fl)
    if not male:
        dn = ImageDraw.Draw(part)
        for (px, py), num in zip(holes, "213"):
            off = (-5.3, -4.6) if num == "2" else (5.3, -4.6) if num == "1" else (5.6, 2.0)
            dn.text(((px + off[0] + w / 2) * BQ, (py + off[1] + h / 2) * BQ), num, font=bfont(5.2), fill=(104, 106, 108, 255), anchor="mm")
    for k, (sx, sy) in enumerate(((-22.5, -28.5), (22.5, 28.5))):
        hd, _ = head_img(3.7, 0.5 + 0.9 * k + cx * 0.01, NICKEL)
        ring = Image.new("RGBA", hd.size, (0, 0, 0, 0))
        ImageDraw.Draw(ring).ellipse((1, 1, hd.width - 2, hd.height - 2), fill=(0, 0, 0, 120))
        pos = (int((sx + w / 2) * BQ - hd.width / 2), int((sy + h / 2) * BQ - hd.height / 2))
        part.alpha_composite(ring.filter(ImageFilter.GaussianBlur(BQ * 0.5)), (pos[0] + BQ // 2, pos[1] + BQ // 2))
        part.alpha_composite(hd, pos)
    lay(img, part, cx, cy)


def din_socket(img, cx, cy, k=1.25):
    """The eight-pin REMOTE socket: a plated flange with two ears, riveted on; the shield ring with
    its key at the bottom; the black insert with its contacts on a horseshoe."""
    w, h = int(76 * k), int(44 * k)
    x, y = grid(w, h)
    x, y = x / k, y / k
    r, th = np.hypot(x, y), np.arctan2(y, x)
    dfl = np.maximum(rbox(x, y, 31.0, 9.5, 9.5), 15.5 - r)
    fl = aa(dfl * k)
    drop(img, fl, cx, cy, 1.8, 2.8, 2.4, 0.55)
    drop(img, fl, cx, cy, 0.5, 0.9, 0.8, 0.5)
    R0, Rf = 12.2, 10.4
    z = rounded(dfl, 1.2, 1.4) + 1.6 * np.clip(1.0 - ((r - R0 - 1.5) / 2.2) ** 2, 0, 1)
    for sx in (-23.5, 23.5):
        z = z + 1.1 * rounded(3.0 - np.hypot(x - sx, y), 2.6, 1.0)             # the rivets' heads
    rgb = metal(z * k, NICKEL, polish=0.30, gloss=0.6, shin=12.0)
    facing = -(np.cos(th) * LIGHT_XY[0] + np.sin(th) * LIGHT_XY[1])
    t = np.clip((r - Rf) / (R0 - Rf), 0, 1)
    cav = np.array(NICKEL, float)[None, None, :] * (0.10 + 0.75 * np.clip(facing, 0, 1) ** 1.4 * (0.4 + 0.6 * t))[:, :, None]
    inlight = smooth(Rf - np.hypot(x - 2.6, y - 3.6), -1.8, 1.8)
    floor = np.array((30, 31, 33), float)[None, None, :] * (0.30 + 0.70 * inlight)[:, :, None]
    for i in range(8):
        a = math.radians(-135 + 45 * i)
        px, py = (0.0, 0.0) if i == 7 else (6.3 * math.sin(a), -6.3 * math.cos(a))
        hd = np.hypot(x - px, y - py)
        floor = over(floor, np.array((6, 6, 7), float)[None, None, :] * np.ones_like(z)[:, :, None], aa((1.25 - hd) * k))
        floor = floor + (np.clip(1.0 - np.abs(hd - 1.5) / 0.5, 0, 1) * np.clip(-(x - px) * LIGHT_XY[0] - (y - py) * LIGHT_XY[1], 0, 1) * 34.0)[:, :, None]
    cav = over(cav, floor, aa((Rf - r) * k))
    key = aa(rbox(x, y - 9.6, 1.9, 2.0, 0.5) * k)
    cav = over(cav, np.array(NICKEL, float)[None, None, :] * 0.62 * np.ones_like(z)[:, :, None], key)
    rgb = over(rgb, cav, aa((R0 - r) * k))
    lay(img, rgba(rgb, fl), cx, cy)


def mains_inlet(img, cx, cy):
    """The mains inlet: a black molded flange held by two screws, and the molded recess with its
    three blades standing in it, the ground blade on top."""
    w, h = 112, 60
    x, y = grid(w, h)
    dfl = rbox(x, y, 51.0, 23.0, 5.0)
    fl = aa(dfl)
    drop(img, fl, cx, cy, 2.2, 3.4, 3.0, 0.6)
    drop(img, fl, cx, cy, 0.6, 1.0, 0.9, 0.55)

    def opening(x, y):
        return np.minimum(np.minimum(27.0 - np.abs(x), 17.5 - np.abs(y)), (36.0 - (np.abs(x) - y)) / math.sqrt(2.0))

    dop = opening(x, y)
    z = rounded(dfl, 2.0, 2.4) + rounded(rbox(x, y, 32.0, 22.0, 3.0), 1.5, 1.2) - 1.2 * smooth(dop, -1.6, 0.2)
    for sx in (-41.5, 41.5):
        z = z - 1.6 * smooth(5.6 - np.hypot(x - sx, y), -1.0, 1.0)             # the screws sit in counterbores
    rng = np.random.default_rng(71)
    rgb = molded(z, MOLDED, gloss=0.30, shin=10.0) * (1.0 + 0.05 * gblur(rng.normal(0, 1, z.shape), 1.0) * 3.0)[:, :, None]
    k = 0.80
    dfloor = opening(x / k, y / k) * k
    gy, gx = np.gradient(dop)
    gn = np.maximum(np.hypot(gx, gy), 1e-9)
    facing = gx / gn * LIGHT_XY[0] + gy / gn * LIGHT_XY[1]                     # the wall's inward normal toward the light
    depth = smooth(dop, 0.0, 5.0)
    wall = np.array(MOLDED, float)[None, None, :] * (0.35 + 2.4 * np.clip(facing, 0, 1) * (1.0 - 0.55 * depth) + 0.15 * (1.0 - depth))[:, :, None]
    inlight = smooth(opening((x - 5.0) / k, (y - 7.0) / k) * k, -2.5, 2.5)
    floor = np.array((20, 20, 21), float)[None, None, :] * (0.30 + 0.75 * inlight)[:, :, None]
    blades = [(0.0, -5.0), (-15.0, 4.5), (15.0, 4.5)]
    for px, py in blades:
        dsh = rbox(x - px * k - 3.6, y - py * k - 5.0, 2.6 + 3.0, 4.2 + 4.2, 1.0)
        floor = floor * (1.0 - 0.7 * smooth(dsh, -1.5, 1.0))[:, :, None]
    cav = over(wall, floor, aa(dfloor))
    for px, py in blades:
        for kk in np.linspace(k, 0.95, 10):
            f = (kk - k) / (0.95 - k)
            cav = over(cav, np.array(NICKEL, float)[None, None, :] * (0.22 + 0.38 * f) * np.ones_like(z)[:, :, None],
                       aa(rbox(x - px * kk, y - py * kk, 2.3 * kk / 0.95, 4.5 * kk / 0.95, 0.6)))
        dt = rbox(x - px * 0.95, y - py * 0.95, 2.3, 4.5, 0.7)
        cav = over(cav, metal(rounded(dt, 1.4, 1.0), NICKEL, polish=0.45, gloss=0.8, shin=12.0), aa(dt))
    rgb = over(rgb, cav, aa(dop))
    part = rgba(rgb, fl)
    for i, sx in enumerate((-41.5, 41.5)):
        hd, _ = head_img(4.2, 0.4 + 0.7 * i, NICKEL)
        part.alpha_composite(hd, (int((sx + w / 2) * BQ - hd.width / 2), int(h / 2 * BQ - hd.height / 2)))
    lay(img, part, cx, cy)


def fuse_holder(img, cx, cy, k=1.25):
    """A panel fuse holder: a black molded flange, and the fluted cap with its screwdriver slot."""
    w = int(48 * k)
    x, y = grid(w, w)
    x, y = x / k, y / k
    r, th = np.hypot(x, y), np.arctan2(y, x)
    fl = aa((17.0 - r) * k)
    drop(img, fl, cx, cy, 2.6, 4.0, 3.0, 0.6)
    drop(img, fl, cx, cy, 0.6, 1.0, 0.9, 0.55)
    z = rounded(17.0 - r, 1.6, 2.2)
    Rc = 11.6 + 0.45 * np.cos(th * 18)                                        # the cap's fluted grip
    cap = rounded(Rc - r, 2.6, 5.0) + 1.6 * np.clip(1.0 - (r / 11.6) ** 2, 0, 1)
    u, v = x * math.cos(0.5) + y * math.sin(0.5), -x * math.sin(0.5) + y * math.cos(0.5)
    slot = smooth(np.minimum(1.25 - np.abs(v), 7.4 - np.abs(u)), -0.5, 0.5)
    z = z + cap - 2.4 * slot
    rgb = molded(z * k, (34, 34, 36), gloss=0.9, shin=26.0) * (1.0 - 0.6 * slot)[:, :, None]
    rgb = rgb + (mirror(z * k) * 58.0 - 14.0)[:, :, None]                     # polished phenolic mirrors the room a little
    rgb = rgb * (1.0 - 0.5 * smooth(Rc + 2.6 - np.hypot(x - 1.2, y - 1.8), 0.0, 2.6) * (1.0 - aa((Rc - r) * k)))[:, :, None]   # the cap's shadow on its flange
    lay(img, rgba(rgb, fl), cx, cy)


def ground_post(img, cx, cy, k=1.3):
    """The ground binding post: a knurled, plated thumb nut on its threaded stud, over a washer."""
    w = int(44 * k)
    x, y = grid(w, w)
    x, y = x / k, y / k
    r, th = np.hypot(x, y), np.arctan2(y, x)
    rng = np.random.default_rng(13)
    wa = aa((14.0 - r) * k)
    drop(img, wa, cx, cy, 1.0, 1.6, 1.4, 0.6)
    Rn = 10.6 + 0.30 * np.sign(np.cos(th * 30)) * smooth(np.abs(np.cos(th * 30)), 0.0, 0.5)   # the knurl
    nut = aa((Rn - r) * k)
    z = rounded(14.0 - r, 0.8, 0.9)
    zn = rounded(Rn - r, 2.4, 6.0) + 0.5 * np.clip(1.0 - np.abs(r - 7.4) / 1.0, 0, 1)
    stud = aa((4.3 - r) * k)
    zs = 1.6 * rounded(4.3 - r, 1.0, 1.0) + 0.25 * np.cos(r * 5.2)
    u, v = x * math.cos(2.2) + y * math.sin(2.2), -x * math.sin(2.2) + y * math.cos(2.2)
    sl = smooth(0.8 - np.abs(v), -0.4, 0.4) * stud
    rings = rng.normal(0, 1, 200)[np.clip((r * 6).astype(int), 0, 199)] * 0.035
    rgb = metal(z * k, ZINC, polish=0.2, gloss=0.4, shin=10.0)
    rgb = rgb * (1.0 - 0.5 * smooth(Rn + 3.0 - np.hypot(x - 1.6, y - 2.4), 0.0, 3.0) * (1.0 - nut))[:, :, None]   # the nut's shadow on the washer
    rgb = over(rgb, metal(zn * k, NICKEL, polish=0.55, gloss=0.8, shin=16.0) * (1.0 + rings * (r < Rn - 2.4))[:, :, None], nut)
    rgb = over(rgb, metal((zs - 1.2 * sl) * k, BRASS, polish=0.35, gloss=0.7, shin=14.0) * (1.0 - 0.6 * sl)[:, :, None], stud)
    rgb = rgb * (1.0 - 0.55 * np.clip(1.0 - np.abs(r - 4.5) / 0.6, 0, 1))[:, :, None]
    drop(img, nut, cx, cy, 3.0, 4.4, 2.6, 0.5)
    lay(img, rgba(rgb, np.maximum(wa, nut)), cx, cy)


def toggle_image(pos):
    """A chrome bat-handle toggle switch, seen from behind the machine: the keyed lock washer (its
    tab at nine o'clock, in the panel's key hole), the hex nut, the threaded bushing with its
    keyway, and the bat coming out of the bushing toward the viewer, thrown up (pos 1), down (-1)
    or, on the three-position switch, standing straight out at its center (0).
    The bat is a solid of revolution on an axis tilted from the line of sight, so it widens toward
    its near end and its shadow falls farther from it the higher it stands."""
    k = TOG_SCALE
    w, h = TOG_IMG
    x, y = grid(w, h)
    x, y = x / k, y / k
    r = np.hypot(x, y)
    sgn = -float(pos)
    # the washer, nut and bushing
    dw = np.maximum(27.0 - r, rbox(x + 28.5, y, 4.0, 2.6, 0.8))
    washer = aa(dw * k)
    rot = 0.14
    dhex = 22.0 - np.max(np.stack([np.abs(x * math.cos(rot + i * math.pi / 3) + y * math.sin(rot + i * math.pi / 3)) for i in range(3)]), axis=0)
    nut = aa(dhex * k)
    znut = np.clip(np.minimum(6.0, (26.3 - r) * 1.3), 0, None) * smooth(dhex, -0.3, 0.9)
    dbush = np.minimum(12.6 - r, -rbox(x + 12.6, y, 2.0, 1.5, 0.4))             # its keyway is a notch at nine o'clock
    bush = aa(dbush * k)
    zb = rounded(dbush, 1.6, 5.5)
    hole = aa((8.4 - r) * k)
    z = (rounded(dw, 0.9, 1.3) + znut + zb - 4.0 * smooth(8.8 - r, 0.0, 1.2)) * k
    rgb = metal(z, ZINC, polish=0.12, gloss=0.35, shin=9.0)
    rgb = over(rgb, metal(z, NICKEL, polish=0.55, gloss=0.85, shin=16.0), nut)
    rgb = over(rgb, metal(z, CHROME, polish=0.65, gloss=0.9, shin=18.0), bush)
    rgb = rgb * (1.0 - 0.5 * smooth(2.0 - dhex, 0.0, 2.0) * (1.0 - nut) * washer * smooth(x * 0.6 + y * 0.8, -6.0, 10.0))[:, :, None]   # the nut's shadow on the washer
    rgb = over(rgb, np.array((9, 9, 10), float)[None, None, :] * np.ones_like(z)[:, :, None], hole)
    rgb = rgb * (1.0 - 0.8 * aa(rbox(x + 31.6, y, 1.3, 2.0, 0.5) * k))[:, :, None]   # the key hole the tab turns into
    img = Image.new("RGBA", z.shape[::-1], (0, 0, 0, 0))

    def shadow(cover, dx, dy, blur, opacity):
        a = np.zeros_like(cover)
        sx, sy = int(round(dx * BQ)), int(round(dy * BQ))
        a[sy:, sx:] = cover[:cover.shape[0] - sy, :cover.shape[1] - sx]
        img.alpha_composite(rgba(np.zeros(z.shape + (3,)), gblur(a, blur * BQ) * opacity))

    shadow(washer, 0.5, 0.9, 0.9, 0.55)
    shadow(washer, 2.2, 3.4, 2.8, 0.50)
    shadow(nut, 3.4, 5.0, 3.2, 0.30)
    img.alpha_composite(rgba(rgb, washer))
    # the bat: spheres swept along its axis
    tilt = math.radians(40.0) * abs(pos)
    length = 66.0
    zl = np.full(z.shape, -1e9)
    lev = np.zeros_like(z)
    sh = np.zeros_like(z)
    kx, ky = 0.17, 0.21                                                          # the shadow's throw per unit of height
    for s in np.linspace(0.0, length, 280):
        rad = 5.2 + 4.4 * (s / length) ** 1.15
        zc = 8.0 + s * math.cos(tilt)
        p = 1.0 + zc / 400.0                                                     # nearer is larger
        py = sgn * s * math.sin(tilt) * p
        d2 = x * x + (y - py) ** 2
        R = rad * p
        zl = np.maximum(zl, np.where(d2 < R * R, zc + np.sqrt(np.clip(R * R - d2, 0, None)), -1e9))
        lev = np.maximum(lev, aa((R - np.sqrt(d2)) * k))
        sh = np.maximum(sh, aa((R - np.hypot(x - kx * zc, y - py - ky * zc)) * k))
    img.alpha_composite(rgba(np.zeros(z.shape + (3,)), gblur(sh, 1.8 * BQ) * 0.62))
    # its end is cut square to the axis and gently domed, not a ball
    ze = 8.0 + (length + 3.5) * math.cos(tilt)
    ye = sgn * (length + 3.5) * math.sin(tilt) * (1.0 + ze / 400.0)
    zl = np.minimum(zl, ze - (y - ye) * sgn * math.tan(tilt) - (x * x + (y - ye) ** 2) / 60.0)
    zl = gblur(np.where(zl < -1e8, 0.0, zl), 2.4) * k
    dif, spec = shade(zl * BQ, amb=0.3, gloss=0.6, shin=40.0)
    lum = (mirror(zl) * 1.8 + 0.05) * (0.40 + 0.60 * smooth(zl / k, 9.0, 22.0))   # dark where it leaves the bushing
    rgbl = np.array(CHROME, float)[None, None, :] * lum[:, :, None] + (255.0 * spec)[:, :, None]
    img.alpha_composite(rgba(rgbl, lev))
    return img.resize(TOG_IMG, Image.LANCZOS)


def credits_plate(img):
    """The rating plate, here the credits plate: brushed aluminum held by four rivets, the lettering
    engraved and filled black. The name stands in bare metal in a filled band; the version is
    stamped into its field digit by digit, the way a serial number is."""
    x0, y0, x1, y1 = BACK_RATING
    w, h = x1 - x0, y1 - y0
    rng = np.random.default_rng(303)
    size = (sc(w), sc(h))
    m = rmask_px(size, sc(3))
    full = Image.new("L", img.size, 0)
    full.paste(m, (sc(x0), sc(y0)))
    cast(img, full, sc(1.4), sc(2.2), sc(2.0), 0.62)
    cast(img, full, sc(0.4), sc(0.7), sc(0.7), 0.5)
    tex = np.asarray(brushed(w, h, (170, 172, 173), amount=6.5, seed=301, sheen=0.65), dtype=np.float64)
    tex = tex + (mottle(rng, size[1], size[0], 40) * 2.2)[:, :, None]            # handling has dulled it unevenly
    dif, spec = shade(relief(as_arr(m), sc(1.4), depth=sc(1.1)), amb=0.35, gloss=0.5, shin=12.0)
    tex = tex * dif[:, :, None] + (255.0 * spec)[:, :, None]
    img.paste(Image.fromarray(np.clip(tex, 0, 255).astype(np.uint8), "RGB"), (sc(x0), sc(y0)), m)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    dl = ImageDraw.Draw(layer, "RGBA")
    ink = PLATE_INK + (255,)
    lx, rx = x0 + 22, x1 - 22
    # the name band: filled, the lettering left in bare metal
    by0, by1 = y0 + 16, y0 + 60
    dl.rounded_rectangle((sc(lx), sc(by0), sc(rx), sc(by1)), sc(2), fill=ink)
    cut = Image.new("RGBA", img.size, (0, 0, 0, 0))
    dc = ImageDraw.Draw(cut, "RGBA")
    text(dc, (lx + 16, (by0 + by1) / 2 + 0.5), NAME, ddin(31), (255, 255, 255), anchor="lm", tracking=9)
    text(dc, (rx - 16, (by0 + by1) / 2 + 0.5), "BY ANTHONYTHEINVENTOR", ddin(13), (255, 255, 255), anchor="rm", tracking=2.6)
    layer.putalpha(ImageChops.subtract(layer.getchannel("A"), cut.getchannel("A")))
    dl = ImageDraw.Draw(layer, "RGBA")
    # the fields
    gy0, gy1 = y0 + 70, y1 - 16
    gm = (gy0 + gy1) / 2.0
    gx = rx - 148
    dl.rounded_rectangle((sc(lx), sc(gy0), sc(rx), sc(gy1)), sc(2), outline=ink, width=S)
    dl.line((sc(lx), sc(gm), sc(rx), sc(gm)), fill=ink, width=S)
    dl.line((sc(gx), sc(gy0), sc(gx), sc(gy1)), fill=ink, width=S)
    fields = [(lx, gy0, "BASED ON", "CHOW TAPE MODEL BY JATIN CHOWDHURY"),
              (gx, gy0, "TYPE", "UNOFFICIAL PORT"),
              (lx, gm, "PRESETS BY", "CARTER · SINK · COOLWAV · AEIOU · RK"),
              (gx, gm, "VERSION", None)]
    for fx, fy, label, value in fields:
        text(dl, (fx + 9, fy + 11), label, ddin(8.5, bold=False), (52, 54, 58), anchor="lm", tracking=1.5)
        if value:
            text(dl, (fx + 9, fy + (gm - gy0) / 2 + 8), value, ddin(13.5), ink, anchor="lm", tracking=1.5)
    engrave(img, layer, depth=1)
    # the version, struck with steel stamps: each digit a little out of line, bare metal in the cut
    stamp_l = Image.new("RGBA", img.size, (0, 0, 0, 0))
    f = ddin(17)
    px = sc(gx + 11)
    for ch in plugin_version():
        cw = int(math.ceil(f.getlength(ch)))
        g = Image.new("RGBA", (cw + 16, sc(26)), (0, 0, 0, 0))
        ImageDraw.Draw(g).text((8, g.height // 2), ch, font=f, fill=(58, 60, 63, 235), anchor="lm")
        g = g.rotate(float(rng.uniform(-2.2, 2.2)), resample=Image.BICUBIC)
        stamp_l.alpha_composite(g, (px - 8, sc(gm + (gm - gy0) / 2 + 8) - g.height // 2 + int(round(rng.uniform(-1.6, 1.6)))))
        px += cw + sc(3.0) + int(round(rng.uniform(-1, 1)))
    engrave(img, stamp_l, depth=2)
    for bx in (x0 + 10, x1 - 10):
        for byy in (y0 + 10, y1 - 10):
            bolt(img, bx, byy, 3.3, tint=(190, 191, 192), cross=False)


def silk(dl, x, y, s, size=12.5, color=None, anchor="mm", tracking=1.6, bold=True):
    text(dl, (x, y), s, ddin(size, bold=bold), color or INK, anchor=anchor, tracking=tracking)


def silk_title(dl, x, y, w, title, size=15, gap=12):
    """A printed block title with a printed rule either side."""
    tw = text_w(dl, title, ddin(size), 2.0)
    silk(dl, x + w / 2, y, title, size, tracking=2.0)
    for a, b in ((x, x + w / 2 - tw / 2 - gap), (x + w / 2 + tw / 2 + gap, x + w)):
        if b > a:
            dl.line((sc(a), sc(y), sc(b), sc(y)), fill=INK_DIM + (255,), width=S)


def print_ink(img, layer, seed=441):
    """Lays screen-printed lettering (an RGBA layer) onto the paint: the ink sits on the surface,
    is a little thin where the screen let less through, has pinholes, and its edge is not quite
    clean."""
    rng = np.random.default_rng(seed)
    a = as_arr(layer.getchannel("A"))
    hs, ws = a.shape
    fine = gblur(rng.normal(0, 1, a.shape), 0.8) * 3.0
    thin = np.clip(mottle(rng, hs, ws, 26) - 0.35, 0, 1.6)
    a = as_arr(layer.getchannel("A").filter(ImageFilter.GaussianBlur(0.55)))
    a = np.clip(a * (0.97 - 0.15 * thin + 0.06 * fine), 0, 1)
    pin = gblur((rng.random(a.shape) < 0.0016).astype(np.float64), 0.7) * 6.0
    a = a * (1.0 - np.clip(pin, 0, 0.6))
    am = Image.fromarray((a * 255).astype(np.uint8), "L")
    edge = Image.new("L", img.size, 0)
    edge.paste(am, (1, 1))
    img.paste((0, 0, 0, 255), (0, 0), ImageChops.subtract(edge, am).point(lambda v: int(v * 0.45)))
    out = layer.copy()
    out.putalpha(am)
    img.alpha_composite(out)


def ground_mark(dl, x, y):
    """The ground symbol, printed."""
    col = INK_DIM + (255,)
    dl.line((sc(x), sc(y - 7), sc(x), sc(y)), fill=col, width=S)
    for i, hw in enumerate((7.0, 4.5, 2.0)):
        dl.line((sc(x - hw), sc(y + 3 * i), sc(x + hw), sc(y + 3 * i)), fill=col, width=S)


def draw_back(with_deco=True):
    img = Image.new("RGBA", (sc(W), sc(H)), GROUND + (255,))
    cabinet(img)
    bx0, by0, bx1, by1 = BACK_PANEL
    vent_slots(img, 96, 1184, 34, 94)
    for sx in (bx0 + 16, (bx0 + bx1) / 2.0, bx1 - 16):
        for sy in (by0 + 15, by1 - 15):
            bolt(img, sx, sy, 5.2)
    for sx in (bx0 + 16, bx1 - 16):
        bolt(img, sx, (by0 + by1) / 2.0, 5.2)
    credits_plate(img)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    dl = ImageDraw.Draw(layer, "RGBA")
    # the OVERSAMPLING box
    ox0, oy0, ox1, oy1 = BACK_OS_BOX
    dl.rounded_rectangle((sc(ox0), sc(oy0), sc(ox1), sc(oy1)), sc(6), outline=INK_DIM + (255,), width=S)
    tw = text_w(dl, "OVERSAMPLING", ddin(15), 2.0) + 24
    cxb = (ox0 + ox1) / 2
    layer_clear = Image.new("L", img.size, 0)
    ImageDraw.Draw(layer_clear).rectangle((sc(cxb - tw / 2), sc(oy0) - 2 * S, sc(cxb + tw / 2), sc(oy0) + 2 * S), fill=255)
    layer.putalpha(ImageChops.subtract(layer.getchannel("A"), layer_clear))
    dl = ImageDraw.Draw(layer, "RGBA")
    silk(dl, cxb, oy0, "OVERSAMPLING", 15, tracking=2.0)
    # the METER CAL box
    mx0, my0, mx1, my1 = BACK_METER_BOX
    dl.rounded_rectangle((sc(mx0), sc(my0), sc(mx1), sc(my1)), sc(6), outline=INK_DIM + (255,), width=S)
    tw = text_w(dl, "METER CAL", ddin(15), 2.0) + 24
    cxm = (mx0 + mx1) / 2
    layer_clear = Image.new("L", img.size, 0)
    ImageDraw.Draw(layer_clear).rectangle((sc(cxm - tw / 2), sc(my0) - 2 * S, sc(cxm + tw / 2), sc(my0) + 2 * S), fill=255)
    layer.putalpha(ImageChops.subtract(layer.getchannel("A"), layer_clear))
    dl = ImageDraw.Draw(layer, "RGBA")
    silk(dl, cxm, my0, "METER CAL", 15.0, tracking=2.0)
    if with_deco:
        for pid, x, y, cap, up, down_ in BACK_SWITCHES:
            silk_title(dl, x - 66, y - BACK_CAPTION_UP, 132, cap, size=12.5, gap=9)
            silk(dl, x, y - BACK_LABEL_OFF, up, 13.5)
            silk(dl, x, y + BACK_LABEL_OFF, down_, 13.5)
        pid, x, y, cap, (low, mid, high) = BACK_METER
        silk_title(dl, x - 66, y - BACK_CAPTION_UP, 132, cap, size=12.5, gap=9)
        silk(dl, x, y - BACK_LABEL_OFF, high, 13.5)
        silk(dl, x, y + BACK_LABEL_OFF, low, 13.5)
        dl.line((sc(x + 40), sc(y), sc(x + 46), sc(y)), fill=INK_DIM + (255,), width=S)
        silk(dl, x + 50, y, mid, 13.5, anchor="lm")
    # the line connectors
    silk_title(dl, 660, 132, 255, "LINE INPUT")
    silk_title(dl, 945, 132, 255, "LINE OUTPUT")
    for x, lab in ((724, "L / 1"), (851, "R / 2")):
        xlr(img, x, 204, male=False)
        silk(dl, x, 262, lab, 11.5, INK_DIM)
    for x, lab in ((1009, "L / 1"), (1136, "R / 2")):
        xlr(img, x, 204, male=True)
        silk(dl, x, 262, lab, 11.5, INK_DIM)
    silk(dl, 787, 286, "+4 dBu  BALANCED", 10.5, INK_DIM, bold=False)
    silk(dl, 1072, 286, "+4 dBu  BALANCED", 10.5, INK_DIM, bold=False)
    # remote, ground and power
    silk_title(dl, 660, oy0, 540, "POWER")
    py = 414
    din_socket(img, 724, py)
    silk(dl, 724, py + 46, "REMOTE", 11.5, INK_DIM)
    ground_post(img, 862, py)
    ground_mark(dl, 862 - 34, py)
    silk(dl, 862, py + 46, "GND", 11.5, INK_DIM)
    fuse_holder(img, 992, py)
    silk(dl, 992, py + 46, "FUSE", 11.5, INK_DIM)
    silk(dl, 992, py + 62, "T 1 A  250 V", 10, INK_DIM, bold=False)
    mains_inlet(img, 1128, py)
    silk(dl, 1128, py + 46, "AC IN", 11.5, INK_DIM)
    silk(dl, 1128, py + 62, "117 V ~ 60 Hz  45 W", 10, INK_DIM, bold=False)
    silk(dl, 930, 548, "CAUTION: TO REDUCE THE RISK OF ELECTRIC SHOCK, DO NOT REMOVE THE COVER.", 9.5, INK_DIM, bold=False, tracking=1.0)
    silk(dl, 930, 564, "NO USER-SERVICEABLE PARTS INSIDE.", 9.5, INK_DIM, bold=False, tracking=1.0)
    print_ink(img, layer)
    # the lens: a little darker toward the corners
    ws, hs = img.size
    vx, vy = np.linspace(-1, 1, ws)[None, :], np.linspace(-1, 1, hs)[:, None]
    a = np.asarray(img.convert("RGB"), dtype=np.float64) * (1.0 - 0.13 * np.clip((vx * vx + vy * vy) / 2.0, 0, 1) ** 1.5)[:, :, None]
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGB").convert("RGBA")


# --------------------------------------------------------------------------------------------
# TUI.json and Q-Links.json
# --------------------------------------------------------------------------------------------
def on_handle(pid, on=True, steps=2, step=None):
    return "IndexedEnabling/%d/%d/Parameter %d" % (step if step is not None else (1 if on else 0), steps, pid)


def value_label_data(color, height):
    """A live read-out: a Value label bound to Data, in Roboto Regular (the style the MPC draws
    for "Medium" too; Regular is the one the proven skins use)."""
    return G.obj(("version", 1),
                 ("textStyle", G.obj(("version", 1),
                                     ("font", G.obj(("version", 1), ("name", "Roboto"), ("style", "Regular"), ("height", float(height)))),
                                     ("colour", color), ("justification", "horizontallyCentred verticallyCentred"),
                                     ("case", "Original"))),
                 ("type", "Value"), ("handleName", "Data"))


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


def knob_def(bipolar, switch=None, overlay=None):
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
        children.append(G.entry("value" + suffix, "Label", value_label_data(argb(color), 17.0), vb,
                                "No", "Show", "Always", invalidating=inv))
    overlay = overlay or ("knob overlay bipolar" if bipolar else "knob overlay")
    return G.component_definition(G.control_actions(overlay), children, "00000000")


def key_def(w, h, bx, caption, switch=None):
    """A lamp key slot (w x h) with its button at x bx: lit while the parameter is on, its caption
    printed in its pictures. With a stage switch, a faded pair of pictures while that is off."""
    children = [focus_entry(w, h)]
    looks = [("", "", None)] if switch is None else [("", "", [on_handle(switch)]), (" dim", "_dim", [on_handle(switch, False)])]
    by = (h - KEY_IMG[1]) // 2 if h < SLOT_H else KEY_IN_SLOT[1] - KEY_PAD[1]
    for suffix, f, inv in looks:
        children.append(G.entry("key" + suffix, "Button", G.button_data(key_file(caption, "on" + f), key_file(caption, "off" + f), 1, 1),
                                "%d %d %d %d" % ((bx, by) + KEY_IMG), "No", "Show", "Always", invalidating=inv))
    return G.component_definition(G.control_actions("menu overlay", double_click=False), children, "00000000")


def toggle_def(w, h):
    """A rear-panel toggle switch: the lever up while the parameter is on (Linear Phase, 4x)."""
    children = [focus_entry(w, h)]
    bx, by = (w - TOG_IMG[0]) // 2, BACK_TOUCH[2] - TOG_IMG[1] // 2
    children.append(G.entry("toggle", "Button", G.button_data("toggle_up.png", "toggle_down.png", 1, 1),
                            "%d %d %d %d" % ((bx, by) + TOG_IMG), "No", "Show", "Always"))
    return G.component_definition(G.control_actions("menu overlay", double_click=False), children, "00000000")


def toggle3_def(w, h):
    """The three-position rear-panel switch: a three-frame film strip the parameter steps through
    (frame 0 the lever down, 2 up); a double tap lists the choices."""
    children = [focus_entry(w, h)]
    bx, by = (w - TOG_IMG[0]) // 2, BACK_TOUCH[2] - TOG_IMG[1] // 2
    children.append(G.entry("toggle", "Knob", G.knob_filmstrip_data("toggle_3.png", 3),
                            "%d %d %d %d" % ((bx, by) + TOG_IMG), "No", "Show", "Always"))
    return G.component_definition(G.control_actions("menu overlay"), children, "00000000")


def mode_def(w, h):
    children = [focus_entry(w, h)]
    for i, cap in enumerate(MODE_CHOICES):
        children.append(G.entry("mode %d" % i, "Button", G.button_data(key_file(cap, "on"), key_file(cap, "off"), i, len(MODE_CHOICES)),
                                "%d 0 %d %d" % ((MODE_STEP * i,) + MODE_KEY_IMG), "No", "Show", "Always"))
    return G.component_definition(G.control_actions("menu overlay", double_click=False), children, "00000000")


_strip_names = {}


def strip_file(key):
    """A moving part's film strip: named after the first page it is seen on (several pages may share
    one, when the part is the same size and equally cut by the plate) and, for a reel's rim cut
    off below a Q-Link rectangle's edge, after that piece."""
    if not _strip_names:
        for page in PAGES:
            for _, k, *_ in moving_parts(page):
                if k not in _strip_names:
                    tag = "" if page["view"] is None else "_" + page["name"].lower()
                    piece = k[3] if k[0] == "reel" and k[3] else ""
                    _strip_names[k] = "%s%s%s.png" % (k[0], "_" + piece if piece else "", tag)
        if len(set(_strip_names.values())) != len(_strip_names):
            sys.exit("make_skin: two different moving-part strips would share a file name")
    return _strip_names[key]


STRIP_FRAMES = {"reel": REEL_FRAMES, "needle": METER_FRAMES, "head": HEAD_FRAMES}


def build_tui():
    defs = {}
    tabs = []
    referenced = set()
    for ti, page in enumerate(PAGES):
        first = page["view"] is None
        children = [image_entry("background", "bg_%s.png" % page["name"].lower(), (0, 0, W, H))]
        cells = layout(page)
        # the dim pictures are part of the panel, so they lie under the reels (page 1's reach
        # into the top of a dim picture's box)
        for c in cells:
            if c["w"] == "knob" and c["pid"] in GOVERNOR:
                children.append(image_entry("dim %d" % c["pid"], dim_file(page, c), dim_box(c),
                                            invalidating=[on_handle(GOVERNOR[c["pid"]], False)]))
        for kind, key, box, pid, _ in moving_parts(page):
            children.append(film_entry(kind, strip_file(key), STRIP_FRAMES[key[0]], pid,
                                       (box[0], box[1], box[2] - box[0], box[3] - box[1])))
        if first:
            children.append(image_entry("badge", "nameplate.png", BADGE))
        for c in cells:
            if c["w"] == "blank":
                children.append(image_entry("blank", "blank.png", c["box"]))
        for c in cells:
            if c["w"] == "blank":
                continue
            pid = c["pid"]
            referenced.add(pid)
            x, y, w, h = c["box"]
            sw = GOVERNOR.get(pid)
            if c["w"] == "knob":
                bi = c["kind"] == "bi"
                steps = c["kind"] == "steps"
                dname = ("cvKnobStep" if steps else "cvKnobBi" if bi else "cvKnob") + (" dim %s" % STAGES[sw][0] if sw is not None else "")
                defs.setdefault(dname, knob_def(bi, sw, "menu overlay" if steps else None))
            elif c["w"] == "mode":
                dname = "cvMode"
                defs.setdefault(dname, mode_def(w, h))
            elif c["w"] == "toggle":
                dname = "cvToggle"
                defs.setdefault(dname, toggle_def(w, h))
            elif c["w"] == "toggle3":
                dname = "cvToggle3"
                defs.setdefault(dname, toggle3_def(w, h))
            else:
                bx = c["key"][0] - KEY_PAD[0] - x
                dname = "cvKey %dx%d %s" % (w, h, key_slug(c["cap"])) + (" dim %s" % STAGES[sw][0] if sw is not None else "")
                defs.setdefault(dname, key_def(w, h, bx, c["cap"], sw))
            children.append(G.entry(PARAM_NAMES[pid], dname, G.obj(("version", 1), ("handleName", "Data")), "%d %d %d %d" % c["box"],
                                    "Yes", "Hide", "Always", remap=[("Data", "Parameter %d" % pid)]))
        rects = list(RECT_BACK if page["view"] == "back" else RECTS_1 if first else RECTS_N)
        groups_used = {c["group"] for c in cells if c["w"] != "blank"}
        rects = [r if g in groups_used else "0 0 0 0" for g, r in enumerate(rects)]
        tabs.append(G.obj(("version", 1), ("tabName", page["name"]), ("fnKeyIndex", ti), ("fnKeySubIndex", 0),
                          ("componentDefinition", G.component_definition([], children, ARGB_GROUND)),
                          ("qlinkBoundsData", rects)))
    deflist = [(k, defs[k]) for k in sorted(defs)]
    deflist.append(("knob overlay", G.overlay_component("KnobOverlay", G.knob_overlay_data(False), ARGB_OVERLAY)))
    deflist.append(("knob overlay bipolar", G.overlay_component("KnobOverlay", G.knob_overlay_data(True), ARGB_OVERLAY)))
    deflist.append(("menu overlay", G.overlay_component("MenuOverlay", G.menu_overlay_data(), ARGB_OVERLAY)))
    discrete = sorted(p for p in referenced if p in CHOICES or p in STAGES or p in (6, 33, 43, 45))   # 49, 52 via CHOICES
    replacements = [G.obj(("key", "Parameter %d" % p), ("value", MODE_CHOICES if p == P_MODE else CHOICES.get(p) or ["Off", "On"]))
                    for p in discrete]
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
    cells = layout(page)
    for c in cells:
        if c["w"] == "knob" and c["pid"] in GOVERNOR and not on(GOVERNOR[c["pid"]]):
            img.alpha_composite(images[dim_file(page, c)].convert("RGBA"), dim_box(c)[:2])
    for kind, key, box, pid, _ in moving_parts(page):
        n = STRIP_FRAMES[key[0]]
        k = frames.get(pid, int(round(val(pid) * (n - 1))) if kind == "head" else 0)
        img.alpha_composite(frame_of(images[strip_file(key)], k, n), box[:2])
    if page["view"] is None:
        img.alpha_composite(images["nameplate.png"], BADGE[:2])
    for c in cells:
        if c["w"] == "blank":
            img.alpha_composite(images["blank.png"], c["box"][:2])
    d = ImageDraw.Draw(img)
    vf = preview_font(17, "Regular")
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
        elif c["w"] == "toggle":
            cx, cy = c["center"]
            img.alpha_composite(images["toggle_up.png" if on(pid) else "toggle_down.png"],
                                (cx - TOG_IMG[0] // 2, cy - TOG_IMG[1] // 2))
        elif c["w"] == "toggle3":
            cx, cy = c["center"]
            img.alpha_composite(frame_of(images["toggle_3.png"], int(round(val(pid) * 2)), 3),
                                (cx - TOG_IMG[0] // 2, cy - TOG_IMG[1] // 2))
        elif c["w"] == "mode":
            cur = int(round(val(pid) * (len(MODE_CHOICES) - 1)))
            for i, (kx, ky) in enumerate(c["keys"]):
                img.alpha_composite(images[key_file(MODE_CHOICES[i], "on" if i == cur else "off")], (kx - KEY_PAD[0], ky - KEY_PAD[1]))
        else:
            kx, ky = c["key"]
            img.alpha_composite(images[key_file(c["cap"], ("on" if on(pid) else "off") + ("_dim" if dim else ""))], (kx - KEY_PAD[0], ky - KEY_PAD[1]))
    return img.convert("RGB")


def with_chrome(tab, pi):
    """The whole 1280 x 800 screen. The bars are a plain stand-in for the MPC's own."""
    scr = Image.new("RGB", (1280, 800), (24, 24, 25))
    d = ImageDraw.Draw(scr)
    f = preview_font(22, "Medium")
    d.rectangle((0, 0, 1280, 109), fill=(30, 30, 31))
    d.text((24, 40), "UNREEL", font=f, fill=(210, 210, 210))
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
    missing = sorted((set(range(46)) | {49, 50, 51, 52, 53}) - shown)
    if missing:
        sys.exit("make_skin: parameters not on any page: " + ", ".join(PARAM_NAMES[p] for p in missing))


def main():
    ap = argparse.ArgumentParser(description="Draws the UNREEL skin.")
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
    images.update(key_pictures())
    images["blank.png"] = blank_plate()
    images["nameplate.png"] = nameplate()
    images["toggle_up.png"] = toggle_image(1)
    images["toggle_down.png"] = toggle_image(-1)
    images["toggle_3.png"] = stack([images["toggle_down.png"], toggle_image(0), images["toggle_up.png"]])

    for page in PAGES:
        if page["view"] == "back":
            images["bg_back.png"] = down(draw_page(page)).convert("RGB")
            continue
        plate, v = page_view(page)
        for kind, key, box, pid, center in moving_parts(page):
            fname = strip_file(key)
            if fname in images:
                continue
            if kind == "reels":
                frames = reel_frames(v, plate, center, box, REEL_FRAMES, free=page["view"] is None)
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
    shots.append(("page_5_back_linear_4x", 4, {P_OS_MODE: 1.0, P_OS_FACTOR: 1.0}, {}))
    shots.append(("page_5_back_meter_cal_18", 4, {P_METER_CAL: 0.0}, {}))
    shots.append(("page_5_back_meter_cal_14", 4, {P_METER_CAL: 0.5}, {}))
    shots.append(("page_1_deck_mode_stn", 0, {P_MODE: 1.0}, {}))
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
