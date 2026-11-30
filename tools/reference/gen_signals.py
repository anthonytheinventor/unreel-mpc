"""Test signals for the reference renders: interleaved stereo float32 at 44.1 kHz, no header.

Usage: python3 gen_signals.py <out dir>
Every signal is deterministic (fixed seeds), so the files can be rebuilt bit for bit.
"""
import pathlib
import sys

import numpy as np
from scipy.signal import resample_poly

FS = 44100
out = pathlib.Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)


def db(x):
    return 10 ** (x / 20)


def save(name, left, right=None):
    right = left if right is None else right
    st = np.stack([left, right], axis=1).astype(np.float32)
    st.tofile(out / f"{name}.f32")
    print(f"{name}: {len(left) / FS:.1f} s, peak {20 * np.log10(np.max(np.abs(st)) + 1e-30):.1f} dBFS")


t4 = np.arange(4 * FS) / FS
save("sine1k_m6", db(-6) * np.sin(2 * np.pi * 1000 * t4))
save("sine100_m12", db(-12) * np.sin(2 * np.pi * 100 * t4))
save("sine5k_m12", db(-12) * np.sin(2 * np.pi * 5000 * t4))

# Stereo difference: 440 Hz left, 660 Hz right (mid/side and stereo stages).
save("stereo_440_660_m12", db(-12) * np.sin(2 * np.pi * 440 * t4), db(-12) * np.sin(2 * np.pi * 660 * t4))

# Log sweep 20 Hz to 20 kHz over 6 s at -12 dBFS.
t6 = np.arange(6 * FS) / FS
f0, f1, T = 20.0, 20000.0, 6.0
k = np.log(f1 / f0)
save("sweep_m12", db(-12) * np.sin(2 * np.pi * f0 * T / k * (np.exp(t6 / T * k) - 1)))

# White noise at -20 dB rms, decorrelated channels.
rng = np.random.default_rng(1)
nl, nr = rng.standard_normal(4 * FS), rng.standard_normal(4 * FS)
save("noise_m20", db(-20) * nl, db(-20) * nr)

# Drum-like bursts made at 44.1 kHz: decaying noise plus a pitched thump every 0.5 s, -6 dBFS peaks.
rng = np.random.default_rng(2)
x = np.zeros(4 * FS)
for i, start in enumerate(range(0, len(x) - FS // 2, FS // 2)):
    n = np.arange(FS // 2)
    env = np.exp(-n / (0.03 * FS if i % 2 else 0.08 * FS))
    thump = np.sin(2 * np.pi * (60 + 120 * np.exp(-n / (0.01 * FS))) * n / FS)
    x[start:start + len(n)] += env * (0.6 * thump + 0.4 * rng.standard_normal(len(n)))
x = resample_poly(resample_poly(x, 2, 1), 1, 2)  # gentle band-limit, as the spike's drums
x *= db(-6) / np.max(np.abs(x))
save("drums_m6", x)

# Impulse at 0.1 s, then silence (latency and linear-stage responses).
imp = np.zeros(2 * FS)
imp[int(0.1 * FS)] = 0.5
save("impulse", imp)

# Burst then silence: tails, noise floors and random stages with no input.
b = np.zeros(3 * FS)
b[:FS] = db(-12) * np.sin(2 * np.pi * 220 * np.arange(FS) / FS)
save("burst_then_silence", b)
