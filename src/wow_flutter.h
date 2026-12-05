// wow_flutter.h: wow (a slow cosine plus an Ornstein-Uhlenbeck drift) and flutter (three cosines)
// moving a delay line, then a 15 Hz DC blocker.
//
// Part of UNREEL. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
// Modified from AnalogTapeModel (Plugin/Source/Processors/Timing_Effects/WowFlutterProcessor.cpp,
// WowProcess.*, FlutterProcess.*, OHProcess.h), copyright (C) Jatin Chowdhury, GPL-3.0; the
// Ornstein-Uhlenbeck process there is from ZetaCarinaeModules (Michael Hampton, GPL-3.0); with
// chowdsp_utils' Noise (normal) and StateVariableFilter (GPL-3.0) and JUCE 6's Random (ISC), on
// 2026-11-30 (GPL-3.0 section 5a). Changes: one modulation for both channels (upstream computes the
// same values once per channel); per control block; a delay bound of 16384 samples.
#pragma once

#include "bypass.h"
#include "dc_blocker.h"
#include "delay_line.h"
#include "juce_random.h"
#include "smoothed_value.h"

#include <algorithm>
#include <cmath>

namespace co {

struct WowFlutter {
    static constexpr int kDelaySize = 16384;
    static constexpr float kTwoPi = 6.283185307f;              // MathConstants<float>::twoPi
    static constexpr float kPi = 3.14159265358979323846f;
    static constexpr float kDepthSlewMin = 0.001f;
    static constexpr float kPhaseOff2 = 13.0f * kPi / 4.0f;
    static constexpr float kPhaseOff3 = -kPi / 10.0f;

    JuceRandom driftRand;       // WowProcess::driftRand
    JuceRandom noiseRand;       // OHProcess::noiseGen
    Bypass bypass;
    DelayBuffer<kDelaySize> delay;
    DCBlocker dc;
    float fs = 44100.0f;
    bool active = false;

    // wow
    Smoothed<float, true> wowDepth;
    float wowPhase = 0.0f, wowDelta = 0.0f, wowAmp = 0.0f;
    // Ornstein-Uhlenbeck
    float ohNoise[kControlBlock];
    float ohY = 1.0f, ohAmt = 0.0f, ohMean = 0.0f, ohDamping = 0.0f, ohSqrtDelta = 0.0f, ohT = 0.0f;
    float lpfA1 = 0.0f, lpfA2 = 0.0f, lpfA3 = 0.0f, lpfAk = 0.0f, lpfS1 = 0.0f, lpfS2 = 0.0f;
    // flutter
    Smoothed<float, true> flutterDepth;
    float fPhase1 = 0.0f, fPhase2 = 0.0f, fPhase3 = 0.0f;
    float fDelta1 = 0.0f, fDelta2 = 0.0f, fDelta3 = 0.0f;
    float fAmp1 = 0.0f, fAmp2 = 0.0f, fAmp3 = 0.0f, fDc = 0.0f;
    // the knob curves of the last values seen (NaN: none yet)
    float kWowDepthK = NAN, kCurDepthWow = 0.0f, kWowRateK = NAN, kWowFreq = 0.0f, kWowVarK = NAN, kWowVarA = 0.0f;
    float kFlutterDepthK = NAN, kCurDepthFlutter = 0.0f, kFlutterRateK = NAN, kFlutterFreq = 0.0f;

