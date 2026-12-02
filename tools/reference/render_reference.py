"""Render the reference set through upstream's processor (RenderHarness).

Usage: python3 render_reference.py <RenderHarness> <signals dir> <out dir> [--seed N] [--block N]
                                  [--only PREFIX ...]
--only renders just the cases whose names start with a prefix, and adds them to an existing manifest.

Writes <out dir>/<case>__<signal>.f32 (interleaved stereo float32, 44.1 kHz), a latency log per
render, params.json (the harness's --list), and manifest.json describing every case: program or
defaults, the parameter settings, seed and block size. Renders call prepareToPlay twice (as many
hosts do) so upstream's Degrade start-up bug does not show; firstprepare_* cases keep one prepare.
Every juce::Random is seeded (CHOWTAPE_TEST_SEED), so a rerun reproduces the files bit for bit.
"""
import argparse
import concurrent.futures
import json
import os
import pathlib
import subprocess

ap = argparse.ArgumentParser()
ap.add_argument("harness")
ap.add_argument("signals")
ap.add_argument("out")
ap.add_argument("--seed", type=int, default=1)
ap.add_argument("--block", type=int, default=64)
ap.add_argument("--single-prepare", action="store_true",
                help="one prepareToPlay, as upstream on a fresh instance (shows its Degrade start-up bug)")
ap.add_argument("--only", nargs="+", default=None, help="render only cases with these name prefixes")
args = ap.parse_args()

out = pathlib.Path(args.out)
out.mkdir(parents=True, exist_ok=True)
sig = pathlib.Path(args.signals)
env = dict(os.environ, CHOWTAPE_TEST_SEED=str(args.seed))

subprocess.run([args.harness, f"--list={out / 'params.json'}"], check=True, env=env)
info = json.loads((out / "params.json").read_text())
ids = {p["id"]: p for p in info["parameters"]}
programs = {p["name"]: p["index"] for p in info["programs"]}
mode_choices = ids["mode"].get("choices", [])

ONOFF = ["ifilt_onoff", "tone_onoff", "comp_onoff", "hyst_onoff", "loss_onoff", "flutter_onoff",
         "deg_onoff", "chew_onoff"]
ALL_OFF = {k: 0 for k in ONOFF} | {"mid_side": 0}

LINEAR = ["impulse", "sweep_m12", "noise_m20"]
NONLIN = ["sine1k_m6", "sine100_m12", "sine5k_m12", "drums_m6", "noise_m20", "sweep_m12"]
RANDOM = ["sine1k_m6", "burst_then_silence", "noise_m20"]
ALL_SIGNALS = sorted(p.stem for p in sig.glob("*.f32"))

cases = []  # (name, base, settings, signals)


def case(name, base, settings, signals):
    cases.append((name, base, settings, signals))


# A. Upstream's programs: Default and the Factory presets, plus every other program on drums.
for name, idx in programs.items():
    # Programs 0-6 are upstream's Default and Factory presets; the pack presets get drums only.
    sigs = ["drums_m6", "sine1k_m6", "noise_m20", "sweep_m12"] if idx < 7 else ["drums_m6"]
    case(f"prog{idx:02d}", {"program": idx}, {}, sigs)

# B. Parameter defaults.
case("defaults", {"defaults": True}, {}, ALL_SIGNALS)

# C. Each stage alone, from parameter defaults with every stage off.
case("dry_alloff", {"defaults": True}, ALL_OFF, ALL_SIGNALS)
case("gains", {"defaults": True}, ALL_OFF | {"ingain": -6, "outgain": 3}, ["sine1k_m6", "noise_m20"])
case("midside", {"defaults": True}, ALL_OFF | {"mid_side": 1, "stereo_balance": 0.5},
     ["stereo_440_660_m12", "noise_m20"])
case("midside_nomakeup", {"defaults": True},
     ALL_OFF | {"mid_side": 1, "stereo_balance": -0.5, "stereo_makeup": 0}, ["stereo_440_660_m12"])
