<!--
manual.md - the text of the UNREEL user manual, in reading order.

Rebuild the PDF with:      python plugins/UNREEL/tools/make_manual.py

What lives where
    manual.md      this file: chapters and everything that is not one control or one program
    controls.md    one entry per control      (the build stops if a parameter has none)
    programs.md    one line per program       (the build stops if a program has none)
    manual.css     the look

Filled in by the generator (do not type these by hand)
    {{version}} {{vendor}} {{controls}} {{pages}} {{programs}} {{upstream_programs}}
    {{latency_min}} {{latency_linear}} {{latency_min_ms}} {{latency_linear_ms}} {{display_only}}
    [[toc]]                     the contents, with page numbers
    [[controls DECK]]           every control of that page, in screen order, numbered as on its
                                opener, with its block, Q-Link, range and default. A control on two
                                pages is described once, on its own page; DECK points there.
    [[programs]]                the program list with each program's Mode and stage keys
    [[switches]]                the stage keys and the controls each one dims
    [[pages]] [[qlink-map PAGE]] [[program-qlinks]]
    [[screenshot PAGE | caption]]   a page's picture (or any build/preview picture, by file name)
    [[pagebreak]]

Blocks
    ::: cover / ::: chapter / ::: page NAME      "key: value" lines, closed by :::
                    a chapter with "break: no" runs on from the one before, without a new page
    ::: signal       the signal path: Name | PAGE | remark | flags (2x)
    ::: anatomy      the DECK page labeled: region | text
    ::: note Title ... :::     ::: steps ... :::

House style: plain American English, active voice, short sentences. No status caveats, no claims
about testing. Never the trademark of the noise reduction maker; no tape brands or machine models
as if UNREEL emulated them. Keep the unofficial notice. The generator warns about passive voice.
-->

::: cover
tag: USER MANUAL
line: A tape machine for your MPC: CHOW Tape Model's hysteresis, losses, wow and flutter, as an insert effect.
:::

::: chapter
id: contents
title: Contents
epigraph: Every page number links to its chapter.
toc: -
:::

[[toc]]

::: chapter
id: what
title: What UNREEL is
toc: The plugin in one page
epigraph: Sound goes onto tape, and comes back changed.
:::

**UNREEL records your sound onto a simulated tape and plays it back.** On the way, the tape saturates, the playback head loses treble, the transport wobbles, and a worn or crinkled tape drops out and hisses, as far as you let it.

- An insert effect for Akai MPC standalone hardware, stereo in and stereo out.
- A port of **CHOW Tape Model** by Jatin Chowdhury (Chowdhury DSP), release 2.11.4. UNREEL keeps its processing, its parameters and its presets, and adds a touch screen made for the MPC.
- At its heart is a physical model of magnetic tape: the hysteresis of the tape's magnetization, worked out sample by sample at twice the sample rate, or four times.
- Around it: input filters, a tone stage, a compressor, playback loss, wow and flutter, chew and degrade, mid/side, and a Dry/Wet blend.
- {{controls}} controls on {{pages}} pages, and {{programs}} built-in programs: CHOW Tape Model's presets, and Init.
- This manual describes version {{version}}.

[[screenshot DECK | The DECK page: the whole machine, with the controls you reach for most.]]

::: note Levels
UNREEL treats your level as the level on tape: a hotter input drives the tape harder. If a program sounds too clean or too dirty on your material, move **INPUT** first, then balance the result with **OUTPUT**.
:::

::: chapter
id: install
title: Install and first sound
toc: Install, and the first minute
epigraph: Thread the tape, press play.
:::

## Install

UNREEL needs **MPC OS 3.10.1 or later**. It runs on the 32-bit MPCs (MPC X, Live, Live II, One, One+, Key 61, Key 37, Force) and on the 64-bit ones (Live III, XL).