    void prepare(double sampleRate, bool onNow)
    {
        fs = (float)sampleRate;
        bypass.prepare(onNow);
        // WowProcess::prepare
        wowDepth = Smoothed<float, true>();
        wowDepth.reset(sampleRate, 0.05);
        wowDepth.setCurrentAndTargetValue(kDepthSlewMin);
        wowAmp = 1000.0f * 1000.0f / (float)sampleRate;
        // OHProcess::prepare (y keeps its value across prepares, starting at 1)
        ohSqrtDelta = 1.0f / std::sqrt((float)sampleRate);
        ohT = 1.0f / (float)sampleRate;
        lpfS1 = lpfS2 = 0.0f;
        {
            // chowdsp::SVFLowpass at 10 Hz, Q = 1 / sqrt 2
            const float g = std::tan(kPi * 10.0f / (float)sampleRate);
            const float k = 1.0f / (float)(1.0 / 1.4142135623730951);
            const float gk = g + k;
            lpfA1 = 1.0f / (1.0f + g * gk);
            lpfA2 = g * lpfA1;
            lpfA3 = g * lpfA2;
            lpfAk = gk * lpfA1;
        }
        // FlutterProcess::prepare
        flutterDepth = Smoothed<float, true>();
        flutterDepth.reset(sampleRate, 0.05);
        flutterDepth.setCurrentAndTargetValue(kDepthSlewMin);
        fAmp1 = -230.0f * 1000.0f / fs;
        fAmp2 = -80.0f * 1000.0f / fs;
        fAmp3 = -99.0f * 1000.0f / fs;
        fDc = 350.0f * 1000.0f / fs;
        delay.reset();
        dc.prepare(sampleRate, 15.0f);
    }

    // WowFlutterProcessor::processBlock up to the processing
    void startBlock(bool onNow, float wowDepthK, float wowRateK, float wowVarK, float wowDriftK,
                    float flutterDepthK, float flutterRateK)
    {
        if (!(wowDepthK == kWowDepthK)) { kWowDepthK = wowDepthK; kCurDepthWow = powf(wowDepthK, 3.0f); }
        if (!(wowRateK == kWowRateK)) { kWowRateK = wowRateK; kWowFreq = powf(4.5f, wowRateK) - 1.0f; }
        const float curDepthWow = kCurDepthWow;
        const float wowFreq = kWowFreq;
        // WowProcess::prepareBlock
        wowDepth.setTargetValue(std::max(kDepthSlewMin, curDepthWow));
        // pow (r, 1.25) is finite and not negative, so times a Drift of 0 it is +0 and the sum is 1
        const float r = driftRand.nextFloat();
        const float freqAdjust = wowFreq * (wowDriftK == 0.0f ? 1.0f : 1.0f + std::pow(r, 1.25f) * wowDriftK);
        wowDelta = kTwoPi * freqAdjust / fs;
        if (!(wowVarK == kWowVarK)) { kWowVarK = wowVarK; kWowVarA = std::pow(wowVarK, 1.25f); }
        const float a = kWowVarA;
        ohAmt = a;
        ohDamping = a * 20.0f + 1.0f;
        ohMean = a;
        // FlutterProcess::prepareBlock
        if (!(flutterDepthK == kFlutterDepthK)) {
            kFlutterDepthK = flutterDepthK;
            kCurDepthFlutter = powf(powf(flutterDepthK, 3.0f) * 81.0f / 625.0f, 0.5f);
        }
        if (!(flutterRateK == kFlutterRateK)) { kFlutterRateK = flutterRateK; kFlutterFreq = 0.1f * powf(1000.0f, flutterRateK); }
        const float curDepthFlutter = kCurDepthFlutter;
        const float flutterFreq = kFlutterFreq;
        flutterDepth.setTargetValue(std::max(kDepthSlewMin, curDepthFlutter));
        fDelta1 = kTwoPi * flutterFreq / fs;
        fDelta2 = 2.0f * fDelta1;
        fDelta3 = 3.0f * fDelta1;

        const bool turnOff = !onNow || (wowDepth.target == kDepthSlewMin && flutterDepth.target == kDepthSlewMin);
        active = bypass.startBlock(!turnOff);

        // OHProcess::prepareBlock: a block of normal noise (chowdsp::Noise, gain 1 / 2.33). Only a block
        // that runs the stage with Variance above 0 reads it; any other block draws the same random
        // numbers (so the sequence stays where upstream's is) and leaves out the maths. Zeros in its
        // place give the same output: with Variance 0, ohAmt is +0, and the next line of process()
        // settles the sign of a zero ohY the same way either way.
        if (active && a != 0.0f) {
            const float gain = 1.0f / 2.33f;
            for (float& v : ohNoise) {
                const float radius = std::sqrt(-2.0f * std::log(1.0f - noiseRand.nextFloat()));
                const float theta = kTwoPi * noiseRand.nextFloat();
                v = 0.0f + (radius * std::sin(theta) / 1.41421356f) * gain;
            }
        } else {
            noiseRand.skip(2 * kControlBlock);   // two draws per value, as above
            for (float& v : ohNoise) v = 0.0f;
        }
    }

