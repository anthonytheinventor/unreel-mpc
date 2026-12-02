"""Compare UNREEL's renders with upstream's reference renders, case by case.

Usage (Windows python with numpy; render_port and the reference harness built in WSL):
    python compare_stage.py <render_port in WSL> <signals dir> <renders dir> <case prefix> [...]
        [--harness HARNESS_IN_WSL] [--margin DB] [--limit DB] [--out DIR] [--skip SECONDS]
        [--port-arg=OPTION ...]

For every reference case whose name starts with one of the prefixes, renders the same signals with the
same settings through the port (same block size as the reference set) and prints the difference:
error RMS against the reference's RMS over the whole render and after --skip seconds (the start-up
ramps), and the peak error.

The tape model is sensitive to the last bit of its input: upstream itself, given its input changed by
one part in 2^23, moves by about -73 dB (a slow drift below 60 Hz that the DC blocker shapes). No port
can match it closer than that. With --harness, each case is also rendered through upstream with the
input nudged that much ("floor"), and a case passes when the port's "after" figure is within --margin
(default 3 dB) of upstream's own floor, or below --exact (default -120 dB, where only rounding is
left). Program cases (upstream's presets) need --harness: the values upstream holds after loading a
program are read from it and given to the port; programs in NR8 or V1 mode are skipped, since the
port does not have those modes (an upstream STN program's mode 4 lands on the port's STN, choice 3). Without --harness a case passes below --limit (default -90 dB).
Exit code 1 if any case fails.
"""
import argparse
import json
import os
import pathlib
import subprocess
import sys

import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("port")
ap.add_argument("signals")
ap.add_argument("renders")
ap.add_argument("prefixes", nargs="+")
ap.add_argument("--harness", default=None, help="upstream RenderHarness (WSL path): measure the floor")
ap.add_argument("--margin", type=float, default=3.0)
ap.add_argument("--exact", type=float, default=-120.0, help="below this a case passes whatever the floor")
ap.add_argument("--limit", type=float, default=-90.0)
ap.add_argument("--out", default=None)
ap.add_argument("--skip", type=float, default=0.1)
ap.add_argument("--port-arg", action="append", default=[], help="extra render_port option (repeatable)")
args = ap.parse_args()

sig_dir, ren_dir = pathlib.Path(args.signals), pathlib.Path(args.renders)
out_dir = pathlib.Path(args.out) if args.out else ren_dir.parent / "port_renders"
out_dir.mkdir(parents=True, exist_ok=True)
manifest = json.loads((ren_dir / "manifest.json").read_text())
block = manifest["block"]
env = {**os.environ, "MSYS_NO_PATHCONV": "1", "CHOWTAPE_TEST_SEED": str(manifest["seed"]),
       "WSLENV": "CHOWTAPE_TEST_SEED"}


def wsl_path(p):
    p = str(pathlib.Path(p).resolve()).replace("\\", "/")
    return "/mnt/" + p[0].lower() + p[2:]


def load(p):
    return np.fromfile(p, dtype=np.float32).reshape(-1, 2).astype(np.float64)


def db(x):
    return 20 * np.log10(max(float(x), 1e-30))


def rel(err, ref):
    return db(np.sqrt(np.mean(err ** 2))) - db(np.sqrt(np.mean(ref ** 2)) + 1e-30)


NUDGE = np.float32(1.0 + 2.0 ** -23)
UPSTREAM_ONLY = {"os_render_factor", "os_render_mode", "os_render_like_realtime", "mix_group"}


def to_port(k, v):
    """An upstream value as the port takes it: upstream's os_factor counts 1x, 2x, 4x, 8x, 16x; the
    port's counts 2x, 4x."""
    if k == "os_factor":
        return str(min(max(int(round(float(v))) - 1, 0), 1))
    return v

failed = 0
skip = int(args.skip * 44100)
print(f"{'render':44s} {'all':>7s} {'after':>7s} {'peak':>7s} {'floor':>7s}"
      "  (error RMS re reference RMS, dB; peak re peak; floor: upstream vs itself, nudged)")
