// tone.h: the tone stages before and after the tape (first-order shelves, the second the inverse of
// the first).
//
// Part of UNREEL. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
// Modified from AnalogTapeModel (Plugin/Source/Processors/Hysteresis/ToneControl.cpp), copyright (C)
// Jatin Chowdhury, GPL-3.0, with chowdsp_utils' ShelfFilter, calcFirstOrderShelf and the first-order
// bilinear transform (GPL-3.0), on 2026-11-30 (GPL-3.0 section 5a). Changes: two lanes with one set of
// ramps (upstream keeps identical ramps per channel); per control block.
#pragma once

#include "mid_side.h"   // dbToGain
#include "smoothed_value.h"

#include <cmath>
#include <initializer_list>

namespace co {

struct ToneStage {
    static constexpr float kTransFreq = 500.0f;
    Smoothed<float, true> lowGain, highGain, tFreq;
    float b0 = 1.0f, b1 = 0.0f, a1 = 0.0f;
    F2 z1 = splat(0.0f);
    float fs = 44100.0f;
    float lastFc = -1.0f, lastK = 0.0f;
    DbMemo lowDb_, highDb_;
    bool smoothing = false;

    // chowdsp CoefficientCalculators::calcFirstOrderShelf, then ConformalMaps bilinear
    void calcCoefs(float lg, float hg, float fc)
    {
        if (lg == hg) {
            b0 = lg;
            b1 = 0.0f;
            a1 = 0.0f;
            return;
        }
        const float rhoRecip = 1.0f / std::sqrt(hg / lg);
        if (fc != lastFc) {   // the tangent only when the frequency moved
            lastFc = fc;
            lastK = 1.0f / std::tan(3.14159265358979323846f * fc / fs);
        }
        const float K = lastK;
        const float bs0 = hg * rhoRecip, bs1 = lg, as0 = rhoRecip, as1 = 1.0f;
        const float a0inv = 1.0f / (as0 * K + as1 * 1.0f);
        b0 = (bs0 * K + bs1 * 1.0f) * a0inv;
        b1 = (bs0 * -K + bs1 * 1.0f) * a0inv;
        a1 = (as0 * -K + as1 * 1.0f) * a0inv;
    }

    void prepare(double sampleRate)
    {
        fs = (float)sampleRate;
        lastFc = -1.0f;
        for (auto* v : {&lowGain, &highGain, &tFreq}) *v = Smoothed<float, true>();
        lowGain.reset(sampleRate, 0.05);
        lowGain.setCurrentAndTargetValue(1.0f);
        highGain.reset(sampleRate, 0.05);
        highGain.setCurrentAndTargetValue(1.0f);
        tFreq.reset(sampleRate, 0.05);
        tFreq.setCurrentAndTargetValue(kTransFreq);
        z1 = splat(0.0f);
        calcCoefs(lowGain.target, highGain.target, tFreq.target);
    }

    void startBlock(float lowDb, float highDb, float freq)
    {
        const float lg = lowDb_(lowDb), hg = highDb_(highDb);
        if (lg != lowGain.target) lowGain.setTargetValue(lg);
        if (hg != highGain.target) highGain.setTargetValue(hg);
        if (freq != tFreq.target) tFreq.setTargetValue(freq);
        smoothing = lowGain.isSmoothing() || highGain.isSmoothing() || tFreq.isSmoothing();
    }

    // Idle parking (see Unreel.cpp): with no ramp the coefficients stand still, and a step of a copy
    // on +0 shows whether +0 in gives +0 out and keeps the state
    bool restFlags() const { return !smoothing; }
    bool restState() const
    {
        if (!isPlusZero(z1)) return false;
        ToneStage t = *this;
        F2 v = splat(0.0f);
        t.process(&v, 1);
        return isPlusZero(v) && sameBits(t.z1, z1);
    }

    void process(F2* x, int n)
    {
        for (int i = 0; i < n; ++i) {
            if (smoothing) calcCoefs(lowGain.getNextValue(), highGain.getNextValue(), tFreq.getNextValue());
            // chowdsp IIRFilter<1>: y = z1 + x b0; z1 = x b1 - y a1
            const F2 y = z1 + x[i] * b0;
            z1 = x[i] * b1 - y * a1;
            x[i] = y;
        }
    }
};

struct ToneControl {
    float dbScale = 18.0f;   // upstream uses 12 only inside Renoise
    ToneStage in, out;

    void prepare(double sampleRate)
    {
        in.prepare(sampleRate);
        out.prepare(sampleRate);
    }

    void startIn(bool on, float bass, float treble, float freq)
    {
        in.startBlock(on ? dbScale * bass : 0.0f, on ? dbScale * treble : 0.0f, freq);
    }
    void startOut(bool on, float bass, float treble, float freq)
    {
        out.startBlock(on ? -1.0f * dbScale * bass : 0.0f, on ? -1.0f * dbScale * treble : 0.0f, freq);
    }
};

} // namespace co
