<!--
controls.md - one entry for every control of UNREEL. Part of the user manual.

    ## <parameter name, exactly as in build/params.json>
    what:   what the control does to the sound, in one to three plain sentences   (required)
    listen: what to listen for                                                   (optional)
    try:    a starting value, or which programs use it                           (optional)
    note:   anything else worth knowing                                          (optional)
    range:  only if tools/make_manual.py cannot read the range from src/Unreel.cpp

A value may run over several lines; a new "key:" or "##" ends it. Lines that begin "- " become a
list. **bold**, *italic*, `code` and ^NAME^ (a name as printed on the screen) work. The printed
name, the page, the block, the Q-Link, the range and the default are NOT written here:
make_manual.py takes them from build/params.json, src/Unreel.cpp, tools/make_skin.py and
skins/Q-Links.json, so they cannot go stale.

The display-only parameters Reel, Level In and Level Out have no entry: they are not controls.

The build stops if a parameter has no entry here, and warns about entries for parameters that no
longer exist. Entries are in screen order: DECK, MOTION, LOSS, CONSOLE.
-->

<!-- ======================================================================== DECK -->

## Input Gain
what: The level into the machine, before every stage. It sets how hard the sound hits the compressor and the tape, so it changes the character as much as the level.
listen: Turn it up and the tape saturates sooner; turn it down for a cleaner, quieter tape.
note: The dry signal that Dry/Wet blends back in leaves before this gain, so Input Gain changes only the processed sound. Balance it with Output Gain.

## Drive
what: How hard the signal magnetizes the tape. The tape stage scales its input by Drive before the hysteresis model, so a higher Drive pushes further into the tape's curve: more saturation, more harmonics, and more level.
listen: Low settings sound thin and quiet; the middle is warm; the top end of the knob compresses and thickens the sound.
try: 5.0 is program 1, Default. Gritty and Gritty II use 10.0.
note: Drive, Saturation and Bias glide to a new value over 500 oversampled samples (about 6 ms at 2x, 3 ms at 4x), so you can turn them while the sound plays.

## Saturation
what: How low the tape's ceiling sits. Saturation sets the level at which the tape magnetization runs out, so a higher setting makes the tape compress and round off at a lower level. UNREEL raises its makeup gain as the ceiling comes down, so the level stays about the same.
listen: Higher settings flatten peaks and add density; lower settings leave transients standing.
try: Bass Pusher I uses 7.5, 808 Maker 9.2, Flow I 2.0.

## Bias
what: How much of the tape's response is smooth and how much is hysteresis. At high Bias the tape records almost linearly; as Bias comes down, the hysteresis loop dominates and quiet detail starts to break up.
listen: Turn Bias down for the crossover-style grit of an underbiased tape, strongest on quiet and decaying sound. Turn it up for a clean, solid tape.
try: Underbiased sits at 0.5, Almost Bitcrushed at 0.0, Clean Fat at 7.5.
note: With Bias at 10 and very hot input, the solver can run away. UNREEL resets it when it does; the chapter on the differences from CHOW Tape Model has the figures.

## Mode
what: The solver that works out the tape model, one sample at a time at twice the sample rate (or four times, with RATE on BACK). Press one of the four keys: **RK2**, **RK4**, **NR4** or **STN**. On the Q-Link, the knob steps through them.
- **RK2**: the lightest. Most of the preset pack authors used it.
- **RK4**: four steps per sample where RK2 takes two.
- **NR4**: a Newton-Raphson solver with four iterations. CHOW Tape Model's default, and program 1's.
- **STN**: a small neural network trained on the model. It changes its network in steps as Saturation and Bias move.
note: The chapter on the hysteresis model compares the four, with measured costs on a 32-bit MPC. A Mode change takes effect within 64 samples.

## Wow Depth
what: How far the tape's speed swings in the slow wow. Wow moves the playback time back and forth, so the pitch rises and falls. The knob's curve is steep at the top: below 3 the wow is subtle, above 7 it is seasick.
listen: A slow pitch sway on held notes and pads.
try: 2.0 for a gentle machine, 8.0 for Woozy Chorus.
note: The wow delays the sound by up to about 45 ms at 10. A faster Wow Rate gives more pitch change for the same depth.

## Flutter Depth
what: How far the tape's speed swings in the fast flutter. Flutter adds three related wobbles (a fundamental and its second and third harmonics) on top of the wow.
listen: A fast warble or a rough, grainy shimmer, depending on Flutter Rate.
try: 2.0 gives a light flutter at the default rate; 8.0 with Wow Depth 8.0 is the chorus of Woozy Chorus.
note: Once Wow Depth passes 1.0 or Flutter Depth passes 0.2, the wow and flutter stage runs and delays the sound by at least 350 samples (about 8 ms). See the chapter on Dry/Wet.