::: steps
1. Copy the folder `{{vendor}} - VST - UNREEL` from the release zip into a folder named `VST2 Plugins` at the top of a USB drive, an SD card or the MPC's internal drive.
2. On the MPC, open **Preferences > Enhancements (Beta)** and switch on both **Enable Enhancements** and **External Plugin Support**.
3. Restart the MPC.
4. Load UNREEL as an insert effect on a track, a program or a send. It is in the plugin list under the external plugins.
:::

## First sound

::: steps
1. Load UNREEL and play something through it. It opens on program 1, **Default**: CHOW Tape Model's own starting point. The tape runs in NR4 at 15 ips with Drive, Saturation and Bias at 5.0. The wow and flutter depths are at 0, so the pitch holds still.
2. Turn **INPUT** or **DRIVE** up to hear the tape saturate. Turn **BIAS** down to hear it break up.
3. Turn **WOW** and **FLUTTER** up for an unsteady transport.
4. Step through the programs. The chapter on the programs lists all {{programs}}.
5. To start from scratch, choose **Init**, the last program: every parameter at its starting value, with the tape in RK2 at 30 ips.
:::

::: chapter
id: screen
title: The screen
toc: Pages, the machine, keys and Q-Links
epigraph: A tape machine seen from the front: the deck on top, the console below.
:::

## The five pages

[[pages]]

The first four pages show the front of the machine, in two parts: a brushed silver **deck plate** on top with the mechanics, and a graphite **console panel** below with the controls, in four blocks. DECK shows the whole machine and the controls you use most. MOTION, LOSS and CONSOLE zoom the deck plate onto the part of the machine their controls belong to: the capstan and pinch roller, the heads, the meters. The fifth page, **BACK**, turns the machine around: its rear panel, with the two oversampling switches and the meters' calibration switch.

## The machine moves with the sound

::: anatomy
reels | **Reels.** They turn while UNREEL runs, faster at a higher Speed.
meter-in | **INPUT meter.** The level after Input Gain, on a VU scale.
meter-out | **OUTPUT meter.** The level that leaves UNREEL.
heads | **Heads.** ERASE, RECORD and PLAY. On the LOSS page, the PLAY head leans with Azimuth.
keys | **Stage keys.** A lit lamp means the stage runs.
flow | **Signal path.** The order of the stages, engraved under the keys.
:::

The meters read like VU meters: a sine wave at −12 dBFS sits at 0 VU, and the needles settle over about a tenth of a second. The **METER CAL** switch on the BACK page moves 0 VU to −14 or −18 dBFS. Three read-only parameters move the reels and needles: {{display_only}}. They are not settings, and you cannot automate them.

## Knobs and keys

| On the screen | What it is | How it reads |
|---|---|---|
| A knob with an engraved scale | A continuous setting | The read-out under it shows the value, with its unit where it has one. Most knobs read 0.0 to 10.0, matching their scale. |
| A knob with ticks and two end names | A stepped setting: the SYNC knobs | Each tick is one choice. Double-tap for a menu. |
| A key with a lamp | A stage key, or a switch | The amber lamp lights when it is on. |
| Four keys under MODE | The tape solver | The lit key is the current Mode. |
| A toggle switch with a bat handle | A two-way switch: the oversampling switches on BACK | The lever points at the setting printed above or below it. |

**A stage that is off dims its knobs.** Each stage key lights its lamp when the stage runs; when you switch a stage off, its knobs and their read-outs dim. You can still turn them: the stage picks up the new settings when it comes back on.

[[switches]]

The DECK page repeats the most played knobs and the stage keys from the other pages. They are the same controls: turn WOW on DECK and the DEPTH knob in MOTION's WOW block moves with it.

## The Q-Links

Each block of four places is one Q-Link group. **Touch a control and the Q-Link knobs follow its block**, left to right. A Q-Link on a key or a toggle switches it; the Q-Link on MODE steps through the four solvers. A blank plate has no Q-Link. On BACK the three switches are the only controls, and they share one group: FILTER, RATE and METER CAL on Q-Links 5, 6 and 7.

