// chew_degrade.h: the chew (crinkled tape dropouts) and degrade (noise, lowpass and gain wander) stages.
//
// Part of UNREEL. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
// Modified from AnalogTapeModel (Plugin/Source/Processors/Chew/ChewProcessor.cpp, Dropout.h,
// Plugin/Source/Processors/Degrade/DegradeProcessor.cpp, DegradeNoise.h, DegradeFilter.h and
// GainProcessor.h), copyright (C) Jatin Chowdhury, GPL-3.0, with chowdsp_utils' LevelDetector
// (GPL-3.0) and JUCE 6's FastMathApproximations::tan (GPL-3.0), on 2026-11-30 (GPL-3.0 section 5a).
// Changes: two lanes with one set of ramps; per control block (64 frames, upstream's chew piece size).
// Deliberate change: upstream sets Degrade's envelope time constants before its level detector knows
// the sample rate, so a freshly loaded instance has negative constants until the next re-cook (a muted
// start, then a burst up to about +39 dBFS); here the detector is prepared first.
#pragma once

#include "bypass.h"
#include "dc_blocker.h"     // DCBlocker::fastTan
#include "juce_random.h"
#include "mid_side.h"       // dbToGain
#include "smoothed_value.h"

#include <algorithm>
#include <cmath>

namespace co {

// DegradeFilter: a first-order lowpass with a 200-step (or as reset) multiplicative frequency ramp
struct DegradeFilter {
    Smoothed<float, true> freq;
    float fs = 44100.0f;
    float b0 = 1.0f, b1 = 0.0f, a1 = 0.0f;
    F2 z1 = splat(0.0f);

    DegradeFilter()
    {
        freq.setCurrentAndTargetValue(20000.0f);
        freq.reset(200);
    }
    void reset(float sampleRate, int steps)
    {
        fs = sampleRate;
        z1 = splat(0.0f);
        if (steps > 0) freq.reset(steps);
        freq.setCurrentAndTargetValue(freq.target);
        calcCoefs(freq.current);
    }
    void calcCoefs(float fc)
    {
        const float wc = 6.283185307f * fc / fs;
        const float c = 1.0f / DCBlocker::fastTan(wc / 2.0f);
        const float a0 = c + 1.0f;
        b0 = 1 / a0;
        b1 = b0;
        a1 = (1.0f - c) / a0;
    }
    void setFreq(float f) { freq.setTargetValue(f); }
    // Idle parking: the coefficient steps of n samples, as process () takes them
    void restSkip(int n)
    {
        for (int i = 0; i < n && freq.isSmoothing(); ++i) calcCoefs(freq.getNextValue());
    }
    inline F2 process(F2 x)
    {
        if (freq.isSmoothing()) calcCoefs(freq.getNextValue());
        const F2 y = z1 + x * b0;
        z1 = x * b1 - y * a1;
        return y;
    }
};

// chowdsp::LevelDetector on one (mono) signal
struct LevelDetector {
    float expFactor = 1.0f;
    float yOld = 0.0f;
    bool increasing = true;
    float tauAtt = 1.0f, tauRel = 1.0f;

    void prepare(double sampleRate)
    {
        expFactor = -1000.0f / (float)sampleRate;
        yOld = 0.0f;
        increasing = true;
    }
    static float timeConstant(float ms, float e) { return ms < 1.0e-3f ? 0.0f : 1.0f - std::exp(e / ms); }
    void setParameters(float attackMs, float releaseMs)
    {
        tauAtt = timeConstant(attackMs, expFactor);
        tauRel = timeConstant(releaseMs, expFactor);
    }
    inline float process(float x)
    {
        const float tau = increasing ? tauAtt : tauRel;
        x = yOld + tau * (x - yOld);
        increasing = x > yOld;
        yOld = x;
        return x;
    }
};

// GainProcessor: a ramp across a block whenever the gain changes
struct BlockGain {
    float cur = 1.0f, old = 0.0f, start = 1.0f, inc = 0.0f;
    bool ramp = false;
    void prepare() { old = cur; }
    void setGain(float g)
    {
        if (g == cur) return;
        old = cur;
        cur = g;
    }
    void blockStart()
    {
        ramp = cur != old;
        start = old;
        inc = (cur - old) / (float)kControlBlock;
        old = cur;
    }
    float at(int pos) const { return ramp ? start + inc * (float)pos : cur; }
};

struct Chew {
    JuceRandom random;
    Bypass bypass;
    DegradeFilter filt;
    Smoothed<float, false> mixSmooth, powerSmooth;
    float sampleRate = 44100.0f;
    float mix = 0.0f, power = 0.0f;
    int samplesUntilChange = 1000;
    bool isCrinkled = false;
    int sampleCounter = 0;
    bool active = false, dropoutOn = false;
    float depth = 0.0f, freq = 0.0f, var = 0.0f;

