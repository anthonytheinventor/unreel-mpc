<!--
programs.md - one line for every built-in program of UNREEL. Part of the user manual.

    ## <program name, exactly as in build/params.json>
    What the program does, in one or two sentences, from its settings.

The list in the manual follows the order of build/params.json (the order on the MPC). Two programs
share a name (LoFi, LoFi Vibe): give each name one entry per program, in program order.
tools/make_manual.py stops if a program has no entry, and warns about entries left over.
Values are as the screen shows them (0 to 10 knobs, dB, ips, um). Settings of a stage whose key is
off do not count.
-->

## Default
The tape at its middle settings (Drive, Saturation and Bias at 5.0) in NR4 at 15 ips, with tiny head losses and no wobble. CHOW Tape Model's starting point, and every new instance's.

## TC-260
Drive 6.6, Saturation 7.5 and Bias 3.6 at 15 ips, with a 4.7 um coating that softens the top, gentle wow and flutter at 2.0, and the output down 2 dB.

## LoFi
Drive and Saturation at 10 into a 7½ ips tape with 3 um spacing and 5 um thickness: hard-driven and dark. Output −3.5 dB.

## Woozy Chorus
Deep wow and flutter (8.0 each) on the default tape: a seasick wobble. Its author stored a 65 % blend; at that Dry/Wet it turns into a chorus.

## Old Tape
The default tape with Degrade on: hiss, a softer top, a level about 5 dB lower that wavers a little.

## Underbiased
Bias down to 0.5, Drive 2.5, Saturation 7.0: quiet sound and decaying tails break into the grit of an underbiased tape.

## Bass Pusher I
Bass +5.0 into a 3¾ ips tape with Drive and Saturation at 7.5: driven, saturated lows under a dark top. Input +2 dB, output −2 dB.

## Chorus II
Deep wow and flutter (8.0) at 7½ ips, with Bass and Treble slightly down so the extremes pass the tape lighter. Stored with a 65 % blend for a chorus.

## Chorus III
A deep, slow wow (8.0) and a slow flutter at 7½ ips, output +2 dB. Stored with a 55 % blend.

## Chorus IV
A very slow, full-depth wow and a deep, slow flutter on a clean-biased (Bias 10) 3¾ ips tape: a slow swirl. Stored with a 55 % blend.

## Clean Fat
Drive and Saturation 6.5, Bias 7.5 at 30 ips, with Bass and Treble at −5.0 so mostly the mids saturate: full and clean.

## Fat II
RK2 with Drive 7.5, Saturation 6.5 and Bias 7.5 at 7½ ips, Bass and Treble at −3.0, output −3 dB: thick and warm.

## Gritty
Drive at 10 into a 3½ ips tape, with Bass and Treble lifted into it: rough, saturated and dark. Input +2 dB, output −2 dB.

## Gritty II
Drive 10 with Bias down to 3.5 at 3½ ips, Treble up and Bass down into the tape: a grittier, underbiased edge.

## Slightly Wobbly
The default tape with a moderate wow (6.1) and flutter (6.6) for a steady, noticeable wobble.

## LoFi
Drive 10 and Saturation 6.5 at 1¾ ips, very dark, with a light wow and flutter. Input +1 dB, output −1.5 dB.

## Disintegrated Memories
Everything at once: a 40 Hz to 8 kHz band, Treble +8.0 into an underbiased tape at 30 ips with large spacing, thickness and gap losses, deep wow and flutter, heavy Degrade and deep Chew. A tape falling apart.

## Funk That 1987
A 12 kHz high cut, Bass and Treble down into a tape at Bias 3.0 with a 10 um gap (a bass bump), gentle wow and flutter, light Degrade and rare, tiny Chew faults.

## Hello Hangover
Only the wow: Tape, Loss and the other stages off, and the wow at full depth. A deep, pure pitch sway.

## I Have A Radio
No tape: a 400 Hz to 6 kHz band, Degrade noise and wear, frequent Chew crinkles and the output up 4 dB. A small, crackly radio.

## Warehouse 1997
A 30 Hz to 16 kHz band, the compressor at 4 dB, an underbiased tape at 3¾ ips, Azimuth 10, an irregular wow, Degrade and a light Chew.