case("ifilt", {"defaults": True}, ALL_OFF | {"ifilt_onoff": 1, "ifilt_low": 200, "ifilt_high": 8000}, LINEAR)
case("ifilt_makeup", {"defaults": True},
     ALL_OFF | {"ifilt_onoff": 1, "ifilt_low": 200, "ifilt_high": 8000, "ifilt_makeup": 1}, LINEAR)
case("tone", {"defaults": True},
     ALL_OFF | {"tone_onoff": 1, "h_bass": 0.5, "h_treble": -0.5, "h_tfreq": 800}, LINEAR)
# Tone in and tone out cancel when nothing between them is nonlinear, so tone is also rendered
# around the tape stage.
case("tone_tape", {"defaults": True},
     ALL_OFF | {"tone_onoff": 1, "hyst_onoff": 1, "h_bass": 0.5, "h_treble": -0.5, "h_tfreq": 800}, NONLIN)
case("comp", {"defaults": True},
     ALL_OFF | {"comp_onoff": 1, "comp_amt": 6, "comp_attack": 5, "comp_release": 200}, NONLIN)
for mi, mname in enumerate(mode_choices):
    if mname in ("RK2", "RK4", "NR4", "STN"):
        case(f"hyst_{mname}", {"defaults": True}, ALL_OFF | {"hyst_onoff": 1, "mode": mi}, NONLIN)
        case(f"hyst_{mname}_hot", {"defaults": True},
             ALL_OFF | {"hyst_onoff": 1, "mode": mi, "drive": 0.9, "sat": 0.8, "width": 0.2},
             ["sine1k_m6", "drums_m6"])
# Linear Phase oversampling (os_mode 1) around the tape stage, and with the stages whose latency adds
# up, half wet, to check the dry delay and the latency.
for mi, mname in enumerate(mode_choices):
    if mname in ("RK2", "RK4", "NR4", "STN"):
        case(f"hyst_{mname}_lin", {"defaults": True}, ALL_OFF | {"hyst_onoff": 1, "mode": mi, "os_mode": 1}, NONLIN)
case("chain_lin_half", {"defaults": True},
     ALL_OFF | {"hyst_onoff": 1, "loss_onoff": 1, "comp_onoff": 1, "comp_amt": 6, "os_mode": 1, "drywet": 0.5},
     ["sine1k_m6", "drums_m6"])
# 4x oversampling (upstream's os_factor 2: its choices are 1x, 2x, 4x, 8x, 16x), Min Phase and
# Linear Phase, and the chain half wet for the dry delay and the latency.
for mi, mname in enumerate(mode_choices):
    if mname in ("RK2", "RK4", "NR4", "STN"):
        case(f"hyst_{mname}_4x", {"defaults": True}, ALL_OFF | {"hyst_onoff": 1, "mode": mi, "os_factor": 2}, NONLIN)
        case(f"hyst_{mname}_4x_lin", {"defaults": True},
             ALL_OFF | {"hyst_onoff": 1, "mode": mi, "os_factor": 2, "os_mode": 1}, NONLIN)
        case(f"hyst_{mname}_4x_hot", {"defaults": True},
             ALL_OFF | {"hyst_onoff": 1, "mode": mi, "os_factor": 2, "drive": 0.9, "sat": 0.8, "width": 0.2},
             ["sine1k_m6", "drums_m6"])
case("chain_4x_half", {"defaults": True},
     ALL_OFF | {"hyst_onoff": 1, "loss_onoff": 1, "comp_onoff": 1, "comp_amt": 6, "os_factor": 2, "drywet": 0.5},
     ["sine1k_m6", "drums_m6"])
case("chain_4x_lin_half", {"defaults": True},
     ALL_OFF | {"hyst_onoff": 1, "loss_onoff": 1, "comp_onoff": 1, "comp_amt": 6, "os_factor": 2, "os_mode": 1,
                "drywet": 0.5},
     ["sine1k_m6", "drums_m6"])
