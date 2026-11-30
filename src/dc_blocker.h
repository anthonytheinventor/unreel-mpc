// dc_blocker.h: 4th-order Butterworth high-pass (two biquads), two lanes.
//
// Part of Coercivity. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
// Modified from AnalogTapeModel (Plugin/Source/Processors/Hysteresis/DCBlocker.h), copyright (C)
// Jatin Chowdhury, GPL-3.0, with chowdsp_utils' IIRFilter (transposed direct form II) and
// QValCalcs::butterworth_Qs (GPL-3.0) and JUCE 6's FastMathApproximations::tan (GPL-3.0), on
// 2026-11-30 (GPL-3.0 section 5a). Changes: the two channels as two lanes; the same float
// coefficient arithmetic.
#pragma once

#include "simd2.h"

#include <cmath>

namespace co {

struct DCBlocker {
    static constexpr int kSections = 2;
    float b0[kSections], b1[kSections], b2[kSections], a1[kSections], a2[kSections];
    F2 z1[kSections], z2[kSections];

    // JUCE's Pade approximation of tan, as upstream uses it
    static float fastTan(float x)
    {
        const float x2 = x * x;
        const float num = x * (-135135.0f + x2 * (17325.0f + x2 * (-378.0f + x2)));
        const float den = -135135.0f + x2 * (62370.0f + x2 * (-3150.0f + 28.0f * x2));
        return num / den;
    }

    void prepare(double sampleRate, float fc)
    {
        reset();
        // chowdsp::QValCalcs::butterworth_Qs<float, 4>(): 1 / (-2 cos((2k + 3) pi / 8)), k = 1, 2
        constexpr double kPi = 3.14159265358979323846;
        const float qs[kSections] = {
            (float)(1.0 / (-2.0 * std::cos((2.0 * 1 + 3.0) * kPi / 8.0))),
            (float)(1.0 / (-2.0 * std::cos((2.0 * 2 + 3.0) * kPi / 8.0))),
        };
        const float fs = (float)sampleRate;
        const float wc = 6.283185307f * fc / fs;   // MathConstants<float>::twoPi
        const float c = 1.0f / fastTan(wc / 2.0f);
        const float phi = c * c;
        for (int i = 0; i < kSections; ++i) {
            const float K = c / qs[i];
            const float a0 = phi + K + 1.0f;
            b0[i] = phi / a0;
            b1[i] = -2.0f * b0[i];
            b2[i] = b0[i];
            a1[i] = 2.0f * (1.0f - phi) / a0;
            a2[i] = (phi - K + 1.0f) / a0;
        }
    }

    void reset()
    {
        for (int i = 0; i < kSections; ++i) z1[i] = z2[i] = splat(0.0f);
    }

    inline F2 process(F2 x)
    {
        for (int i = 0; i < kSections; ++i) {
            const F2 y = z1[i] + x * b0[i];
            z1[i] = z2[i] + x * b1[i] - y * a1[i];
            z2[i] = x * b2[i] - y * a2[i];
            x = y;
        }
        return x;
    }
};

} // namespace co
