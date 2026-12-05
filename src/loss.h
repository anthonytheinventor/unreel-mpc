// loss.h: playback losses (spacing, thickness and gap as a 64-tap FIR), the head bump, and azimuth.
//
// Part of UNREEL. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
// Modified from AnalogTapeModel (Plugin/Source/Processors/Loss_Effects/LossFilter.cpp and
// AzimuthProc.cpp), copyright (C) Jatin Chowdhury, GPL-3.0, with chowdsp_utils' FIRFilter (GPL-3.0)
// and JUCE 6's IIR peak filter, Lagrange3rd delay line and SmoothedValue (GPL-3.0), on 2026-11-30
// (GPL-3.0 section 5a). Changes: two lanes; per control block. Kept as upstream: every new set of FIR
// coefficients is added to the previous set before the division by the length, so each filter keeps
// 1/64 of the one before it, and tap 0 is never written.
#pragma once

#include "bypass.h"
#include "delay_line.h"
#include "smoothed_value.h"

#include <algorithm>
#include <cmath>

namespace co {

struct Loss {
    static constexpr int kMaxOrder = 128;   // 64 at 44.1 kHz, 128 up to 88.2 kHz
    static constexpr int kFadeLength = 1024;
    static constexpr float kTwoPi = 6.283185307f;
    static constexpr float kPi = 3.14159265358979323846f;

    // FIR: chowdsp::FIRFilter, y = sum h[k] x[n - k]. As there, the state is stored twice in a row
    // so every read is contiguous, and the taps go four at a time per channel, summed at the end as
    // xsimd's reduce_add does: (a0 + a2) + (a1 + a3). The order is padded to a multiple of four with
    // zero taps.
    typedef float F4 __attribute__((vector_size(16)));
    struct Fir {
        float h[kMaxOrder + 4] = {};
        float zl[2 * kMaxOrder + 8], zr[2 * kMaxOrder + 8];
        int w = 0;
        void reset()
        {
            for (float& v : zl) v = 0.0f;
            for (float& v : zr) v = 0.0f;
            w = 0;
        }
        inline void push(F2 x, int order)
        {
            w = (w == 0 ? order - 1 : w - 1);
            zl[w] = zl[w + order] = x[0];
            zr[w] = zr[w + order] = x[1];
        }
        inline F2 out(int order) const
        {
            F4 al = {0.0f, 0.0f, 0.0f, 0.0f}, ar = al;
            const float* l = zl + w;
            const float* r = zr + w;
            for (int k = 0; k < order; k += 4) {
                F4 hk, lk, rk;
                __builtin_memcpy(&hk, h + k, 16);
                __builtin_memcpy(&lk, l + k, 16);
                __builtin_memcpy(&rk, r + k, 16);
                al += hk * lk;
                ar += hk * rk;
            }
            return F2{(al[0] + al[2]) + (al[1] + al[3]), (ar[0] + ar[2]) + (ar[1] + ar[3])};
        }
    };

    // juce::dsp::IIR::Filter<float>, second order, one state per lane
    struct Peak {
        float c[5] = {0, 0, 0, 0, 0};
        F2 s1 = splat(0.0f), s2 = splat(0.0f);
        void reset() { s1 = s2 = splat(0.0f); }
        inline F2 process(F2 x)
        {
            const F2 y = c[0] * x + s1;
            s1 = c[1] * x - c[3] * y + s2;
            s2 = c[2] * x - c[4] * y;
            return y;
        }
        static void snap(F2& v)
        {
            const I2 tiny = vabs(v) <= 1.0e-8f;
            v = sel(tiny, splat(0.0f), v);
        }
        void snapToZero()
        {
            snap(s1);
            snap(s2);
        }
        // IIR::Coefficients<float>::makePeakFilter, normalized by a0
        void makePeak(double sampleRate, float freq, float Q, float gainFactor)
        {
            const float A = std::max(0.0f, std::sqrt(gainFactor));
            const float omega = (2.0f * kPi * std::max(freq, 2.0f)) / (float)sampleRate;
            const float alpha = std::sin(omega) / (Q * 2.0f);
            const float c2 = -2.0f * std::cos(omega);
            const float alphaTimesA = alpha * A;
            const float alphaOverA = alpha / A;
            const float b0 = 1.0f + alphaTimesA, b1 = c2, b2 = 1.0f - alphaTimesA;
            const float a0 = 1.0f + alphaOverA, a1 = c2, a2 = 1.0f - alphaOverA;
            const float a0inv = a0 == 0.0f ? 0.0f : 1.0f / a0;
            c[0] = b0 * a0inv;
            c[1] = b1 * a0inv;
            c[2] = b2 * a0inv;
            c[3] = a1 * a0inv;
            c[4] = a2 * a0inv;
        }
    };

