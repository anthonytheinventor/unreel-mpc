#!/usr/bin/env python3
"""make_manual.py - builds the UNREEL user manual (PDF) from the text in manual/.

Run it from anywhere (Windows, macOS or Linux; needs Python 3.8+, numpy and Pillow for
make_skin.py's import, and Chrome, Edge or Chromium for the PDF):

    python plugins/UNREEL/tools/make_manual.py

Reads   plugin.json                 the version and the manufacturer
        build/params.json           parameters, defaults, programs (written by tools/build.py)
        src/Unreel.cpp              each parameter's range and unit (the addParam lines), the value
                                    text of the 0 to 10 knobs (formatValue), the latency figures
        src/programs.inc            each program's settings (its Mode and its stage switches)
        src/oversampler2x_fir.h     the Linear Phase filter's latency
        tools/make_skin.py          pages, blocks, captions and geometry (imported; it draws and
                                    writes nothing here; outside the SDK's plugins/ folder, put the
                                    SDK's tools/ folder on PYTHONPATH for its gen_ui import)
        tools/presets/programs.md   the preset pack and the upstream Mode of each program
        tools/fonts/D-DIN*.ttf      the lettering of the skin, used for the headings
        skins/Q-Links.json          which Q-Link each control is on
        build/preview/page_N_*.png  the screens (tools/make_skin.py --preview writes them)
        manual/manual.md            the chapters
        manual/controls.md          one entry per control
        manual/programs.md          one line per program
        manual/manual.css           the look
Writes  manual/UNREEL-Manual.html   (kept: open it in a browser to check the text)
        manual/UNREEL-Manual.pdf

The checks that keep the manual honest. The build STOPS if
    - a parameter in build/params.json has no entry in manual/controls.md,
    - a program has no line in manual/programs.md,
    - a page of the screen has no [[controls PAGE]] in manual/manual.md, or there is no [[programs]],
    - a parameter's name never appears in the manual,
    - the text names something it must never name (BANNED),
    - the unofficial notice is missing (REQUIRED).
It WARNS about entries for parameters or programs that no longer exist, a build/params.json older
than the source, screenshots older than build/params.json, British spellings, and sentences that
look passive or use a "not X but Y" turn (the house style: active voice, plain statements).

The display-only parameters (Reel, Level In, Level Out: not automatable) are not controls. The
manual covers them in one note on the screen; they need no entry in controls.md.

Options
    --html-only        write the HTML, skip the PDF
    --browser PATH     the Chrome / Edge / Chromium executable to print with (or UNREEL_MANUAL_BROWSER)
"""

import argparse
import html
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True          # importing make_skin must not leave __pycache__ in the repo

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
MANUAL = os.path.join(PROJECT, "manual")
OUT_HTML = os.path.join(MANUAL, "UNREEL-Manual.html")
OUT_PDF = os.path.join(MANUAL, "UNREEL-Manual.pdf")
SOURCE = os.path.join(PROJECT, "src", "Unreel.cpp")

# Never printed: a trademark that has nothing to do with this plugin, and a device UNREEL is not made for
# (owner's decision 2026-12-01: MPC standalone models only; plugin.json keeps the SDK's required knob
# mapping, but the manual never mentions it).
BANNED = ["D" + "olby", "MPC Sample", "Knob FX"]
# Always printed: the port's notice that Chowdhury DSP did not make or endorse it.
REQUIRED = ["unofficial port, not made or endorsed by Chowdhury DSP"]
# British spellings and words: warned about (the manual is in American English).
BRITISH = ["modelled", "modelling", "colour", "behaviour", "analogue", "centre", "grey", "metre", "favour",
           "optimis", "normalis", "recognis", "realis", "organis", "licence", "programme", "tidied", "tidy up",
           "brackets", "whilst", "amongst", "fortnight"]

# The tab area of a preview picture (make_skin.with_chrome puts it at y 110 of a 1280 x 800 screen)
TAB_Y, TAB_W, TAB_H = 110, 1280, 628

WARNINGS = []


def warn(msg):
    WARNINGS.append(msg)
    print("make_manual: WARNING: " + msg)


def die(msgs):
    if isinstance(msgs, str):
        msgs = [msgs]
    print("make_manual: STOPPED. Nothing was written.", file=sys.stderr)
    for m in msgs:
        print("  - " + m, file=sys.stderr)
    sys.exit(1)


