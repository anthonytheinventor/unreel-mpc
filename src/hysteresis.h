// hysteresis.h: the Jiles-Atherton tape magnetization model with upstream's RK2, RK4 and NR4 solvers,
// in single precision with the two channels as two lanes.
//
// Part of UNREEL. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
// Modified from AnalogTapeModel (Plugin/Source/Processors/Hysteresis/HysteresisOps.h,
// HysteresisProcessing.h and HysteresisProcessing.cpp), copyright (C) Jatin Chowdhury,
// GPL-3.0, on 2026-11-30 (GPL-3.0 section 5a). Changes:
//   - float in two lanes instead of double;
//   - the Langevin function and its derivatives without the cancellation of coth(Q) - 1/Q in float:
//     a series below |Q| = 0.5, and above it coth from e = exp(-2|Q|), so no tanh and no 1/tanh;
//   - 1 / f3 as 1 + u + u^2 with u = 1 - f3 (|u| < 0.0033 for every setting, error under 4e-8);
//   - the ill-condition reset also fires when M falls below -20 (upstream only checks above +20,
//     so M runs away negative at hot input with Bias near 100 %);
//   - the STN mode (upstream's State Transition Network, HysteresisSTN.cpp and STNModel.h) in float,
//     with tanh from exp2 (a few parts in ten million) in place of std::tanh;
//   - V1 mode, NR8 and the non-SIMD path are left out.
#pragma once

#include "fast_math.h"
#include "simd2.h"

#include <algorithm>
#include <cmath>

