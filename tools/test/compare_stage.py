"""Compare Coercivity's renders with upstream's reference renders, case by case.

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
(default 3 dB) of upstream's own floor. Without --harness a case passes below --limit (default -90 dB).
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
failed = 0
skip = int(args.skip * 44100)
print(f"{'render':44s} {'all':>7s} {'after':>7s} {'peak':>7s} {'floor':>7s}"
      "  (error RMS re reference RMS, dB; peak re peak; floor: upstream vs itself, nudged)")
for c in manifest["cases"]:
    if not any(c["name"].startswith(p) for p in args.prefixes):
        continue
    if "program" in c["base"] or c["base"].get("single_prepare"):
        continue
    sets = ",".join(f"{k}={v}" for k, v in c["settings"].items())
    for s in c["signals"]:
        stem = f"{c['name']}__{s}"
        out = out_dir / f"{stem}.f32"
        cmd = ["wsl", "-e", args.port, f"--in={wsl_path(sig_dir / (s + '.f32'))}",
               f"--out={wsl_path(out)}", f"--block={block}"]
        if sets:
            cmd.append(f"--set={sets}")
        cmd += args.port_arg
        subprocess.run(cmd, check=True, env=env)
        y, ref = load(out), load(ren_dir / f"{stem}.f32")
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
            if sets:
                hcmd.append(f"--set={sets}")
            subprocess.run(hcmd, check=True, env=env, capture_output=True)
            f = rel((load(nudged_out) / float(NUDGE) - ref)[skip:], ref[skip:])
            floor_txt = f"{f:7.1f}"
            ok = b <= f + args.margin
        failed += 0 if ok else 1
        print(f"{stem:44s} {a:7.1f} {b:7.1f} {pk:7.1f} {floor_txt:>7s}{'' if ok else '  <-- FAIL'}")

rule = f"within {args.margin:g} dB of upstream's floor" if args.harness else f"below {args.limit:g} dB"
print(f"\n{failed} failed (pass: 'after {args.skip:g} s' {rule})")
sys.exit(1 if failed else 0)
