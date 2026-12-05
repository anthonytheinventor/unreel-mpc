// mid_side.h: optional mid/side processing and the stereo balance, with the inverse balance at the
// output when Stereo Makeup is on.
//
// Part of UNREEL. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
// Modified from AnalogTapeModel (Plugin/Source/Processors/MidSide/MidSideProcessor.cpp), copyright
// (C) Jatin Chowdhury, GPL-3.0, with juce::dsp::Gain (JUCE 6, GPL-3.0), on 2026-11-30 (GPL-3.0
// section 5a). Changes: the two channels as two lanes; per control block. As upstream, the balance
// gains start at 0 and ramp up over 50 ms when the plugin starts.
#pragma once

#include "bypass.h"
#include "smoothed_value.h"

#include <cmath>
#include <limits>

namespace co {

// juce::Decibels::decibelsToGain (float, -100 dB floor)
inline float dbToGain(float db) { return db > -100.0f ? std::pow(10.0f, db * 0.05f) : 0.0f; }

// dbToGain of the last value asked for, worked out again only when the value changes
struct DbMemo {
    float db = std::numeric_limits<float>::quiet_NaN(), g = 0.0f;
    float operator()(float d)
    {
        if (!(d == db)) {
            db = d;
            g = dbToGain(d);
        }
        return g;
    }
};

// juce::dsp::Gain with a 50 ms ramp: a linear SmoothedValue<float> from 0
struct RampedGain {
    Smoothed<float, false> gain;
    void prepare(double sampleRate)
    {
        gain = Smoothed<float, false>();
        gain.reset(sampleRate, 0.05);
    }
    DbMemo toGain;
    void setGainDecibels(float db) { gain.setTargetValue(toGain(db)); }
};

struct MidSide {
    static constexpr float kBalanceDb = 6.0f;
    RampedGain inGain[2], outGain[2];
    Smoothed<float, false> fadeSmooth;
    bool curMS = false, prevMS = false;
    // this control block
    bool msParam = false, makeup = true;
    float fadeStart = 1.0f, fadeInc = 0.0f, fadeGain = 1.0f;
    bool fading = false;

    void prepare(double sampleRate, bool msNow)
    {
        fadeSmooth = Smoothed<float, false>();
        fadeSmooth.reset(sampleRate, 0.04);
        for (auto& g : inGain) g.prepare(sampleRate);
        for (auto& g : outGain) g.prepare(sampleRate);
        curMS = prevMS = msNow;
    }

    void startInput(float balance)
    {
        inGain[0].setGainDecibels(balance * kBalanceDb);
        inGain[1].setGainDecibels(balance * -kBalanceDb);
    }

    // MidSideProcessor::processInput, n frames
    void processInput(F2* x, int n)
    {
        const float m3 = minus3_(-3.0f);
        for (int i = 0; i < n; ++i) {
            float l = x[i][0], r = x[i][1];
            if (curMS) {
                const float mid = l + r;
                float side = 2.0f * r;
                side = side + mid * -1.0f;
                side = side * -1.0f;
                l = mid * m3;
                r = side * m3;
            }
            l *= inGain[0].gain.getNextValue();
            r *= inGain[1].gain.getNextValue();
            x[i] = F2{l, r};
        }
    }

    // The start of processOutput for this control block
    void startOutput(bool msNow, bool makeupNow, float balance)
    {
        msParam = msNow;
        makeup = makeupNow;
        if (prevMS != msNow && !fadeSmooth.isSmoothing()) {
            fadeSmooth.setCurrentAndTargetValue(1.0f);
            fadeSmooth.setTargetValue(0.0f);
        }
        if (makeup) {
            outGain[0].setGainDecibels(balance * -kBalanceDb);
            outGain[1].setGainDecibels(balance * kBalanceDb);
        }
        fading = fadeSmooth.isSmoothing();
        if (fading) {
            // applyGainRamp over the whole (control) block
            fadeStart = fadeSmooth.current;
            const float end = fadeSmooth.skip(kControlBlock);
            fadeInc = (end - fadeStart) / (float)kControlBlock;
            fadeGain = fadeStart;
            if (end == 0.0f) {
                fadeSmooth.setTargetValue(1.0f);
                pendingSwitch = true;
            }
        }
    }

    void processOutput(F2* x, int n)
    {
        const float p3 = plus3_(3.0f);
        for (int i = 0; i < n; ++i) {
            float l = x[i][0], r = x[i][1];
            if (makeup) {
                l *= outGain[0].gain.getNextValue();
                r *= outGain[1].gain.getNextValue();
            }
            if (curMS) {
                l *= p3;
                r *= p3;
                r *= -1.0f;
                l = l + r * -1.0f;
                l *= 0.5f;
                r = r + l;
            }
            if (fading) {
                l *= fadeGain;
                r *= fadeGain;
                fadeGain += fadeInc;
            }
            x[i] = F2{l, r};
        }
    }

    // Idle parking (see Unreel.cpp): without mid/side, fades or moving gains, +0 in is +0 out (the
    // gains are never below 0) and nothing moves. Mid/side turns +0 into -0, so it never rests.
    bool restIn() const { return !curMS && !inGain[0].gain.isSmoothing() && !inGain[1].gain.isSmoothing(); }
    bool restOut() const
    {
        return !curMS && !fading && !pendingSwitch
               && (!makeup || (!outGain[0].gain.isSmoothing() && !outGain[1].gain.isSmoothing()));
    }

    // End of the control block: at the bottom of a fade the new mode takes over
    void endBlock()
    {
        if (pendingSwitch) {
            curMS = msParam;
            prevMS = curMS;
            pendingSwitch = false;
        }
    }

    bool pendingSwitch = false;
    DbMemo minus3_, plus3_;
};

} // namespace co
