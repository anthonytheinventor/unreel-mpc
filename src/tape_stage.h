// tape_stage.h: the tape (hysteresis) stage: input clip, 2x up, the Jiles-Atherton solver with
// ramped Drive / Saturation / Bias, makeup gain, 2x down, a 35 Hz DC blocker, and the crossfade when
// the stage is switched on or off.
//
// Part of Coercivity. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
// Modified from AnalogTapeModel (Plugin/Source/Processors/Hysteresis/HysteresisProcessor.cpp and
// Plugin/Source/Processors/BypassProcessor.h), copyright (C) Jatin Chowdhury, GPL-3.0, on 2026-11-30
// (GPL-3.0 section 5a). Changes:
//   - float in two lanes; the oversampler fixed at 2x with upstream's default filters;
//   - upstream works per host block; the port works per control block of a fixed 64 frames (see
//     Coercivity.cpp), so the sound does not depend on the MPC's buffer size. Everything upstream does
//     once per block (reading the knobs, starting a ramp, the on/off crossfade, flushing tiny filter
//     states) happens once per control block, with the same per-sample arithmetic in between;
//   - V1 and STN modes, NR8 and the bias oscillator are left out.
#pragma once

#include "dc_blocker.h"
#include "hysteresis.h"
#include "oversampler2x.h"
#include "smoothed_value.h"

namespace co {

constexpr int kControlBlock = 64;

struct TapeStage {
    static constexpr int kRampSteps = 500;      // upstream's numSteps, counted at the oversampled rate
    static constexpr float kDcFreq = 35.0f;

    Oversampler2x os;
    Hysteresis hyst;
    DCBlocker dc;
    SmoothedValue<false> drive, width, sat;     // width is 1 - Bias, as upstream passes it
    SmoothedValue<true> makeup;

    Solver solver = kRK4;                       // upstream's initial value; the first block sets it
    float clipLevel = 20.0f;
    bool prevOn = true;
    bool active = false;                        // this control block runs the stage
    bool smoothing = false;                     // this control block re-cooks the solver every sample
    bool fading = false;
    float wetGain = 1.0f, wetInc = 0.0f, dryGain = 0.0f, dryInc = 0.0f;

    // HysteresisProcessor::prepareToPlay. The smoothers keep their values (upstream only resets
    // their step counts), so a fresh instance ramps Drive, Bias and Saturation up from 0 at the start.
    void prepare(double sampleRate, bool onNow)
    {
        drive.reset(kRampSteps);
        width.reset(kRampSteps);
        sat.reset(kRampSteps);
        os.reset();
        hyst.setSampleRate(sampleRate * 2.0);
        hyst.cook(drive.current, width.current, sat.current);
        hyst.reset();
        makeup.reset(kRampSteps);
        dc.prepare(sampleRate, kDcFreq);
        prevOn = onNow;
        active = fading = false;
    }

    void setSolver(int mode)
    {
        switch (mode) {
            case kRK2: solver = kRK2; clipLevel = 8.0f; break;
            case kRK4: solver = kRK4; clipLevel = 10.0f; break;
            default:   solver = kNR4; clipLevel = 12.5f; break;
        }
    }

    // Once at the start of every control block (BypassProcessor::processBlockIn and the start of
    // HysteresisProcessor::processBlock). Knob values as the parameters hold them.
    void startBlock(bool onNow, int mode, float driveKnob, float satKnob, float biasKnob)
    {
        if (!onNow && !prevOn) {
            active = false;
            return;
        }
        active = true;
        fading = onNow != prevOn;
        if (fading) {
            // BypassProcessor::processBlockOut: the processed signal ramps from 0 to 1 (switching on)
            // or 1 to 0 (switching off) across the block, the unprocessed one the other way.
            const float start = onNow ? 0.0f : 1.0f;
            wetGain = start;
            wetInc = ((1.0f - start) - start) / (float)kControlBlock;
            dryGain = 1.0f - start;
            dryInc = (start - (1.0f - start)) / (float)kControlBlock;
            prevOn = onNow;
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
        if (active) os.snapToZero();
    }

    // n frames, all inside the current control block, in place
    void process(float* left, float* right, int n)
    {
        if (!active) return;
        switch (solver) {
            case kRK2: smoothing ? run<kRK2, true>(left, right, n) : run<kRK2, false>(left, right, n); break;
            case kRK4: smoothing ? run<kRK4, true>(left, right, n) : run<kRK4, false>(left, right, n); break;
            case kNR4: smoothing ? run<kNR4, true>(left, right, n) : run<kNR4, false>(left, right, n); break;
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
    void run(float* left, float* right, int n)
    {
        const F2 lo = splat(-clipLevel), hi = splat(clipLevel);
        for (int i = 0; i < n; ++i) {
            const F2 dry = F2{left[i], right[i]};
            const F2 x = vmin2(vmax2(dry, lo), hi);   // the input clip that keeps the solver stable
            F2 u0, u1;
            os.up(x, u0, u1);
            const F2 y0 = solve<S, smooth>(u0);
            const F2 y1 = solve<S, smooth>(u1);
            F2 y = dc.process(os.down(y0, y1));
            if (fading) {
                y = y * wetGain + dry * dryGain;
                wetGain += wetInc;
                dryGain += dryInc;
            }
            left[i] = y[0];
            right[i] = y[1];
        }
    }
};

} // namespace co