## Bad Tape Good Player
A 50 ips transport with a worn tape: Treble +6.6 into the tape, some spacing and thickness loss, a faint wobble, Degrade at 0.1X and a light Chew.

## Cozy Unstable
Treble +3.9 into the tape at 30 ips with 4.9 um spacing, wow and flutter at 3.0 and a light Degrade that follows the music.

## Fast Wobble
The wow at its fastest (3.5 Hz) with drift, a flutter at 4.9, a 7½ ips tape at Bias 6.0 and a touch of Degrade.

## Good Tape Bad Player
A clean 50 ips tape, Treble +6.6 into it, a quick flutter and a light wow, and a light Degrade.

## INIT
A starting point from the Carter pack: the default tape in RK2 at 30 ips, with the input filter, Degrade and Chew keys lit at settings that leave the sound almost untouched.

## Just Warmth
RK2 with Bias 4.0 at 3¾ ips and about 2 um spacing: the tape's warmth and a darker top, nothing else. Stored with a 50 % blend.

## Low Cut High Cut
A 214 Hz to 2 kHz band before an RK2 tape at 30 ips, output +3.5 dB: a narrow, boxy band.

## Old Telephone
A 349 Hz to 2 kHz band, a clean-biased RK2 tape, wow and flutter at 2 to 3, and Degrade that follows the music. Output +7.1 dB.

## Punchy Lofi Drums
A 2 kHz high cut, Drive 8.0 and Treble +3.9 into an RK2 tape at 30 ips with 4.9 um spacing, wow and flutter at 3.0 and a light Degrade.

## That Dirty LoFi
An RK2 tape at 3¾ ips with about 2 um losses, Saturation 6.6 and Bias 6.5, a wow at 4.2 and a flutter at 2.9, light Degrade and Chew.

## Underwater
A 2 ips tape with 16.5 um spacing (almost no treble left), the lows trimmed into the tape, a light compressor, RK4, and a drifting wow and flutter.

## Noise After Hit
An RK2 tape at 30 ips with Degrade noise that swells after each hit (Envelope 3.5). Input +2.3 dB, output +5.1 dB.

## Sub Beef
Drive 9.4 and Saturation 7.3 in RK2 at 15 ips, a faint wobble and Degrade at 0.1X with Envelope 6.9: thick, driven lows. Output −4 dB.

## Warm Tape
Saturation 8.5 and Drive 6.3 in NR4 at 30 ips, Bass and Treble lifted into the tape around 100 Hz, a faint wobble and a light Degrade. Output −2.1 dB.

## 808 Comp and Tone
Bass +10 into the tape around 246 Hz, a fast compressor, Saturation 9.2 and Bias 10, a 3.5 um gap, a quick flutter and light Degrade and Chew: for long bass drums.

## 808 Maker
808 Comp and Tone without the compressor, with a 6.9 um gap that puts the head bump near 110 Hz.

## Phaser Like
The flutter at full depth and a slow rate, a light wow, at 7½ ips: a slow, deep pitch sweep. Its author stored a 50 % blend, where it combs like a phaser.

## Short Plucked
Treble at +10 into a clean-biased NR4 tape at 7½ ips, a light wobble, Degrade and Chew. Output +2 dB.

## Slower Chorus
A flutter at 5.0 with the slowest rate, a light wow with drift, Bias 7.5 at 7½ ips and a touch of Degrade. Stored with a 50 % blend for a chorus.

## Vintage Chorus
Slower Chorus with a faster flutter (rate 5.0) and Bias 5.0. Stored with a 50 % blend.

## Breaking Up
A light compressor, Bias 7.5 in RK2 at 7½ ips, a fast, irregular wow, flutter at 4.5, and Degrade at 0.1X with Amount 7.1: a dark tape that crumbles.

## Hats Shorter
Drive 9.0 and Bias 1.5: the underbiased tape eats quiet tails, so hats and cymbals decay faster. Treble +4.0 into the tape; output −15 dB.

## Lofi Vibe
A 63 Hz to 2.9 kHz band, a clean-biased RK2 tape at 50 ips with 2.3 um spacing, a light wow and flutter and a light Degrade. Output +5.1 dB.