namespace co {

// 2^y for y <= 0 (clamped at -120): y = i + f with f in [-0.5, 0.5], 2^f by a degree-6 polynomial
static inline F2 exp2neg(F2 y)
{
    y = vmax2(y, splat(-120.0f));
    const I2 i = __builtin_convertvector(y - 0.5f, I2);   // truncation; y - 0.5 < 0, so this is round(y)
    const F2 f = y - __builtin_convertvector(i, F2);
    constexpr float c1 = 0.69314718056f, c2 = 0.24022650695f, c3 = 0.05550410866f, c4 = 0.00961812911f,
                    c5 = 0.00133335581f, c6 = 0.00015403530f;
    const F2 p = 1.0f + f * (c1 + f * (c2 + f * (c3 + f * (c4 + f * (c5 + f * c6)))));
    return bits(ibits(p) + (i << 23));
}

// The Langevin function L(Q) = coth Q - 1/Q, its first and (if asked) second derivative. Below
// |Q| = 0.5 a series, above it coth from exp(-2|Q|). Each form is worked out only when a lane needs
// it (both lanes, the two channels, usually fall on the same side); the lanes take the same values as
// when both forms are worked out and one is picked.
template <bool second>
static inline void langevinLarge(F2 aq, F2& L, F2& Lp, F2& Lpp)
{
    constexpr float q0 = 0.5f;
    const F2 ab = vmax2(aq, splat(q0));
    const F2 e = exp2neg(ab * -2.8853900818f);            // exp(-2|Q|)
    const F2 r1e = rcp(1.0f - e);
    const F2 coth = (1.0f + e) * r1e;
    const F2 iq = rcp(ab);
    const F2 csch2 = 4.0f * e * r1e * r1e;                // coth^2 - 1 = 1 / sinh^2, without the cancellation
    L = coth - iq;
    Lp = iq * iq - csch2;
    if (second) Lpp = 2.0f * coth * csch2 - 2.0f * iq * iq * iq;
}

template <bool second>
static inline void langevinSmall(F2 aq, F2& L, F2& Lp, F2& Lpp)
{
    const F2 x2 = aq * aq;
    L = aq * (1.0f / 3.0f + x2 * (-1.0f / 45.0f + x2 * (2.0f / 945.0f + x2 * (-1.0f / 4725.0f + x2 * (2.0f / 93555.0f)))));
    Lp = 1.0f / 3.0f + x2 * (-1.0f / 15.0f + x2 * (2.0f / 189.0f + x2 * (-1.0f / 675.0f + x2 * (2.0f / 10395.0f))));
    if (second)
        Lpp = aq * (-2.0f / 15.0f + x2 * (8.0f / 189.0f + x2 * (-6.0f / 675.0f + x2 * (16.0f / 10395.0f + x2 * (-152020.0f / 638512875.0f)))));
}

template <bool second>
static inline void langevin(F2 Q, F2& L, F2& Lp, F2& Lpp)
{
    constexpr float q0 = 0.5f;
    const F2 aq = vabs(Q);
    const I2 s = signbit(Q);
    const I2 small = aq < q0;
    const int nSmall = -(small[0] + small[1]);   // lanes below q0 (a true lane is -1)
    F2 Lv, Lpv, Lppv = splat(0.0f);
    if (nSmall == 2) {
        langevinSmall<second>(aq, Lv, Lpv, Lppv);
    } else if (nSmall == 0) {
        langevinLarge<second>(aq, Lv, Lpv, Lppv);
    } else {
        F2 Ls, Lps, Lpps = splat(0.0f), Lb, Lpb, Lppb = splat(0.0f);
        langevinSmall<second>(aq, Ls, Lps, Lpps);
        langevinLarge<second>(aq, Lb, Lpb, Lppb);
        Lv = sel(small, Ls, Lb);
        Lpv = sel(small, Lps, Lpb);
        if (second) Lppv = sel(small, Lpps, Lppb);
    }
    L = withsign(Lv, s);
    Lp = Lpv;
    if (second) Lpp = withsign(Lppv, s);
}

struct HystParams {
    F2 M_s, inv_a, k, nc, M_s_oa_tc, M_s_oa_tc_talpha, M_s_oa_talpha, M_s_oaSq_tc_talpha, M_s_oaSq_tc_talphaSq;
};

constexpr float kHystAlpha = 1.6e-3f;

struct HystTemps { F2 M_diff, L_prime, Lpp, kap1, oneOverF1Denom, oneOverF3; };

template <bool prime>
static inline F2 hysteresisFunc(F2 M, F2 H, F2 H_d, const HystParams& p, HystTemps& t)
{
    const F2 Q = (H + M * kHystAlpha) * p.inv_a;
    F2 L, Lp, Lpp;
    langevin<prime>(Q, L, Lp, Lpp);
    t.M_diff = L * p.M_s - M;
    const F2 delta = sel(H_d >= 0.0f, splat(1.0f), splat(-1.0f));
    // sign(delta) == sign(M_diff): delta is never 0, so the same as delta * M_diff > 0
    t.kap1 = sel(delta * t.M_diff > 0.0f, p.nc, splat(0.0f));
    const F2 f1Denom = p.nc * delta * p.k - kHystAlpha * t.M_diff;
    t.oneOverF1Denom = rcp(f1Denom);
    const F2 f1 = t.kap1 * t.M_diff * t.oneOverF1Denom;
    const F2 f2 = Lp * p.M_s_oa_tc;
    const F2 u = Lp * p.M_s_oa_tc_talpha;                 // 1 - f3
    t.oneOverF3 = 1.0f + u * (1.0f + u);
    t.L_prime = Lp;
    if (prime) t.Lpp = Lpp;
    return H_d * (f1 + f2) * t.oneOverF3;
}

static inline F2 hysteresisFuncPrime(F2 H_d, F2 dMdt, const HystParams& p, const HystTemps& t)
{
    const F2 M_diff2 = t.L_prime * p.M_s_oa_talpha - 1.0f;
    F2 f1_p = M_diff2 * t.oneOverF1Denom;
    f1_p += t.M_diff * kHystAlpha * M_diff2 * (t.oneOverF1Denom * t.oneOverF1Denom);
    f1_p *= t.kap1;
    const F2 f2_p = t.Lpp * p.M_s_oaSq_tc_talpha;
    const F2 f3_p = t.Lpp * (-p.M_s_oaSq_tc_talphaSq);
    return (H_d * (f1_p + f2_p) - dMdt * f3_p) * t.oneOverF3;
}

// The port's Mode list: RK2, RK4, NR4, STN (upstream's has NR8 between NR4 and STN, and V1 after).
enum Solver { kRK2 = 0, kRK4 = 1, kNR4 = 2, kSTN = 3 };

#include "stn_weights.inc"

static inline F2 fastTanh(F2 x)
{
    const F2 e = fastExp2(x * 2.88539008f);   // exp (2 x)
    return 1.0f - 2.0f * rcp(e + 1.0f);
}

struct Hysteresis {
    float T = 1.0f / 88200.0f, Talpha = T / 1.9f, dScale = 1.75f * 88200.0f;
    static constexpr float upperLim = 20.0f;
    F2 M_n1 = splat(0), H_n1 = splat(0), H_d_n1 = splat(0);
    HystParams p;
    int resets = 0;   // lane resets since the last reset() (both channels counted), for the tests