def read(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def esc(s):
    return html.escape(str(s), quote=True)


def rgb(c):
    return "#%02x%02x%02x" % tuple(c)


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def rel(path):
    return os.path.relpath(path, MANUAL).replace(os.sep, "/")


# --------------------------------------------------------------------------------------------
# Inputs
# --------------------------------------------------------------------------------------------
def load_skin_module():
    try:
        sys.path.insert(0, HERE)
        import make_skin
        return make_skin
    except SystemExit as e:
        die("tools/make_skin.py stopped on import: %s" % e)
    except Exception as e:  # noqa: BLE001  (any failure here has the same remedy)
        die("cannot import tools/make_skin.py for the page layout (%s: %s). It needs numpy, Pillow and "
            "the SDK's tools/gen_ui.py." % (type(e).__name__, e))


NUM = r"(-?\d+(?:\.\d+)?)f?"


def source_facts():
    """From src/Unreel.cpp: {name: (lo, hi, unit, decimals)} for the float parameters, {name: [choices]},
    {parameter index: (scale, decimals, signed)} from formatValue, and the latency figures."""
    text = read(SOURCE)
    ranges, choices = {}, {}
    r_float = re.compile(r'floatParam\s*\(\s*"[^"]*"\s*,\s*"([^"]+)"\s*,\s*' + NUM + r"\s*,\s*" + NUM + r"\s*,\s*" + NUM
                         + r'\s*,\s*"([^"]*)"\s*(?:,\s*(\d+))?')
    for m in r_float.finditer(text):
        ranges[m.group(1)] = (float(m.group(2)), float(m.group(3)), m.group(5), int(m.group(6) or 2))
    for m in re.finditer(r'choiceParam\s*\(\s*"[^"]*"\s*,\s*"([^"]+)"\s*,\s*\{([^}]*)\}', text):
        choices[m.group(1)] = re.findall(r'"([^"]*)"', m.group(2))

    # the parameter enum: enum name -> index
    m = re.search(r"enum\s+ParamIndex\s*\{(.*?)\};", text, re.S)
    if not m:
        die("src/Unreel.cpp: cannot find 'enum ParamIndex { ... };'")
    enum = {}
    i = 0
    for item in re.sub(r"//[^\n]*", "", m.group(1)).split(","):
        item = item.strip()
        if not item:
            continue
        name, _, val = item.partition("=")
        if val.strip():
            i = int(val.strip())
        enum[name.strip()] = i
        i += 1

    # formatValue: the value text of the knobs that do not show their plain value
    shown = {}
    m = re.search(r"bool\s+formatValue\s*\((.*?)\n    \}", text, re.S)
    if not m:
        die("src/Unreel.cpp: cannot find formatValue()")
    body = m.group(1)
    for g in re.finditer(r"((?:case\s+k\w+\s*:\s*)+)(.*?)(?=case\s+k\w+\s*:|default\s*:)", body, re.S):
        labels = re.findall(r"case\s+(k\w+)", g.group(1))
        seg = g.group(2)
        sm = re.search(r"plainValue\s*\*\s*" + NUM, seg)
        fm = re.search(r'"(\+?)%\.(\d)f"', seg)
        if not sm or not fm:
            die("src/Unreel.cpp: formatValue case %s has no 'plainValue * N' and \"%%.Nf\" format that the manual "
                "can read" % ", ".join(labels))
        signed = bool(fm.group(1)) or '"+%' in seg
        for lab in labels:
            if lab not in enum:
                die("src/Unreel.cpp: formatValue names %s, which is not in ParamIndex" % lab)
            shown[enum[lab]] = (float(sm.group(1)), int(fm.group(2)), signed)

    # latency at 44.1 kHz: loss + tape (2x or 4x, Min Phase or Linear Phase) + compressor, as constantLatency
    lat = {}
    try:
        loss = float(int(float(re.search(r"lossLatency\(double sr\)\s*\{\s*return \(float\)\(int\)\(" + NUM, text).group(1))) / 2.0)
        q = re.search(r"if \(quad\) return linear \? " + NUM + r" \+ " + NUM + r" : \(float\)" + NUM + r" \+ " + NUM, text)
        t = re.search(r"return linear \? \(float\)co::kFirLatency2x \+ " + NUM + r" : \(float\)" + NUM + r" \+ " + NUM, text)
        comp = float(re.search(r"kCompLatency\s*=\s*" + NUM, text).group(1))
        fir = float(re.search(r"kFirLatency2x\s*=\s*(\d+)", read(os.path.join(PROJECT, "src", "oversampler2x_fir.h"))).group(1))
        lat["min"] = int(round(loss + float(t.group(2)) + float(t.group(3)) + comp))
        lat["linear"] = int(round(loss + fir + float(t.group(1)) + comp))
        lat["min4"] = int(round(loss + float(q.group(3)) + float(q.group(4)) + comp))
        lat["linear4"] = int(round(loss + float(q.group(1)) + float(q.group(2)) + comp))
    except (AttributeError, OSError, ValueError):
        die("src/Unreel.cpp: cannot work out the latency (lossLatency, hystLatency, kCompLatency or kFirLatency2x "
            "changed form). Update source_facts() in tools/make_manual.py")
    return ranges, choices, shown, lat


def fmt_num(v, decimals=None):
    s = ("%.*f" % (decimals, v)) if decimals is not None else ("%g" % v)
    return s.replace("-", "\u2212")


def fmt_range(lo, hi, unit):
    if unit == "Hz":
        def hz(v):
            return ("%g kHz" % (v / 1000.0)) if v >= 1000 else ("%g Hz" % v)
        return "%s to %s" % (hz(lo), hz(hi))
    u = (" " + unit) if unit else ""
    if lo < 0 < hi:
        return "%s to +%s%s" % (fmt_num(lo), fmt_num(hi), u)
    return "%s to %s%s" % (fmt_num(lo), fmt_num(hi), u)


def fmt_shown_range(lo, hi, unit, scale, decimals, signed):
    a, b = lo * scale, hi * scale
    u = (" " + unit) if unit else ""
    plus = "+" if (signed or a < 0) and b > 0 else ""
    return "%s to %s%s%s" % (fmt_num(a, decimals), plus, fmt_num(b, decimals), u)


def parse_entries(path, keyed, allow_repeats=False):
    """'## name' entries. keyed: 'key: value' lines (continuation lines join); else free text.
    allow_repeats: a name may come more than once (programs with the same name); returns a list."""
    text = re.sub(r"<!--.*?-->", "", read(path), flags=re.S)
    entries, order, cur, key = {}, [], None, None
    for n, line in enumerate(text.split("\n"), 1):
        if line.startswith("## "):
            name = line[3:].strip()
            if name in entries and not allow_repeats:
                die("%s: entry '%s' appears twice" % (os.path.basename(path), name))
            cur = {} if keyed else {"text": ""}
            entries.setdefault(name, cur)
            order.append((name, cur))
            key = None
            continue
        if not line.strip() or cur is None:
            if line.strip():
                die("%s line %d: text before the first '## name'" % (os.path.basename(path), n))
            continue
        if keyed:
            m = re.match(r"^([a-z]+):\s*(.*)$", line)
            if m:
                key = m.group(1)
                if key not in ("what", "listen", "try", "note", "range"):
                    die("%s line %d: unknown key '%s:' (use what, listen, try, note, range)" % (os.path.basename(path), n, key))
                cur[key] = m.group(2).strip()
            elif key:
                cur[key] += ("\n- " + line.strip()[2:].strip()) if line.strip().startswith("- ") else (" " + line.strip())
            else:
                die("%s line %d: expected 'what: ...'" % (os.path.basename(path), n))
        else:
            cur["text"] = (cur["text"] + " " + line.strip()).strip()
    return order if allow_repeats else entries


def entry_parts(text):
    parts = text.split("\n- ")
    return parts[0].strip(), [p.strip() for p in parts[1:]]


def entry_list(items, cls):
    return ('<ul class="%s">%s</ul>' % (cls, "".join("<li>%s</li>" % md_inline(i) for i in items))) if items else ""


def program_values():
    """[(name, [values in parameter order])] from src/programs.inc."""
    out = []
    for m in re.finditer(r'addProgram\("([^"]+)",\s*\{([^}]*)\}', read(os.path.join(PROJECT, "src", "programs.inc"))):
        out.append((m.group(1), [float(v.strip().rstrip("f")) for v in m.group(2).split(",")]))
    return out


def preset_table():
    """{program number: {pack, mode, notes}} from tools/presets/programs.md (written by convert_presets.py)."""
    path = os.path.join(HERE, "presets", "programs.md")
    rows = {}
    if not os.path.isfile(path):
        warn("tools/presets/programs.md not found: the program list has no preset pack names")
        return rows
    for line in read(path).split("\n"):
        if line.startswith("## "):          # the first table only (a "## Values" table follows it)
            break
        f = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(f) >= 6 and f[0].isdigit():
            rows[int(f[0])] = {"name": f[1], "pack": f[2], "mode": f[4], "notes": f[5]}
    return rows


class Data:
    pass


DECK_LOWER_TITLES = None      # filled from make_skin's source (draw_page's header calls)
BACK_TITLE = None             # the BACK page's one block: the silkscreened box title


def load():
    d = Data()
    errors = []
    d.plugin = json.loads(read(os.path.join(PROJECT, "plugin.json")))
    d.version = d.plugin.get("version", "")
    d.vendor = d.plugin.get("manufacturer", "")
    d.url = d.plugin.get("url", "")

    pj = os.path.join(PROJECT, "build", "params.json")
    if not os.path.isfile(pj):
        die("build/params.json not found. It is written by a build: python tools/build.py plugins/UNREEL")
    d.built = json.loads(read(pj))
    pj_time = os.path.getmtime(pj)
    try:
        a, b, c = (int(x) for x in (d.version.split(".") + ["0", "0"])[:3])
        if int(d.built.get("version", -1)) != a * 1000 + b * 100 + c:
            warn("build/params.json was built as version %s but plugin.json says %s: rebuild" % (d.built.get("version"), d.version))
    except ValueError:
        pass
    src_time = max(os.path.getmtime(os.path.join(PROJECT, "src", f)) for f in os.listdir(os.path.join(PROJECT, "src")))
    if src_time > pj_time + 2:
        warn("build/params.json is older than src/: defaults and the program list may be stale until the next build")

    d.mk = mk = load_skin_module()
    ranges, src_choices, shown, d.latency = source_facts()

    # ---- parameters -------------------------------------------------------------------
    d.params = {p["name"]: p for p in d.built["params"]}
    d.by_index = {p["index"]: p for p in d.built["params"]}
    d.display_only = [p for p in d.built["params"] if not p.get("automatable", True)]

    # ---- the pages, from make_skin's layout ----------------------------------------------
    global DECK_LOWER_TITLES
    titles = re.findall(r'header\(d, dl, [^\n]*?"([A-Z][A-Z /]*)"\)', read(os.path.join(HERE, "make_skin.py")))
    if len(titles) < 3:
        die("tools/make_skin.py: cannot find the DECK page's key-row titles (header(..., \"MODE\") etc.)")
    DECK_LOWER_TITLES = {2: "%s / %s" % (titles[0], titles[1]), 3: titles[2]}
    global BACK_TITLE
    m = re.findall(r'silk\(dl, [^\n]*?"([A-Z][A-Z ]*)", 15', read(os.path.join(HERE, "make_skin.py")))
    if not m:
        die("tools/make_skin.py: cannot find the BACK page's box titles (silk(dl, ..., \"OVERSAMPLING\", 15 ...))")
    BACK_TITLE = " / ".join(m)
    # A control can appear on two pages (DECK repeats the main knobs and the stage keys of the other
    # pages). Its entry (its "home") is on the page where its stage lives: the last page it is on.
    d.pages, where, appear = [], {}, {}
    for pi, page in enumerate(mk.PAGES):
        cells = [c for c in mk.layout(page) if c["w"] != "blank"]
        blocks = []
        number = 0
        for g in range(4):
            if page["view"] is None:
                title = mk.DECK_BLOCKS[g][0] if g < len(mk.DECK_BLOCKS) else DECK_LOWER_TITLES[g]
            elif page["view"] == "back":
                title = BACK_TITLE if any(c["group"] == g for c in cells) else ""
            else:
                title = page["blocks"][g][0]
            ctrls = []
            for cell in sorted((c for c in cells if c["group"] == g), key=lambda c: c["pos"]):
                number += 1
                p = d.by_index[cell["pid"]]
                if cell["w"] == "mode":
                    kind, cap = "selector", "MODE"
                elif cell["w"] == "key":
                    kind, cap = ("switch" if p["kind"] == "bool" else "key"), cell["cap"]
                elif cell["w"] in ("toggle", "toggle3"):
                    kind, cap = cell["w"], cell["cap"]
                elif cell.get("kind") == "steps":
                    kind, cap = "menu", cell["cap"]
                else:
                    kind, cap = "knob", cell["cap"]
                c = {"name": p["name"], "pid": cell["pid"], "page": page["name"], "page_index": pi, "group": g,
                     "pos": cell["pos"], "number": number, "caption": cap, "kind": kind, "cell": cell,
                     "block_title": title, "qlink": None, "home": None}
                appear.setdefault(p["name"], []).append(c)
                ctrls.append(c)
            blocks.append({"index": g, "title": title, "controls": ctrls})
        d.pages.append({"name": page["name"], "index": pi, "blocks": blocks, "view": page["view"]})
    for name, cs in appear.items():
        home = cs[-1]
        for c in cs:
            c["home"] = home
        where[name] = home
    d.where, d.appear = where, appear
    d.settings = [p for p in d.built["params"] if p.get("automatable", True)]
    for p in d.settings:
        if p["name"] not in where:
            errors.append("parameter '%s' is on no page in tools/make_skin.py: the manual cannot place it" % p["name"])

    # ---- Q-Links as shipped ----------------------------------------------------------------
    d.program_qlinks = []
    ql = os.path.join(PROJECT, "skins", "Q-Links.json")
    if os.path.isfile(ql):
        q = json.loads(read(ql))
        for entry in q.get("Screen Mode Q-Links", {}).get("map", []):
            for key, idx in entry.get("Q-Links", {}).items():
                if idx in d.by_index:
                    for c in appear.get(d.by_index[idx]["name"], []):
                        if c["page_index"] == entry.get("Tab", 0) - 1:
                            c["qlink"] = int(key.split()[-1])
        for key, idx in sorted(q.get("Program Mode Q-Links", {}).items(), key=lambda kv: int(kv[0].split()[-1])):
            if idx in d.by_index:
                d.program_qlinks.append((int(key.split()[-1]), d.by_index[idx]["name"]))
    else:
        warn("skins/Q-Links.json not found: the manual will not give Q-Link numbers")

    # ---- range and default of each control ------------------------------------------------
    d.controls = parse_entries(os.path.join(MANUAL, "controls.md"), keyed=True)
    for p in d.settings:
        name = p["name"]
        c = where.get(name)
        if c is None:
            continue
        entry = d.controls.get(name)
        if entry is None:
            errors.append("manual/controls.md has no entry for the parameter '%s' (add '## %s' with a 'what:' line)" % (name, name))
            continue
        if not entry.get("what"):
            errors.append("manual/controls.md: entry '%s' has no 'what:' line" % name)
        c["default"] = p["display"] + ((" " + p["label"]) if p["label"] else "")
        if p["kind"] == "bool":
            c["range"] = "Off / On"
        elif p["kind"] == "choice":
            built = list(p["choices"])
            src = src_choices.get(name)
            if src and src != built:
                warn("'%s': src/ says the choices are %s, build/params.json says %s: rebuild" % (name, " / ".join(src), " / ".join(built)))
            names = src or built
            c["range"] = " / ".join(names)
            text_all = " ".join(entry.values()).lower()
            for ch in names:
                if ch.lower() not in text_all:
                    warn("manual/controls.md: the entry '%s' never mentions its choice '%s'" % (name, ch))
        elif entry.get("range"):
            c["range"] = entry["range"]
        elif name in ranges:
            lo, hi, unit, _ = ranges[name]
            if p["index"] in shown:
                scale, dec, signed = shown[p["index"]]
                c["range"] = fmt_shown_range(lo, hi, unit, scale, dec, signed)
            else:
                c["range"] = fmt_range(lo, hi, unit)
        else:
            errors.append("cannot find the range of '%s' in src/Unreel.cpp; give it with a 'range:' line in manual/controls.md" % name)
        for other in appear[name]:
            other["default"], other["range"] = c["default"], c.get("range", "")
    for name in d.controls:
        if name not in d.params:
            warn("manual/controls.md has an entry '%s' but there is no such parameter any more: remove it" % name)
        elif name not in where:
            warn("manual/controls.md has an entry '%s' but that parameter is not a control on any page" % name)

    # ---- programs ---------------------------------------------------------------------------
    d.programs = list(d.built.get("programs", []))
    listed = parse_entries(os.path.join(MANUAL, "programs.md"), keyed=False, allow_repeats=True)
    queue = {}
    for name, e in listed:
        queue.setdefault(name, []).append(e["text"])
    d.program_text = []
    for name in d.programs:
        texts = queue.get(name, [])
        if not texts or not texts[0]:
            errors.append("manual/programs.md has no line for the program '%s' (add '## %s' and one line; a name used "
                          "twice needs two entries, in program order)" % (name, name))
            d.program_text.append("")
        else:
            d.program_text.append(texts.pop(0))
    for name, left in queue.items():
        if left:
            warn("manual/programs.md has %d entr%s '%s' more than there are programs of that name: remove %s"
                 % (len(left), "y" if len(left) == 1 else "ies", name, "it" if len(left) == 1 else "them"))
    values = program_values()
    if [n for n, _ in values] != d.programs:
        warn("src/programs.inc and build/params.json list different programs: rebuild")
    d.program_values = values
    d.presets = preset_table()
    for n, name in enumerate(d.programs):
        row = d.presets.get(n)
        if row and row["name"] != name:
            warn("tools/presets/programs.md row %d is '%s' but program %d is '%s': rerun convert_presets.py" % (n, row["name"], n, name))

    # ---- screenshots ------------------------------------------------------------------------
    d.preview = os.path.join(PROJECT, "build", "preview")
    d.shots = {}
    for pg in d.pages:
        fname = "page_%d_%s.png" % (pg["index"] + 1, pg["name"].lower())
        path = os.path.join(d.preview, fname)
        if os.path.isfile(path):
            d.shots[pg["name"]] = path
            if os.path.getmtime(path) < pj_time - 120:
                warn("%s is older than build/params.json: run tools/make_skin.py so the picture matches" % os.path.relpath(path, PROJECT))
        else:
            errors.append("no screenshot build/preview/%s (python plugins/UNREEL/tools/make_skin.py writes them)" % fname)

    if errors:
        die(errors)
    return d


# --------------------------------------------------------------------------------------------
# Drawing: reels and screenshots
# --------------------------------------------------------------------------------------------
_uid = [0]


def uid(prefix):
    _uid[0] += 1
    return "%s%d" % (prefix, _uid[0])


def reel_svg(cx, cy, R, angle=0.0, pack=0.74):
    """A three-window metal reel with its tape pack, as SVG elements (units as the caller's viewBox)."""
    g_metal, g_pack = uid("rm"), uid("rp")
    out = ['<defs><linearGradient id="%s" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#eef0f1"/>'
           '<stop offset="0.45" stop-color="#c2c5c8"/><stop offset="0.55" stop-color="#d6d8da"/><stop offset="1" stop-color="#9a9da1"/></linearGradient>'
           '<radialGradient id="%s"><stop offset="0.3" stop-color="#5a3a2a"/><stop offset="1" stop-color="#3a2419"/></radialGradient></defs>'
           % (g_metal, g_pack)]
    out.append('<circle cx="%.2f" cy="%.2f" r="%.2f" fill="#101214"/>' % (cx, cy, R * 0.97))
    out.append('<circle cx="%.2f" cy="%.2f" r="%.2f" fill="url(#%s)"/>' % (cx, cy, R * pack, g_pack))
    # the flange: the outer disc minus three windows (even-odd)
    r1, r2 = 0.47 * R, 0.86 * R
    path = ["M %.2f %.2f a %.2f %.2f 0 1 0 %.2f 0 a %.2f %.2f 0 1 0 %.2f 0 Z" % (cx - R, cy, R, R, 2 * R, R, R, -2 * R)]
    for k in range(3):
        a0 = math.radians(angle + 120 * k - 33)
        a1 = math.radians(angle + 120 * k + 33)
        p = [(cx + r2 * math.cos(a0), cy + r2 * math.sin(a0)), (cx + r2 * math.cos(a1), cy + r2 * math.sin(a1)),
             (cx + r1 * math.cos(a1), cy + r1 * math.sin(a1)), (cx + r1 * math.cos(a0), cy + r1 * math.sin(a0))]
        path.append("M %.2f %.2f A %.2f %.2f 0 0 1 %.2f %.2f A %.2f %.2f 0 0 1 %.2f %.2f A %.2f %.2f 0 0 0 %.2f %.2f "
                    "A %.2f %.2f 0 0 1 %.2f %.2f Z"
                    % (p[0][0], p[0][1], r2, r2, p[1][0], p[1][1], (r2 - r1) / 2, (r2 - r1) / 2, p[2][0], p[2][1],
                       r1, r1, p[3][0], p[3][1], (r2 - r1) / 2, (r2 - r1) / 2, p[0][0], p[0][1]))
    out.append('<path d="%s" fill="url(#%s)" fill-rule="evenodd" stroke="#7d8084" stroke-width="%.2f"/>' % (" ".join(path), g_metal, R * 0.012))
    hr = 0.33 * R
    out.append('<circle cx="%.2f" cy="%.2f" r="%.2f" fill="#e3e4e2" stroke="#8d9094" stroke-width="%.2f"/>' % (cx, cy, hr, R * 0.012))
    for k in range(3):
        a = math.radians(angle + 60 + 120 * k)
        out.append('<circle cx="%.2f" cy="%.2f" r="%.2f" fill="#24272a"/>' % (cx + 0.62 * hr * math.cos(a), cy + 0.62 * hr * math.sin(a), 0.14 * hr))
    out.append('<circle cx="%.2f" cy="%.2f" r="%.2f" fill="#24272a"/>' % (cx, cy, 0.26 * hr))
    for k in range(3):
        a = math.radians(angle + 120 * k)
        q = 0.26 * hr
        out.append('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="#24272a" stroke-width="%.2f" stroke-linecap="round"/>'
                   % (cx, cy, cx + 1.5 * q * math.cos(a), cy + 1.5 * q * math.sin(a), q * 0.42))
    out.append('<circle cx="%.2f" cy="%.2f" r="%.2f" fill="#d9dad8"/>' % (cx, cy, 0.16 * hr))
    return "".join(out)


def brushed_svg(x, y, w, h, seed=3, lines=46):
    """A brushed-silver plate: a gradient and a few hairlines (cheap for a PDF viewer)."""
    g = uid("pl")
    out = ['<defs><linearGradient id="%s" x1="0" y1="0" x2="1" y2="0.25"><stop offset="0" stop-color="#cfd1d3"/>'
           '<stop offset="0.24" stop-color="#e2e4e5"/><stop offset="0.5" stop-color="#c4c6c8"/><stop offset="0.79" stop-color="#d8dadb"/>'
           '<stop offset="1" stop-color="#b9bbbd"/></linearGradient></defs>' % g,
           '<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" rx="%.2f" fill="url(#%s)"/>' % (x, y, w, h, min(w, h) * 0.03, g)]
    state = seed
    for k in range(lines):
        state = (state * 1103515245 + 12345) & 0x7FFFFFFF
        yy = y + 1 + (h - 2) * (state % 1000) / 1000.0
        state = (state * 1103515245 + 12345) & 0x7FFFFFFF
        op = 0.05 + 0.09 * (state % 100) / 100.0
        col = "#ffffff" if k % 2 else "#6d7073"
        out.append('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="%s" stroke-width="%.2f" opacity="%.2f"/>'
                   % (x + 1, yy, x + w - 1, yy, col, h * 0.004, op))
    return "".join(out)


def shot_html(d, path, overlay="", cls="shot"):
    """A preview picture cropped to the 1280 x 628 tab area; overlay is SVG in tab coordinates."""
    return ('<div class="%s"><img src="%s" alt=""><svg viewBox="0 0 %d %d" xmlns="http://www.w3.org/2000/svg">%s</svg></div>'
            % (cls, esc(rel(path)), TAB_W, TAB_H, overlay))


def marker_xy(mk, c):
    """Where the number of a control goes, in tab coordinates: the free corner up and to the right of
    a knob or of a key in a slot; under a key in the DECK page's key row."""
    cell = c["cell"]
    x, y, w, h = cell["box"]
    if cell["w"] == "mode":
        kx = (cell["keys"][0][0] + cell["keys"][-1][0] + cell["kw"]) / 2.0
        return kx, cell["keys"][0][1] + mk.KEY_H + 13
    if cell["w"] in ("toggle", "toggle3"):
        cx, cy = cell["center"]
        return cx + 52, cy - 34
    if cell["w"] == "key" and h < mk.SLOT_H:          # DECK's key row
        kx, ky = cell["key"]
        return kx + mk.KEY_W / 2.0, ky + mk.KEY_H + 13
    return x + w - 15, y + 15


def marker(x, y, n, r=12):
    return ('<circle cx="%.1f" cy="%.1f" r="%d" fill="#ffb23e" stroke="#0c0e0f" stroke-width="2.5"/>'
            '<text x="%.1f" y="%.1f" text-anchor="middle" font-family="D-DIN, Arial, sans-serif" font-weight="700" '
            'font-size="%d" fill="#0c0e0f">%s</text>' % (x, y, r, x, y + r * 0.42, int(r * 1.25), esc(n)))


def markers_svg(d, page):
    return "".join(marker(*marker_xy(d.mk, c), c["number"]) for blk in page["blocks"] for c in blk["controls"])


def qrange(ctrls):
    """The Q-Links a block's controls are on: from the group's first to its last control (a blank
    plate at the end of a group has no Q-Link, so it is left out of the span)."""
    qs = sorted(c["qlink"] for c in ctrls if c.get("qlink"))
    if not qs:
        return ""
    first = min(c["qlink"] - c["pos"] for c in ctrls if c.get("qlink"))
    return ("Q-LINK %d" % first) if qs[-1] == first else ("Q-LINK %d-%d" % (first, qs[-1]))


def qlink_map_html(d, pname):
    mk = d.mk
    page = [p for p in d.pages if p["name"] == pname][0]
    rects = mk.RECTS_1 if page["view"] is None else mk.RECT_BACK if page["view"] == "back" else mk.RECTS_N
    svg = []
    for blk, r in zip(page["blocks"], rects):
        x, y, w, h = (float(v) for v in r.split())
        label = qrange(blk["controls"])
        svg.append('<rect x="%.0f" y="%.0f" width="%.0f" height="%.0f" rx="10" fill="#ffb23e" fill-opacity="0.10" stroke="#ffb23e" stroke-width="4"/>'
                   % (x, y, w, h))
        pw = 172
        svg.append('<rect x="%.0f" y="%.0f" width="%d" height="32" rx="16" fill="#0c0e0f" stroke="#ffb23e" stroke-width="2.5"/>'
                   '<text x="%.0f" y="%.0f" text-anchor="middle" font-family="D-DIN, Arial, sans-serif" font-weight="700" font-size="19" '
                   'letter-spacing="1.5" fill="#ffb23e">%s</text>' % (x + 14, y - 16, pw, x + 14 + pw / 2.0, y + 6.5, esc(label)))
    cap = "The four Q-Link groups of the %s page. The knobs of a group run left to right." % pname
    return '<figure>%s<figcaption>%s</figcaption></figure>' % (shot_html(d, d.shots[pname], "".join(svg)), esc(cap))


def anatomy_html(d, lines):
    """::: anatomy: 'region | text' lines over the DECK page with its reels and meters moving."""
    mk = d.mk
    path = os.path.join(d.preview, "page_1_deck_moving.png")
    if not os.path.isfile(path):
        path = d.shots[d.pages[0]["name"]]
    (lc, mi, mo) = (mk.REEL_L, mk.METERS[0][0], mk.METERS[1][0])
    hx0, hy0, hx1, hy1 = mk.HOUSING
    bx, by, bw, bh = mk.BADGE
    regions = {
        "reels": ("circle", lc[0], lc[1], mk.REEL_RAD + 4),
        "meter-in": ("rect", mi[0] - mk.METER_W / 2 - 6, mi[1] - mk.METER_H / 2 - 6, mk.METER_W + 12, mk.METER_H + 12),
        "meter-out": ("rect", mo[0] - mk.METER_W / 2 - 6, mo[1] - mk.METER_H / 2 - 6, mk.METER_W + 12, mk.METER_H + 12),
        "heads": ("rect", hx0 - 6, hy0 - 6, hx1 - hx0 + 12, hy1 - hy0 + 30),
        "badge": ("rect", bx - 6, by - 6, bw + 12, bh + 12),
        "keys": ("rect", mk.DECK_LEFT_KEYS[3] - 8, mk.DECK_KEY_Y - 8, mk.DECK_LEFT_KEYS[5] + mk.KEY_W - mk.DECK_LEFT_KEYS[3] + 16, mk.KEY_H + 16),
        "flow": ("rect", 300, 584, 680, 24),
    }
    svg, keys = [], []
    for n, line in enumerate(l for l in lines if l.strip()):
        region, _, text = (s.strip() for s in line.partition("|"))
        if region not in regions:
            die("manual.md: ::: anatomy does not know the region '%s' (use %s)" % (region, ", ".join(regions)))
        letter = chr(ord("A") + n)
        r = regions[region]
        if r[0] == "circle":
            _, cx, cy, rr = r
            svg.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="none" stroke="#ffb23e" stroke-width="4" stroke-dasharray="14 8"/>' % (cx, cy, rr))
            tx, ty = cx + rr * 0.72, cy + rr * 0.72
        else:
            _, x, y, w, h = r
            svg.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="8" fill="none" stroke="#ffb23e" stroke-width="4" stroke-dasharray="14 8"/>'
                       % (x, y, w, h))
            tx, ty = (x - 14, y + h / 2.0) if region == "flow" else (x + w, y)
        svg.append(marker(tx, ty, letter, 15))
        keys.append('<div><b class="k">%s</b><span>%s</span></div>' % (letter, md_inline(text)))
    return '<figure>%s<div class="keys">%s</div></figure>' % (shot_html(d, path, "".join(svg)), "".join(keys))