## Dry/Wet
what: The blend of the processed sound with the untouched input. At 100 % you hear only the tape; at 0 % only the input. UNREEL delays the dry sound by the plugin's latency so the two line up.
note: With wow or flutter on, keep Dry/Wet at 100 % unless you want a chorus or comb. The wow and flutter delay sits in the tape path only, so a blend combs, as in CHOW Tape Model. The chapter on Dry/Wet explains it.

## Output Gain
what: The level of the processed sound, after every stage and before the Dry/Wet blend.
note: Output Gain leaves the dry signal alone: at Dry/Wet 0 % it has no effect. The MPC nudges this parameter when it loads the plugin, which is harmless here.
try: Many programs trim it: Hats Shorter sits at −15.0 dB, Old Telephone at +7.1 dB.

## Tape
what: Switches the tape stage on or off: the hysteresis model with Drive, Saturation and Bias. While it is off, those three knobs dim.
note: Every stage key fades its stage in or out over 64 samples, so a switch does not click.

## Loss
what: Switches the playback loss stage on or off: the high-frequency losses of the head and tape (Speed, Spacing, Thickness, Gap), the head bump and Azimuth. While it is off, their knobs dim.

## Wow/Flutter
what: Switches the wow and flutter stage on or off. While it is off, the depth, rate, variance and drift knobs and both SYNC knobs dim.
note: The stage also rests by itself while Wow Depth and Flutter Depth are both 0.

## Tone
what: Switches the tone stage on or off: the Bass and Treble shelves around the tape. Off glides both shelves to flat over 50 ms.

## Compression
what: Switches the compressor on or off. While it is off, Amount, Attack and Release dim.

## Chew
what: Switches the chew stage on or off: the crinkled-tape dropouts. While it is off, its three knobs dim.

## Degrade
what: Switches the degrade stage on or off: noise, a lowpass and a level drop. While it is off, its four knobs and the 0.1X key dim.

<!-- ======================================================================== MOTION -->

## Flutter Rate
what: How fast the flutter runs. The read-out goes from 0 to 10; underneath, the rate runs from 0.1 Hz at 0 through about 0.8 Hz at 3.0 and 3.2 Hz at 5.0 to 100 Hz at 10.
listen: Low settings wobble; above about 6 the flutter turns into a buzzy roughness.
note: The SYNC block's FLUTTER knob can set this knob for you and keep it locked to the tempo.

## Wow Rate
what: How fast the wow runs. The read-out goes from 0 to 10; underneath, the rate runs from 0 Hz (no movement) at 0 through about 0.46 Hz at 2.5 and 1.1 Hz at 5.0 to 3.5 Hz at 10.
note: The SYNC block's WOW knob can set this knob for you and keep it locked to the bars of the project.

## Wow Variance
what: Adds a random drift to the wow, so its motion stops repeating. It mixes a slowly wandering random signal (filtered below 10 Hz) into the wow's cycle.
listen: The sway turns irregular, like a reel that does not run true.
try: Up to 3.0 for an unsteady machine; Warehouse 1997 and I Have A Radio use 10.

## Wow Drift
what: Makes the wow's speed wander. Every 64 samples it picks a new random speed between the Wow Rate and up to twice it.
listen: The wow speeds up and slows down by itself.

## Chew Depth
what: How badly each crinkle damages the sound. A crinkle bends the waveform (quiet parts sink further than loud ones) and closes a lowpass from 22 kHz toward 5 kHz at 10.
listen: Short, dull, gritty patches in the sound.

## Chew Freq
what: How often the crinkles come. At 0 there are none; at 10 they never stop. Between them, clean and crinkled stretches take turns at random, and the clean stretches get shorter as the knob rises.
try: Funk That 1987 sets 0.1 with Depth 0.1 for rare, small faults; Chew Loss sets 8.6.

## Chew Variance
what: How much the lengths of the clean and crinkled stretches vary. At 0 they keep to a narrow range; at 10 some last much longer and some much shorter.

## Flutter Sync
what: Locks Flutter Rate to the tape or to the project's tempo. **Free** leaves Rate to you. **Tape** sets Rate to the turning speed of the tape's motor at the present Speed. The note lengths (**1/8T**, **1/8**, **1/4T**, **1/4**, **1/2T**, **1/2**, **1/1T**, **1/1**) make one flutter cycle last that long at the project's tempo; T is a triplet, two thirds of the length.
note: UNREEL writes the Rate knob and keeps it there as the tempo or Speed changes. It lets go (back to Free) when you turn Rate, when automation moves it, or when you choose a program. A saved project keeps the setting. Double-tap the knob for the menu.
try: At 120 BPM, 1/8 is 4 Hz and 1/1 is 0.5 Hz.