    void reset() { M_n1 = H_n1 = H_d_n1 = splat(0.0f); resets = 0; }

    // sr: the oversampled rate the solver runs at
    void setSampleRate(double sr)
    {
        stnRateCorr = (float)(96.0e3 / sr);
        T = (float)(1.0 / sr);
        Talpha = (float)(1.0 / sr / 1.9);
        dScale = (float)(1.75 * sr);   // (1 + 0.75) / T in upstream's derivative
    }

    // STN: the network for the present Bias and Saturation steps, upstream's input scale (0.7071 / a)
    // and its sample-rate correction (the models were trained at 96 kHz)
    const float* stn = kStnWeights[0][0];
    float stnScale = 1.0f, stnRateCorr = 1.0f;
    bool stnActive = false;
    double cookSat = 0.0, cookWidth = 0.0, cookA = 1.0;

    // HysteresisProcessing::cook in double, then rounded to float. width here is 1 - the Bias knob,
    // as HysteresisProcessor passes it.
    // While Drive, Saturation and Bias ramp, the tape stage cooks every oversampled sample, and
    // usually only one of them moves: the parts that depend only on Saturation and Drive (three
    // divides) or only on Bias (a square root) are kept from the last cook when their inputs are the
    // same, and give the same numbers.
    double memoSat = std::nan(""), memoDrive = std::nan(""), memoWidth = std::nan("");
    double memoMs = 0.0, memoA = 1.0, memoMsOa = 0.0, memoInvA = 1.0, memoC = 0.0;

    void cook(double drive, double width, double sat)
    {
        if (sat != memoSat || drive != memoDrive) {
            memoMs = 0.5 + 1.5 * (1.0 - sat);
            memoA = memoMs / (0.01 + 6.0 * drive);
            memoMsOa = memoMs / memoA;
            memoInvA = 1.0 / memoA;
            memoSat = sat;
            memoDrive = drive;
        }
        if (width != memoWidth) {
            memoC = std::sqrt(1.0f - width) - 0.01;
            memoWidth = width;
        }
        const double M_s = memoMs, a = memoA, c = memoC;
        const double alpha = 1.6e-3, k = 0.47875;
        const double M_s_oa = memoMsOa, M_s_oa_tc = c * M_s_oa, M_s_oa_tc_talpha = alpha * M_s_oa_tc;
        const double M_s_oaSq_tc_talpha = M_s_oa_tc_talpha / a;
        p.M_s = splat((float)M_s);
        p.inv_a = splat((float)memoInvA);
        p.k = splat((float)k);
        p.nc = splat((float)(1.0 - c));
        p.M_s_oa_tc = splat((float)M_s_oa_tc);
        p.M_s_oa_tc_talpha = splat((float)M_s_oa_tc_talpha);
        p.M_s_oa_talpha = splat((float)(alpha * M_s_oa));
        p.M_s_oaSq_tc_talpha = splat((float)M_s_oaSq_tc_talpha);
        p.M_s_oaSq_tc_talphaSq = splat((float)(alpha * M_s_oaSq_tc_talpha));
        cookSat = sat;
        cookWidth = width;
        cookA = a;
        if (stnActive) cookStn();
    }

    // HysteresisSTN::setParams ((float) sat, (float) width) and the input scale, from the last cook;
    // worked out only while STN is the mode, so the other modes cost what they did
    void cookStn()
    {
        const int satIdx = std::clamp((int)(20.0f * (float)cookSat), 0, 20);
        const int widthIdx = std::clamp((int)(10.0f * (float)cookWidth), 0, 10);
        stn = kStnWeights[widthIdx][satIdx];
        stnScale = (float)(0.7071 / cookA);
    }
    void setStnActive(bool on)
    {
        if (on && !stnActive) cookStn();
        stnActive = on;
    }

    inline F2 RK2Solver(F2 H, F2 H_d)
    {
        HystTemps t;
        const F2 k1 = hysteresisFunc<false>(M_n1, H_n1, H_d_n1, p, t) * T;
        const F2 k2 = hysteresisFunc<false>(M_n1 + k1 * 0.5f, (H + H_n1) * 0.5f, (H_d + H_d_n1) * 0.5f, p, t) * T;
        return M_n1 + k2;
    }