# --------------------------------------------------------------------------------------------
# The small Markdown
# --------------------------------------------------------------------------------------------
def md_inline(s):
    s = html.escape(s, quote=False)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"<em>\1</em>", s)
    s = re.sub(r"\^([^^\n]+)\^", r'<span class="pr">\1</span>', s)      # ^NAME^: a name as printed on the screen
    return s


def keyvals(lines, where):
    out = {}
    for line in lines:
        if not line.strip():
            continue
        m = re.match(r"^([a-z]+):\s*(.*)$", line)
        if not m:
            die("manual.md: expected 'key: value' in the ::: %s block, got: %s" % (where, line))
        out[m.group(1)] = m.group(2).strip()
    return out


ICONS = {
    "knob": '<svg class="ico" viewBox="0 0 44 30"><circle cx="22" cy="15" r="11.5" fill="#141718"/><circle cx="22" cy="15" r="7" fill="#cec9bd"/>'
            '<line x1="22" y1="15" x2="22" y2="8.6" stroke="#b5522d" stroke-width="2" stroke-linecap="round"/></svg>',
    "menu": '<svg class="ico" viewBox="0 0 44 30"><circle cx="22" cy="15" r="11.5" fill="#141718"/><circle cx="22" cy="15" r="7" fill="#cec9bd"/>'
            '<line x1="22" y1="15" x2="17.5" y2="10.5" stroke="#b5522d" stroke-width="2" stroke-linecap="round"/>'
            '<g fill="#5b5f66"><circle cx="6" cy="22" r="1.4"/><circle cx="6" cy="9" r="1.4"/><circle cx="38" cy="9" r="1.4"/><circle cx="38" cy="22" r="1.4"/></g></svg>',
    "switch": '<svg class="ico" viewBox="0 0 44 30"><rect x="8" y="3" width="28" height="24" rx="3.5" fill="#3e4247"/>'
              '<rect x="12" y="7" width="20" height="5" rx="2" fill="#ffb23e"/></svg>',
    "key": '<svg class="ico" viewBox="0 0 44 30"><rect x="8" y="3" width="28" height="24" rx="3.5" fill="#3e4247"/>'
           '<rect x="12" y="7" width="20" height="5" rx="2" fill="#ffb23e"/></svg>',
    "selector": '<svg class="ico" viewBox="0 0 44 30"><g fill="#3e4247"><rect x="1" y="5" width="9.5" height="20" rx="2"/><rect x="12" y="5" width="9.5" height="20" rx="2"/>'
                '<rect x="23" y="5" width="9.5" height="20" rx="2"/><rect x="34" y="5" width="9.5" height="20" rx="2"/></g>'
                '<rect x="25" y="8" width="5.5" height="3" rx="1.2" fill="#f6f0de"/></svg>',
}
ICONS["toggle"] = ('<svg class="ico" viewBox="0 0 44 30"><circle cx="22" cy="19" r="8" fill="#c6c8cb" stroke="#5b5f66" stroke-width="1"/>'
                   '<line x1="22" y1="19" x2="22" y2="4" stroke="#8e9296" stroke-width="3" stroke-linecap="round"/><circle cx="22" cy="4" r="3" fill="#c6c8cb"/></svg>')
