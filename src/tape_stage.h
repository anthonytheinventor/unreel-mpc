// tape_stage.h: the tape (hysteresis) stage: input clip, 2x up, the Jiles-Atherton solver with
// ramped Drive / Saturation / Bias, makeup gain, 2x down, a 35 Hz DC blocker, and the crossfade when
// the stage is switched on or off.
//
// Part of UNREEL. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
// Modified from AnalogTapeModel (Plugin/Source/Processors/Hysteresis/HysteresisProcessor.cpp and
// Plugin/Source/Processors/BypassProcessor.h), copyright (C) Jatin Chowdhury, GPL-3.0, on 2026-11-30
// (GPL-3.0 section 5a). Changes:
//   - float in two lanes; the oversampler at 2x (the default) or 4x, with upstream's two filter
//     choices (Min Phase, the default, and Linear Phase); 4x is JUCE's two 2x stages in a row, as
//     upstream's; the filters switched to start from silence (upstream keeps one oversampler per
//     choice and the one switched to resumes from where it last stopped); upstream's 1x, 8x and 16x
//     are left out;
//   - upstream works per host block; the port works per control block of a fixed 64 frames (see
//     Unreel.cpp), so the sound does not depend on the MPC's buffer size. Everything upstream does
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

    Oversampler2x<HystFilters> os;              // Min Phase (at 4x, the first stage)
    Oversampler2xFIR fir;                       // Linear Phase (at 4x, the first stage)
    Oversampler2x<HystFilters2> os2;            // 4x: the second stages
    HalfBandFIR<FirStage2> fir2;
    bool linear = false;                        // the oversampler in use is fir
    bool quad = false;                          // 4x
    Hysteresis hyst;
    DCBlocker dc;
    SmoothedValue<false> drive, width, sat;     // width is 1 - Bias, as upstream passes it
    SmoothedValue<true> makeup;

    double fs = 44100.0;
    Solver solver = kRK4;                       // upstream's initial value; the first block sets it
    float clipLevel = 20.0f;
    Bypass bypass;
    bool active = false;                        // this control block runs the stage
    bool smoothing = false;                     // this control block re-cooks the solver every sample

    // HysteresisProcessor::prepareToPlay. The smoothers keep their values (upstream only resets
    // their step counts), so a fresh instance ramps Drive, Bias and Saturation up from 0 at the start.
    void prepare(double sampleRate, bool onNow, bool linearNow, bool quadNow)
    {
        fs = sampleRate;
        linear = linearNow;
        quad = quadNow;
        fir.reset();
        fir2.reset();
        os2.reset();
        drive.reset(kRampSteps);
        width.reset(kRampSteps);
        sat.reset(kRampSteps);
        os.reset();
        hyst.setSampleRate(sampleRate * (quad ? 4.0 : 2.0));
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
    // A FILTER or RATE flip while the stage plays: one control block fades the stage out with the
    // old filters, the next switches them and fades the stage back in (the stage keys' fade), so
    // the flip does not click. Upstream switches at once.
    bool switchPending = false;

    void startBlock(bool onNow, int mode, bool linearNow, bool quadNow, float driveKnob, float satKnob, float biasKnob)
    {
        const bool change = linearNow != linear || quadNow != quad;
        if (switchPending) {
            switchPending = false;
            active = bypass.startBlock(onNow);
        } else if (change && onNow && bypass.prevOn) {
            switchPending = true;
            active = bypass.startBlock(false);
            if (!active) return;
            linearNow = linear;      // this block still runs the old filters
            quadNow = quad;
        } else {
            active = bypass.startBlock(onNow);
        }
        if (!active) return;
        if (linearNow != linear || quadNow != quad) {   // HysteresisProcessor::setOversampling
            if (quadNow != quad) hyst.setSampleRate(fs * (quadNow ? 4.0 : 2.0));
            linear = linearNow;
            quad = quadNow;
            if (linear) fir.reset();
            else os.reset();
            fir2.reset();
            os2.reset();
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
        if (active && !linear) {
            os.snapToZero();
            if (quad) os2.snapToZero();
        }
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

    // ----- idle parking (see Unreel.cpp) -----
    // The front of the stage (clip, up, solver) at rest: with +0 in, every up filter holds +0 (Min Phase:
    // allpass states; Linear Phase: rings), so it hands +0 to every solver call; and the solver is at a
    // fixed point for +0 (checked by a step of a copy: the same state after it), so every call returns
    // the same value and moves nothing. The tape's remanence makes that value M a constant other than
    // 0, so the down filters and the DC blocker after them keep running (processRestFront), and their
    // output is not +0 in general. y: what solve () returns at rest.
    bool restFlags() const
    {
        return !active || (!bypass.fading && !smoothing && !makeup.isSmoothing() && !switchPending);
    }
    bool restFront(F2& y) const
    {
        if (!active) return true;
        if (!isPlusZero(hyst.H_n1) || !isPlusZero(hyst.H_d_n1)) return false;
        if (linear) {
            if (!fir.upState.allPlusZero() || (quad && !fir2.upState.allPlusZero())) return false;
        } else {
            for (const F2& v : os.vUp) if (!isPlusZero(v)) return false;
            if (quad) for (const F2& v : os2.vUp) if (!isPlusZero(v)) return false;
        }
        Hysteresis h = hyst;
        const F2 zero = splat(0.0f);
        F2 M;
        switch (solver) {
            case kRK2: M = h.process<kRK2>(zero); break;
            case kRK4: M = h.process<kRK4>(zero); break;
            case kNR4: M = h.process<kNR4>(zero); break;
            default:   M = h.process<kSTN>(zero); break;
        }
        if (!sameBits(h.M_n1, hyst.M_n1) || !sameBits(h.H_n1, hyst.H_n1) || !sameBits(h.H_d_n1, hyst.H_d_n1)
            || h.resets != hyst.resets)
            return false;
        y = M * (float)makeup.target;   // solve (): the idle ramp's getNextValue () is its target
        return true;
    }
    // n frames of +0 in with the front at rest: the up filters are left out (a Linear Phase ring only
    // moves its positions), every solver call gives y, the down filters and the DC blocker run as in run().
    void processRestFront(F2* x, int n, F2 y)
    {
        if (!active) return;
        if (quad) {
            if (linear) {
                fir.upState.skip(n);
                fir2.upState.skip(2 * n);
                for (int i = 0; i < n; ++i) {
                    const F2 d0 = fir2.down(y, y);
                    const F2 d1 = fir2.down(y, y);
                    x[i] = dc.process(fir.down(d0, d1));
                }
            } else {
                for (int i = 0; i < n; ++i) x[i] = dc.process(downMin(y));
            }
        } else if (linear) {
            fir.upState.skip(n);
            for (int i = 0; i < n; ++i) x[i] = dc.process(fir.down(y, y));
        } else {
            for (int i = 0; i < n; ++i) x[i] = dc.process(downMin(y));
        }
    }
    // Min Phase: the down filters fed y at every oversampled sample, as run() and run4() call them
    static inline F2 downMin(Oversampler2x<HystFilters>& o1, Oversampler2x<HystFilters2>& o2, bool quad, F2 y)
    {
        if (quad) {
            const F2 d0 = o2.down(y, y);
            const F2 d1 = o2.down(y, y);
            return o1.down(d0, d1);
        }
        return o1.down(y, y);
    }
    inline F2 downMin(F2 y) { return downMin(os, os2, quad, y); }
    // The down filters at rest too (Min Phase). Fed the same y at every step, they settle into a pattern
    // that repeats with the control block: from the state at a block's start, the block's 64 steps give
    // the same 64 values and, after the block's snapToZero, the same start state again (a fixed point, a
    // cycle of two that rounding keeps up, or states so small that the snap clears them every block and
    // they grow back the same way). restDown, at the start of a control block, runs one block of steps on
    // copies to show it, and keeps the 64 values and the states at both ends. processRestDown hands the
    // DC blocker those values and leaves the filters where the steps would have: at the block's end the
    // kept end state (which the snap turns into the start state), inside a block the start state stepped
    // on with downMin itself.
    Oversampler2x<HystFilters> restOsStart, restOsEnd;
    Oversampler2x<HystFilters2> restOs2Start, restOs2End;
    F2 restD[kControlBlock];
    F2 restY = splat(0.0f);
    bool restDown(F2 y)
    {
        if (!active) return true;
        if (linear) return false;
        Oversampler2x<HystFilters> a = os;
        Oversampler2x<HystFilters2> b = os2;
        for (int k = 0; k < kControlBlock; ++k) restD[k] = downMin(a, b, quad, y);
        Oversampler2x<HystFilters> as = a;
        Oversampler2x<HystFilters2> bs = b;
        as.snapToZero();                // endBlock ()
        if (quad) bs.snapToZero();
        if (__builtin_memcmp(&as, &os, sizeof os) != 0 || __builtin_memcmp(&bs, &os2, sizeof os2) != 0) return false;
        restOsStart = os;
        restOs2Start = os2;
        restOsEnd = a;
        restOs2End = b;
        restY = y;
        return true;
    }
    // pos: the position of x[0] in the control block
    void processRestDown(F2* x, int n, int pos)
    {
        if (!active) return;
        for (int i = 0; i < n; ++i) x[i] = dc.process(restD[pos + i]);
        if (pos + n == kControlBlock) {
            os = restOsEnd;
            os2 = restOs2End;
        } else {
            os = restOsStart;
            os2 = restOs2Start;
            for (int k = 0; k < pos + n; ++k) downMin(restY);
        }
    }
    // The whole stage at rest: the down filters at a fixed point (one step leaves them as they are, so
    // every step gives restD[0]), and the DC blocker fed that value at a fixed point too, with +0 out
    // (steps of copies). Then nothing in the stage moves at all.
    bool restFull() const
    {
        if (!active) return true;
        Oversampler2x<HystFilters> a = os;
        Oversampler2x<HystFilters2> b = os2;
        const F2 d = downMin(a, b, quad, restY);
        if (__builtin_memcmp(&a, &os, sizeof os) != 0 || __builtin_memcmp(&b, &os2, sizeof os2) != 0) return false;
        DCBlocker c = dc;
        const F2 v = c.process(d);
        return isPlusZero(v) && __builtin_memcmp(&c, &dc, sizeof dc) == 0;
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
        if (quad) {
            if (linear) run4<S, smooth>(fir, fir2, x, n);
            else run4<S, smooth>(os, os2, x, n);
        } else {
            if (linear) run<S, smooth>(fir, x, n);
            else run<S, smooth>(os, x, n);
        }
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

    // 4x: JUCE runs the first stage over the block, then the second on its output (and back down in
    // the reverse order); per sample, in the same order, the result is the same
    template <Solver S, bool smooth, typename OS1, typename OS2>
    void run4(OS1& o1, OS2& o2, F2* x, int n)
    {
        const F2 lo = splat(-clipLevel), hi = splat(clipLevel);
        for (int i = 0; i < n; ++i) {
            const F2 dry = x[i];
            const F2 c = vmin2(vmax2(dry, lo), hi);
            F2 u0, u1, v0, v1, v2, v3;
            o1.up(c, u0, u1);
            o2.up(u0, v0, v1);
            o2.up(u1, v2, v3);
            const F2 y0 = solve<S, smooth>(v0);
            const F2 y1 = solve<S, smooth>(v1);
            const F2 y2 = solve<S, smooth>(v2);
            const F2 y3 = solve<S, smooth>(v3);
            const F2 d0 = o2.down(y0, y1);
            const F2 d1 = o2.down(y2, y3);
            F2 y = dc.process(o1.down(d0, d1));
            if (bypass.fading) y = bypass.mix(y, dry);
            x[i] = y;
        }
    }
};

} // namespace co
