# Tests against upstream

These tools render audio through UNREEL's own code on a desktop and compare it with the reference
renders made by `tools/reference` from upstream's processor. Nothing here ships in the plugin.

| File | What it does |
|---|---|
| `render_port.cpp` | Renders a raw stereo float32 file through the plugin class (no VST host), with parameters set by id, a chosen block size, and `--upstream-startup` to imitate the 50 ms gain ramps upstream's mid/side stage applies at the start |
| `compare_stage.py` | Renders the reference cases whose names start with the given prefixes and prints the error against upstream; with `--harness` it also measures upstream's own floor and passes a case within 3 dB of it |
| `cbhost.c` | A host that logs the plugin's calls at real-time pace: the latency the plugin reports, and when it tells the host of a change |
| `cbsync.c` | A host with a tempo: checks the wow and flutter sync menus step by step |

## Build

On Linux or WSL, from the plugin folder:

```
g++ -std=c++17 -O2 -I ../../framework -I src tools/test/render_port.cpp -o render_port
```

For the 32-bit MPC code path (NEON), the same source builds with
`zig c++ -O2 -std=c++17 -target arm-linux-musleabihf -mcpu=cortex_a17 -static ...` and runs under
`qemu-arm`.

## The floor

The tape model is sensitive to the last bit of its input. Upstream, given its own input changed by one
part in 2^23, moves by about -73 dB: a slow drift below about 60 Hz, shaped by the 35 Hz DC blocker,
that both upstream and the port produce at the same level but along a different path. A port cannot
match upstream closer than upstream matches itself, so `compare_stage.py --harness` measures that floor
for each case and compares the port with it.

## Results (2026-11-30, whole chain)

`compare_stage.py ... "" --harness ... --port-arg=--align` over the whole reference set:

- 91 stage renders (dry path, gains, mid/side, input filters and makeup, tone, compression, tape in
  three modes, chew, degrade, wow, flutter, loss, Dry/Wet, parameter defaults): every one within
  3 dB of upstream's floor or more than 120 dB down. The stages without the tape model match to
  rounding: dry path, gains, mid/side, filters, tone, wow, flutter and the default loss to -570 dB
  or better (identical), compression to -145 dB, chew to -180 dB, degrade to -136 dB, with every
  random generator seeded as upstream's.
- 98 renders of upstream's programs: the 81 programs in RK2, RK4 or NR4 mode, every one within 3 dB
  of upstream's floor (that floor ranges from -82 to -42 dB, depending on how chaotic the program's
  tape and random stages are). The 13 programs in NR8, STN or V1 are skipped.
- The first 0.1 s is left out of the pass figure: the start-up ramps (Dry/Wet in the first block,
  the 50 ms balance ramps) happen 41 samples earlier relative to the signal in UNREEL, which pads
  its output to a constant latency (41 samples at 2x with Min Phase; see `constantLatency`).
- The worn loss case's floor is -81 dB: the 76 Hz head-bump filter, in float, amplifies its own
  rounding, in upstream as in the port.

Upstream facts found on the way: the wow generators are created noise first, then drift (seeds 3
and 4); skewed knobs set through JUCE can hold a value one float step from the typed one (Gap 5 is
5.00000048), so `compare_stage.py` reads the values upstream holds from its harness
(`--print-values`) and passes them to the port.

## Results (2026-11-30, tape stage)

- `hyst_` cases (RK2, RK4, NR4, default and hot settings, six signals): every case within 3 dB of
  upstream's floor, after the first 0.1 s; the 1 kHz component and its harmonics agree to about
  -135 dB. The arm32 NEON build under qemu gives the same figures.
- The output is bit-identical with process() blocks of 32, 37, 64, 100 and 512 frames.
- Runaway at hot input (drums at +13 dBFS peaks, RK2, Bias 100 %): upstream stays near +40 dBFS for
  the rest of the render; UNREEL resets the solver 30 times, with spikes up to +24 dBFS, and
  recovers each time. In the hot `hyst_` cases no reset fires.
