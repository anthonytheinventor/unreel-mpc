# Reference renders from upstream

UNREEL is tested against renders from upstream's own processor (AnalogTapeModel 2.11.4, commit
604372e). These tools build that processor with a small render harness and render a fixed set of
cases. Nothing here ships in the plugin.

| File | What it does |
|---|---|
| `build_reference.sh <work dir>` | Clones upstream at 604372e with its submodules, applies `apply_patches.py`, builds `ChowTapeModel_RenderHarness` (Linux, CMake, Ninja) and prints its path |
| `apply_patches.py` | Reference-build-only patches: fixed `juce::Random` seeds when `CHOWTAPE_TEST_SEED` is set, the update check compiled out, the harness added to the build |
| `RenderHarness.cpp`, `CMakeLists.txt` | The harness: `--list` (parameters, programs, latency), `--render` (raw stereo float32 in and out, fixed block size) and `--os-coeffs` (the 2x filter coefficients: Min Phase for the hysteresis and compressor stages, which `src/oversampler2x.h` uses, and Linear Phase, which `src/oversampler2x_fir.h` uses; for 4x, the second stage's designs and the 4x latencies) |
| `gen_signals.py <dir>` | The test signals (sines, a sweep, noise, drum bursts, an impulse, a burst then silence) |
| `render_reference.py <harness> <signals> <out>` | The reference set: upstream's 94 programs, parameter defaults, each stage alone, the tape stage with Linear Phase and with 4x oversampling (`os_factor` 2), the dry path, gains, mid/side, half-wet cases; writes `manifest.json` and a latency log per render; `--only PREFIX ...` renders just those cases and adds them to the manifest |

On Ubuntu 24.04 with GCC 13, JUCE at upstream's pin needs `<utility>` and `<cstdint>` forced in
(`build_reference.sh` does this through `CXXFLAGS`).

## Seeds

With `CHOWTAPE_TEST_SEED=S`, each default-constructed `juce::Random` gets the seed `S * 1000 + n`,
where n counts them in construction order. In a render (one processor, stereo, prepared once), n is:

| n | Owner | Used for |
|---|---|---|
| 0 | a JUCE static, before the processor | not audio |
| 1 | `DegradeProcessor::random` | degrade filter frequency and gain variance per re-cook |
| 2 | `ChewProcessor::random` | chew timing and power |
| 3 | `OHProcess::noiseGen` (chowdsp::Noise, Normal) | the wow Ornstein-Uhlenbeck noise (`WowProcess` declares `ohProc` before `driftRand`) |
| 4 | `WowProcess::driftRand` | the wow drift frequency per block |
| 5 | `MixGroupsController` | not audio |
| 6, 7 | `DegradeNoise` left, right (created in `prepareToPlay`) | degrade noise |

`CHOWTAPE_TEST_SEED_TRACE=1` prints a backtrace for each seed (resolve with `addr2line`).

## Facts from the harness (2026-11-30)

- 52 parameters upstream: the 46 the port keeps, plus `os_factor`, `os_mode`, `os_render_factor`,
  `os_render_mode`, `os_render_like_realtime` and `mix_group`. Upstream's own order starts with
  `ingain`, then `outgain`; the port puts `outgain` first (parameter 0) and keeps every id.
- The constructor loads upstream's Default preset: Mode reads NR4 and Speed 15 ips although their
  declared defaults are RK2 and 30 ips. `--defaults` gives the declared defaults.
- Programs 0 to 6 are Default and the six Factory presets; 94 programs in all.
- Latency after `prepareToPlay` at 44.1 kHz with the Default preset: 37 samples (loss 32,
  hysteresis 5). Compression alone reports 4.
- The reference set (seed 1, blocks of 64): 203 renders, bit for bit the same on a rerun; with seed
  2 only the cases with wow, degrade or chew change. The dry path with every stage off is the input
  exactly, with no delay.

## Upstream's Degrade start-up bug

`DegradeProcessor::prepareToPlay` calls `cookParams()`, which sets the level detector's attack and
release, before `levelDetector.prepare()` sets the detector's sample-rate factor. On an instance's
first prepare both time constants come out negative (1 - exp(1 / ms)), so the envelope follower
grows exponentially until the next re-cook 2048 samples later. Whenever Degrade is on with Envelope
above 0, the output's final safety check clears the blocks that pass 100 and lets through the
decaying tail: the factory pack preset "Sub Beef" on drums at -6 dBFS peaks is muted for about
0.1 s, then peaks at +38.7 dBFS. `cookParams()` runs only while Degrade is on, so by the same code
path an instance loaded with Degrade off keeps the negative constants until Degrade is switched on
and its first re-cook comes. A second `prepareToPlay` (many hosts call it twice) hides it.

The reference set therefore calls `prepareToPlay` twice (`--prepare-twice`; the harness's second
prepare also consumes Degrade's random draws a second time, which the port's seeded test must
match). `firstprepare_prog34` keeps one prepare to document the bug. UNREEL computes the
detector's time constants correctly from the start.