## Old MPC
A 12 kHz high cut, a clean-biased RK2 tape at 15 ips with 2.3 um spacing, a slow wow, a light flutter and a light Degrade.

## A Little Punch
Drive 7.0, Saturation 6.5 and Bias 4.0 in NR4 at 7½ ips, with a faint wobble and a faint Degrade: firm, rounded transients.

## Broken Kick
A 45 Hz to 2 kHz band, Bass +10 and Treble +7.0 into a tape at full Saturation and Bias, 15 ips with a 5.8 um coating, and a light Chew.

## LoFi Kick
A 36 Hz to 2 kHz band, Drive 6.6, Saturation and Bias at 10, 7½ ips, a light wobble and Degrade at 0.1X. Output −4 dB.

## LoFi Kick Short
LoFi Kick with Bias at 1.5, so the tails break up and end sooner, and a light Chew.

## Punch Hi Cut
A Little Punch with a 5 kHz high cut before the tape.

## Cassette Like
A slow 1.78 ips tape in RK4 with a low cut at 25 Hz, a slow flutter at 5.0, a drifting wow and a light Degrade.

## Super LoFi
The compressor at 4.2 dB, a 15 ips tape with 5.9 um spacing and 4 um thickness, a quick wow, a flutter at 4.0, light Degrade and an irregular Chew.

## 30ips Glue
A gentle, slow compressor (0.5 dB) into an RK4 tape at 30 ips with Saturation 4.5 and a faint wobble. Input −2 dB, output +3 dB.

## Just Tape Noise
A 50 ips RK2 tape with 10.7 um spacing, light Degrade noise and a light Chew.

## Subtle Tape Noise
A 30 ips tape with 10.7 um spacing, Degrade at 0.1X and a light Chew: a little hiss and a softer top.

## Tape Noise Hard Rain
A 2 kHz high cut, then Degrade with Amount 8.5: the whole sound muffled below about 400 Hz, with noise under it. Output −2.4 dB.

## Tape Noise Rain
A 3¾ ips RK2 tape with 10.7 um spacing (very dark), Degrade noise with some variance, and a light Chew.

## Almost LoFi Piano
A clean-biased RK2 tape at 30 ips with Bass +2.5 into it, a wow with drift, a light flutter and Degrade at 0.1X.

## Clean Cassette
A 100 Hz to 12 kHz band, an RK2 tape at 30 ips with light losses, a light wow and flutter and a faint Degrade. Output +3.1 dB.

## Dirtier Cassette
Clean Cassette at 7½ ips with 5.3 um spacing, a 1.9 um coating, a 3 um gap and more Degrade.

## Almost Bitcrushed
Bias at 0 and Saturation 3.0 in RK4: quiet detail breaks into a coarse grit. A 140 Hz to 11.8 kHz band, Treble up and Bass down into the tape, a wobble and light Degrade and Chew.

## Cut The Lows
A 620 Hz low cut and a 15.8 kHz high cut, Bass −6.5 into a 3¾ ips RK2 tape, a light wobble and light Degrade and Chew: thin and dark.

## LoFi Vibe
A 140 Hz to 11.8 kHz band, Bass down and Treble up into a 3¾ ips RK2 tape, a light wobble and light Degrade and Chew.

## Shorter LoFi
A 140 Hz to 3 kHz band and Bias at 1.2 in RK2 at 15 ips: decays break up and end sooner. A light wobble and Degrade.

## Shorter Snare
A 140 Hz to 11.8 kHz band and Bias at 0.5 in RK2 at 15 ips, for snares with shorter tails. A light wobble and Degrade.

## Chew Loss
Bass −10 and Treble +10 into a 7½ ips tape with large losses, a light compressor, Degrade, and Chew crinkling most of the time (Frequency 8.6).

## Drift with Me
A 50 um gap (a notch near 7.6 kHz), Drive 7.0 and Bias 8.5 at 15 ips, Treble +6.8 into the tape, and a wow with full Drift.

## Goodbye Highs
A 112 Hz to 3 kHz band into an RK2 tape at 15 ips with 6 um spacing, an 11 um coating and a 3.4 um gap: very dark.

## Heavy Drumloop
Input +6 dB, the compressor at its full 9 dB, Drive, Saturation and Bias at 10, and a Degrade with Amount 4.4: crushed and dense. Output −5.5 dB.