ICONS["toggle3"] = ICONS["toggle"]
KIND_WORD = {"toggle": "Toggle switch, two positions", "toggle3": "Toggle switch, three positions", "knob": "Knob", "menu": "Stepped knob", "switch": "Key, on / off", "key": "Key, two choices", "selector": "Four keys, one lit"}


class Book:
    def __init__(self, d):
        self.d = d
        self.chapters = []
        self.used_pages = set()
        self.has_programs = False
        self.toc_pages = {}         # destination id -> page number (from the previous print)
        self.links = set()          # the control entries other pages point at

    # ---- directives ----------------------------------------------------------------------
    def directive(self, text):
        d = self.d
        parts = text.split()
        name, args = parts[0], parts[1:]
        if name == "toc":
            return "<!--TOC-->"
        if name == "pagebreak":
            return '<div class="pb"></div>'
        if name == "controls":
            page = [p for p in d.pages if p["name"] == (args[0] if args else "")]
            if not page:
                die("manual.md: [[controls %s]] names no page (pages: %s)" % (" ".join(args), ", ".join(p["name"] for p in d.pages)))
            self.used_pages.add(args[0])
            return self.controls_html(page[0])
        if name == "programs":
            self.has_programs = True
            return self.programs_html()
        if name == "screenshot":
            pname, _, caption = " ".join(args).partition("|")
            pname = pname.strip()
            path = d.shots.get(pname) or os.path.join(d.preview, pname + ".png")
            if not os.path.isfile(path):
                die("manual.md: [[screenshot %s]] names neither a page nor a picture in build/preview/" % pname)
            cap = "<figcaption>%s</figcaption>" % md_inline(caption.strip()) if caption.strip() else ""
            return '<figure class="hero">%s%s</figure>' % (shot_html(d, path), cap)
        if name == "pages":
            rows = []
            for pg in d.pages:
                titles = []
                for blk in pg["blocks"]:
                    if blk["controls"] and blk["title"] not in titles:
                        titles.append(blk["title"])
                rows.append('<tr><td class="cap">%s</td><td>%s</td><td class="num">%d</td></tr>'
                            % (esc(pg["name"]), esc(", ".join(titles)), sum(len(b["controls"]) for b in pg["blocks"])))
            return ('<table class="pages whole"><thead><tr><th>Page</th><th>Blocks on it</th><th>Controls</th></tr></thead><tbody>%s</tbody></table>'
                    % "".join(rows))
        if name == "qlink-map":
            return qlink_map_html(d, args[0] if args else d.pages[0]["name"])
        if name == "program-qlinks":
            return self.program_qlinks_html()
        if name == "switches":
            rows, seen = [], set()
            for pg in d.pages:
                for blk in pg["blocks"]:
                    for c in blk["controls"]:
                        if c["kind"] == "switch" and c["pid"] in d.mk.STAGES and c["name"] not in seen:
                            seen.add(c["name"])
                            c = c["home"]
                            gov = [d.by_index[p]["name"] for p in d.mk.STAGES[c["pid"]][1]]
                            rows.append('<tr><td class="cap">%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'
                                        % (esc(c["caption"]), esc(c["page"]), esc(c["default"]), esc(", ".join(gov))))
            return ('<table class="switches whole"><thead><tr><th>Stage key</th><th>Page</th><th>In a new instance</th>'
                    '<th>Controls it dims while off</th></tr></thead><tbody>%s</tbody></table>' % "".join(rows))
        die("manual.md: unknown directive [[%s]]" % text)

    def program_qlinks_html(self):
        d = self.d
        if not d.program_qlinks:
            return "<p>(skins/Q-Links.json was not found when this manual was built.)</p>"
        rows = []
        for q, name in d.program_qlinks:
            c = d.where.get(name)
            rows.append('<tr><td class="no">Q-LINK %d</td><td class="cap">%s</td><td>%s</td></tr>'
                        % (q, esc(c["caption"] if c else name), esc(name)))
        half = (len(rows) + 1) // 2
        head = '<thead><tr><th>Q-Link</th><th>On the screen</th><th>Parameter</th></tr></thead>'
        return ('<div class="cols2"><table class="ql">%s<tbody>%s</tbody></table><table class="ql">%s<tbody>%s</tbody></table></div>'
                % (head, "".join(rows[:half]), head, "".join(rows[half:])))

    def programs_html(self):
        d = self.d
        idx = {p["name"]: p["index"] for p in d.built["params"]}
        stage_keys = [("Tape", "TAPE"), ("Loss", "LOSS"), ("Wow/Flutter", "W/F"), ("Tone", "TONE"), ("Compression", "COMP"),
                      ("Chew", "CHEW"), ("Degrade", "DEG"), ("Input Filters", "FILT"), ("Mid/Side", "M/S")]
        modes = d.params["Mode"]["choices"]
        rows = []
        for n, name in enumerate(d.programs):
            vals = d.program_values[n][1] if n < len(d.program_values) else []
            row = d.presets.get(n, {})
            tape_on = vals and vals[idx["Tape"]] >= 0.5
            mode = modes[int(round(vals[idx["Mode"]]))] if vals else ""
            mark = "*" if "NR8 plays as NR4" in row.get("notes", "") else ""
            mode_html = ('<span class="mode">%s%s</span>' % (esc(mode), mark)) if tape_on else '<span class="mode off">%s</span>' % esc(mode)
            chips = "".join('<i>%s</i>' % esc(short) for key, short in stage_keys if vals and vals[idx[key]] >= 0.5)
            rows.append('<tr><td class="no">%d</td><td class="name">%s<span class="pack">%s</span></td><td>%s</td>'
                        '<td class="chips">%s</td><td>%s</td></tr>'
                        % (n + 1, esc(name), esc(row.get("pack", "")), mode_html, chips, md_inline(d.program_text[n])))
        return ('<table class="programs long"><thead><tr><th>No.</th><th>Program</th><th>Mode</th><th>Stage keys lit</th>'
                '<th>What it does</th></tr></thead><tbody>%s</tbody></table>' % "".join(rows))

    def controls_html(self, page):
        d = self.d
        out = []
        for blk in page["blocks"]:
            if not blk["controls"]:
                continue
            out.append('<div class="blk"><span class="t">%s</span><span class="r"></span><span class="q">%s</span></div>'
                       % (esc(blk["title"]), esc(qrange(blk["controls"]))))
            for c in blk["controls"]:
                e = d.controls[c["name"]]
                home = c["home"]
                if home is not c:
                    # described on its own page: a short row that points there
                    dest = "ctl-" + slug(c["name"])
                    self.links.add(dest)
                    q = (" · Q-Link %d" % c["qlink"]) if c.get("qlink") else ""
                    out.append('<div class="ctl ref"><div class="meta"><div class="id"><span class="n">%d</span><span class="cap">%s</span>%s</div></div>'
                               '<div class="txt"><p><strong>%s</strong>%s. The same control as no. %d on the %s page: '
                               '<a href="#%s">its entry</a><span class="pgref" data-dest="%s"></span>.</p></div></div>'
                               % (c["number"], esc(c["caption"]), ICONS[c["kind"]], esc(c["name"]), esc(q), home["number"],
                                  esc(home["page"]), dest, dest))
                    continue
                more = ""
                for key, tag in (("listen", "LISTEN"), ("try", "TRY"), ("note", "NOTE")):
                    if e.get(key):
                        head, items = entry_parts(e[key])
                        more += '<p class="more"><span class="tag">%s</span>%s</p>%s' % (tag, md_inline(head), entry_list(items, "more"))
                rows = []
                for a in d.appear[c["name"]][::-1]:          # its own page first, then DECK
                    place = "%s \u203a %s" % (a["page"], a["block_title"])
                    if a.get("qlink"):
                        place += " \u00b7 Q-Link %d" % a["qlink"]
                    rows.append(("WHERE" if not rows else "ALSO", place, ""))
                rows += [("KIND", KIND_WORD[c["kind"]], ""), ("RANGE", c["range"], ""),
                         ("DEFAULT", c["default"], "v"), ("PARAMETER", c["name"], "")]
                dl = "".join('<dt>%s</dt><dd class="%s">%s</dd>' % (k, cls, re.sub(r"(Q-Link \d+)", r'<span class="nw">\g<1></span>', esc(v)))
                             for k, v, cls in rows)
                what_head, what_items = entry_parts(e["what"])
                out.append('<div class="ctl" id="ctl-%s"><div class="meta"><div class="id"><span class="n">%d</span><span class="cap">%s</span>%s</div>'
                           '<dl>%s</dl></div><div class="txt"><p class="what">%s</p>%s%s</div></div>'
                           % (slug(c["name"]), c["number"], esc(c["caption"]), ICONS[c["kind"]], dl,
                              md_inline(what_head), entry_list(what_items, "what"), more))
        return "".join(out)

    # ---- blocks -----------------------------------------------------------------------------
    def blocks(self, lines):
        out, para, i = [], [], 0

        def flush():
            if para:
                out.append("<p>%s</p>" % md_inline(" ".join(s.strip() for s in para)))
                del para[:]

        while i < len(lines):
            line = lines[i]
            s = line.strip()
            if not s:
                flush()
                i += 1
            elif s.startswith(":::"):
                flush()
                head = s[3:].strip()
                j = i + 1
                while j < len(lines) and lines[j].strip() != ":::":
                    j += 1
                if j >= len(lines):
                    die("manual.md: a '::: %s' block is never closed with ':::'" % head)
                body = lines[i + 1:j]
                kind, _, arg = head.partition(" ")
                if kind == "note":
                    out.append('<div class="note"><div class="nt">%s</div>%s</div>' % (md_inline(arg), self.blocks(body)))
                elif kind == "steps":
                    out.append('<div class="steps">%s</div>' % self.blocks(body))
                elif kind == "signal":
                    out.append(signal_html(self.d, body))
                elif kind == "anatomy":
                    out.append(anatomy_html(self.d, body))
                else:
                    die("manual.md: unknown block ':::%s'" % head)
                i = j + 1
            elif re.match(r"^\[\[.+\]\]$", s):
                flush()
                out.append(self.directive(s[2:-2].strip()))
                i += 1
            elif s.startswith("### "):
                flush()
                out.append("<h3>%s</h3>" % md_inline(s[4:]))
                i += 1
            elif s.startswith("## "):
                flush()
                out.append("<h2>%s</h2>" % md_inline(s[3:]))
                i += 1
            elif s.startswith("|"):
                flush()
                rows = []
                while i < len(lines) and lines[i].strip().startswith("|"):
                    rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                    i += 1
                if len(rows) < 2 or not all(re.match(r"^:?-+:?$", c) for c in rows[1]):
                    die("manual.md: a table needs a header row and a |---| row (near: %s)" % " | ".join(rows[0]))
                head = "".join("<th>%s</th>" % md_inline(c) for c in rows[0])
                body = "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % md_inline(c) for c in r) for r in rows[2:])
                out.append('<table class="%s"><thead><tr>%s</tr></thead><tbody>%s</tbody></table>'
                           % ("long" if len(rows) > 14 else "whole", head, body))
            elif re.match(r"^(- |\d+\. )", s):
                flush()
                ordered = not s.startswith("- ")
                items = []
                while i < len(lines):
                    t = lines[i].strip()
                    m = re.match(r"^(- |\d+\. )(.*)$", t)
                    if m and (m.group(1) == "- ") != ordered:
                        items.append(m.group(2))
                    elif t and items and lines[i].startswith("  "):
                        items[-1] += " " + t
                    else:
                        break
                    i += 1
                tag = "ol" if ordered else "ul"
                out.append("<%s>%s</%s>" % (tag, "".join("<li>%s</li>" % md_inline(x) for x in items), tag))
            else:
                para.append(line)
                i += 1
        flush()
        return "".join(out)

    # ---- chapters ---------------------------------------------------------------------------
    def banner(self, ch, n, total):
        reel = ('<svg class="reel" viewBox="0 0 60 60" xmlns="http://www.w3.org/2000/svg">%s</svg>'
                % reel_svg(30, 30, 29, angle=17 * n))
        num = ('<div class="num">%02d<span>/%02d</span></div>' % (n, total)) if n else '<div class="num"></div>'
        return ('<div class="banner">%s%s<div class="title">%s</div><div class="epi">%s</div><div class="rule"></div></div>'
                % (reel, num, esc(ch["title"]), md_inline(ch.get("epigraph", ""))))

    def opener(self, ch):
        d = self.d
        page = ch["page"]
        cells = []
        for blk in page["blocks"]:
            if not blk["controls"]:
                if page["view"] != "back":
                    cells.append('<div class="lg-block empty"></div>')
                continue
            inner, col = [], 0
            for c in blk["controls"]:
                while col < c["pos"]:
                    inner.append('<div class="lg-cell"></div>')
                    col += 1
                inner.append('<div class="lg-cell"><span class="n">%d</span><span class="c">%s</span><span class="d">%s</span></div>'
                             % (c["number"], esc(c["caption"]), esc(c["default"])))
                col += 1
            head = '<div class="lg-head"><span class="q">%s</span>%s</div>' % (esc(qrange(blk["controls"])), esc(blk["title"]))
            cells.append('<div class="lg-block">%s<div class="lg-cells">%s</div></div>' % (head, "".join(inner)))
        return ('<div class="opener" id="%s"><div class="pg">PAGE %d OF %d</div><div class="word">%s</div><div class="rule"></div>'
                '<div class="epi">%s</div>%s'
                '<div class="legend"><div class="lt">WHERE THINGS ARE</div>'
                '<p class="hint">The numbers on the picture are the numbers in the pages that follow. Under each name: its value in a new instance.</p>'
                '<div class="lg-grid">%s</div></div><div class="strip">UNREEL \u00b7 %s \u00b7 V%s</div></div>'
                % (ch["id"], page["index"] + 1, len(d.pages), esc(page["name"]), md_inline(ch.get("epigraph", "")),
                   shot_html(d, d.shots[page["name"]], markers_svg(d, page)), "".join(cells), esc(page["name"]), esc(d.version)))

    def cover(self, kv):
        d = self.d
        W, H = 210.0, 297.0
        svg = ['<svg class="scene" viewBox="0 0 %g %g" xmlns="http://www.w3.org/2000/svg">' % (W, H)]
        svg.append('<rect x="0" y="0" width="%g" height="%g" fill="#0c0e0f"/>' % (W, H))
        svg.append(brushed_svg(12, 18, W - 24, 92, seed=7))
        for sx, sy in ((17, 23), (W - 17, 23), (17, 105), (W - 17, 105)):
            svg.append('<circle cx="%g" cy="%g" r="1.6" fill="#8e9296"/><line x1="%g" y1="%g" x2="%g" y2="%g" stroke="#4a4d50" stroke-width="0.5"/>'
                       % (sx, sy, sx - 1.1, sy - 0.6, sx + 1.1, sy + 0.6))
        # the tape path: under both reels, over two guides and past the heads
        svg.append('<path d="M 28 92 L 66 99 L 144 99 L 182 92" fill="none" stroke="#462c20" stroke-width="0.9"/>')
        for gx in (66, 144):
            svg.append('<circle cx="%g" cy="96.5" r="3" fill="#d8d9d8" stroke="#7d8084" stroke-width="0.4"/><circle cx="%g" cy="96.5" r="1" fill="#24272a"/>' % (gx, gx))
        svg.append('<rect x="88" y="86" width="34" height="9" rx="1.2" fill="#1c1e20"/>')
        for k, lab in enumerate(("ERASE", "RECORD", "PLAY")):
            svg.append('<text x="%g" y="91.6" text-anchor="middle" font-family="D-DIN, Arial, sans-serif" font-weight="700" font-size="2" '
                       'letter-spacing="0.2" fill="#eeede6">%s</text>' % (93.5 + 11.5 * k, lab))
        svg.append(reel_svg(45, 60, 36, angle=8))
        svg.append(reel_svg(W - 45, 60, 36, angle=71))
        # the badge
        svg.append('<rect x="80" y="27" width="50" height="14" rx="1" fill="#141617" stroke="#3a3d40" stroke-width="0.4"/>'
                   '<text x="105" y="36.4" text-anchor="middle" font-family="D-DIN, Arial, sans-serif" font-weight="700" font-size="7" '
                   'letter-spacing="1.6" fill="#eeede6">UNREEL</text><line x1="88" y1="38.2" x2="122" y2="38.2" stroke="#b5522d" stroke-width="0.5"/>')
        # two meters
        for mx, lab in ((84, "INPUT"), (110, "OUTPUT")):
            svg.append('<rect x="%g" y="48" width="16" height="11" rx="1" fill="#1b1d1f"/><rect x="%g" y="49.2" width="13.6" height="8.6" rx="0.6" fill="#f0e6c4"/>'
                       '<path d="M %g 55.5 A 7 7 0 0 1 %g 55.5" fill="none" stroke="#3a3328" stroke-width="0.3"/>'
                       '<path d="M %g 52.6 A 7 7 0 0 1 %g 55.5" fill="none" stroke="#c23b22" stroke-width="0.6"/>'
                       '<line x1="%g" y1="58" x2="%g" y2="51.5" stroke="#1b1d1f" stroke-width="0.35"/>'
                       '<text x="%g" y="57.3" text-anchor="middle" font-family="D-DIN, Arial, sans-serif" font-size="1.4" fill="#3a3328">%s</text>'
                       % (mx, mx + 1.2, mx + 2.6, mx + 13.4, mx + 10.8, mx + 13.4, mx + 8, mx + 5.6 + (2.2 if lab == "OUTPUT" else 0), mx + 8, lab))
        svg.append('</svg>')
        shot = shot_html(d, d.shots[d.pages[0]["name"]], cls="shot cover-shot")
        return ('<div class="cover">%s<div class="name">UNREEL</div><div class="tag">%s</div><div class="line">%s</div>%s'
                '<div class="foot"><span>%s</span><span>VERSION %s</span></div></div>'
                % ("".join(svg), esc(kv.get("tag", "USER MANUAL")), md_inline(kv.get("line", "")), shot, esc(d.vendor), esc(d.version)))

    def toc_html(self):
        rows = []
        n = 0
        for ch in self.chapters:
            if ch.get("toc") == "-":
                continue
            if ch["kind"] == "page":
                label = '<span class="t">%s</span>' % esc(ch["title"])
            else:
                n += 1
                label = '<span class="t"><span class="cn">%02d</span>%s</span>' % (n, esc(ch["title"]))
            rows.append('<a href="#%s" class="%s">%s<span class="w">%s</span><span class="dots"></span><span class="p">%s</span></a>'
                        % (ch["id"], "pg" if ch["kind"] == "page" else "", label, md_inline(ch.get("toc", "")), self.toc_pages.get(ch["id"], "")))
        return '<div class="toc">%s</div>' % "".join(rows)

    def render(self, text):
        d = self.d
        lines = text.split("\n")
        parts, buf, i = [], [], 0
        while i < len(lines):
            m = re.match(r"^:::\s*(cover|chapter|page)\b\s*(.*)$", lines[i].strip())
            if m:
                j = i + 1
                while j < len(lines) and lines[j].strip() != ":::":
                    j += 1
                if j >= len(lines):
                    die("manual.md: the '::: %s' block is never closed with ':::'" % m.group(1))
                parts.append(("md", buf))
                buf = []
                parts.append((m.group(1), m.group(2).strip(), keyvals(lines[i + 1:j], m.group(1))))
                i = j + 1
            else:
                buf.append(lines[i])
                i += 1
        parts.append(("md", buf))

        for part in parts:
            if part[0] == "chapter":
                kv = part[2]
                for need in ("id", "title"):
                    if need not in kv:
                        die("manual.md: a ::: chapter block has no '%s:' line" % need)
                kv["kind"] = "chapter"
                self.chapters.append(kv)
            elif part[0] == "page":
                page = [p for p in d.pages if p["name"] == part[1]]
                if not page:
                    die("manual.md: '::: page %s' names no page (pages: %s)" % (part[1], ", ".join(p["name"] for p in d.pages)))
                kv = part[2]
                kv.update(kind="page", page=page[0], id="page-" + page[0]["name"].lower(), title=page[0]["name"] + " page")
                self.chapters.append(kv)
        ids = [c["id"] for c in self.chapters]
        if len(set(ids)) != len(ids):
            die("manual.md: two chapters have the same id")

        out, n, open_section = [], 0, False
        numbered = [c for c in self.chapters if c["kind"] == "chapter" and c.get("toc") != "-"]
        for part in parts:
            if part[0] == "md":
                out.append(self.blocks(part[1]))
                continue
            if open_section:
                out.append("</section>")
                open_section = False
            if part[0] == "cover":
                out.append(self.cover(part[2]))
                continue
            ch = part[2]
            if ch["kind"] == "page":
                out.append(self.opener(ch))
                out.append('<section class="after-opener">')
            else:
                num = 0
                if ch.get("toc") != "-":
                    n += 1
                    num = n
                cls = "chapter" + (" cont" if ch.get("break") == "no" else "")
                out.append('<section class="%s" id="%s">%s' % (cls, ch["id"], self.banner(ch, num, len(numbered))))
            open_section = True
        if open_section:
            out.append("</section>")

        errors = ["manual.md has no [[controls %s]]: the controls of that page would be missing" % p["name"]
                  for p in d.pages if p["name"] not in self.used_pages]
        if not self.has_programs:
            errors.append("manual.md has no [[programs]]: the program list would be missing")
        if errors:
            die(errors)
        return "".join(out)


