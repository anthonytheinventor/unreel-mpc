// compression.h: the soft compressor, run at 2x.
//
// Part of UNREEL. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
// Modified from AnalogTapeModel (Plugin/Source/Processors/Compression/CompressionProcessor.cpp),
// copyright (C) Jatin Chowdhury, GPL-3.0, with chowdsp_utils' LevelDetector and SIMD decibel helpers
// and JUCE 6's float oversampler with integer latency (GPL-3.0), on 2026-11-30 (GPL-3.0 section 5a).
// Changes: two lanes; per control block. Kept as upstream: the detector's times are set for the base
// rate but it runs at 2x (so they act at half the knob's value), its attack and release arguments are
// swapped (Attack sets the falling time, Release the rising one), and the Amount ramp moves in steps
// of four oversampled samples (upstream's SIMD width).
#pragma once

#include "bypass.h"
#include "delay_line.h"
#include "fast_math.h"
#include "oversampler2x.h"
#include "smoothed_value.h"

#include <cmath>

namespace co {

struct Compression {
    static constexpr int kSimdWidth = 4;
    static constexpr float kMinusInf = -100.0f;
    Oversampler2x<CompFilters> os;
    ThiranDelay fracDelay;
    Bypass bypass;
    Smoothed<float, false> dbPlus;
    float expFactor = -1000.0f / 44100.0f;
    float tauAtt = 1.0f, tauRel = 1.0f;
    F2 yOld = splat(0.0f);
    I2 increasing = I2{-1, -1};
    bool active = false;
    float groupDbPlus = 0.0f;   // dbPlus for the current group of four oversampled samples
    float groupGain = 1.0f;     // the gain of the group, when it does not depend on the input
    int groupLeft = 0;
    bool fresh = true;          // the detector has not run since prepare

    void prepare(double sampleRate, bool onNow)
    {
        os.reset();
        fracDelay.reset();
        // juce::dsp::Oversampling<float> latency 3.137321 -> 1 - 0.137321 of fractional delay
        fracDelay.setDelay(1.0f - (3.13732100f - std::floor(3.13732100f)));
        bypass.prepare(onNow);
        dbPlus = Smoothed<float, false>();
        dbPlus.reset(sampleRate, 0.05);
        expFactor = -1000.0f / (float)sampleRate;
        yOld = splat(0.0f);
        increasing = I2{-1, -1};
        groupLeft = 0;
        fresh = true;
    }

    // after a load's reset with COMP on: the detector starts at full level, not at silence
    void primeUnity()
    {
        yOld = splat(1.0f);
        fresh = false;
    }

    static float timeConstant(float ms, float expFactor)
    {
        return ms < 1.0e-3f ? 0.0f : 1.0f - std::exp(expFactor / ms);
    }

    void startBlock(bool onNow, float amountDb, float attackMs, float releaseMs)
    {
        active = bypass.startBlock(onNow);
        if (!active) return;
        // Upstream's detector starts at 0 (silence), so switching COMP on for the first time ducks the
        // sound for about 0.3 s. Switched on while audio plays, a detector that has not run yet
        // starts at unity instead. A COMP that is on from the start runs as upstream's.
        if (fresh && bypass.fading) yOld = splat(1.0f);
        fresh = false;
        dbPlus.setTargetValue(amountDb);
        // LevelDetector::setParameters (attack, release) called as (release, attack)
        tauAtt = timeConstant(releaseMs, expFactor);
        tauRel = timeConstant(attackMs, expFactor);
        groupLeft = 0;
    }

    void endBlock()
    {
        if (active) os.snapToZero();
    }

    static inline float compressionDB(float xDB, float dbP)
    {
        if (dbP <= 0.0f) return dbP;
        const float window = 2.0f * dbP;
        return xDB < -window ? dbP : std::log(xDB + window + 1.0f) - dbP - xDB;
    }
    static inline float gainToDb(float g)
    {
        return g > 0.0f ? std::fmax(std::log10(g) * 20.0f, kMinusInf) : kMinusInf;
    }
    static inline float dbToGainSimd(float db) { return db > kMinusInf ? std::pow(10.0f, db * 0.05f) : 0.0f; }