## Wow Sync
what: Locks Wow Rate to the tape or to the project's bars. **Free** leaves Rate to you. **Tape** sets Rate from the tape's motor at the present Speed. The bar lengths (**1 Bar T**, **1 Bar**, **2 Bars T**, **2 Bars**, **4 Bars T**, **4 Bars**, **8 Bars T**, **8 Bars**) make one wow cycle last that long, with the bar taken from the project's time signature; T is a triplet, two thirds of the length.
note: It writes Wow Rate and lets go the same way as Flutter Sync. A wow faster than 3.5 Hz is out of reach: the knob stops at 10.
try: At 120 BPM in 4/4, 1 Bar is 0.5 Hz and 8 Bars one cycle every 16 seconds.

<!-- ======================================================================== LOSS -->

## Speed
what: The tape speed, in inches per second (ips). Every playback loss depends on how long the recorded wavelength is, so a faster tape loses less treble and a slower one sounds darker. Speed also moves the head bump and sets how fast the reels on the screen turn.
listen: From 30 down to 3¾ the top end closes in, more so with Spacing, Thickness and Gap up.
try: The scale marks 3¾, 7½, 15 and 30 ips. Program 1 runs at 15 ips.
note: The SYNC knobs' **Tape** setting follows Speed too.

## Gap
what: The width of the playback head's gap, in micrometers (um on the screen). A wider gap loses more treble and puts a deep notch where the recorded wavelength equals the gap: at 15 ips, 38 kHz for a 10 um gap and 7.6 kHz for 50 um. Gap also tunes the head bump, a lift of up to 3.5 dB in the bass: at 15 ips it peaks at 100 Hz with a gap of about 7.6 um and fades out below about 1.8 um.
listen: A thick low end and a dull, slightly hollow top as it rises.
try: Drift with Me and String Mojo use 50 um.

## Azimuth
what: Tilts the playback head across the tape, so one channel arrives later than the other. Positive angles delay the left channel, negative ones the right. The delay grows with the angle and with Speed: at 15 ips and 75 degrees it is about 2.3 ms.
listen: A wider, phasey stereo image; in mono, a comb filter.
try: Tape Wide and Thats Cool use 75 degrees.
note: The PLAY head on the LOSS page leans with this knob, by a fifth of its angle.

## Spacing
what: The distance between the tape and the head, in micrometers. Spacing loss is the steepest of the three: the treble falls away exponentially with frequency, by about 55 dB for each wavelength of spacing.
listen: The most direct way to darken the tape. A few micrometers at a low Speed muffle the sound.
try: Underwater uses 16.5 um at 2 ips.

## Thickness
what: The thickness of the tape's magnetic coating, in micrometers. A thicker coating loses treble gently, from the frequency where the recorded wavelength gets close to the coating's thickness.
listen: A soft roll-off of the top end, gentler than Spacing.

## Deg Depth
what: How much the degrade stage takes away. Depth sets the noise level (with Amount) and lowers the level of the sound by up to 24 dB at 10.
listen: Hiss and a quieter, duller tape.
note: The **0.1X** key divides Depth by 10 for fine settings.

## Deg Amount
what: How dark the worn tape gets, and how loud its noise is. Amount moves a lowpass from 20 kHz at 0 down to 200 Hz at 10, and scales the noise with Depth.
listen: A tape that loses its top end, from slightly soft to a muffled thump.

## Deg Variance
what: Makes the wear uneven. Every 2048 samples (about 46 ms) the stage picks a new random cutoff around the Amount setting and a new random level, up to 18 dB above or below at 10.
listen: Level and tone that flicker and pump.

## Deg Envelope
what: Makes the noise follow the music. At 0 the hiss runs all the time, through silence too. Above 0 the stage scales the noise by the level of the input, with a 10 ms attack and a release that shortens from 5 s at the bottom of the knob to 20 ms at 10.
listen: Noise that swells after each hit and fades in the gaps.
try: Noise After Hit uses 3.5; Sub Beef uses 6.9.

## Degrade 0.1x
what: Divides Degrade Depth by 10, for a light touch: the noise and the level drop shrink to a tenth.
try: Many of Carter's programs use it, for example Cassette Like and Old MPC.

<!-- ======================================================================== CONSOLE -->

## Input Filters
what: Switches the input filters on or off: Low Cut and High Cut, and Cut Makeup. While it is off, their controls dim.

## Low Cut
what: Removes the lows below this frequency before the tape, with a steep Linkwitz-Riley filter (24 dB per octave).
listen: Less boom into the saturation, so the low end stays tight.
try: 30 to 60 Hz cleans up rumble; Old Telephone sets 349 Hz.

