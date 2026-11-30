// fast_math.h: log2 and exp2 for two float lanes, accurate to a few parts in ten million, without
// library calls (the 32-bit MPCs spend about 100 instructions on each logf, log10f or powf).
//
// Part of Coercivity. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
#pragma once

#include "simd2.h"

namespace co {

// log2 (x) for x > 0: x = 2^e * m with m in [sqrt(1/2), sqrt(2)); log2 m = 2 atanh(t) / ln 2 with
// t = (m - 1) / (m + 1), |t| < 0.172, by its series to t^9
static inline F2 fastLog2(F2 x)
{
    I2 bitsx = ibits(x);
    I2 e = ((bitsx >> 23) & 0xff) - 127;
    F2 m = bits((bitsx & 0x007fffff) | 0x3f800000);   // [1, 2)
    const I2 big = m > 1.41421356f;
    m = sel(big, m * 0.5f, m);
    e = e + (big & I2{1, 1});
    const F2 t = (m - 1.0f) * rcp(m + 1.0f);
    const F2 t2 = t * t;
    const F2 s = t * (2.0f + t2 * (2.0f / 3.0f + t2 * (2.0f / 5.0f + t2 * (2.0f / 7.0f + t2 * (2.0f / 9.0f)))));
    return __builtin_convertvector(e, F2) + s * 1.44269504089f;
}

// 2^y, y clamped to [-126, 126]: y = i + f with f in [-0.5, 0.5], 2^f by a degree-6 polynomial
static inline F2 fastExp2(F2 y)
{
    y = vmin2(vmax2(y, splat(-126.0f)), splat(126.0f));
    const F2 r = y + sel(y >= 0.0f, splat(0.5f), splat(-0.5f));
    const I2 i = __builtin_convertvector(r, I2);   // round to nearest (truncation of y +- 0.5)
    const F2 f = y - __builtin_convertvector(i, F2);
    constexpr float c1 = 0.69314718056f, c2 = 0.24022650695f, c3 = 0.05550410866f, c4 = 0.00961812911f,
                    c5 = 0.00133335581f, c6 = 0.00015403530f;
    const F2 p = 1.0f + f * (c1 + f * (c2 + f * (c3 + f * (c4 + f * (c5 + f * c6)))));
    return bits(ibits(p) + (i << 23));
}

} // namespace co
