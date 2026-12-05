// juce_random.h: JUCE's 48-bit linear congruential random generator.
//
// Part of UNREEL. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
// Transcribed from JUCE 6 (juce_core/maths/juce_Random.cpp, at the commit AnalogTapeModel 2.11.4
// pins), copyright (C) Raw Material Software Limited, used under the ISC license:
//   Permission to use, copy, modify, and/or distribute this software for any purpose with or without
//   fee is hereby granted provided that the above copyright notice and this permission notice appear
//   in all copies.
// Same sequence for the same seed, so the randomized stages can be compared sample for sample with
// upstream renders made with fixed seeds.
#pragma once

#include <cstdint>
#include <limits>

namespace co {

// n steps of the generator as one: seed -> seed * mul + add (mod 2^48), for n = 0 to 128
struct LcgJumps {
    uint64_t mul[129], add[129];
    constexpr LcgJumps() : mul{}, add{}
    {
        uint64_t m = 1, a = 0;
        for (int n = 0; n <= 128; ++n) {
            mul[n] = m;
            add[n] = a;
            m = (m * 0x5deece66dULL) & 0xffffffffffffULL;
            a = (a * 0x5deece66dULL + 11) & 0xffffffffffffULL;
        }
    }
};
inline constexpr LcgJumps kLcgJumps{};

struct JuceRandom {
    int64_t seed = 1;

    void setSeed(int64_t s) { seed = s; }

    int nextInt()
    {
        seed = (int64_t)((((uint64_t)seed) * 0x5deece66dULL + 11) & 0xffffffffffffULL);
        return (int)(seed >> 16);
    }
    int nextInt(int maxValue) { return (int)((((unsigned int)nextInt()) * (uint64_t)maxValue) >> 32); }
    // nextInt (Range<int> (start, end))
    int nextInt(int start, int end) { return start + nextInt(end - start); }
    float nextFloat()
    {
        const float result = (float)(uint32_t)nextInt() / ((float)std::numeric_limits<uint32_t>::max() + 1.0f);
        return result == 1.0f ? 1.0f - std::numeric_limits<float>::epsilon() : result;
    }
    double nextDouble() { return (uint32_t)nextInt() / (std::numeric_limits<uint32_t>::max() + 1.0); }
    // n calls of nextInt () with the results unused (0 <= n <= 128): the same seed afterwards
    void skip(int n)
    {
        seed = (int64_t)((((uint64_t)seed) * kLcgJumps.mul[n] + kLcgJumps.add[n]) & 0xffffffffffffULL);
    }
};

} // namespace co
