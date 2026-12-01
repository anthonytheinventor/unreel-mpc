"""Convert upstream's presets (AnalogTapeModel's .chowpreset files) into Coercivity's built-in programs.

Usage: python convert_presets.py <PresetConfigs dir> <params.json> <out programs.inc> <out table.md>
         [--held <dir of harness --print-values output, one <index>.txt per program>]

params.json is the reference harness's --list output (upstream's program order and parameter ranges).
Rules (port plan, section 3, and the decisions of 2026-11-30):
  1. A parameter the file does not name gets its declared default (upstream would keep whatever was
     loaded before; the port makes every program repeatable).
  2. Values outside a parameter's range are clamped, as upstream does: Dry/Wet stored as 50 to 100
     plays fully wet there, and so here; gap, spacing and thickness stored in meters clamp to their
     minimum.
  3. Mode NR8 plays as NR4 (the closest solver the port has); STN is the port's mode 3 (its list is RK2,
     RK4, NR4, STN); V1 programs are left out.
  4. Keys that are not parameters (preset, os, mix_group) are ignored, and so is a PARAM with no
     value (upstream's state loader gives such a parameter its default).
  5. Program order is upstream's, with the left-out programs removed, and "Init" (every parameter at
     its declared default) last. The order is permanent once released: projects store the number.

With --held, the table also lists every value that differs from what upstream itself holds after
loading the program into a fresh instance (which keeps the Default preset's value for a parameter the
file leaves out).
"""
import argparse
import json
import pathlib
import xml.etree.ElementTree as ET

ap = argparse.ArgumentParser()
ap.add_argument("presets")
ap.add_argument("params")
ap.add_argument("out_inc")
ap.add_argument("out_table")
ap.add_argument("--held", default=None)
args = ap.parse_args()

# Coercivity's parameter order (src/Coercivity.cpp, ParamIndex); the three display-only ones at the end
PORT_IDS = ["outgain", "ingain", "drywet", "ifilt_onoff", "ifilt_low", "ifilt_high", "ifilt_makeup",
            "tone_onoff", "h_bass", "h_treble", "h_tfreq", "comp_onoff", "comp_amt", "comp_attack",
            "comp_release", "hyst_onoff", "drive", "sat", "width", "mode", "loss_onoff", "speed", "spacing",
            "thick", "gap", "azimuth", "flutter_onoff", "rate", "depth", "wow_rate", "wow_depth", "wow_var",
            "wow_drift", "deg_point1x", "deg_onoff", "deg_depth", "deg_amt", "deg_var", "deg_env",
            "chew_onoff", "chew_depth", "chew_freq", "chew_var", "mid_side", "stereo_balance",
            "stereo_makeup"]
VIS_IDS = ["vis_reel", "vis_level_in", "vis_level_out"]
IGNORED = {"preset", "os", "mix_group"}
MODES = ["RK2", "RK4", "NR4", "NR8", "STN", "V1"]   # upstream's list
PORT_MODES = ["RK2", "RK4", "NR4", "STN"]           # Coercivity's

info = json.loads(pathlib.Path(args.params).read_text())
ranges = {p["id"]: p for p in info["parameters"]}
DEFAULTS = {i: ranges[i]["default"] for i in PORT_IDS}
DEFAULTS["h_tfreq"] = 500.0   # declared 500 (JUCE's skew round trip prints 499.999908)

files = {}
for f in sorted(pathlib.Path(args.presets).rglob("*.chowpreset")):
    root = ET.parse(f).getroot()
    # a PARAM with no value (some files have them for hyst_onoff, loss_onoff) loads as its default
    vals = {p.get("id"): float(p.get("value")) for p in root.iter("PARAM") if p.get("value") is not None}
    files.setdefault(root.get("name"), []).append((f, root.get("vendor", ""), vals))

programs, skipped, ignored_keys, missing_files, dup_notes = [], [], set(), [], []


def load_held(index):
    if not args.held:
        return {}
    f = pathlib.Path(args.held) / f"{index}.txt"
    if not f.exists():
        return {}
    return dict((k, float(v)) for k, v in (l.split("=", 1) for l in f.read_text().split() if "=" in l))