[[qlink-map DECK]]

## The Q-Links in Program mode

In the MPC's Program Q-Link mode the sixteen Q-Links do not follow the page. They hold the DECK page, the same set as there:

[[program-qlinks]]

::: chapter
id: path
title: The signal path
toc: The stages in order
epigraph: Every stage has its own key; the tape is in the middle.
:::

The sound runs through UNREEL in this order, the same as in CHOW Tape Model. Each box is one stage; its color says which page its controls are on.

::: signal
Input Gain | DECK | the level in |
Input Filters | CONSOLE | low cut, high cut |
Mid/Side in | CONSOLE | Balance, M/S |
Tone in | CONSOLE | Bass, Treble |
Compressor | CONSOLE | soft compression | 2x
Tape | DECK | hysteresis model | 2x
Tone out | CONSOLE | the inverse shelves |
Chew | MOTION | crinkled tape |
Degrade | LOSS | noise, lowpass |
Wow/Flutter | MOTION | a moving delay |
Loss | LOSS | head, tape, Azimuth |
Mid/Side out | CONSOLE | back to L/R |
Cut Makeup | CONSOLE | filtered bands back |
Output Gain | DECK | the level out |
Dry/Wet | DECK | blend with the input |
:::

## What the order means

- **The input filters shape what reaches the tape.** With Cut Makeup on, the bands they remove come back at the end, past the tape.
- **The tone stage wraps the tape.** It shelves the sound before the tape and undoes the shelf after it. So Bass and Treble change what the tape distorts, and only a little of the final balance.
- **The compressor sits before the tape.** It raises quiet sound into the tape's curve.
- **Chew and degrade come after the tape**, so their dropouts and noise stay clean of saturation.
- **Wow and flutter move everything before them**, the tape's distortion included, and the playback loss comes after, as in a real playback chain.
- **Mid/Side wraps all of it**: with it on, every stage from the tone stage to the loss works on mid and side.
- **Dry/Wet** blends in the input as it was before Input Gain, delayed to line up with the processed sound.

::: page DECK
toc: The record and playback knobs, the Mode and the stage keys
epigraph: The whole machine at a glance. The controls you reach for most.
:::

[[controls DECK]]

::: page MOTION
toc: Flutter, wow, chew and the SYNC block
epigraph: The capstan and the pinch roller: where the tape's speed comes from, and where it goes wrong.
:::

[[controls MOTION]]

::: page LOSS
toc: Head loss, tape contact and degrade
epigraph: The heads, and the gap between the tape and the sound.
:::

[[controls LOSS]]

::: page CONSOLE
toc: Input filters, tone, compressor and stereo
epigraph: The meters, and the studio around the machine.
:::

[[controls CONSOLE]]

::: page BACK
toc: The oversampling and meter switches on the rear panel
epigraph: Turn the machine around. Two switches set how finely UNREEL works out the tape; a third sets the meters.
:::

The BACK page shows the machine from behind: cooling slots, the credits plate, the line connectors, the power inlet. All of that is picture. The controls are the three toggle switches at the lower left. The two in the **OVERSAMPLING** box set how the tape stage runs: **FILTER** its filter type, **RATE** how many times the sample rate; the chapter on oversampling explains both, with the latency and the cost of each setting. The one in the **METER CAL** box sets which level reads 0 VU on the meters, and changes nothing in the sound.

[[controls BACK]]

::: chapter
id: hysteresis
title: The tape model
toc: Hysteresis, and the four solvers
epigraph: Tape remembers where it has been.
:::

## Hysteresis

Magnetic tape does not follow the signal one to one. How strongly a patch of tape magnetizes depends on the field the head puts on it and on what the patch held a moment before: the tape remembers. Plotted against the field, the magnetization runs up one curve and down another, a loop. That loop is hysteresis, and it is where the sound of tape saturation comes from: soft compression at high levels, odd harmonics, and a slight smear of the transients.