for c in manifest["cases"]:
    if not any(c["name"].startswith(p) for p in args.prefixes):
        continue
    if c["base"].get("single_prepare"):
        continue
    sets = ",".join(f"{k}={v}" for k, v in c["settings"].items())
    port_sets = ",".join(f"{k}={to_port(k, v)}" for k, v in c["settings"].items())
    if "program" in c["base"]:
        # a program: every value upstream holds after loading it, for the parameters the port has
        if not args.harness:
            continue
        hv = ["wsl", "-e", args.harness, "--render", f"--in={wsl_path(sig_dir / (c['signals'][0] + '.f32'))}",
              "--out=/tmp/unreel_values.f32", "--block=64", "--print-values", f"--program={c['base']['program']}"]
        held = dict(l.split("=", 1) for l in subprocess.run(hv, check=True, env=env, capture_output=True,
                                                             text=True).stdout.split() if "=" in l)
        if float(held.get("mode", 0)) in (3.0, 5.0):   # NR8 (played as NR4 by the port) and V1
            print(f"{c['name']:44s} skipped: mode {['RK2', 'RK4', 'NR4', 'NR8', 'STN', 'V1'][int(float(held['mode']))]}")
            continue
        port_sets = ",".join(f"{k}={to_port(k, v)}" for k, v in held.items() if k not in UPSTREAM_ONLY)
    elif args.harness and sets:
        # the values upstream's processor actually holds for these settings (skewed knobs can land a
        # float step away from the typed value), passed to the port as they are
        hv = ["wsl", "-e", args.harness, "--render", f"--in={wsl_path(sig_dir / (c['signals'][0] + '.f32'))}",
              "--out=/tmp/unreel_values.f32", "--block=64", "--print-values", f"--set={sets}"]
        if c["base"].get("defaults"):
            hv.append("--defaults")
        held = dict(l.split("=", 1) for l in subprocess.run(hv, check=True, env=env, capture_output=True,
                                                             text=True).stdout.split() if "=" in l)
        port_sets = ",".join(f"{k}={to_port(k, held.get(k, v))}" for k, v in c["settings"].items())
    for s in c["signals"]:
        stem = f"{c['name']}__{s}"
        out = out_dir / f"{stem}.f32"
        cmd = ["wsl", "-e", args.port, f"--in={wsl_path(sig_dir / (s + '.f32'))}",
               f"--out={wsl_path(out)}", f"--block={block}"]
        if port_sets:
            cmd.append(f"--set={port_sets}")
        cmd.append(f"--seed={manifest['seed']}")
        if c["base"].get("defaults"):
            cmd.append("--defaults")
        cmd += args.port_arg
        subprocess.run(cmd, check=True, env=env)
        # the last 64 frames are left out: --align shifts the port's render by its padding
        y, ref = load(out)[:-64], load(ren_dir / f"{stem}.f32")[:-64]
        e = y - ref
        a, b = rel(e, ref), rel(e[skip:], ref[skip:])
        pk = db(np.max(np.abs(e))) - db(np.max(np.abs(ref)) + 1e-30)

        floor_txt, ok = "", b <= args.limit
        if args.harness:
            nudged_in = out_dir / f"{s}__nudged.f32"
            if not nudged_in.exists():
                (np.fromfile(sig_dir / f"{s}.f32", dtype=np.float32) * NUDGE).astype(np.float32).tofile(nudged_in)
            nudged_out = out_dir / f"{stem}__upstream_nudged.f32"
            hcmd = ["wsl", "-e", args.harness, "--render", f"--in={wsl_path(nudged_in)}",
                    f"--out={wsl_path(nudged_out)}", f"--block={block}"]
            if manifest.get("prepareTwice", True):
                hcmd.append("--prepare-twice")
            if c["base"].get("defaults"):
                hcmd.append("--defaults")
            if "program" in c["base"]:
                hcmd.append(f"--program={c['base']['program']}")
            if sets:
                hcmd.append(f"--set={sets}")
            subprocess.run(hcmd, check=True, env=env, capture_output=True)
            f = rel((load(nudged_out)[:-64] / float(NUDGE) - ref)[skip:], ref[skip:])
            floor_txt = f"{f:7.1f}"
            ok = b <= f + args.margin or b <= args.exact
        failed += 0 if ok else 1
        print(f"{stem:44s} {a:7.1f} {b:7.1f} {pk:7.1f} {floor_txt:>7s}{'' if ok else '  <-- FAIL'}")

rule = f"within {args.margin:g} dB of upstream's floor or below {args.exact:g} dB" if args.harness else f"below {args.limit:g} dB"
print(f"\n{failed} failed (pass: 'after {args.skip:g} s' {rule})")
sys.exit(1 if failed else 0)
