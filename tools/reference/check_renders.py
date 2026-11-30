"""Sanity checks on a reference render set: no NaN or infinity, nothing silent that should not be,
the latency each render reported, and the dry path against its input.

Usage: python check_renders.py <signals dir> <renders dir>
"""
import json
import pathlib
import sys

import numpy as np

sig_dir, ren_dir = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
manifest = json.loads((ren_dir / "manifest.json").read_text())


def load(p):
    return np.fromfile(p, dtype=np.float32).reshape(-1, 2).astype(np.float64)


def dbfs(x):
    return 20 * np.log10(max(float(x), 1e-30))


problems = 0
latencies = {}
rows = []
for c in manifest["cases"]:
    for s in c["signals"]:
        stem = f"{c['name']}__{s}"
        y = load(ren_dir / f"{stem}.f32")
        x = load(sig_dir / f"{s}.f32")
        lat = np.loadtxt(ren_dir / f"{stem}.lat", dtype=int, ndmin=2)[:, 1]
        latencies[stem] = (int(lat.min()), int(lat.max()))
        bad = not np.all(np.isfinite(y))
        peak = np.max(np.abs(y))
        rms = np.sqrt(np.mean(y ** 2))
        silent = peak < 1e-6 and s != "impulse"
        documented = c["name"].startswith("firstprepare_")  # upstream's Degrade start-up bug
        if bad or silent or (peak > 4.0 and not documented):
            problems += 1
            print(f"PROBLEM {stem}: finite={not bad} peak {dbfs(peak):.1f} dBFS")
        rows.append((stem, dbfs(peak), dbfs(rms), dbfs(np.sqrt(np.mean(x ** 2))), latencies[stem]))

# Dry path: every stage off. Output against input moved by the reported latency.
print("\ndry path (all stages off), output - input delayed by the reported latency:")
for c in manifest["cases"]:
    if c["name"] != "dry_alloff":
        continue
    for s in c["signals"]:
        stem = f"dry_alloff__{s}"
        y = load(ren_dir / f"{stem}.f32")
        x = load(sig_dir / f"{s}.f32")
        lo, hi = latencies[stem]
        best = (0, float("inf"))
        for d in range(0, 80):
            e = y[d + 4410:] - x[4410:len(x) - d]
            r = dbfs(np.sqrt(np.mean(e ** 2))) - dbfs(np.sqrt(np.mean(x[4410:] ** 2)) + 1e-30)
            if r < best[1]:
                best = (d, r)
        print(f"  {s:22s} reported {lo}..{hi}, best match at {best[0]} samples: {best[1]:.1f} dB")

print("\nlatency ranges reported (min..max over the render), by case:")
by_case = {}
for stem, (lo, hi) in latencies.items():
    by_case.setdefault(stem.split("__")[0], set()).add((lo, hi))
for k in sorted(by_case):
    if not k.startswith("prog") or k in ("prog00", "prog01", "prog02", "prog03", "prog04", "prog05", "prog06"):
        print(f"  {k:22s} {sorted(by_case[k])}")

print("\nlevels (peak / rms out, rms in), first 7 programs and the stage cases:")
for stem, pk, r, rin, lat in rows:
    k = stem.split("__")[0]
    if not k.startswith("prog") or int(k[4:]) < 7:
        print(f"  {stem:40s} peak {pk:6.1f}  rms {r:6.1f}  (in {rin:6.1f})")

print(f"\n{len(rows)} renders, {problems} problems")
sys.exit(1 if problems else 0)