    inline F2 RK4Solver(F2 H, F2 H_d)
    {
        HystTemps t;
        const F2 H_1_2 = (H + H_n1) * 0.5f;
        const F2 H_d_1_2 = (H_d + H_d_n1) * 0.5f;
        const F2 k1 = hysteresisFunc<false>(M_n1, H_n1, H_d_n1, p, t) * T;
        const F2 k2 = hysteresisFunc<false>(M_n1 + k1 * 0.5f, H_1_2, H_d_1_2, p, t) * T;
        const F2 k3 = hysteresisFunc<false>(M_n1 + k2 * 0.5f, H_1_2, H_d_1_2, p, t) * T;
        const F2 k4 = hysteresisFunc<false>(M_n1 + k3, H, H_d, p, t) * T;
        return M_n1 + k1 * (1.0f / 6.0f) + k2 * (1.0f / 3.0f) + k3 * (1.0f / 3.0f) + k4 * (1.0f / 6.0f);
    }

    template <int nIterations>
    inline F2 NRSolver(F2 H, F2 H_d)
    {
        HystTemps t;
        F2 M = M_n1;
        const F2 last_dMdt = hysteresisFunc<false>(M_n1, H_n1, H_d_n1, p, t);
        for (int n = 0; n < nIterations; ++n) {
            const F2 dMdt = hysteresisFunc<true>(M, H, H_d, p, t);
            const F2 dMdtPrime = hysteresisFuncPrime(H_d, dMdt, p, t);
            const F2 deltaNR = (M - M_n1 - Talpha * (dMdt + last_dMdt)) * rcp(1.0f - Talpha * dMdtPrime);
            M -= deltaNR;
        }
        return M;
    }

    // HysteresisProcessing::STNSolver: inputs H, H_d, H_n1, H_d_n1 (the derivatives scaled by 1 / 60000,
    // all four by 0.7071 / a) and M_n1; the network gives the change of M
    inline F2 STNSolver(F2 H, F2 H_d)
    {
        constexpr float kDiffMakeup = (float)(1.0 / 6.0e4);
        const F2 in[5] = {H * stnScale, (H_d * kDiffMakeup) * stnScale, H_n1 * stnScale,
                          (H_d_n1 * kDiffMakeup) * stnScale, M_n1};
        const float* w1 = stn;          // 5 x 4
        const float* b1 = stn + 20;
        const float* w2 = stn + 24;     // 4 x 4
        const float* b2 = stn + 40;
        const float* w3 = stn + 44;     // 4
        const float b3 = stn[48];
        F2 h1[4], h2[4];
        for (int j = 0; j < 4; ++j) {
            F2 acc = in[0] * w1[j];
            for (int i = 1; i < 5; ++i) acc += in[i] * w1[i * 4 + j];
            h1[j] = fastTanh(acc + b1[j]);
        }
        for (int j = 0; j < 4; ++j) {
            F2 acc = h1[0] * w2[j];
            for (int i = 1; i < 4; ++i) acc += h1[i] * w2[i * 4 + j];
            h2[j] = fastTanh(acc + b2[j]);
        }
        F2 out = h2[0] * w3[0];
        for (int j = 1; j < 4; ++j) out += h2[j] * w3[j];
        return (out + b3) * stnRateCorr + M_n1;
    }

    template <Solver solver>
    inline F2 process(F2 H)
    {
        F2 H_d = dScale * (H - H_n1) - 0.75f * H_d_n1;
        F2 M;
        switch (solver) {
            case kRK2: M = RK2Solver(H, H_d); break;
            case kRK4: M = RK4Solver(H, H_d); break;
            case kNR4: M = NRSolver<4>(H, H_d); break;
            case kSTN: M = STNSolver(H, H_d); break;
        }
        // Ill condition, per lane: NaN, above +20 (upstream) or below -20 (added here)
        const I2 ill = (M != M) | (M > upperLim) | (M < -upperLim);
        resets -= ill[0] + ill[1];
        M = sel(ill, splat(0.0f), M);
        H_d = sel(ill, splat(0.0f), H_d);
        M_n1 = M;
        H_n1 = H;
        H_d_n1 = H_d;
        return M;
    }
};

} // namespace co
