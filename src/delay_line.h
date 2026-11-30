// delay_line.h: a two-lane delay buffer and the fractional reads upstream uses.
//
// Part of Coercivity. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
// The reads are transcribed from JUCE 6 (juce_dsp/processors/juce_DelayLine.h: Lagrange3rd,
// Thiran), copyright (C) Raw Material Software Limited, and chowdsp_utils
// (chowdsp_DelayInterpolation.h: Lagrange5th, Lagrange3rd), copyright (C) Chowdhury DSP, both used
// under GPL-3.0, on 2026-11-30. Same arithmetic; the buffer is a power-of-two ring instead of their
// mirrored buffers, which only changes where samples are stored.
#pragma once

#include "simd2.h"

#include <cmath>

namespace co {

// x(n - k) for 0 <= k < kSize, after push(x(n)).
template <int kSize>
struct DelayBuffer {
    static_assert((kSize & (kSize - 1)) == 0, "power of two");
    F2 buf[kSize];
    int w = 0;

    void reset()
    {
        for (F2& v : buf) v = splat(0.0f);
        w = 0;
    }
    inline void push(F2 x)
    {
        w = (w + 1) & (kSize - 1);
        buf[w] = x;
    }
    inline F2 at(int k) const { return buf[(w - k) & (kSize - 1)]; }
};

// The split of a delay into whole samples and a fraction, as the interpolators adjust it.
struct FracDelay {
    int i = 0;
    float f = 0.0f;
};

// JUCE and chowdsp Lagrange3rd: the read starts one sample nearer when it can
inline FracDelay lagrange3Split(float delay)
{
    FracDelay d;
    d.i = (int)delay;   // every delay here is 0 or more, so this is floor (and costs no call)
    d.f = delay - (float)d.i;
    if (d.i >= 1) { d.f += 1.0f; d.i -= 1; }
    return d;
}

template <int N>
inline F2 lagrange3(const DelayBuffer<N>& b, FracDelay d)
{
    const F2 v1 = b.at(d.i), v2 = b.at(d.i + 1), v3 = b.at(d.i + 2), v4 = b.at(d.i + 3);
    const float d1 = d.f - 1.0f, d2 = d.f - 2.0f, d3 = d.f - 3.0f;
    const float c1 = -d1 * d2 * d3 / 6.0f;
    const float c2 = d2 * d3 * 0.5f;
    const float c3 = -d1 * d3 * 0.5f;
    const float c4 = d1 * d2 / 6.0f;
    return v1 * c1 + d.f * (v2 * c2 + v3 * c3 + v4 * c4);
}

// chowdsp Lagrange5th: two samples nearer when it can
inline FracDelay lagrange5Split(float delay)
{
    FracDelay d;
    d.i = (int)delay;   // every delay here is 0 or more, so this is floor (and costs no call)
    d.f = delay - (float)d.i;
    if (d.i >= 2) { d.f += 2.0f; d.i -= 2; }
    return d;
}

template <int N>
inline F2 lagrange5(const DelayBuffer<N>& b, FracDelay d)
{
    const F2 v1 = b.at(d.i), v2 = b.at(d.i + 1), v3 = b.at(d.i + 2), v4 = b.at(d.i + 3),
             v5 = b.at(d.i + 4), v6 = b.at(d.i + 5);
    const float d1 = d.f - 1.0f, d2 = d.f - 2.0f, d3 = d.f - 3.0f, d4 = d.f - 4.0f, d5 = d.f - 5.0f;
    const float c1 = -d1 * d2 * d3 * d4 * d5 / 120.0f;
    const float c2 = d2 * d3 * d4 * d5 / 24.0f;
    const float c3 = -d1 * d3 * d4 * d5 / 12.0f;
    const float c4 = d1 * d2 * d4 * d5 / 12.0f;
    const float c5 = -d1 * d2 * d3 * d5 / 24.0f;
    const float c6 = d1 * d2 * d3 * d4 / 120.0f;
    return v1 * c1 + d.f * (v2 * c2 + v3 * c3 + v4 * c4 + v5 * c5 + v6 * c6);
}

// JUCE's Thiran allpass fractional delay (stateful), for a fixed delay
struct ThiranDelay {
    F2 x1 = splat(0.0f);   // the previous input
    F2 v = splat(0.0f);    // the previous output
    float alpha = 0.0f;
    float frac = 0.0f;

    // JUCE: delayInt = floor, delayFrac = rest; one sample nearer when the fraction is under 0.618
    // (the compressor's oversampler only ever asks for 0.8627, so the read stays at 0 and 1)
    void setDelay(float delay)
    {
        int i = (int)std::floor(delay);
        float f = delay - (float)i;
        if (f < 0.618f && i >= 1) { f += 1.0f; --i; }
        frac = f;
        alpha = (1.0f - f) / (1.0f + f);
    }
    void reset() { x1 = v = splat(0.0f); }
    inline F2 process(F2 x)
    {
        // value1 = x(n), value2 = x(n - 1)
        const F2 out = frac == 0.0f ? x : x1 + alpha * (x - v);
        v = out;
        x1 = x;
        return out;
    }
};

} // namespace co