UNREEL works out this loop with CHOW Tape Model's physical model of magnetization (the Jiles-Atherton model), for both channels, at twice the sample rate (four times with the RATE switch on BACK). A 35 Hz filter after it keeps the model's slow drift out of the output.

## The four solvers

The model is an equation that says how fast the magnetization changes. **Mode** picks the method that solves it, one step per sample.

| Mode | How it solves | What it is like |
|---|---|---|
| **RK2** | Runge-Kutta, two evaluations per step | The lightest. Most of the presets from the preset packs use it. With low Bias and loud content between 12 and 16 kHz it can turn noisy, as in CHOW Tape Model. |
| **RK4** | Runge-Kutta, four evaluations per step | Steadier than RK2 at the same settings. |
| **NR4** | Newton-Raphson, four iterations per step | The most exact of the three. CHOW Tape Model's default, and program 1's. |
| **STN** | A small neural network trained on the model | No iteration: two small layers per sample. It holds a network for each step of Saturation (21 steps, every 0.5) and Bias (11 steps, every 1.0), so the sound changes in steps as those two knobs turn. Drive stays smooth. |

Each solver also clips its input at a fixed level to keep the model stable: about +18 dBFS in RK2, +20 in RK4, +22 in NR4 and +26 in STN. Normal levels never reach it.

## What they cost

On an MPC One+ at 2x, program 1 (NR4) takes about 8 % of the processor, and NR4 with every stage on about 13 %. The tape solver alone measures about 2.9 % in RK2, 6.0 % in RK4 and 7.4 % in NR4. If a project runs short of processing power, RK2 is the cheapest way to keep the tape. The chapter on oversampling gives the figures at 4x.

::: chapter
id: dsb
title: Drive, Saturation and Bias
toc: The three tape knobs
epigraph: How hard, how far, and how clean.
break: no
:::

The three knobs on the RECORD block set the shape of the tape's loop:

- **Drive** scales the signal before it reaches the model. More Drive pushes further up the curve: more saturation, more harmonics, and more level.
- **Saturation** sets how high the curve can go before the tape is full. A higher setting lowers that ceiling, so the tape compresses earlier. UNREEL adds makeup gain as the ceiling comes down, so the level holds.
- **Bias** sets how much of the tape's response is smooth and how much is loop. At high Bias the tape records almost linearly; low Bias leaves mostly the loop, and quiet sound comes out grainy and broken. Bias also feeds the makeup gain, so the level holds there too.

All three glide to a new value over about 6 ms (3 ms at 4x), so you can play them like any knob. Together with **Input Gain**, they decide how much the tape changes the sound. A good way to learn them: put Saturation and Bias at 5.0, sweep Drive, then hold Drive and sweep Bias.

::: chapter
id: oversampling
title: Oversampling and latency
toc: 2x or 4x, Min Phase or Linear Phase, latency and cost
epigraph: The tape runs faster than the song, and arrives a little late.
break: no
:::

The compressor and the tape make harmonics. A harmonic above half the sample rate has nowhere to go: it folds back into the sound as a tone that does not belong to the music (aliasing). So both stages run at a higher sample rate, with filters that bring the sound up to it and back down. The compressor always runs at twice the sample rate. The tape stage has two switches of its own, in the OVERSAMPLING box on the BACK page.

- **RATE** (OS Factor) sets how much higher: **2X** (lever down, the default) or **4X** (lever up). At 4x the tape runs at four times the sample rate, through two 2x stages in a row, as in CHOW Tape Model. The second stage uses gentler half-band filters: 5 and 4 allpass sections up and down with Min Phase, 51 and 35 taps with Linear Phase.
- **FILTER** (Oversampling) sets the filter type: **MIN PHASE** (lever down, the default) uses minimum-phase filters, which shift the phase of the top octave and add the least delay. **LINEAR PHASE** (lever up) keeps every frequency's timing, at the cost of a longer delay.

## 2x or 4x