    Bypass bypass;
    Fir fir[2];
    Peak bump[2];
    float coefs[kMaxOrder] = {};   // LossFilter::currentCoefs: kept, and added to, across updates
    // cosf (2 pi k n / order) for n < order / 2, k < order: the same values upstream computes on every
    // update, worked out once at prepare
    float cosTab[kMaxOrder / 2 * kMaxOrder];
    int cosTabOrder = 0;
    float H[kMaxOrder] = {};
    int order = 64;
    int active = 0;
    int fadeCount = 0;
    float fs = 44100.0f;
    float prevSpeed = 0.5f, prevSpacing = 0.5f, prevThickness = 0.5f, prevGap = 0.5f;
    bool isActive = false, fading = false;
    float fadeGain = 1.0f, fadeInc = 0.0f;
    int fadeSamples = 0;

    // azimuth
    DelayBuffer<512> azDelay;
    Smoothed<float, false> azSmooth[2];
    FracDelay azRead[2];
    bool azSmoothing[2] = {false, false};

    void calcCoefs(float speed, float spacing, float thickness, float gap, Peak& bumpFilter)
    {
        const float binWidth = fs / (float)order;
        for (int k = 0; k < order / 2; k++) {
            const float freq = (float)k * binWidth;
            const float waveNumber = kTwoPi * std::max(freq, 20.0f) / (speed * 0.0254f);
            const float thickTimesK = waveNumber * (thickness * (float)1.0e-6);
            const float kGapOverTwo = waveNumber * (gap * (float)1.0e-6) / 2.0f;
            H[k] = expf(-waveNumber * (spacing * (float)1.0e-6));
            H[k] *= (1.0f - expf(-thickTimesK)) / thickTimesK;
            H[k] *= sinf(kGapOverTwo) / kGapOverTwo;
            H[order - k - 1] = H[k];
        }
        for (int n = 0; n < order / 2; n++) {
            const int idx = order / 2 + n;
            const float* c = cosTab + n * order;
            for (int k = 0; k < order; k++)
                coefs[idx] += H[k] * c[k];
            coefs[idx] /= (float)order;
            coefs[order / 2 - n] = coefs[idx];
        }
        // the head bump
        const float gapMeters = gap * (float)1.0e-6;
        const float bumpFreq = speed * 0.0254f / (gapMeters * 500.0f);
        const float gain = std::max(1.5f * (1000.0f - std::abs(bumpFreq - 100.0f)) / 1000.0f, 1.0f);
        bumpFilter.makePeak((double)fs, bumpFreq, 2.0f, gain);
    }

    void prepare(double sampleRate, bool onNow, float speed, float spacing, float thickness, float gap)
    {
        fs = (float)sampleRate;
        order = std::min(kMaxOrder, (int)(64.0f * ((float)fs / 44100.0f)));
        if (cosTabOrder != order) {
            for (int n = 0; n < order / 2; n++)
                for (int k = 0; k < order; k++)
                    cosTab[n * order + k] = cosf(kTwoPi * (float)k * (float)n / (float)order);
            cosTabOrder = order;
        }
        bump[0].reset();
        bump[1].reset();
        calcCoefs(speed, spacing, thickness, gap, bump[active]);
        for (auto& f : fir) {
            std::copy(coefs, coefs + order, f.h);
            f.reset();
        }
        prevSpeed = speed;
        prevSpacing = spacing;
        prevThickness = thickness;
        prevGap = gap;
        azDelay.reset();
        for (int c = 0; c < 2; ++c) {
            azSmooth[c] = Smoothed<float, false>();
            azSmooth[c].reset(sampleRate, 0.05);
            azRead[c] = lagrange3Split(0.0f);
        }
        bypass.prepare(onNow);
    }