## High Cut
what: Removes the highs above this frequency before the tape, with a steep Linkwitz-Riley filter (24 dB per octave).
note: UNREEL keeps it below 48 % of the sample rate: 21.2 kHz at 44.1 kHz.

## Cut Makeup
what: Adds what the input filters removed back in at the output, delayed to line up. The filtered bands then skip the tape: only the band between Low Cut and High Cut goes through it.
try: Low Cut 1 kHz with Makeup on saturates only the mids and highs and leaves the lows clean (High Sauce I). High Cut 4 kHz with Makeup on does the reverse (Low Grinder).

## Bass
what: A low shelf before the tape, and the same shelf turned upside down after it. Turning Bass up feeds more lows into the saturation and then takes the boost away, so the lows distort more while their level stays about the same. ±10 is ±18 dB.
listen: Up: a fatter, more driven bottom. Down: lows that pass the tape cleanly.
note: With Tape and Compression off, the two shelves cancel and Bass does nothing.

## Treble
what: A high shelf before the tape, and the same shelf turned upside down after it. Turning Treble up drives the highs harder into the tape and then takes the boost away. ±10 is ±18 dB.
listen: Up: highs that fray and soften. Down: highs that slip past the saturation.

## Transition
what: The frequency where Bass hands over to Treble. Both shelves turn around it.
try: Lower it to aim Treble at the mids; raise it to keep Bass on the whole low end.

## Comp Amount
what: How hard the compressor works, in dB. It is a soft, upward-and-downward compressor: sound below a threshold at twice the Amount (−8 dBFS at 4.0 dB) rises by the Amount, and louder sound flattens out on a gentle curve. At 9.0 dB a full-scale peak comes down by about 6 dB.
listen: Quiet detail and room tone come up; peaks settle.
note: At 0.0 dB the compressor runs but changes nothing.

## Comp Attack
what: How long a short peak keeps holding the level down. The compressor pulls the gain down at once on a peak; with a short Attack the gain then stays down for the Release time, and with a long Attack a brief peak lets the gain spring back almost at once.
note: The detector runs at twice the sample rate with times set for the base rate, so Attack and Release act about twice as fast as they read, as in CHOW Tape Model.

## Comp Release
what: How fast the gain comes back after a loud passage ends.
listen: Short: a pumping, breathing sound. Long: a steady, held-down level.

## Mid/Side
what: Runs the tape on mid and side: the sum and the difference of the two channels. UNREEL turns the stereo pair into mid (the sum) and side (the difference) before the tone stage, runs the whole tape on those two, and turns them back after the loss stage. Switching fades out and back in over 40 ms.
listen: The center saturates and wobbles apart from the sides; with Balance, one of them takes more drive.

## Balance
what: Tips the drive between the two channels: up to 6 dB more into one and 6 dB less into the other, before the tape. Positive values favor the left channel, or the mid with Mid/Side on.
note: With Stereo Makeup on, UNREEL undoes the tilt after the tape, so the two channels differ in how hard they saturate, not in level.

## Stereo Makeup
what: Undoes Balance at the output, so Balance changes the saturation of each channel without moving the stereo image.

<!-- ======================================================================== BACK -->

## Oversampling
what: The filter type of the tape stage's oversampling, on the FILTER switch. **Min Phase** (lever down) uses minimum-phase filters: the top octave shifts in phase, and the latency stays short. **Linear Phase** (lever up) keeps every frequency's timing and adds latency.
note: Programs leave this switch alone. A flip fades the tape stage out and back in, so it does not click. Linear Phase adds latency, which the MPC does not compensate; the chapter on oversampling has the figures.
try: Linear Phase when you blend the tape with Dry/Wet, so the top octave stays in time with the dry sound.

## OS Factor
what: How many times the sample rate the tape stage runs at, on the RATE switch: **2x** (lever down) or **4x** (lever up). At 4x the tape's harmonics get twice the room before they fold back as aliasing, so a hard-driven tape sounds cleaner in the top octave.
listen: Bright, loud sound with Drive high or Bias low: at 4x the faint, inharmonic grit above the music thins out.
note: 4x roughly doubles the tape stage's cost, and adds latency: one sample with Min Phase, 11 with Linear Phase. Programs leave this switch alone.

## Meter Cal
what: Which level reads 0 VU on the two meters, on the METER CAL switch: a sine wave at **-12 dBFS** (lever up, the starting position), **-14 dBFS** (center) or **-18 dBFS** (lever down). At -18 dBFS the needles reach 0 VU at a level many studios use for a mix's average, so they swing higher on the same sound.
note: It moves the needles only; the sound stays the same. Programs leave this switch alone.