    // compressionDB (gainToDb (|x|), dbP) then dbToGainSimd, for both lanes, with log2 and exp2 of a
    // few parts in ten million in place of log10f, logf and powf
    static inline F2 gainFast(F2 x, float dbP)
    {
        const F2 ax = vmax2(vabs(x), splat(1.0e-30f));
        const F2 xDB = vmax2(fastLog2(ax) * 6.02059991f, splat(kMinusInf));   // 20 log10 |x|
        const float window = 2.0f * dbP;
        const F2 lnArg = vmax2(xDB + (window + 1.0f), splat(1.0f));           // >= 1 where it is used
        const F2 above = fastLog2(lnArg) * 0.69314718f - dbP - xDB;
        const F2 compDB = sel(xDB < -window, splat(dbP), above);
        const F2 g = fastExp2(compDB * (0.05f * 3.32192809f));                // 10^(dB / 20)
        return sel(compDB > kMinusInf, g, splat(0.0f));
    }

    inline F2 compressOne(F2 x)
    {
        if (groupLeft == 0) {
            groupDbPlus = dbPlus.skip(kSimdWidth);
            groupLeft = kSimdWidth;
            // at an amount of 0 dB or less compressionDB is the amount itself, whatever the input:
            // one gain for the whole group
            if (groupDbPlus <= 0.0f) groupGain = dbToGainSimd(groupDbPlus);
        }
        --groupLeft;
        F2 g;
        if (groupDbPlus <= 0.0f) g = splat(groupGain);
        else g = gainFast(x, groupDbPlus);
        // LevelDetector::processSample, per lane
        const F2 tau = sel(increasing, splat(tauAtt), splat(tauRel));
        const F2 lev = yOld + tau * (g - yOld);
        increasing = lev > yOld;
        yOld = lev;
        return x * vmin2(g, lev);
    }

    // Idle parking (see Unreel.cpp). At rest the filters and the fractional delay hold +0 and the
    // detector sits where a +0 input leaves it (its gain for +0 is the same every time while Amount
    // does not move), checked by a step of a copy at the start of a control block, when every group
    // takes the ramp's target. +0 in then gives +0 out, and only the group count moves.
    bool restFlags() const { return !active || (!bypass.fading && !dbPlus.isSmoothing()); }
    bool restState() const
    {
        if (!active) return true;
        for (const F2& v : os.vUp) if (!isPlusZero(v)) return false;
        for (const F2& v : os.vDown) if (!isPlusZero(v)) return false;
        if (!isPlusZero(os.delayDown) || !isPlusZero(fracDelay.x1) || !isPlusZero(fracDelay.v)) return false;
        Compression c = *this;
        F2 v = splat(0.0f);
        c.process(&v, 1);
        if (!isPlusZero(v) || !sameBits(c.yOld, yOld) || !sameBits(c.increasing, increasing)) return false;
        for (int k = 0; k < os.kUpStages; ++k) if (!sameBits(c.os.vUp[k], os.vUp[k])) return false;
        for (int k = 0; k < os.kDownStages; ++k) if (!sameBits(c.os.vDown[k], os.vDown[k])) return false;
        return sameBits(c.os.delayDown, os.delayDown) && sameBits(c.fracDelay.x1, fracDelay.x1)
               && sameBits(c.fracDelay.v, fracDelay.v);
    }
    // n frames at rest: compressOne's group count, as 2n calls move it. A call that finds the count at
    // 0 loads the group from the idle ramp (its target, every time), so one load stands for all.
    void restSkip(int n)
    {
        if (!active) return;
        const int calls = 2 * n;
        if (calls > groupLeft) {
            const float d = dbPlus.skip(kSimdWidth);
            if (d <= 0.0f && !(d == groupDbPlus)) groupGain = dbToGainSimd(d);
            groupDbPlus = d;
        }
        groupLeft = ((groupLeft - calls) % kSimdWidth + kSimdWidth) % kSimdWidth;
    }

    void process(F2* x, int n)
    {
        if (!active) return;
        for (int i = 0; i < n; ++i) {
            const F2 dry = x[i];
            F2 u0, u1;
            os.up(dry, u0, u1);
            const F2 y0 = compressOne(u0);
            const F2 y1 = compressOne(u1);
            F2 y = fracDelay.process(os.down(y0, y1));
            x[i] = bypass.fading ? bypass.mix(y, dry) : y;
        }
    }
};

} // namespace co
