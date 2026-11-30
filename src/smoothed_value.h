// smoothed_value.h: JUCE's SmoothedValue (linear and multiplicative ramps over a fixed number of steps).
//
// Part of Coercivity. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
// Transcribed from JUCE 6 (juce_audio_basics/utilities/juce_SmoothedValue.h, at the commit
// AnalogTapeModel 2.11.4 pins), copyright (C) Raw Material Software Limited, used under GPL-3.0, on
// 2026-11-30. Same stepping rules, in double; only the members the port uses.
#pragma once

#include <cmath>

namespace co {

template <bool multiplicative>
struct SmoothedValue {
    // JUCE starts a linear ramp at 0 and a multiplicative one at 1
    double current = multiplicative ? 1.0 : 0.0;
    double target = current;
    double step = 0.0;
    int countdown = 0;
    int stepsToTarget = 0;

    bool isSmoothing() const { return countdown > 0; }

    void reset(int numSteps)
    {
        stepsToTarget = numSteps;
        current = target;
        countdown = 0;
    }

    void setTargetValue(double v)
    {
        if (v == target) return;
        if (stepsToTarget <= 0) {
            current = target = v;
            countdown = 0;
            return;
        }
        target = v;
        countdown = stepsToTarget;
        if (multiplicative)
            step = std::exp((std::log(std::fabs(target)) - std::log(std::fabs(current))) / (double)countdown);
        else
            step = (target - current) / (double)countdown;
    }

    double getNextValue()
    {
        if (!isSmoothing()) return target;
        --countdown;
        if (isSmoothing()) {
            if (multiplicative) current *= step;
            else current += step;
        } else {
            current = target;
        }
        return current;
    }
};

} // namespace co