case("loss", {"defaults": True}, ALL_OFF | {"loss_onoff": 1}, LINEAR)
case("loss_worn", {"defaults": True},
     ALL_OFF | {"loss_onoff": 1, "speed": 7.5, "spacing": 5, "thick": 10, "gap": 5, "azimuth": 30}, LINEAR)
case("flutter", {"defaults": True},
     ALL_OFF | {"flutter_onoff": 1, "depth": 0.5, "rate": 0.3}, RANDOM)
case("wow", {"defaults": True},
     ALL_OFF | {"flutter_onoff": 1, "wow_depth": 0.5, "wow_rate": 0.25, "wow_var": 0.5, "wow_drift": 0.5},
     RANDOM)
case("degrade", {"defaults": True},
     ALL_OFF | {"deg_onoff": 1, "deg_depth": 0.5, "deg_amt": 0.5, "deg_var": 0.5, "deg_env": 0.3}, RANDOM)
case("degrade_point1x", {"defaults": True},
     ALL_OFF | {"deg_onoff": 1, "deg_point1x": 1, "deg_depth": 0.5, "deg_amt": 0.5, "deg_var": 0.5}, RANDOM)
case("chew", {"defaults": True},
     ALL_OFF | {"chew_onoff": 1, "chew_depth": 0.5, "chew_freq": 0.5, "chew_var": 0.5}, RANDOM)
# Upstream's Degrade start-up bug on a fresh instance (one prepare), kept as documentation.
case("firstprepare_prog34", {"program": programs.get("Sub Beef", 34), "single_prepare": True}, {}, ["drums_m6"])
case("drywet_half_tape", {"defaults": True}, ALL_OFF | {"hyst_onoff": 1, "drywet": 0.5}, ["sine1k_m6", "drums_m6"])

unknown = sorted({k for _, _, s, _ in cases for k in s} - set(ids))
if unknown:
    raise SystemExit(f"unknown parameter ids: {unknown}")


def run(job):
    name, base, settings, signal = job
    stem = f"{name}__{signal}"
    cmd = [args.harness, "--render", f"--in={sig / (signal + '.f32')}", f"--out={out / (stem + '.f32')}",
           f"--block={args.block}", f"--latency-log={out / (stem + '.lat')}"]
    if not (args.single_prepare or base.get("single_prepare")):
        cmd.append("--prepare-twice")
    if "program" in base:
        cmd.append(f"--program={base['program']}")
    if base.get("defaults"):
        cmd.append("--defaults")
    if settings:
        cmd.append("--set=" + ",".join(f"{k}={v}" for k, v in settings.items()))
    r = subprocess.run(cmd, env=env, capture_output=True, text=True)
    return stem, r.returncode, (r.stdout + r.stderr).strip().splitlines()[-1:]


if args.only:
    cases = [c for c in cases if any(c[0].startswith(p) for p in args.only)]
jobs = [(n, b, s, g) for n, b, s, sigs in cases for g in sigs]
failed = 0
with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
    for stem, rc, tail in ex.map(run, jobs):
        if rc != 0:
            failed += 1
            print("FAIL", stem, tail)

manifest = {
    "upstream": "AnalogTapeModel 604372e (2.11.4)",
    "seed": args.seed,
    "block": args.block,
    "prepareTwice": not args.single_prepare,
    "sampleRate": 44100,
    "format": "interleaved stereo float32",
    "cases": [{"name": n, "base": b, "settings": s, "signals": g} for n, b, s, g in cases],
}
if args.only and (out / "manifest.json").exists():
    old = json.loads((out / "manifest.json").read_text())
    names = {c["name"] for c in manifest["cases"]}
    manifest["cases"] = [c for c in old["cases"] if c["name"] not in names] + manifest["cases"]
(out / "manifest.json").write_text(json.dumps(manifest, indent=1))
print(f"{len(jobs) - failed} of {len(jobs)} renders written to {out}")
raise SystemExit(1 if failed else 0)