At 4x the tape's harmonics get twice the room before they fold back, so a hard-driven tape aliases less. You hear the difference most on bright, loud material with Drive high or Bias low, where 2x leaves a faint, inharmonic grit in the top octave. 4x roughly doubles the cost of the tape stage. **2x stays the default**, and it is all most material needs; switch to 4x for a hot tape on bright sound when the MPC has processing power to spare.

Linear Phase keeps the top octave in time with the dry sound, which helps when you blend with Dry/Wet.

## Latency

UNREEL delays its sound by one fixed amount, whatever stages run. Only the two oversampling switches change it. At 44.1 kHz:

| RATE | FILTER: MIN PHASE | FILTER: LINEAR PHASE |
|---|---|---|
| **2X** | {{latency_min}} samples ({{latency_min_ms}} ms) | {{latency_linear}} samples ({{latency_linear_ms}} ms) |
| **4X** | {{latency_min4}} samples ({{latency_min4_ms}} ms) | {{latency_linear4}} samples ({{latency_linear4_ms}} ms) |

When a stage is off, UNREEL pads the sound so the total stays the same; switching a stage never moves the sound in time. The MPC doesn't compensate a plugin's latency, so the track plays this much later than the others: under a millisecond at the default 2x Min Phase, 2.2 ms at 4x Linear Phase. Flipping either switch fades the tape stage out and back in over two blocks of 64 samples, so it does not click. Programs leave the BACK page's switches as they are.

## What it costs

On an MPC One+, measured at 2x; the 4x figures are estimates from the same timings:

| On an MPC One+ | 2X | 4X |
|---|---|---|
| Program 1, Default (NR4) | 8 % | about 13 % |
| NR4 with every stage on | 12.7 % | about 18 % (about 20 % with Linear Phase) |
| The Default program in RK2 | 4.2 % | about 6 % |

::: chapter
id: loss
title: Playback loss
toc: Speed, spacing, thickness, gap, the head bump and Azimuth
epigraph: Treble is the first thing a tape forgets.
:::

The loss stage models what happens when the tape passes the playback head. Each loss depends on the **recorded wavelength**: the length of tape one cycle of a tone takes up. At a lower **Speed** every wavelength is shorter, so every loss reaches further down.

| Loss | Knob | What it does |
|---|---|---|
| Spacing | Spacing | The tape rides a little above the head. The treble falls away exponentially, about 55 dB for each wavelength of distance: the steepest of the three. |
| Thickness | Thickness | Deep layers of the coating reach the head weaker. A gentle roll-off. |
| Gap | Gap | The head reads an average across its gap. Treble falls, with a notch where the wavelength equals the gap. |
| Head bump | Gap and Speed | A lift of up to 3.5 dB in the bass. At 15 ips it sits at 100 Hz with a 7.6 um gap; it moves up with Speed and down with Gap. |

The screen shows micrometers as **um**. Program 1 sets Spacing and Thickness to 0.1 um and Gap to 1 um at 15 ips: the losses are tiny and the head bump is out of the way, so the tape model does almost all the work. To hear a darker tape, lower Speed, then raise Spacing.

## Azimuth

A playback head tilted across the tape reads one edge of the track before the other. UNREEL turns this into a short delay on one channel: positive angles delay the left channel, negative angles the right. The delay grows with the angle and with Speed: at 15 ips and 75 degrees it is about 2.3 ms. In stereo the image widens and goes phasey; summed to mono it combs.

When you change Speed, Spacing, Thickness or Gap, the stage crossfades from the old filter to the new one, so a sweep does not click.

::: chapter
id: wow
title: Wow, flutter and SYNC
toc: The two wobbles, and locking them to the tape or the tempo
epigraph: The capstan is never quite round.
:::

UNREEL moves the playback time back and forth with a delay line, as an uneven transport does, so the pitch bends with it.

