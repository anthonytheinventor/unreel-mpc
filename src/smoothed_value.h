// smoothed_value.h: JUCE's SmoothedValue (linear and multiplicative ramps over a fixed number of steps).
//
// Part of Coercivity. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
// Transcribed from JUCE 6 (juce_audio_basics/utilities/juce_SmoothedValue.h, at the commit
// AnalogTapeModel 2.11.4 pins), copyright (C) Raw Material Software Limited, used under GPL-3.0, on
// 2026-11-30. Same stepping rules in the same type (float or double); only the members the port uses.
#pragma once

#include <cmath>

namespace co {

template <typename T, bool multiplicative>
struct Smoothed {
    // JUCE starts a linear ramp at 0 and a multiplicative one at 1
    T current = multiplicative ? (T)1 : (T)0;
    T target = current;
    T step = (T)0;
    int countdown = 0;
    int stepsToTarget = 0;

    bool isSmoothing() const { return countdown > 0; }

    void setCurrentAndTargetValue(T v)
    {
        current = target = v;
        countdown = 0;
    }

    void reset(int numSteps)
    {
        stepsToTarget = numSteps;
        setCurrentAndTargetValue(target);
    }

    // reset (sampleRate, rampLengthInSeconds)
    void reset(double sampleRate, double seconds) { reset((int)std::floor(seconds * sampleRate)); }

    void setTargetValue(T v)
    {
        if (v == target) return;
        if (stepsToTarget <= 0) {
            setCurrentAndTargetValue(v);
            return;
        }
        target = v;
        countdown = stepsToTarget;
        if (multiplicative)
            step = std::exp((std::log(std::abs(target)) - std::log(std::abs(current))) / (T)countdown);
        else
            step = (target - current) / (T)countdown;
    }

    T getNextValue()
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

    T skip(int numSamples)
    {
        if (numSamples >= countdown) {
            setCurrentAndTargetValue(target);
            return target;
        }
        if (multiplicative) current *= (T)std::pow(step, (T)numSamples);
        else current += step * (T)numSamples;
        countdown -= numSamples;
        return current;
    }
};

// The tape stage's ramps run in double
template <bool multiplicative>
using SmoothedValue = Smoothed<double, multiplicative>;

} // namespace co