## Studio Time
A compressor at 3.1 dB, full Saturation at 7½ ips, a 5.2 um gap, a deep, slow wow with drift and Degrade at 0.1X. Stored with a 54 % blend.

## Tape Wide
Azimuth at 75 at 7½ ips (the left channel about 1.2 ms late), full Saturation, and a Chew that crinkles often: wide and rough.

## Thats Cool
Input +6 dB, Azimuth at 75, Saturation 8.8 at 7½ ips, a flutter at 4.2, Degrade and a light Chew.

## Vibe Drive
A 36 Hz to 17.8 kHz band, a light compressor, a clean-biased RK2 tape at 15 ips, Azimuth 17, and a drifting wow with a light flutter.

## Wack
The input filters cut below 2 kHz and above 11.9 kHz with Cut Makeup on, so only the band between goes through the tape and its full-depth flutter: the mids swim, the lows and top stay put.

## Wow Dude
A 22 Hz to 13.7 kHz band, a light compressor, Drive 10 in RK2 at 30 ips, and an irregular, drifting wow. Output −5.8 dB.

## Bleak
A 60 Hz to 18.8 kHz band, a 2 dB compressor with a long release, Drive 4.0 at 10 ips, a light wow and flutter, Degrade at 0.1X and an irregular Chew.

## Crane I
A 400 Hz low cut, a 1 dB compressor, Drive 6.0 in RK2 at 50 ips with 2 to 4 um losses, and no wobble: thin and driven.

## Crane II
A 300 Hz to 11 kHz band, Drive 6.0 and Bias 4.5 in RK2 at 25 ips, and no wobble.

## Flavor I
A 160 Hz to 12 kHz band, a light compressor, Saturation 6.0 in RK2 at 30 ips, and a faint wow and flutter.

## Flavor II
A 40 Hz to 14 kHz band, a light compressor, Drive 6.0 in RK2 at 12 ips with large losses (dark), and a light wobble.

## Flow I
A 1 dB compressor, Saturation 2.0, a 15 ips tape with a 30 um coating and a 10 um gap (dark, with a bass bump near 76 Hz), Azimuth 3 and a flutter at 3.0.

## Flow II
Flow I with Azimuth at −1.2, a deeper flutter and an irregular wow.

## High Sauce I
A 1 kHz low cut with Cut Makeup, so only the mids and highs go through the tape: the compressor at 4.2 dB, Drive 8.0, Saturation 9.6 and Bias 8.0 in NR4 at 26 ips. The lows pass clean.

## High Sauce II
High Sauce I in RK2 with Drive 6.0, Saturation 8.0 and a light wobble.

## Low Grinder
A 4 kHz high cut with Cut Makeup, so only the lows and mids go through the tape: the compressor at 4 dB, Drive 7.0, Saturation 7.0 and Bias 4.6 at 6 ips. The highs pass clean.

## Low Rider
Low Grinder without Cut Makeup: the highs above 4 kHz are gone.

## Low Smasher
A 2.4 kHz high cut with Cut Makeup, the compressor at 4.2 dB, Drive 8.8 and Saturation 9.4 at 6 ips: the lows and mids crushed, the highs clean.

## Solid Tape I
A wide band, a very light compressor, Drive 6.2, Saturation 4.2 and Bias 4.0 in RK2 at 20 ips, and an irregular, drifting wow.

## Solid Tape II
Solid Tape I with Bias 5.8, the lows lifted into the tape and a little more wow.

## Spice I
A 3 dB compressor with a long release, Drive 4.0 and Saturation 5.8 at 8 ips, Treble up and Bass down into the tape, and an irregular wow and flutter at 2.0.

## Spice II
Saturation 7.6 and Bias 6.8 in RK2 at 28 ips with a 4 um coating, and an irregular wow and flutter at 2.0.

## String Mojo
An 18 kHz high cut, a light compressor, Saturation 6.0 at 6 ips with a 50 um gap (a notch near 3 kHz), and a faint wobble.

## Init
Every parameter at its starting value: the tape in RK2 at 30 ips, Tape, Loss, Wow/Flutter and Tone on with every depth at 0. Build your own from here.