    int dryTime()
    {
        const float tScale = std::pow(freq, 0.1f);
        const float varScale = std::pow(random.nextFloat() * 2.0f, var);
        return random.nextInt((int)((1.0 - tScale) * sampleRate * varScale),
                              (int)((2 - 1.99 * tScale) * sampleRate * varScale));
    }
    int wetTime()
    {
        const float tScale = std::pow(freq, 0.1f);
        const double start = 0.2 + 0.8 * depth;
        const double end = start - (0.001 + 0.01 * depth);
        const float varScale = std::pow(random.nextFloat() * 2.0f, var);
        return random.nextInt((int)((1.0 - tScale) * sampleRate * varScale),
                              (int)(((1.0 - tScale) + start - end * tScale) * sampleRate * varScale));
    }

    void prepare(double sr, bool onNow, float depthNow, float freqNow, float varNow)
    {
        sampleRate = (float)sr;
        depth = depthNow;
        freq = freqNow;
        var = varNow;
        mixSmooth = Smoothed<float, false>();
        mixSmooth.reset(sr, 0.01);
        powerSmooth = Smoothed<float, false>();
        powerSmooth.reset(sr, 0.005);
        filt.reset(sampleRate, (int)(sr * 0.02));
        isCrinkled = false;
        samplesUntilChange = dryTime();
        sampleCounter = 0;
        bypass.prepare(onNow);
    }

    // ChewProcessor::processShortBlock up to the dropout
    void startBlock(bool onNow, float depthNow, float freqNow, float varNow)
    {
        active = bypass.startBlock(onNow);
        if (!active) return;
        depth = depthNow;
        freq = freqNow;
        var = varNow;
        const float highFreq = std::min(22000.0f, 0.49f * sampleRate);
        const float freqChange = highFreq - 5000.0f;
        if (freq == 0.0f) {
            mix = 0.0f;
            filt.setFreq(highFreq);
        } else if (freq == 1.0f) {
            mix = 1.0f;
            power = 3.0f * depth;
            filt.setFreq(highFreq - freqChange * depth);
        } else if (sampleCounter >= samplesUntilChange) {
            sampleCounter = 0;
            isCrinkled = !isCrinkled;
            if (isCrinkled) {
                mix = 1.0f;
                power = (1.0f + 2.0f * random.nextFloat()) * depth;
                filt.setFreq(highFreq - freqChange * depth);
                samplesUntilChange = wetTime();
            } else {
                mix = 0.0f;
                filt.setFreq(highFreq);
                samplesUntilChange = dryTime();
            }
        } else {
            power = (1.0f + 2.0f * random.nextFloat()) * depth;
            if (isCrinkled) filt.setFreq(highFreq - freqChange * depth);
        }
        mixSmooth.setTargetValue(mix);
        powerSmooth.setTargetValue(1.0f + power);
        dropoutOn = !(mixSmooth.target == 0.0f && !mixSmooth.isSmoothing());
    }

    // Idle parking (see Unreel.cpp). At rest (+0 in, the filter state +0) the dropout gives +0 for
    // every mix in [0, 1] and power of 0 or more (the sign factor of +0 is +0), and the lowpass keeps
    // +0 and gives +0 whatever its coefficients do (b0 = b1 > 0): +0 out. Only the ramps and the
    // sample count move.
    bool restFlags() const { return !active || !bypass.fading; }
    bool restState() const { return !active || isPlusZero(filt.z1); }
    void restSkip(int n)
    {
        if (!active) return;
        if (dropoutOn)
            for (int i = 0; i < n && (mixSmooth.isSmoothing() || powerSmooth.isSmoothing()); ++i) {
                mixSmooth.getNextValue();
                powerSmooth.getNextValue();
            }
        filt.restSkip(n);
        sampleCounter += n;
    }

    void process(F2* x, int n)
    {
        if (!active) return;
        for (int i = 0; i < n; ++i) {
            const F2 dry = x[i];
            F2 y = dry;
            if (dropoutOn) {
                const float m = mixSmooth.getNextValue();
                const float p = powerSmooth.getNextValue();
                for (int c = 0; c < 2; ++c) {
                    const float v = y[c];
                    const float sign = (float)((0.0f < v) - (v < 0.0f));
                    y[c] = m * (std::pow(std::fabs(v), p) * sign) + (1.0f - m) * v;
                }
            }
            y = filt.process(y);
            x[i] = bypass.fading ? bypass.mix(y, dry) : y;
        }
        sampleCounter += n;
    }
};

struct Degrade {
    static constexpr int kSmallBlock = 2048;
    JuceRandom random;           // filter frequency and gain variance
    JuceRandom noiseRandom[2];   // DegradeNoise, one per channel
    Bypass bypass;
    DegradeFilter filters[2];    // one per channel: each gets its own random frequency
    LevelDetector level;
    BlockGain gain;
    float fs = 44100.0f;
    float noiseCur = 0.0f, noisePrev = 0.0f;
    int sampleCounter = 0;
    bool active = false, applyEnvelope = false, noiseRamp = false;
    float noiseStart = 0.0f;
    // knobs
    bool point1x = false;
    float depth = 0.0f, amt = 0.0f, var = 0.0f, env = 0.0f;