# --------------------------------------------------------------------------------------------
# The signal path: the tape threading through the stages
# --------------------------------------------------------------------------------------------
PAGE_COLORS = {}      # page name -> color on paper (main())


def signal_html(d, lines):
    stages = []
    for line in lines:
        if not line.strip():
            continue
        f = [s.strip() for s in line.split("|")] + ["", "", ""]
        if f[1] not in PAGE_COLORS:
            die("manual.md: ::: signal stage '%s' names the page '%s', which the plugin does not have" % (f[0], f[1]))
        stages.append({"name": f[0], "page": f[1], "sub": f[2], "flags": f[3].split()})
    cols, W, mx, gap, bh, vgap, top = 5, 712.0, 58.0, 20.0, 46.0, 28.0, 8.0
    bw = (W - 2 * mx - (cols - 1) * gap) / cols
    rows = (len(stages) + cols - 1) // cols
    H = top + rows * bh + (rows - 1) * vgap + 8
    pos = []
    for i in range(len(stages)):
        r, c = divmod(i, cols)
        if r % 2:
            c = cols - 1 - c
        pos.append((mx + c * (bw + gap), top + r * (bh + vgap), r))
    tape, accent = "#462c20", "#b5522d"
    R = (bh + vgap) / 2.0
    path = ["M 30 %.1f" % (pos[0][1] + bh / 2)]
    arrows = []

    def arrow(x, y, direction):
        s = 5.0
        pts = {"r": [(x - s, y - s), (x + s, y), (x - s, y + s)], "l": [(x + s, y - s), (x - s, y), (x + s, y + s)],
               "d": [(x - s, y - s), (x, y + s), (x + s, y - s)]}[direction]
        arrows.append('<polygon points="%s" fill="%s"/>' % (" ".join("%.1f,%.1f" % p for p in pts), accent))

    arrow(mx - 12, pos[0][1] + bh / 2, "r")
    end = (0, 0, "start")
    for i, (x, y, r) in enumerate(pos):
        cy = y + bh / 2
        path.append("L %.1f %.1f" % (x + bw / 2, cy))
        if i + 1 == len(pos):
            right = r % 2 == 0
            xe = x + bw + 34 if right else x - 34
            path.append("L %.1f %.1f" % (xe, cy))
            arrow(x + bw + 12 if right else x - 12, cy, "r" if right else "l")
            end = (xe + (6 if right else -6), cy, "start" if right else "end")
        elif pos[i + 1][2] != r:
            right = r % 2 == 0
            xe = (W - mx + 10) if right else (mx - 10)
            path.append("L %.1f %.1f A %.1f %.1f 0 0 %d %.1f %.1f" % (xe, cy, R, R, 1 if right else 0, xe, cy + 2 * R))
            arrow(xe + (R if right else -R), cy + R, "d")
        else:
            nx = pos[i + 1][0]
            arrow((x + bw + nx) / 2 if nx > x else (nx + bw + x) / 2, cy, "r" if nx > x else "l")
    f_lab = "D-DIN, Arial, sans-serif"
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %g %g">' % (W, H)]
    svg.append('<path d="%s" fill="none" stroke="%s" stroke-width="4" stroke-linejoin="round" stroke-linecap="round"/>' % (" ".join(path), tape))
    svg.append('<text x="4" y="%.1f" font-family="%s" font-weight="700" font-size="10" letter-spacing="1" fill="#24272a">IN</text>'
               % (pos[0][1] + bh / 2 + 3.5, f_lab))
    svg.append('<text x="%.1f" y="%.1f" text-anchor="%s" font-family="%s" font-weight="700" font-size="10" letter-spacing="1" fill="#24272a">OUT</text>'
               % (end[0], end[1] + 3.5, end[2], f_lab))
    for st, (x, y, r) in zip(stages, pos):
        col = PAGE_COLORS[st["page"]]
        svg.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="5" fill="#ffffff" stroke="%s" stroke-width="2"/>' % (x, y, bw, bh, col))
        svg.append('<rect x="%.1f" y="%.1f" width="%.1f" height="11" rx="5" fill="%s"/><rect x="%.1f" y="%.1f" width="%.1f" height="6" fill="%s"/>'
                   % (x, y, bw, col, x, y + 5, bw, col))
        svg.append('<text x="%.1f" y="%.1f" text-anchor="middle" font-family="%s" font-weight="700" font-size="7" letter-spacing="1.2" fill="#ffffff">%s</text>'
                   % (x + bw / 2, y + 8.4, f_lab, esc(st["page"])))
        svg.append('<text x="%.1f" y="%.1f" text-anchor="middle" font-family="%s" font-weight="700" font-size="11.5" fill="#1d1f22">%s</text>'
                   % (x + bw / 2, y + 26.5, f_lab, esc(st["name"])))
        svg.append('<text x="%.1f" y="%.1f" text-anchor="middle" font-family="%s" font-size="7.6" fill="#4b4f55">%s</text>'
                   % (x + bw / 2, y + 38.5, esc(FONT_BODY_SVG), esc(st["sub"])))
        if "2x" in st["flags"]:
            svg.append('<rect x="%.1f" y="%.1f" width="20" height="11" rx="5.5" fill="#1d1f22"/>'
                       '<text x="%.1f" y="%.1f" text-anchor="middle" font-family="%s" font-weight="700" font-size="7" fill="#ffb23e">2X</text>'
                       % (x + bw - 25, y - 5.5, x + bw - 15, y + 2.6, f_lab))
    svg += arrows
    svg.append("</svg>")
    key = "".join('<span><i style="background:%s"></i>%s</span>' % (PAGE_COLORS[p["name"]], esc(p["name"])) for p in d.pages)
    key += '<span class="plain"><i class="x2">2X</i>runs at twice the sample rate (the tape: twice or four times)</span>'
    return '<div class="signal">%s</div><div class="sig-key">%s</div>' % ("".join(svg), key)


