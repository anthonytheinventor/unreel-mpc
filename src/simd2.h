// simd2.h: two float lanes, one per channel (left, right), with NEON where it helps.
//
// Part of UNREEL. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
#pragma once

#include <cstdint>
#if defined(__ARM_NEON)
#include <arm_neon.h>
#endif

namespace co {

typedef float   F2 __attribute__((vector_size(8)));
typedef int32_t I2 __attribute__((vector_size(8)));

static inline F2 splat(float x) { return F2{x, x}; }
static inline F2 bits(I2 x) { F2 r; __builtin_memcpy(&r, &x, 8); return r; }
static inline I2 ibits(F2 x) { I2 r; __builtin_memcpy(&r, &x, 8); return r; }
// m: a lane mask (all ones or all zeros per lane)
static inline F2 sel(I2 m, F2 a, F2 b) { return bits((m & ibits(a)) | (~m & ibits(b))); }
static inline F2 vabs(F2 x) { return bits(ibits(x) & I2{0x7fffffff, 0x7fffffff}); }
static inline I2 signbit(F2 x) { return ibits(x) & I2{(int32_t)0x80000000, (int32_t)0x80000000}; }
static inline F2 withsign(F2 x, I2 s) { return bits(ibits(x) ^ s); }

static inline F2 vmax2(F2 a, F2 b)
{
#if defined(__ARM_NEON)
    return (F2)vmax_f32((float32x2_t)a, (float32x2_t)b);
#else
    return sel(a > b, a, b);
#endif
}

static inline F2 vmin2(F2 a, F2 b)
{
#if defined(__ARM_NEON)
    return (F2)vmin_f32((float32x2_t)a, (float32x2_t)b);
#else
    return sel(a < b, a, b);
#endif
}

// Idle parking (Unreel.cpp) compares bits, not values: +0 and -0 differ there
static inline bool isPlusZero(F2 x) { const I2 b = ibits(x); return (b[0] | b[1]) == 0; }
static inline bool sameBits(F2 a, F2 b) { const I2 d = ibits(a) ^ ibits(b); return (d[0] | d[1]) == 0; }
static inline bool sameBits(I2 a, I2 b) { const I2 d = a ^ b; return (d[0] | d[1]) == 0; }
// every float of p[0, n) is +0
static inline bool allPlusZero(const void* p, int nFloats)
{
    typedef uint32_t U32 __attribute__((may_alias));
    const U32* u = static_cast<const U32*>(p);
    uint32_t acc = 0;
    for (int i = 0; i < nFloats; ++i) acc |= u[i];
    return acc == 0;
}

// 1 / x: on ARM a reciprocal estimate refined by two Newton steps (NEON has no vector divide)
static inline F2 rcp(F2 x)
{
#if defined(__ARM_NEON)
    const float32x2_t v = (float32x2_t)x;
    float32x2_t r = vrecpe_f32(v);
    r = vmul_f32(r, vrecps_f32(v, r));
    r = vmul_f32(r, vrecps_f32(v, r));
    return (F2)r;
#else
    return 1.0f / x;
#endif
}

} // namespace co