    void setKnobs(bool p1x, float d, float a, float v, float e)
    {
        point1x = p1x;
        depth = d;
        amt = a;
        var = v;
        env = e;
    }

    // DegradeProcessor::cookParams. withChannels is false on an instance's first prepare, where
    // upstream's per-channel noise generators and filters do not exist yet (no filter draws, no noise
    // gain); later prepares and every re-cook see both channels.
    void cookParams(bool withChannels)
    {
        const float depthValue = point1x ? depth * 0.1f : depth;
        const float freqHz = 200.0f * powf(20000.0f / 200.0f, 1.0f - amt);
        const float gainDB = -24.0f * depthValue;
        if (withChannels) {
            noiseCur = 0.5f * depthValue * amt;
            for (int c = 0; c < 2; ++c)   // one draw per channel's filter, left first
                filters[c].setFreq(std::min(freqHz + (var * (freqHz / 0.6f) * (random.nextFloat() - 0.5f)), 0.49f * fs));
        }
        const float envSkew = 1.0f - std::pow(env, 0.8f);
        level.setParameters(10.0f, 20.0f * std::pow(5000.0f / 20.0f, envSkew));
        gain.setGain(dbToGain(std::min(gainDB + (var * 36.0f * (random.nextFloat() - 0.5f)), 3.0f)));
    }

    // DegradeProcessor::prepareToPlay
    void prepare(double sampleRate, bool onNow)
    {
        fs = (float)sampleRate;
        level.prepare(sampleRate);   // before the cook, unlike upstream (see the note at the top)
        cookParams(prepared);
        noisePrev = noiseCur;
        for (auto& f : filters) f.reset(fs, 20);
        gain.prepare();
        bypass.prepare(onNow);
        sampleCounter = 0;
        prepared = true;
    }
    bool prepared = false;

    void startBlock(bool onNow)
    {
        active = bypass.startBlock(onNow);
        if (!active) return;
        sampleCounter += kControlBlock;
        if (sampleCounter >= kSmallBlock) {
            cookParams(true);
            sampleCounter = 0;
        }
        applyEnvelope = env > 0.0f;
        noiseRamp = noiseCur != noisePrev;
        noiseStart = noisePrev;
        noisePrev = noiseCur;
        gain.blockStart();
    }

    // Idle parking (see Unreel.cpp). At rest (+0 in, both filter states and the detector at +0, the
    // detector not rising) the detector stays at +0; the noise is +0 when its level is 0, or is
    // multiplied by the +0 envelope, and +0 plus either zero is +0; the lowpasses keep +0 (b0 = b1 > 0)
    // and the gain (above 0) keeps it: +0 out. The noise generators and the filter ramps move.
    bool restFlags() const
    {
        return !active || (!bypass.fading && (applyEnvelope || (noiseCur == 0.0f && noiseStart == 0.0f)));
    }
    bool restState() const
    {
        return !active || (isPlusZero(filters[0].z1) && isPlusZero(filters[1].z1) && !level.increasing
                           && isPlusZero(splat(level.yOld)));
    }
    void restSkip(int n)
    {
        if (!active) return;
        noiseRandom[0].skip(n);
        noiseRandom[1].skip(n);
        filters[0].restSkip(n);
        filters[1].restSkip(n);
    }

    void process(F2* x, int n, int pos)
    {
        if (!active) return;
        for (int i = 0; i < n; ++i) {
            const F2 dry = x[i];
            const float lev = level.process(std::fabs(dry[0]) * 0.5f + std::fabs(dry[1]) * 0.5f);
            F2 noise = splat(0.0f);
            const int k = pos + i;
            const float g = noiseRamp ? (noiseCur * (float)k / (float)kControlBlock)
                                            + (noiseStart * (1.0f - (float)k / (float)kControlBlock))
                                      : noiseCur;
            for (int c = 0; c < 2; ++c) noise[c] = 0.0f + (noiseRandom[c].nextFloat() - 0.5f) * g;
            if (applyEnvelope) noise = noise * lev;
            F2 y = dry + noise;
            y = F2{filters[0].process(splat(y[0]))[0], filters[1].process(splat(y[1]))[1]};
            y = y * gain.at(k);
            x[i] = bypass.fading ? bypass.mix(y, dry) : y;
        }
    }

};

} // namespace co