    // One sample of the Ornstein-Uhlenbeck drift and its 10 Hz lowpass (process () and restSkip ());
    // returns the lowpass output
    inline float stepDrift(int k)
    {
        ohY += ohSqrtDelta * ohNoise[k] * ohAmt;
        ohY += ohDamping * (ohMean - ohY) * ohT;
        const float v3 = ohY - lpfS2;
        const float v1 = lpfA2 * v3 + lpfA1 * lpfS1;
        const float v2 = lpfA3 * v3 + lpfA2 * lpfS1 + lpfS2;
        lpfS1 = 2.0f * v1 - lpfS1;
        lpfS2 = 2.0f * v2 - lpfS2;
        return v2;
    }

    // Idle parking (see Unreel.cpp). zeros: the +0 samples pushed into the delay since anything else
    // (Unreel counts them); with every sample +0, a read anywhere is +0 (Lagrange3rd of +0 samples is +0
    // for every fraction it uses, 0 to 2, and the clamped length is finite), and the DC blocker, at a
    // fixed point for +0 (a step of a copy), gives +0: +0 out. Bypassed, the stage only moves its phases
    // and fills the delay with +0. The phases, the drift and the delay's position move as in process ().
    bool restFlags(int zeros) const
    {
        return zeros >= kDelaySize
               && (!active || (!bypass.fading && !wowDepth.isSmoothing() && !flutterDepth.isSmoothing()));
    }
    bool restState() const
    {
        if (!active) return true;
        DCBlocker d = dc;
        const F2 y = d.process(splat(0.0f));
        return isPlusZero(y) && __builtin_memcmp(&d, &dc, sizeof dc) == 0;
    }
    void restSkip(int n, int pos)
    {
        for (int i = 0; i < n; ++i) {
            wowPhase += wowDelta;
            if (active) stepDrift(pos + i);
            fPhase1 += fDelta1;
            fPhase2 += fDelta2;
            fPhase3 += fDelta3;
        }
        delay.w = (delay.w + n) & (kDelaySize - 1);
    }

    void process(F2* x, int n, int pos)
    {
        for (int i = 0; i < n; ++i) {
            if (!active) {
                // processBypassed: the phases keep moving, the delay fills with silence
                wowPhase += wowDelta;
                fPhase1 += fDelta1;
                fPhase2 += fDelta2;
                fPhase3 += fDelta3;
                delay.push(splat(0.0f));
                continue;
            }
            // WowProcess::getLFO
            wowPhase += wowDelta;
            const float curDepth = wowDepth.getNextValue() * wowAmp;
            const float v2 = stepDrift(pos + i);
            const float wowLFO = curDepth * (std::cos(wowPhase) + v2);
            // FlutterProcess::getLFO
            fPhase1 += fDelta1;
            fPhase2 += fDelta2;
            fPhase3 += fDelta3;
            const float flutterLFO = flutterDepth.getNextValue()
                                     * (fAmp1 * std::cos(fPhase1 + 0.0f) + fAmp2 * std::cos(fPhase2 + kPhaseOff2)
                                        + fAmp3 * std::cos(fPhase3 + kPhaseOff3));
            float len = (wowLFO + flutterLFO + fDc + curDepth) * fs / 1000.0f;
            len = std::min(std::max(len, 0.0f), (float)(kDelaySize - 4));
            const F2 dry = x[i];
            delay.push(dry);
            F2 y = dc.process(lagrange3(delay, lagrange3Split(len)));
            x[i] = bypass.fading ? bypass.mix(y, dry) : y;
        }
    }

    static void boundPhase(float& p)
    {
        while (p >= kTwoPi) p -= kTwoPi;
    }
    void endBlock()
    {
        boundPhase(wowPhase);
        boundPhase(fPhase1);
        boundPhase(fPhase2);
        boundPhase(fPhase3);
    }
};

} // namespace co
