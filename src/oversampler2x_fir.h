// oversampler2x_fir.h: 2x up and down with linear-phase half-band FIR filters, two lanes (the
// tape stage's "Linear Phase" oversampling).
//
// Part of UNREEL. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
// Transcribed from JUCE 6 (juce_dsp/processors/juce_Oversampling.cpp,
// Oversampling2TimesEquirippleFIR, at the commit AnalogTapeModel 2.11.4 pins), copyright (C) Raw
// Material Software Limited, used under GPL-3.0, on 2026-11-30. Changes: float in two lanes instead
// of double per channel; ring buffers instead of shifting the state every sample, and the symmetric taps summed two
// at a time in four lanes (the sum's order differs from JUCE's); only the taps that
// are not zero are stored (a half-band filter's odd taps are zero, apart from the centre tap, 0.5).
// The coefficients are what JUCE's FilterDesign::designFIRLowpassHalfBandEquirippleMethod gives for
// upstream's settings (chowdsp::VariableOversampling, OSMode::LinPhase: 2x, maximum quality,
// transition width 0.05 and -90 dB up, 0.06 and -75 dB down) in double, rounded to float, printed by
// tools/reference (RenderHarness --os-coeffs). 119 taps up, 79 down; the design does not depend on
// the sample rate. Its latency is (118 + 78) / 2 = 98 oversampled samples, 49 at the base rate.
#pragma once

#include "simd2.h"

namespace co {

// A filter's taps for HalfBandFIR's 4-wide sum: each tap twice (left, right), two taps per F4. An odd
// number of taps gets one zero tap at the end, which adds exactly nothing.
template <int kPairs>
struct FirTaps {
    float v[2 * kPairs];
    constexpr FirTaps(const float* c, int n) : v{}
    {
        for (int j = 0; j < kPairs; ++j) v[2 * j] = v[2 * j + 1] = j < n ? c[j] : 0.0f;
    }
};

// The 2x design (base rate <-> 2x), and for 4x the first of JUCE's two stages
struct FirStage1 {
    static constexpr int kUpTaps = 119, kDownTaps = 79;
    // taps 0, 2, 4, ... up to the middle (the rest mirror them)
    static constexpr float kUp[30] = {
        -1.44136447e-05f, 2.56071671e-05f, -4.75897505e-05f, 8.1180362e-05f,
        -0.000130350789f, 0.000199900125f, -0.000295527891f, 0.000423903402f,
        -0.000592734839f, 0.000810843485f, -0.0010882538f, 0.00143631513f,
        -0.00186787837f, 0.00239756447f, -0.00304217986f, 0.00382135832f,
        -0.00475856382f, 0.00588266179f, -0.00723040663f, 0.00885046832f,
        -0.0108101126f, 0.0132067148f, -0.0161885954f, 0.0199951734f,
        -0.0250410065f, 0.0321118683f, -0.0428969041f, 0.0617977567f,
        -0.104973629f, 0.317925066f,
    };
    static constexpr float kDown[20] = {
        -0.000103024759f, 0.000185793848f, -0.00034591576f, 0.000588640338f,
        -0.00094019057f, 0.00143147656f, -0.00209866581f, 0.00298417709f,
        -0.00413847249f, 0.00562330987f, -0.00751761533f, 0.00992821995f,
        -0.0130099896f, 0.0170054175f, -0.0223282557f, 0.0297594052f,
        -0.040979065f, 0.0603758991f, -0.104091376f, 0.317587584f,
    };
};

// 4x only: JUCE's second stage (2x <-> 4x), transition width 0.10 and -80 dB up, 0.12 and -65 dB
// down (RenderHarness --os-coeffs). 51 taps up, 35 down.
struct FirStage2 {
    static constexpr int kUpTaps = 51, kDownTaps = 35;
    static constexpr float kUp[13] = {
        9.49577e-05f, -0.00030650696f, 0.00076438935f, -0.0016196423f, 0.0030788968f, -0.005412098f,
        0.008978303f, -0.014292588f, 0.022204956f, -0.034418363f, 0.05528964f, -0.10087405f, 0.31651208f,
    };
    static constexpr float kDown[9] = {
        0.00042145938f, -0.0014465682f, 0.0036977984f, -0.0079422025f, 0.01531124f, -0.027734831f,
        0.049672622f, -0.09711287f, 0.31513336f,
    };
};

template <typename D>
struct HalfBandFIR {
    static constexpr int kUpTaps = D::kUpTaps, kDownTaps = D::kDownTaps;
    static constexpr int kUpLen = (kUpTaps + 1) / 2;       // the up filter sees every other sample
    static constexpr int kUpPairs = kUpLen / 2;            // symmetric pairs
    static constexpr int kDownLen = (kDownTaps + 1) / 2;   // even-phase samples
    static constexpr int kDownPairs = kDownLen / 2;        // symmetric pairs
    static constexpr int kDownOdd = kDownTaps / 4 + 1;     // the odd phase's delay (JUCE stateDown2)
    static constexpr int kUpSum = (kUpPairs + 1) / 2 * 2, kDownSum = (kDownPairs + 1) / 2 * 2;   // even
    static_assert(sizeof(D::kUp) / sizeof(float) == kUpPairs && sizeof(D::kDown) / sizeof(float) == kDownPairs, "taps");
    static constexpr float kMid = 0.5f;   // the centre tap of both filters