- **Wow** is the slow wobble: a cosine at **Wow Rate** (0 to 3.5 Hz), with **Wow Variance** mixing in a random drift and **Wow Drift** making its speed wander.
- **Flutter** is the fast one: a cosine at **Flutter Rate** (0.1 to 100 Hz) with its second and third harmonics, for the rough, uneven flutter of a real capstan.

Both depth knobs have steep curves at the top, and flat ones at the bottom: Wow Depth does nothing up to 1.0 and Flutter Depth nothing up to 0.2. The wow and flutter stage runs once either depth passes that point, and it rests while both are below it.

## SYNC

The SYNC block on the MOTION page sets each Rate knob for you.

| Choice | Flutter Rate | Wow Rate |
|---|---|---|
| **Free** | Yours to turn | Yours to turn |
| **Tape** | The turning speed of the tape's motor at the present Speed | The square root of that |
| **Note or bar lengths** | One cycle lasts 1/8, 1/4, 1/2 or 1/1 note | One cycle lasts 1, 2, 4 or 8 bars |
| **T (triplet)** | Two thirds of the length beside it | Two thirds of the bars beside it |

- **It follows the project.** UNREEL reads the MPC's tempo and time signature: a bar in 3/4 is three quarter notes. When the tempo changes, or Speed for Tape, it moves the Rate knob again.
- **It writes the Rate knob.** You see the knob turn and its read-out change.
- **It lets go when you take over.** Turn Rate, automate it, or choose a program, and the SYNC knob goes back to **Free**. Rate stays where it was.
- **It stays through a saved project.** A project you save with a sync setting opens with it.

UNREEL's note lengths are the lengths their names say. CHOW Tape Model's menus run four times faster than their names (its quarter note lasts a sixteenth, and its bar one beat) and set the knob once. The chapter on the differences lists this with the others.

::: chapter
id: chew
title: Chew and degrade
toc: A crinkled tape and a worn one
epigraph: Some tapes have been through the machine too many times.
break: no
:::

## Chew

**Chew** models a tape that the transport has crinkled. Clean stretches and crinkled stretches take turns at random. In a crinkled stretch the waveform bends (quiet parts sink further than loud ones) and a lowpass closes, down to 5 kHz at full **Chew Depth**. **Chew Freq** sets how often the crinkles come: 0 never, 10 all the time. **Chew Variance** spreads their lengths.

## Degrade

**Degrade** models a worn tape. It adds noise, darkens the sound and lowers its level:

- **Deg Depth** sets the noise level and lowers the level by up to 24 dB. The **0.1X** key divides Depth by 10.
- **Deg Amount** sets a lowpass from 20 kHz down to 200 Hz, and scales the noise too.
- **Deg Variance** makes the cutoff and the level jump at random about twenty times a second.
- **Deg Envelope** makes the noise follow the level of the input. At 0 the hiss runs through silence; turned up, it swells after each hit and dies in the gaps.

::: chapter
id: console
title: Compressor, tone and mid/side
toc: The studio around the machine
epigraph: What happens before the tape decides what the tape does.
:::

## The compressor

The compressor runs before the tape, at twice the sample rate. **Comp Amount** sets a threshold at twice its value below 0 dBFS. Sound below the threshold rises by the Amount; sound above it flattens out on a soft curve. At 4.0 dB, quiet sound comes up 4 dB and the knee sits at −8 dBFS.

The compressor pulls the gain down at once on a peak. **Comp Attack** sets how long a short peak keeps the gain down: a short Attack holds it for the Release time, a long one lets a brief peak pass with a quick dip. **Comp Release** sets how fast the gain returns. Both act at about half their read-out, as in CHOW Tape Model.

## The tone stage

**Bass** and **Treble** are shelves that turn around the **Transition** frequency, up to 18 dB each way. The stage puts them before the tape and the opposite shelves after it. Turning Treble up drives the highs harder into the tape, then takes the boost back off: the highs distort more and end up near their old level. With both Tape and Compression off, the shelves cancel each other.

## Mid/side and Balance

