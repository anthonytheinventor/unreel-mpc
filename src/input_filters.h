// input_filters.h: the Linkwitz-Riley low cut and high cut at the input, and the optional makeup that
// adds the removed bands back (delayed by the chain's latency) at the output.
//
// Part of UNREEL. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
// Modified from AnalogTapeModel (Plugin/Source/Processors/Input_Filters/InputFilters.cpp and
// LinkwitzRileyFilter.h), copyright (C) Jatin Chowdhury, GPL-3.0, on 2026-11-30 (GPL-3.0 section 5a).
// Changes: two lanes; per control block. Upstream's LinkwitzRileyFilter::snapToZero works on copies of
// the states and so does nothing; the port does not snap either.
#pragma once

#include "bypass.h"
#include "delay_line.h"

#include <algorithm>
#include <cmath>

namespace co {

struct LinkwitzRiley {
    static constexpr float R2 = 1.41421356237f;
    float g = 0.0f, h = 0.0f;
    float cutoff = 2000.0f;
    double sampleRate = 44100.0;
    F2 s[4];

    void prepare(double sr)
    {
        sampleRate = sr;
        update();
        reset();
    }
    void reset() { for (F2& v : s) v = splat(0.0f); }
    void setCutoff(float fc)
    {
        if (fc == cutoff) return;   // update() would give the same g and h
        cutoff = fc;
        update();
    }
    void update()
    {
        g = (float)std::tan(3.14159265358979323846 * (double)cutoff / sampleRate);
        h = (float)(1.0 / (1.0 + R2 * g + g * g));
    }
    inline void process(F2 x, F2& low, F2& high)
    {
        const F2 yH = (x - (R2 + g) * s[0] - s[1]) * h;
        const F2 tB = g * yH;
        const F2 yB = tB + s[0];
        s[0] = tB + yB;
        const F2 tL = g * yB;
        const F2 yL = tL + s[1];
        s[1] = tL + yL;
        const F2 yH2 = (yL - (R2 + g) * s[2] - s[3]) * h;
        const F2 tB2 = g * yH2;
        const F2 yB2 = tB2 + s[2];
        s[2] = tB2 + yB2;
        const F2 tL2 = g * yB2;
        const F2 yL2 = tL2 + s[3];
        s[3] = tL2 + yL2;
        low = yL2;
        high = yL - R2 * yB + yH - yL2;
    }
};

struct InputFilters {
    LinkwitzRiley lowCut, highCut;
    Bypass bypass, makeupBypass;
    DelayBuffer<256> makeupDelay;     // JUCE DelayLine, Lagrange3rd; up to the chain's latency
    FracDelay makeupRead;
    float fs = 44100.0f;
    bool active = false, makeupActive = false, makeupOn = false;
    F2 cutLow[kControlBlock], cutHigh[kControlBlock];   // the removed bands, by position in the block

    void prepare(double sampleRate, bool onNow)
    {
        fs = (float)sampleRate;
        lowCut.prepare(sampleRate);
        highCut.prepare(sampleRate);
        makeupDelay.reset();
        bypass.prepare(onNow);
        makeupBypass.prepare(onNow);
        for (int i = 0; i < kControlBlock; ++i) cutLow[i] = cutHigh[i] = splat(0.0f);
    }

    void startBlock(bool onNow, float lowHz, float highHz)
    {
        active = bypass.startBlock(onNow);
        if (!active) return;
        lowCut.setCutoff(lowHz);
        highCut.setCutoff(std::min(highHz, fs * 0.48f));
    }

    // pos: the position of x[0] in the control block
    void process(F2* x, int n, int pos)
    {
        if (!active) return;
        for (int i = 0; i < n; ++i) {
            const F2 dry = x[i];
            F2 y, removedLow, removedHigh;
            lowCut.process(dry, removedLow, y);
            highCut.process(y, y, removedHigh);
            cutLow[pos + i] = removedLow;
            cutHigh[pos + i] = removedHigh;
            x[i] = bypass.fading ? bypass.mix(y, dry) : y;
        }
    }

    // Idle parking (see Unreel.cpp). At rest, +0 in gives +0 out, +0 removed bands, and leaves both
    // filters as they are: checked by stepping copies on +0. The removed bands already hold +0, which
    // is what a step at rest writes there.
    bool restFlags() const { return !active || !bypass.fading; }
    bool restState() const
    {
        if (!active) return true;
        for (int k = 0; k < 4; ++k)
            if (!isPlusZero(lowCut.s[k]) || !isPlusZero(highCut.s[k])) return false;
        LinkwitzRiley a = lowCut, b = highCut;
        F2 y, removedLow, removedHigh;
        a.process(splat(0.0f), removedLow, y);
        b.process(y, y, removedHigh);
        if (!isPlusZero(y) || !isPlusZero(removedLow) || !isPlusZero(removedHigh)) return false;
        for (int k = 0; k < 4; ++k)
            if (!sameBits(a.s[k], lowCut.s[k]) || !sameBits(b.s[k], highCut.s[k])) return false;
        return allPlusZero(cutLow, 2 * kControlBlock) && allPlusZero(cutHigh, 2 * kControlBlock);
    }
    // The makeup at rest: the removed bands (+0, above) go into a delay that holds only +0, so it adds
    // +0 (Lagrange3rd of +0 samples is +0 for every fraction it uses, 0 to 2)
    bool restMakeupFlags() const { return !makeupActive || !makeupBypass.fading; }
    bool restMakeupState() const { return !makeupActive || !makeupOn || allPlusZero(makeupDelay.buf, 2 * 256); }
    void restMakeupSkip(int n)
    {
        if (makeupActive && makeupOn) makeupDelay.w = (makeupDelay.w + n) & 255;
    }

    // At the output, after the latency compensation has set the makeup delay
    void startMakeupBlock(bool onNow, bool makeupNow, float delaySamples)
    {
        makeupActive = makeupBypass.startBlock(onNow);
        makeupOn = makeupNow;
        makeupRead = lagrange3Split(delaySamples);
    }

    void processMakeup(F2* x, int n, int pos)
    {
        if (!makeupActive) return;
        for (int i = 0; i < n; ++i) {
            const F2 dry = x[i];
            F2 y = dry;
            if (makeupOn) {
                makeupDelay.push(splat(0.0f) + cutLow[pos + i] + cutHigh[pos + i]);
                y = dry + lagrange3(makeupDelay, makeupRead);
            }
            x[i] = makeupBypass.fading ? makeupBypass.mix(y, dry) : y;
        }
    }
};

} // namespace co
