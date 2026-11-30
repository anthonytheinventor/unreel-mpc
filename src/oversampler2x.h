// oversampler2x.h: 2x up and down with polyphase allpass half-band filters, two lanes.
//
// Part of Coercivity. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
// Transcribed from JUCE 6 (juce_dsp/processors/juce_Oversampling.cpp,
// Oversampling2TimesPolyphaseIIR, at the commit AnalogTapeModel 2.11.4 pins), copyright (C) Raw
// Material Software Limited, used under GPL-3.0, on 2026-11-30. Changes: float in two lanes instead
// of double per channel; the coefficients are the numbers JUCE's
// FilterDesign::designIIRLowpassHalfBandPolyphaseAllpassMethod gives for upstream's settings (2x,
// maximum quality: transition width 0.05 and -90 dB up, 0.06 and -75 dB down), printed by
// tools/reference (RenderHarness --os-coeffs): the hysteresis stage's design in double rounded to
// float, the compressor's design in float. The design does not depend on the sample rate. Its
// latency is 3.1373 samples at the base rate.
#pragma once

#include "simd2.h"

namespace co {

// The hysteresis stage's filters (double design, rounded to float)
struct HystFilters {
    static constexpr int kUpStages = 7, kUpDirect = 4;       // 4 direct-path sections, 3 delayed
    static constexpr int kDownStages = 6, kDownDirect = 3;   // 3 direct-path sections, 3 delayed
    static constexpr float kUp[kUpStages] = {
        0.045728148016233122f, 0.33250111173947311f, 0.66320202241939952f, 0.93385580374462795f,
        0.16808754571240941f, 0.50448575028293263f, 0.80378086791112258f,
    };
    static constexpr float kDown[kDownStages] = {
        0.054217525755190787f, 0.38308732729094908f, 0.74872094443642634f,
        0.19679796981431272f, 0.57313641114809111f, 0.914293709685017f,
    };
};

// The compressor's filters: the same settings designed in float (juce::dsp::Oversampling<float>)
struct CompFilters {
    static constexpr int kUpStages = 7, kUpDirect = 4;
    static constexpr int kDownStages = 6, kDownDirect = 3;
    static constexpr float kUp[kUpStages] = {
        0.045728147029876709f, 0.3325011134147644f, 0.66320204734802246f, 0.93385583162307739f,
        0.16808754205703735f, 0.50448572635650635f, 0.80378085374832153f,
    };
    static constexpr float kDown[kDownStages] = {
        0.054217524826526642f, 0.38308733701705933f, 0.74872094392776489f,
        0.19679796695709229f, 0.57313638925552368f, 0.91429370641708374f,
    };
};

template <typename Filters>
struct Oversampler2x {
    static constexpr int kUpStages = Filters::kUpStages, kUpDirect = Filters::kUpDirect;
    static constexpr int kDownStages = Filters::kDownStages, kDownDirect = Filters::kDownDirect;
    static constexpr const float* kUp = Filters::kUp;
    static constexpr const float* kDown = Filters::kDown;

    F2 vUp[kUpStages];
    F2 vDown[kDownStages];
    F2 delayDown;

    void reset()
    {
        for (F2& v : vUp) v = splat(0.0f);
        for (F2& v : vDown) v = splat(0.0f);
        delayDown = splat(0.0f);
    }

    // one first-order allpass section: y = a x + v; v = x - a y
    static inline F2 allpass(F2 x, float a, F2& v)
    {
        const F2 y = a * x + v;
        v = x - a * y;
        return y;
    }

    // One base-rate sample in, two oversampled samples out (out0 first).
    inline void up(F2 x, F2& out0, F2& out1)
    {
        F2 d = x;
        for (int n = 0; n < kUpDirect; ++n) d = allpass(d, kUp[n], vUp[n]);
        F2 e = x;
        for (int n = kUpDirect; n < kUpStages; ++n) e = allpass(e, kUp[n], vUp[n]);
        out0 = d;
        out1 = e;
    }

    // Two oversampled samples in (in0 first), one base-rate sample out.
    inline F2 down(F2 in0, F2 in1)
    {
        F2 d = in0;
        for (int n = 0; n < kDownDirect; ++n) d = allpass(d, kDown[n], vDown[n]);
        F2 e = in1;
        for (int n = kDownDirect; n < kDownStages; ++n) e = allpass(e, kDown[n], vDown[n]);
        const F2 out = (delayDown + d) * 0.5f;
        delayDown = e;
        return out;
    }

    // JUCE flushes the allpass states below 1e-8 to zero after every block it processes
    // (JUCE_DSP_ENABLE_SNAP_TO_ZERO); the port does it once per control block.
    static inline void snap(F2& v)
    {
        const I2 tiny = vabs(v) <= 1.0e-8f;
        v = sel(tiny, splat(0.0f), v);
    }
    void snapToZero()
    {
        for (F2& v : vUp) snap(v);
        for (F2& v : vDown) snap(v);
    }
};

} // namespace co