# --------------------------------------------------------------------------------------------
# Fonts
# --------------------------------------------------------------------------------------------
FONT_BODY_SVG = ""


def font_stacks():
    roles = [
        ("body", "running text", [("Roboto", ["Roboto-Regular.ttf"]), ("Segoe UI", ["segoeui.ttf"]), ("Helvetica Neue", []), ("Arial", ["arial.ttf"])], "sans-serif"),
        ("mono", "file names", [("Consolas", ["consola.ttf"]), ("Menlo", []), ("DejaVu Sans Mono", [])], "monospace"),
    ]
    dirs = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts"),
            "/usr/share/fonts", "/Library/Fonts", os.path.expanduser("~/Library/Fonts")]
    stacks, report = {}, []
    for role, use, families, generic in roles:
        stacks[role] = ", ".join('"%s"' % f for f, _ in families) + ", " + generic
        found = None
        for fam, files in families:
            if any(os.path.isfile(os.path.join(dd, fn)) for dd in dirs if dd for fn in files):
                found = fam
                break
        if found != families[0][0]:
            warn("font for %s: '%s' not found, the browser falls back (%s)" % (use, families[0][0], found or "its own default"))
        report.append("%s: %s" % (use, found or "(browser fallback)"))
    for f in ("D-DIN.ttf", "D-DIN-Bold.ttf"):
        if not os.path.isfile(os.path.join(HERE, "fonts", f)):
            die("tools/fonts/%s is missing: the headings use the skin's lettering" % f)
    report.append("headings: D-DIN (tools/fonts)")
    return stacks, report