for prog in info["programs"]:
    name = prog["name"]
    if name not in files:
        missing_files.append(name)
        continue
    candidates = files[name]
    if len(candidates) > 1:
        # two files share the name (Factory and Sink both have "LoFi"); upstream loads only one.
        # Take the one whose values match what upstream holds after loading this program.
        h = load_held(prog["index"])
        def mismatch(c):
            return sum(1 for k, v in c[2].items() if k in h and abs(h[k] - v) > 1e-4 * max(1.0, abs(v))
                       and k not in ("drywet", "spacing", "thick", "gap"))
        candidates = sorted(candidates, key=mismatch)
        dup_notes.append(f"{name}: {len(files[name])} files, used {candidates[0][0].parent.name}/{candidates[0][0].name}")
    path, vendor, vals = candidates[0]
    out, notes = {}, []
    for pid in PORT_IDS:
        if pid in vals:
            v = vals[pid]
            lo, hi = ranges[pid]["min"], ranges[pid]["max"]
            if v < lo or v > hi:
                notes.append(f"{pid} {v:g} clamped to {min(max(v, lo), hi):g}")
                v = min(max(v, lo), hi)
            out[pid] = v
        else:
            out[pid] = DEFAULTS[pid]
    ignored_keys |= {k for k in vals if k not in PORT_IDS} - set(PORT_IDS)
    mode = int(round(out["mode"]))
    if mode == 5:
        skipped.append((prog["index"], name, MODES[mode]))
        continue
    if mode == 3:
        notes.append("mode NR8 plays as NR4")
        out["mode"] = 2.0
    elif mode == 4:
        out["mode"] = 3.0   # STN, the port's fourth choice
    programs.append({"upstream": prog["index"], "name": name, "vendor": vendor, "file": path.name,
                     "values": out, "notes": notes, "given": sorted(k for k in vals if k in PORT_IDS)})

init = {"upstream": None, "name": "Init", "vendor": "", "file": "", "values": dict(DEFAULTS),
        "notes": ["every parameter at its declared default"], "given": []}
programs.append(init)


def fmt(v):
    return f"{v:.9g}f" if "." in f"{v:.9g}" or "e" in f"{v:.9g}" else f"{v:.9g}.0f"


# programs.inc: addProgram calls with every plain value in Coercivity's order
lines = ["// Generated by tools/presets/convert_presets.py from AnalogTapeModel's presets (GPL-3.0).",
         "// Do not edit by hand. Program order is permanent once released.", ""]
for p in programs:
    vals = [p["values"][i] for i in PORT_IDS] + [0.0] * len(VIS_IDS)
    body = ", ".join(fmt(v) for v in vals)
    name = p["name"].replace("\\", "\\\\").replace('"', '\\"')
    lines.append(f'addProgram("{name}", {{{body}}});')
pathlib.Path(args.out_inc).write_text("\n".join(lines) + "\n")

# the review table
held = {}
if args.held:
    for p in programs:
        if p["upstream"] is None:
            continue
        f = pathlib.Path(args.held) / f"{p['upstream']}.txt"
        if f.exists():
            held[p["upstream"]] = dict(
                (k, float(v)) for k, v in (l.split("=", 1) for l in f.read_text().split() if "=" in l))

t = ["# Coercivity programs", "",
     f"{len(programs)} programs: {len(programs) - 1} converted from upstream's presets plus Init. "
     f"Left out: {', '.join(f'{n} ({m})' for _, n, m in skipped) or 'none'}.", ""]
if missing_files:
    t += [f"Upstream programs with no preset file found: {', '.join(missing_files)}.", ""]
if dup_notes:
    t += ["Names used by more than one file: " + "; ".join(dup_notes) + ".", ""]
t += [f"Keys ignored: {', '.join(sorted(ignored_keys)) or 'none'}.", "",
      "| # | Program | Pack | Upstream # | Mode | Notes | Differs from upstream's loaded values |",
      "|---|---|---|---|---|---|---|"]
for n, p in enumerate(programs):
    v = p["values"]
    diffs = []
    if p["upstream"] in held:
        h = held[p["upstream"]]
        for pid in PORT_IDS:
            if pid in h:
                hv = h[pid]
                if pid == "mode" and (hv, v[pid]) in ((3, 2), (4, 3)):   # NR8 as NR4; STN renumbered
                    continue
                if abs(hv - v[pid]) > 1e-4 * max(1.0, abs(hv)):
                    diffs.append(f"{pid} {v[pid]:g} (upstream {hv:g})")
    t.append(f"| {n} | {p['name']} | {p['vendor']} | {'' if p['upstream'] is None else p['upstream']} | "
             f"{PORT_MODES[int(round(v['mode']))]} | {'; '.join(p['notes'])} | {'; '.join(diffs)} |")
t += ["", "## Values", "", "| # | " + " | ".join(PORT_IDS) + " |", "|---|" + "---|" * len(PORT_IDS)]
for n, p in enumerate(programs):
    t.append(f"| {n} | " + " | ".join(f"{p['values'][i]:.4g}" for i in PORT_IDS) + " |")
pathlib.Path(args.out_table).write_text("\n".join(t) + "\n")
print(f"{len(programs)} programs written, {len(skipped)} left out, {len(missing_files)} without a file")