**Mid/Side** turns left and right into mid (the sum) and side (the difference) before the tone stage, and back after the loss. Every stage in between, the tape included, works on mid and side: the center saturates and wobbles apart from the width.

**Balance** sends up to 6 dB more into one channel and 6 dB less into the other: left and right, or mid and side with Mid/Side on. **Stereo Makeup** undoes that tilt after the tape, so one channel saturates harder while the image stays put.

::: chapter
id: drywet
title: Dry/Wet
toc: Blending, and why wow and flutter comb
epigraph: Two copies of a song, a few milliseconds apart.
break: no
:::

**Dry/Wet** blends the processed sound with the untouched input. UNREEL delays the input by its latency, so the two line up while the wow and flutter stage rests.

The wow and flutter stage delays the processed sound by at least 350 samples (about 8 ms) while it runs (Wow Depth above 1.0 or Flutter Depth above 0.2), plus the swing of the wow, and the dry sound has no such delay. **With wow or flutter on, Dry/Wet below 100 % combs**: the two copies cancel at regular frequencies, and the notches sweep as the delay moves. It sounds like a flanger or a chorus. CHOW Tape Model behaves the same way.

For a parallel tape sound without the comb, turn both wow and flutter depths to 0 before you blend.

::: chapter
id: programs
title: The programs
toc: All {{programs}} programs
epigraph: Other people's tapes.
:::

The programs are CHOW Tape Model's presets, in its order: its six factory presets, then the preset packs by Sink, AEIOU, Carter, CoolWAV and RK. **Init** comes last.

- **Program 1, Default**, is what a new instance of UNREEL opens with, as in CHOW Tape Model.
- Presets saved in the NR8 mode play in **NR4** (marked * below).
- UNREEL leaves out the two presets in CHOW Tape Model's V1 mode.
- Some presets store a Dry/Wet below 100 %. CHOW Tape Model plays them fully wet, and so does UNREEL.
- A setting a preset does not name takes its starting value, so a program sounds the same whichever program came before.
- Choosing a program sets both SYNC knobs to Free and leaves both oversampling switches alone.
- **Init** sets every parameter to its starting value: the tape in RK2 at 30 ips, Tape, Loss, Wow/Flutter and Tone on with every depth at 0.

The Mode column shows the solver; a struck-through Mode means the program has the Tape stage off. The stage keys column shows which keys the program lights.

[[programs]]

::: chapter
id: differences
title: Differences from CHOW Tape Model
toc: What UNREEL changes, and why
epigraph: Same tape, different transport.
:::

UNREEL keeps CHOW Tape Model's processing. With the same settings, the same input and the same random seeds, the stages outside the tape model give the same output to within rounding, and the tape stage and the programs in RK2, RK4 and NR4, and the tape stage at 4x in all four modes, come as close to CHOW Tape Model as CHOW Tape Model comes to itself when its input moves by one part in eight million. These are the changes:

## In the sound

- **The tape model no longer runs away at hot input.** CHOW Tape Model resets its solver when the magnetization runs off the top of its range, but not off the bottom. With very hot input and Bias at 10, it can then stay stuck: drums peaking at +13 dBFS in RK2 left it near +40 dBFS for the rest of the sound. UNREEL resets at both ends: on the same drums it recovers each time, with spikes up to +24 dBFS. At normal levels no reset happens.
- **Degrade starts right.** On a freshly loaded CHOW Tape Model, the degrade stage's envelope starts with the wrong time constants: the sound drops out for about a tenth of a second, then jumps as high as +39 dBFS. UNREEL sets them before the first sound.
- **Single precision.** UNREEL computes the tape model in 32-bit floating point, where CHOW Tape Model uses 64-bit for the tape stage. The two agree to the figures above.

## In time