# --------------------------------------------------------------------------------------------
# PDF (Chrome / Edge / Chromium, headless)
# --------------------------------------------------------------------------------------------
def find_browser(explicit):
    cands = [c for c in (explicit, os.environ.get("UNREEL_MANUAL_BROWSER")) if c]
    if sys.platform == "win32":
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
            if base:
                cands.append(os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"))
                cands.append(os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"))
    elif sys.platform == "darwin":
        cands += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                  "/Applications/Chromium.app/Contents/MacOS/Chromium"]
    for name in ("chrome", "google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "msedge", "microsoft-edge"):
        w = shutil.which(name)
        if w:
            cands.append(w)
    for c in cands:
        if c and os.path.isfile(c.strip('"')):
            return c.strip('"')
    die("no Chrome, Edge or Chromium found. Name one with --browser PATH; --html-only skips the PDF.")


def print_pdf(browser, html_path, pdf_path):
    profile = tempfile.mkdtemp(prefix="unreel-manual-browser-")
    tmp_pdf = pdf_path + ".tmp"
    url = "file:///" + html_path.replace(os.sep, "/").lstrip("/").replace(" ", "%20")
    try:
        last = ""
        for headless in ("--headless=new", "--headless"):
            if os.path.exists(tmp_pdf):
                os.remove(tmp_pdf)
            cmd = [browser, headless, "--disable-gpu", "--no-first-run", "--disable-extensions", "--no-pdf-header-footer",
                   "--allow-file-access-from-files", "--user-data-dir=" + profile, "--print-to-pdf=" + tmp_pdf, url]
            try:
                r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
                last = r.stdout.decode("utf-8", "replace")[-600:]
            except subprocess.TimeoutExpired:
                last = "timed out after 300 s"
            if os.path.isfile(tmp_pdf) and os.path.getsize(tmp_pdf) > 1000:
                with open(tmp_pdf, "rb") as f:
                    data = f.read()
                if data[:5] == b"%PDF-":
                    try:
                        os.replace(tmp_pdf, pdf_path)
                    except OSError as e:
                        die("cannot write %s (%s). Is the PDF open in a viewer?" % (pdf_path, e))
                    return data
        die("the browser made no PDF (%s). Its last words: %s" % (browser, last.strip() or "none"))
    finally:
        shutil.rmtree(profile, ignore_errors=True)
        if os.path.exists(tmp_pdf):
            try:
                os.remove(tmp_pdf)
            except OSError:
                pass


def pdf_pages_of_dests(data):
    """({destination name: page number}, page count) of a PDF written by Chrome. Empty on any surprise."""
    try:
        objs = {int(m.group(1)): m.group(2) for m in re.finditer(rb"(\d+) 0 obj\s*(<<.*?>>)\s*(?:stream|endobj)", data, re.S)}
        cat = [b for b in objs.values() if re.search(rb"/Type\s*/Catalog", b)][0]
        root = int(re.search(rb"/Pages (\d+) 0 R", cat).group(1))
        order = []

        def walk(n):
            body = objs[n]
            if re.search(rb"/Type\s*/Pages", body):
                for kid in re.findall(rb"(\d+) 0 R", re.search(rb"/Kids\s*\[(.*?)\]", body, re.S).group(1)):
                    walk(int(kid))
            else:
                order.append(n)

        walk(root)
        dests = {}
        m = re.search(rb"/Dests (\d+) 0 R", cat)
        if m:
            for name, page in re.findall(rb"/([^\s/\[\]<>]+)\s*\[\s*(\d+) 0 R", objs[int(m.group(1))]):
                if int(page) in order:
                    dests[name.decode("latin-1")] = order.index(int(page)) + 1
        return dests, len(order)
    except Exception:  # noqa: BLE001
        return {}, 0


# --------------------------------------------------------------------------------------------
# Checks on the finished text
# --------------------------------------------------------------------------------------------
# Active voice only. "is on", "is off" and "is open" describe states; every other participle after a
# form of "be" or "get" counts as passive, and so does a participle with an agent ("made by").
PASSIVE_OK = {"open", "on", "off", "used", "based"}
IRREGULAR = {"sent", "found", "heard", "brought", "chosen", "driven", "written", "drawn", "hidden", "lost", "led", "fed",
             "made", "done", "given", "taken", "shown", "seen", "known", "built", "held", "kept", "left", "set", "cut",
             "laid", "spread", "shut", "lit", "told", "said", "meant", "worn", "wound"}
BY_OK = {"followed by", "divided by", "multiplied by", "made by", "endorsed by"}   # the last: the unofficial notice


def style_check(plain):
    sentences = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", plain))
    for s in sentences:
        for m in re.finditer(r"\b(is|are|was|were|be|been|being|gets|get|got|getting)\s+(?:\w+ly\s+|not\s+|also\s+|still\s+)?(\w+)\b", s, re.I):
            w = m.group(2).lower()
            if (w.endswith("ed") or w in IRREGULAR) and w not in PASSIVE_OK:
                warn("style passive? '%s' in: %s" % (m.group(0), s[:170]))
        for m in re.finditer(r"\b(\w+ed|%s)\s+by\b" % "|".join(sorted(IRREGULAR)), s, re.I):
            if m.group(0).lower() not in BY_OK:
                warn("style passive? '%s' in: %s" % (m.group(0), s[:170]))
        if re.search(r"\bnot\b[^.;:]{0,60}?,?\s+but\b", s, re.I) or re.search(r"\brather than\b|\binstead of\b", s, re.I):
            warn("style not-X-but-Y? in: %s" % s[:170])
    low = plain.lower()
    for w in BRITISH:
        if w in low:
            warn("style: British spelling or word '%s' (write American English)" % w)


def checks_on_html(d, page):
    plain = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<(style|svg)\b.*?</\1>", " ", page, flags=re.S)))
    errors = []
    for word in BANNED:
        n = len(re.findall(re.escape(word), plain, re.I))
        if n:
            errors.append("the manual names '%s' %d times; it must never appear (see BANNED at the top of tools/make_manual.py)" % (word, n))
    for text in REQUIRED:
        if text.lower() not in re.sub(r"\s+", " ", plain).lower():
            errors.append("the manual must say '%s' (the port's notice, in Credits and license)" % text)
    for p in d.settings:
        if not re.search(r"(?<![\w])" + re.escape(p["name"]) + r"(?![\w])", plain):
            errors.append("the parameter name '%s' does not appear in the manual" % p["name"])
    if errors:
        die(errors)
    # the running text only: the generated tables repeat names and settings
    prose = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<(style|svg|table|dl)\b.*?</\1>", " ", page, flags=re.S)))
    style_check(prose)


# --------------------------------------------------------------------------------------------
def build_html(d, css, toc_pages):
    _uid[0] = 0
    text = re.sub(r"<!--.*?-->", "", read(os.path.join(MANUAL, "manual.md")), flags=re.S)
    values = {"version": d.version, "vendor": d.vendor, "controls": str(len(d.settings)), "pages": str(len(d.pages)),
              "programs": str(len(d.programs)), "latency_min": str(d.latency["min"]), "latency_linear": str(d.latency["linear"]),
              "latency_min_ms": "%.2f" % (d.latency["min"] / 44.1), "latency_linear_ms": "%.2f" % (d.latency["linear"] / 44.1),
              "latency_min4": str(d.latency["min4"]), "latency_linear4": str(d.latency["linear4"]),
              "latency_min4_ms": "%.2f" % (d.latency["min4"] / 44.1), "latency_linear4_ms": "%.2f" % (d.latency["linear4"] / 44.1),
              "upstream_programs": str(sum(1 for r in d.presets.values() if r.get("pack"))),
              "display_only": ", ".join(p["name"] for p in d.display_only)}

    def sub(m):
        if m.group(1) not in values:
            die("manual.md: unknown {{%s}} (known: %s)" % (m.group(1), ", ".join(sorted(values))))
        return values[m.group(1)]

    text = re.sub(r"\{\{(\w+)\}\}", sub, text)
    book = Book(d)
    book.toc_pages = toc_pages
    body = book.render(text).replace("<!--TOC-->", book.toc_html())
    body = re.sub(r'<span class="pgref" data-dest="([^"]+)"></span>',
                  lambda m: (', page %s' % toc_pages[m.group(1)]) if m.group(1) in toc_pages else "", body)
    title = "UNREEL %s User Manual" % d.version
    page = ('<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><title>%s</title>\n<meta name="author" content="%s">\n'
            '<!-- Written by tools/make_manual.py. Do not edit: change manual/*.md and run it again. -->\n'
            '<style>\n%s\n</style></head><body>\n%s\n</body></html>\n' % (esc(title), esc(d.vendor), css, body))
    return page, book


def main():
    global FONT_BODY_SVG
    ap = argparse.ArgumentParser(description="Build the UNREEL user manual (manual/UNREEL-Manual.pdf).")
    ap.add_argument("--html-only", action="store_true", help="write the HTML and skip the PDF")
    ap.add_argument("--browser", help="Chrome / Edge / Chromium executable to print with")
    args = ap.parse_args()

    d = load()
    mk = d.mk
    stacks, font_report = font_stacks()
    FONT_BODY_SVG = stacks["body"].replace('"', "'")
    colors = {"DECK": rgb(mk.OXIDE), "MOTION": "#b07a14", "LOSS": "#3f6a7d", "CONSOLE": "#4b4f55"}
    for p in d.pages:
        PAGE_COLORS[p["name"]] = colors.get(p["name"], "#4b4f55")

    tokens = {"panel": rgb(mk.PANEL), "panel_hi": rgb(mk.PANEL_HI), "panel_lo": rgb(mk.PANEL_LO), "plate": rgb(mk.PLATE),
              "cream": rgb(mk.CREAM), "muted": rgb(mk.MUTED), "oxide": rgb(mk.OXIDE), "amber": rgb(mk.AMBER),
              "ground": rgb(mk.GROUND), "tape": rgb(mk.TAPE), "vu_face": rgb(mk.VU_FACE),
              "f_body": stacks["body"], "f_mono": stacks["mono"],
              "font_regular": rel(os.path.join(HERE, "fonts", "D-DIN.ttf")), "font_bold": rel(os.path.join(HERE, "fonts", "D-DIN-Bold.ttf")),
              "footer_left": "UNREEL  \u00b7  USER MANUAL  \u00b7  V%s" % d.version}
    css = read(os.path.join(MANUAL, "manual.css"))

    def tok(m):
        if m.group(1) not in tokens:
            die("manual.css: unknown {{%s}}" % m.group(1))
        return tokens[m.group(1)]

    css = re.sub(r"\{\{(\w+)\}\}", tok, css)
    page, book = build_html(d, css, {})
    checks_on_html(d, page)
    with open(OUT_HTML, "w", encoding="utf-8", newline="\n") as f:
        f.write(page)
    print("make_manual: wrote %s" % os.path.relpath(OUT_HTML, PROJECT))

    if not args.html_only:
        browser = find_browser(args.browser)
        data = print_pdf(browser, OUT_HTML, OUT_PDF)
        pages = 0
        wanted = [ch["id"] for ch in book.chapters if ch.get("toc") != "-"] + sorted(book.links)
        known = {}
        for _ in range(3):              # the page numbers in the contents settle in a pass or two
            dests, pages = pdf_pages_of_dests(data)
            if not all(w in dests for w in wanted):
                warn("could not read every chapter's page back from the PDF: the contents list has gaps")
            new = {w: str(dests[w]) for w in wanted if w in dests}
            if new == known:
                break
            known = new
            page, book = build_html(d, css, known)
            with open(OUT_HTML, "w", encoding="utf-8", newline="\n") as f:
                f.write(page)
            data = print_pdf(browser, OUT_HTML, OUT_PDF)
        else:
            warn("the page numbers in the contents still moved after three passes: run again")
        print("make_manual: wrote %s (%d pages, %.1f MB) with %s"
              % (os.path.relpath(OUT_PDF, PROJECT), pages, os.path.getsize(OUT_PDF) / 1048576.0, browser))

    print("make_manual: version %s, %d controls on %d pages, %d programs, %d display-only parameters left out"
          % (d.version, len(d.settings), len(d.pages), len(d.programs), len(d.display_only)))
    print("make_manual: fonts: " + "; ".join(font_report))
    if WARNINGS:
        print("make_manual: %d warning(s), listed above." % len(WARNINGS))


if __name__ == "__main__":
    main()