    void startBlock(bool onNow, float speed, float spacing, float thickness, float gap, float azimuthDeg)
    {
        isActive = bypass.startBlock(onNow);
        if (!isActive) return;
        if ((speed != prevSpeed || spacing != prevSpacing || thickness != prevThickness || gap != prevGap)
            && fadeCount == 0) {
            calcCoefs(speed, spacing, thickness, gap, bump[1 - active]);
            std::copy(coefs, coefs + order, fir[1 - active].h);
            bump[1 - active].reset();
            fadeCount = kFadeLength;
            prevSpeed = speed;
            prevSpacing = spacing;
            prevThickness = thickness;
            prevGap = gap;
        }
        fading = fadeCount > 0;
        if (fading) {
            const float start = (float)fadeCount / (float)kFadeLength;
            fadeSamples = std::min(fadeCount, kControlBlock);
            fadeCount -= fadeSamples;
            const float end = (float)fadeCount / (float)kFadeLength;
            // applyGainRamp on the old filter's output, addFromWithRamp of the new one's
            fadeGain = start;
            fadeInc = (end - start) / (float)fadeSamples;
            fadeGainB = 1.0f - start;
            fadeIncB = ((1.0f - end) - (1.0f - start)) / (float)fadeSamples;
            fadeEnd = end;
        }
        // AzimuthProc::setAzimuthAngle
        const int delayIdx = azimuthDeg < 0.0f ? 1 : 0;
        const float tapeSpeed = speed / 39.370078740157f;
        const float angle = std::abs(azimuthDeg) * kPi / 180.0f;
        const float delayDist = (0.25f / 39.370078740157f) * std::sin(angle);
        const float delaySamp = (delayDist * tapeSpeed) * fs;
        azSmooth[delayIdx].setTargetValue(delaySamp);
        azSmooth[1 - delayIdx].setTargetValue(0.0f);
        for (int c = 0; c < 2; ++c) azSmoothing[c] = azSmooth[c].isSmoothing();
    }
    float fadeEnd = 0.0f, fadeGainB = 0.0f, fadeIncB = 0.0f;

    void endBlock()
    {
        if (!isActive) return;
        bump[0].snapToZero();
        bump[1].snapToZero();
        if (fading && fadeCount == 0) active = 1 - active;
    }

    // Idle parking (see Unreel.cpp). At rest both FIR states and the azimuth delay hold only +0 (a sum
    // of products of +0 is +0, and so is Lagrange3rd of +0 samples for every fraction it uses, 0 to 2),
    // and the head bump is at a fixed point for +0 with +0 out (a step of a copy): +0 out, and only the
    // positions in the rings move.
    bool restFlags() const { return !isActive || (!bypass.fading && !fading && !azSmoothing[0] && !azSmoothing[1]); }
    bool restState() const
    {
        if (!isActive) return true;
        Peak b = bump[active];
        const F2 y = b.process(splat(0.0f));
        if (!isPlusZero(y) || !sameBits(b.s1, bump[active].s1) || !sameBits(b.s2, bump[active].s2)) return false;
        for (const Fir& f : fir)
            if (!allPlusZero(f.zl, 2 * order) || !allPlusZero(f.zr, 2 * order)) return false;
        return allPlusZero(azDelay.buf, 2 * 512);
    }
    void restSkip(int n)
    {
        if (!isActive) return;
        for (Fir& f : fir) f.w = ((f.w - n) % order + order) % order;
        azDelay.w = (azDelay.w + n) & 511;
    }

    void process(F2* x, int n, int pos)
    {
        if (!isActive) return;
        Fir& a = fir[active];
        Fir& b = fir[1 - active];
        for (int i = 0; i < n; ++i) {
            const F2 dry = x[i];
            a.push(dry, order);
            F2 y = bump[active].process(a.out(order));
            b.push(dry, order);   // the other filter keeps its state current (processBlockBypassed)
            if (fading) {
                const F2 yb = bump[1 - active].process(b.out(order));
                if (pos + i < fadeSamples) {
                    y = y * fadeGain + yb * fadeGainB;
                    fadeGain += fadeInc;
                    fadeGainB += fadeIncB;
                } else {
                    y = y * fadeEnd;
                }
            }
            // azimuth: a fractional delay on one channel
            azDelay.push(y);
            F2 out;
            for (int c = 0; c < 2; ++c) {
                if (azSmoothing[c]) azRead[c] = lagrange3Split(azSmooth[c].getNextValue());
                out[c] = lagrange3(azDelay, azRead[c])[c];
            }
            x[i] = bypass.fading ? bypass.mix(out, dry) : out;
        }
    }
};

} // namespace co
