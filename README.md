<p align="center">
  <img src="docs/images/banner.png" alt="UNREEL" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/MPC-standalone-EEEDE6?style=for-the-badge&labelColor=161719" alt="MPC standalone">
  <img src="https://img.shields.io/badge/MPC_OS-3.10.1+-EEEDE6?style=for-the-badge&labelColor=161719" alt="MPC OS 3.10.1+">
  <img src="https://img.shields.io/badge/format-VST2_effect-FFB23E?style=for-the-badge&labelColor=161719" alt="VST2 effect">
  <img src="https://img.shields.io/badge/license-GPL--3.0-B5522D?style=for-the-badge&labelColor=161719" alt="GPL-3.0 license">
</p>

<p align="center">
  <b>A physical model of magnetic tape, from the record head to the playback head,<br>
  as an insert effect for Akai MPC standalone hardware.</b><br>
  <sub>By anthonytheinventor · an unofficial port of Jatin Chowdhury's
  <a href="https://github.com/jatinchowdhury18/AnalogTapeModel">CHOW Tape Model</a></sub>
</p>

<p align="center">
  <img src="docs/images/deck.gif" alt="UNREEL's DECK page on the MPC, the reels turning and the VU meters moving" width="860">
</p>

---

## The sound

UNREEL runs the DSP of CHOW Tape Model 2.11.4 on the MPC's own processor: the same equations, the
same parameter ranges and the same presets. The port compares its output with renders from the
original plugin, stage by stage.

<table>
<tr>
<td width="50%" valign="top">

**What's modeled**

- **magnetic hysteresis**: the Jiles-Atherton model of tape magnetization, with four solvers
  (**RK2**, **RK4**, **NR4** and the neural **STN**), oversampled 2x or 4x
- **Drive**, **Saturation** and **Bias**, the record-side controls of that model
- **playback head loss**: tape speed in ips, head spacing, tape thickness, gap width, the head bump
  and **Azimuth**
- **wow and flutter**, with random variance and slow drift
- **chew**, **degrade** and dropouts: worn, crinkled and aging tape
- a soft **compressor**, **tone** shelves, **input filters** and **mid/side**

</td>
<td width="50%" valign="top">

**Made for the MPC**

- **tempo sync** for wow and flutter: note lengths for flutter, bars for wow, triplets on both,
  following the project's tempo and time signature, or **Tape** to lock them to the motor speed
- **2x** or **4x** oversampling with **Min Phase** or **Linear Phase** filters, switched on the
  machine's back panel
- a constant latency, so the dry and wet paths stay aligned however the stages switch
- reels that turn and VU meters that follow the signal
- 93 programs: upstream's presets, plus Init

</td>
</tr>
</table>

## On the screen

Four front pages, each two rows of two blocks, and the machine's back panel. Each block is one bank
of four Q-Links.

<p align="center">
  <img src="docs/images/deck.png" alt="DECK page" width="425">
  &nbsp;
  <img src="docs/images/motion.png" alt="MOTION page" width="425">
</p>
<p align="center">
  <img src="docs/images/loss.png" alt="LOSS page" width="425">
  &nbsp;
  <img src="docs/images/console.png" alt="CONSOLE page" width="425">
</p>
<p align="center">
  <img src="docs/images/back.png" alt="BACK page" width="860">
</p>

| Page | Blocks |
|---|---|
| **DECK** | **Record** Input · Drive · Saturation · Bias &nbsp;·&nbsp; **Repro** Wow · Flutter · Dry/Wet · Output &nbsp;·&nbsp; the **Mode** keys (RK2, RK4, NR4, STN) and a lamp key for every stage |
| **MOTION** | **Flutter** Depth · Rate &nbsp;·&nbsp; **Wow** Depth · Rate · Variance · Drift &nbsp;·&nbsp; **Chew** Depth · Frequency · Variance &nbsp;·&nbsp; **Sync** Flutter · Wow |
| **LOSS** | **Head Loss** Speed · Gap · Azimuth &nbsp;·&nbsp; **Tape Contact** Spacing · Thickness &nbsp;·&nbsp; **Degrade** Depth · Amount · Variance · Envelope · 0.1x |
| **CONSOLE** | **Input Filters** Low Cut · High Cut · Makeup &nbsp;·&nbsp; **Tone** Bass · Treble · Transition &nbsp;·&nbsp; **Compressor** Amount · Attack · Release &nbsp;·&nbsp; **Stereo** Mid/Side · Balance · Makeup |
| **BACK** | **Oversampling** Filter (Min Phase / Linear Phase) · Rate (2x / 4x) &nbsp;·&nbsp; **Meter Cal** 0 VU at -12, -14 or -18 dBFS: three toggle switches on Q-Links 5 to 7, beside the credits plate and the machine's connectors |

A stage that is switched off dims its knobs. The playback head on the LOSS page leans with Azimuth.

The signal runs in this order:

<p align="center"><code>IN › FILTERS › M/S › TONE › COMP › TAPE › CHEW › DEGRADE › WOW/FLUT › LOSS › OUT</code></p>

### Sync

The **SYNC** block on MOTION sets the wow and flutter rates for you.

| Setting | Flutter | Wow |
|---|---|---|
| **Free** | the Rate knob | the Rate knob |
| **Tape** | the capstan's turn at the tape speed | the square root of that rate, as in upstream |
| **Notes and bars** | 1/8 to 1/1, each with a triplet | 1 to 8 bars, each with a triplet |