    typedef float F4 __attribute__((vector_size(16)));

    // One filter's state: the even-phase samples as left/right pairs, in two rings, each stored
    // twice over so reads are contiguous. old[] runs oldest first (s[0], s[1], ...), recent[] newest
    // first (s[kLen - 1], s[kLen - 2], ...), so the symmetric pairs s[j] + s[kLen - 1 - j] are
    // old[j] + recent[j], read four floats (two samples) at a time.
    template <int kLen>
    struct Rings {
        float old[4 * kLen], recent[4 * kLen];
        int o = 0, r = 0;
        void reset()
        {
            for (float& v : old) v = 0.0f;
            for (float& v : recent) v = 0.0f;
            o = r = 0;
        }
        // JUCE: buf[N - 1] = x after the previous sample's shift
        inline void push(F2 x)
        {
            o = o == kLen - 1 ? 0 : o + 1;
            const int w = o + kLen - 1;
            const int w2 = w >= kLen ? w - kLen : w + kLen;
            __builtin_memcpy(old + 2 * w, &x, 8);           // the pair as one store (left, right)
            __builtin_memcpy(old + 2 * w2, &x, 8);
            r = r == 0 ? kLen - 1 : r - 1;
            __builtin_memcpy(recent + 2 * r, &x, 8);
            __builtin_memcpy(recent + 2 * (r + kLen), &x, 8);
        }
        // sum over j < kPairs of (s[j] + s[kLen - 1 - j]) * c[j]; two taps per step, the halves added at the end
        template <int kPairs>
        inline F2 sum(const FirTaps<kPairs>& t) const
        {
            static_assert(kPairs % 2 == 0, "two taps per step");
            const float* a = old + 2 * o;
            const float* b = recent + 2 * r;
            F4 acc = {0.0f, 0.0f, 0.0f, 0.0f};
            for (int k = 0; k < 2 * kPairs; k += 4) {
                F4 x, y, c;
                __builtin_memcpy(&x, a + k, 16);
                __builtin_memcpy(&y, b + k, 16);
                __builtin_memcpy(&c, t.v + k, 16);
                acc += (x + y) * c;
            }
            return F2{acc[0] + acc[2], acc[1] + acc[3]};
        }
        inline F2 at(int j) const { return F2{old[2 * (o + j)], old[2 * (o + j) + 1]}; }
        // Idle parking: k pushes of +0 into rings that hold only +0 move the positions and nothing else
        bool allPlusZero() const { return co::allPlusZero(old, 4 * kLen) && co::allPlusZero(recent, 4 * kLen); }
        void skip(int k)
        {
            o = (o + k) % kLen;
            r = ((r - k) % kLen + kLen) % kLen;
        }
    };

    static constexpr FirTaps<kUpSum> kUpTaps2{D::kUp, kUpPairs};
    static constexpr FirTaps<kDownSum> kDownTaps2{D::kDown, kDownPairs};

    Rings<kUpLen> upState;
    Rings<kDownLen> downState;
    F2 odd[kDownOdd];
    int oddPos = 0;

    void reset()
    {
        upState.reset();
        downState.reset();
        for (F2& v : odd) v = splat(0.0f);
        oddPos = 0;
    }

    // One base-rate sample in, two oversampled samples out (out0 first).
    inline void up(F2 x, F2& out0, F2& out1)
    {
        upState.push(x * 2.0f);
        out0 = upState.sum(kUpTaps2);
        out1 = upState.at(kUpPairs) * kMid;   // JUCE buf[Ndiv2 + 1] * fir[Ndiv2]
    }

    // Two oversampled samples in (in0 first), one base-rate sample out.
    inline F2 down(F2 in0, F2 in1)
    {
        downState.push(in0);
        F2 out = downState.sum(kDownTaps2);
        out += odd[oddPos] * kMid;   // JUCE stateDown2: the odd phase, kDownOdd samples back
        odd[oddPos] = in1;
        oddPos = oddPos == 0 ? kDownOdd - 1 : oddPos - 1;
        return out;
    }
};

using Oversampler2xFIR = HalfBandFIR<FirStage1>;
static constexpr int kFirLatency2x = 49;   // base-rate samples: (118 + 78) / 2 oversampled

} // namespace co