- **Constant latency.** CHOW Tape Model's latency changes as stages switch on and off. UNREEL keeps one fixed delay and pads the sound to hold it; only the two oversampling switches change it.
- **The same sound at any buffer size.** The MPC calls a plugin with anywhere from 32 to 512 samples at a time. CHOW Tape Model does several things once per call: start a fade, pick a new wow drift, refresh the degrade stage. UNREEL does them every 64 samples, whatever the MPC's setting, so its output does not change with the buffer size.
- **Oversampling switches cleanly.** Flipping FILTER or RATE fades the tape stage out, switches the filters and fades it back in. CHOW Tape Model switches at once.
- **Program changes don't click.** Choosing a program while the music plays fades the sound out over 64 samples, starts every stage fresh with the new settings, and brings the sound back in over about 50 ms. CHOW Tape Model keeps the stages running instead, and a stage the new preset switches on can start with a burst of what it held before.
- **COMP comes in smoothly.** The first time you switch COMP on, its detector starts at full level. CHOW Tape Model starts it at silence, which ducks the sound for about a third of a second.

## In the controls

- **Sync note lengths.** UNREEL's SYNC lengths last as long as their names say, with the bar from the time signature, and add triplets. CHOW Tape Model's run four times as fast as their names. UNREEL also keeps following the tempo and Speed until you turn Rate.
- **Read-outs.** The 0 to 1 knobs read 0.0 to 10.0, matching their engraved scales; Bass and Treble read −10.0 to +10.0. The stored values are CHOW Tape Model's.
- **Speed.** The 3¾, 7½, 15 and 30 ips buttons became marks on the Speed knob's scale.

## In the programs

- NR8 presets play in NR4, and UNREEL leaves out the two V1 presets (it has neither the NR8 nor the V1 mode).
- A setting a preset does not name takes its starting value. CHOW Tape Model keeps whatever the previous preset left there.

## Left out

The NR8 and V1 solvers; CHOW Tape Model's 1x, 8x and 16x oversampling (UNREEL offers 2x and 4x) and its separate oversampling settings for offline rendering; the Mix Groups that link instances; and the oscilloscope.

::: chapter
id: credits
title: Credits and license
toc: Who made what, and the license
epigraph: Thanks to everyone who threaded this tape.
break: no
:::

## Credits

**UNREEL** {{version}}, by **{{vendor}}**.

UNREEL is a port of **CHOW Tape Model** (AnalogTapeModel, release 2.11.4) by **Jatin Chowdhury** of **Chowdhury DSP**. The processing, the parameters and the presets are his work and that of the preset pack authors. UNREEL is an unofficial port, not made or endorsed by Chowdhury DSP. CHOW Tape Model is Chowdhury DSP's name for its plugin.

- **The programs** are CHOW Tape Model's presets, by Jatin Chowdhury and the preset pack authors **Carter**, **Sink**, **CoolWAV**, **AEIOU** and **RK**.
- **The lettering** on the screen and the headings of this manual use **D-DIN** by Datto Inc., under the SIL Open Font License 1.1.
- **The MPC Plugin SDK** framework that UNREEL builds on is under the MIT license.

### Code from other projects

UNREEL transcribes code from these projects, under GPL-3.0, and keeps their copyright notices:

- CHOW Tape Model's plugin code, by Jatin Chowdhury (GPL-3.0).
- Modules of **chowdsp_utils**, by Chowdhury DSP (GPL-3.0).
- Parts of **JUCE** 6 (`juce_dsp`, `juce_audio_basics` and `juce_core`), from the JUCE version CHOW Tape Model uses (GPL-3.0; its random number generator ISC).
- The Ornstein-Uhlenbeck process of the wow, from **ZetaCarinaeModules** by Michael Hampton (GPL-3.0).

## License

UNREEL is free software under the **GNU General Public License, version 3 or later** (GPL-3.0-or-later), the same license as CHOW Tape Model. You may use, share and change it under its terms. It comes with no warranty. The full text is in the file `LICENSE` that comes with UNREEL.

Akai and MPC are trademarks of their owners, who have no tie to UNREEL and do not endorse it.