A synced rate follows tempo and time signature changes, and stays synced when you save the project.
Turning the Rate knob or picking a program sets the menu back to Free.

## Programs

92 of CHOW Tape Model's presets, in the original order, plus **Init** at the end. **Default**
opens with every new instance.

| Pack | Programs |
|---|---|
| **CHOW** (Jatin Chowdhury) | Default, TC-260, LoFi, Woozy Chorus, Old Tape, Underbiased |
| **Sink** | 10, from Bass Pusher I to Slightly Wobbly |
| **Carter** | 44, from Bad Tape Good Player to Shorter Snare |
| **AEIOU** | 5, from Disintegrated Memories to Warehouse 1997 |
| **CoolWAV** | 10, from Chew Loss to Wow Dude |
| **RK** | 17, from Bleak to String Mojo |

Presets made for upstream's NR8 solver play with NR4. The two presets made for upstream's V1 solver
(Found Tape Player and In The Cut) are left out.

## Install

1. Copy the folder `anthonytheinventor - VST - UNREEL` into a folder named `VST2 Plugins` at the root
   of a USB drive, an SD card or the internal drive.
2. The MPC needs **MPC OS 3.10.1 or later**, with **Preferences > Enhancements (Beta) > Enable
   Enhancements** and **External Plugin Support** turned on.
3. Restart the MPC, then load UNREEL into an insert effect slot. It is listed under **External
   Plugins**.

The [user manual](manual/UNREEL-Manual.pdf) covers every page, control and program.

<details>
<summary><b>Under the hood</b></summary>
<br>

- Upstream's hysteresis runs in double precision. UNREEL runs it in float, with the two channels
  side by side in the processor's vector unit. Its output stays within 3 dB of upstream's own noise
  floor (upstream itself differs by about -73 dB when its input moves by one part in 2<sup>23</sup>).
- Latency at 44.1 kHz:

  | | Min Phase | Linear Phase |
  |---|---|---|
  | **2x** | 41 samples (0.9 ms) | 86 samples (2.0 ms) |
  | **4x** | 42 samples (1.0 ms) | 97 samples (2.2 ms) |

  The MPC doesn't compensate a plugin's latency, so the track plays this much later than the
  others: under a millisecond at the default 2x Min Phase.
- 4x runs upstream's own design: two 2x stages in a row, the second with gentler filters. It
  roughly doubles the cost of the tape stage, and it is off unless you turn it on.
- Every stage runs on a fixed internal control block of 64 samples, so the sound is the same at
  every MPC buffer size.
- On a first-generation MPC (One+), one instance uses about 8 % of a core at the Default program
  and about 13 % with every stage on in NR4. At 4x those become about 13 % and 18 %. Many programs
  use far less while the input is silent. RK2 costs the least. NR4 is upstream's
  default mode; each program keeps the mode its preset was made in (46 RK2, 40 NR4, 5 RK4, 2 STN).
- Two deliberate changes from upstream: the hysteresis resets when its state runs away (upstream
  blows up with a hot input and Bias at 100 %), and Degrade's envelope starts with the right time
  constants (upstream mutes, then bursts, on a fresh instance).
- Upstream's tempo sync makes notes four times too short. UNREEL uses true note lengths.
- With wow or flutter on, Dry/Wet below 100 % combs, as in upstream: the wet path carries the wow
  and flutter delay and the dry path doesn't.
- Upstream's 1x, 8x and 16x oversampling, its mix groups and its scope are left out.

</details>

<details>
<summary><b>Build from source</b></summary>
<br>

UNREEL builds with the MPC Plugin SDK 1.1. From the SDK folder:

```
python tools/build.py plugins/UNREEL
python tools/package.py plugins/UNREEL
```

- `tools/make_skin.py` regenerates the skin (`skins/`) from `build/params.json`.
- `tools/make_readme_art.py` redraws the pictures in this README from the skin.
- `tools/presets/convert_presets.py` converts upstream's presets into the built-in programs.
- `tools/reference/` builds a render harness against upstream's processor, and `tools/test/`
  compares UNREEL's renders with it (see `tools/test/README.md`).

</details>

## License

GPL-3.0-or-later, the same license as CHOW Tape Model. See [`LICENSE`](LICENSE).

Code transcribed from the upstream project keeps its copyright notices:

- AnalogTapeModel plugin code: Jatin Chowdhury, GPL-3.0.
- chowdsp_utils modules: Chowdhury DSP, GPL-3.0.
- JUCE 6 `juce_dsp`, `juce_audio_basics` and `juce_core` parts, from the JUCE commit upstream pins:
  GPL-3.0 and ISC.
- The Ornstein-Uhlenbeck process used for wow: from ZetaCarinaeModules, GPL-3.0.

The built-in programs are upstream's presets, by Jatin Chowdhury and the preset pack authors (AEIOU,
Carter, CoolWAV, RK, Sink). The skin's lettering is D-DIN (Datto Inc., SIL Open Font License 1.1;
`tools/fonts/`). The MPC Plugin SDK framework is MIT licensed.

<sub>UNREEL is an unofficial port of CHOW Tape Model. It is not made or endorsed by Chowdhury DSP.
Akai and MPC are trademarks of inMusic Brands.</sub>
