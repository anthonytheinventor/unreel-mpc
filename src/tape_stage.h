// tape_stage.h: the tape (hysteresis) stage: input clip, 2x up, the Jiles-Atherton solver with
// ramped Drive / Saturation / Bias, makeup gain, 2x down, a 35 Hz DC blocker, and the crossfade when
// the stage is switched on or off.
//
// Part of Coercivity. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
// Modified from AnalogTapeModel (Plugin/Source/Processors/Hysteresis/HysteresisProcessor.cpp and
// Plugin/Source/Processors/BypassProcessor.h), copyright (C) Jatin Chowdhury, GPL-3.0, on 2026-11-30
// (GPL-3.0 section 5a). Changes:
//   - float in two lanes; the oversampler fixed at 2x, with upstream's two filter choices (Min Phase,
//     the default, and Linear Phase); the filters switched to start from silence (upstream keeps two
//     oversamplers and the one switched to resumes from where it last stopped);
//   - upstream works per host block; the port works per control block of a fixed 64 frames (see
//     Coercivity.cpp), so the sound does not depend on the MPC's buffer size. Everything upstream does
//     once per block (reading the knobs, starting a ramp, the on/off crossfade, flushing tiny filter
//     states) happens once per control block, with the same per-sample arithmetic in between;
//   - V1 mode, NR8 and the bias oscillator are left out.
#pragma once

#include "bypass.h"
#include "dc_blocker.h"
#include "hysteresis.h"
#include "oversampler2x.h"
#include "oversampler2x_fir.h"
#include "smoothed_value.h"

namespace co {

struct TapeStage {
    static constexpr int kRampSteps = 500;      // upstream's numSteps, counted at the oversampled rate
    static constexpr float kDcFreq = 35.0f;

    Oversampler2x<HystFilters> os;              // Min Phase
    Oversampler2xFIR fir;                       // Linear Phase
    bool linear = false;                        // the oversampler in use is fir
    Hysteresis hyst;
    DCBlocker dc;
    SmoothedValue<false> drive, width, sat;     // width is 1 - Bias, as upstream passes it
    SmoothedValue<true> makeup;

    Solver solver = kRK4;                       // upstream's initial value; the first block sets it
    float clipLevel = 20.0f;
    Bypass bypass;
    bool active = false;                        // this control block runs the stage
    bool smoothing = false;                     // this control block re-cooks the solver every sample

    // HysteresisProcessor::prepareToPlay. The smoothers keep their values (upstream only resets
    // their step counts), so a fresh instance ramps Drive, Bias and Saturation up from 0 at the start.
    void prepare(double sampleRate, bool onNow, bool linearNow)
    {
        linear = linearNow;
        fir.reset();
        drive.reset(kRampSteps);
        width.reset(kRampSteps);
        sat.reset(kRampSteps);
        os.reset();
        hyst.setSampleRate(sampleRate * 2.0);
        hyst.cook(drive.current, width.current, sat.current);
        hyst.reset();
        makeup.reset(kRampSteps);
        dc.prepare(sampleRate, kDcFreq);
        bypass.prepare(onNow);
        active = false;
    }

    void setSolver(int mode)
    {
        switch (mode) {
            case kRK2: solver = kRK2; clipLevel = 8.0f; break;
            case kRK4: solver = kRK4; clipLevel = 10.0f; break;
            case kNR4: solver = kNR4; clipLevel = 12.5f; break;
            default:   solver = kSTN; clipLevel = 20.0f; break;
        }
        hyst.setStnActive(solver == kSTN);
    }

    // Once at the start of every control block (BypassProcessor::processBlockIn and the start of
    // HysteresisProcessor::processBlock). Knob values as the parameters hold them.
    void startBlock(bool onNow, int mode, bool linearNow, float driveKnob, float satKnob, float biasKnob)
    {
        active = bypass.startBlock(onNow);
        if (!active) return;
        if (linearNow != linear) {   // HysteresisProcessor::setOversampling
            linear = linearNow;
            if (linear) fir.reset();
            else os.reset();
            hyst.cook(drive.current, width.current, sat.current);
            hyst.reset();
        }
        setSolver(mode);
        drive.setTargetValue((double)driveKnob);
        sat.setTargetValue((double)satKnob);
        width.setTargetValue((double)(1.0f - biasKnob));
        makeup.setTargetValue((1.0 + 0.6 * width.target) / (0.5 + 1.5 * (1.0 - sat.target)));
        smoothing = drive.isSmoothing() || width.isSmoothing() || sat.isSmoothing();
    }

    // Once at the end of every control block
    void endBlock()
    {
        if (active && !linear) os.snapToZero();
    }

    // n frames, all inside the current control block, in place
    void process(F2* x, int n)
    {
        if (!active) return;
        switch (solver) {
            case kRK2: smoothing ? runOs<kRK2, true>(x, n) : runOs<kRK2, false>(x, n); break;
            case kRK4: smoothing ? runOs<kRK4, true>(x, n) : runOs<kRK4, false>(x, n); break;
            case kNR4: smoothing ? runOs<kNR4, true>(x, n) : runOs<kNR4, false>(x, n); break;
            case kSTN: smoothing ? runOs<kSTN, true>(x, n) : runOs<kSTN, false>(x, n); break;
        }
    }

private:
    template <Solver S, bool smooth>
    inline F2 solve(F2 H)
    {
        if (smooth) {
            const double d = drive.getNextValue();
            const double w = width.getNextValue();
            const double s = sat.getNextValue();
            hyst.cook(d, w, s);
        }
        return hyst.process<S>(H) * (float)makeup.getNextValue();
    }

    template <Solver S, bool smooth>
    void runOs(F2* x, int n)
    {
        if (linear) run<S, smooth>(fir, x, n);
        else run<S, smooth>(os, x, n);
    }

    template <Solver S, bool smooth, typename OS>
    void run(OS& o, F2* x, int n)
    {
        const F2 lo = splat(-clipLevel), hi = splat(clipLevel);
        for (int i = 0; i < n; ++i) {
            const F2 dry = x[i];
            const F2 c = vmin2(vmax2(dry, lo), hi);   // the input clip that keeps the solver stable
            F2 u0, u1;
            o.up(c, u0, u1);
            const F2 y0 = solve<S, smooth>(u0);
            const F2 y1 = solve<S, smooth>(u1);
            F2 y = dc.process(o.down(y0, y1));
            if (bypass.fading) y = bypass.mix(y, dry);
            x[i] = y;
        }
    }
};

} // namespace co
