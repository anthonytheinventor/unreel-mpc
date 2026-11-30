// bypass.h: the one-block crossfade upstream uses when a stage is switched on or off.
//
// Part of Coercivity. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
// Modified from AnalogTapeModel (Plugin/Source/Processors/BypassProcessor.h), copyright (C) Jatin
// Chowdhury, GPL-3.0, on 2026-11-30 (GPL-3.0 section 5a). Changes: per control block instead of per
// host block; the unprocessed signal is taken sample by sample instead of copied as a block.
#pragma once

#include "simd2.h"

namespace co {

constexpr int kControlBlock = 64;

struct Bypass {
    bool prevOn = false;
    bool fading = false;
    float wetGain = 1.0f, wetInc = 0.0f, dryGain = 0.0f, dryInc = 0.0f;

    void prepare(bool onNow)
    {
        prevOn = onNow;
        fading = false;
    }

    // Start of a control block. Returns false when the stage is off and stays off (skip it).
    bool startBlock(bool onNow)
    {
        fading = false;
        if (!onNow && !prevOn) return false;
        if (onNow != prevOn) {
            // processBlockOut: the processed signal ramps from 0 to 1 (switching on) or 1 to 0
            // (switching off) across the block, the unprocessed one the other way
            fading = true;
            const float start = onNow ? 0.0f : 1.0f;
            wetGain = start;
            wetInc = ((1.0f - start) - start) / (float)kControlBlock;
            dryGain = 1.0f - start;
            dryInc = (start - (1.0f - start)) / (float)kControlBlock;
            prevOn = onNow;
        }
        return true;
    }

    // processed, unprocessed -> out (only while fading)
    inline F2 mix(F2 wet, F2 dry)
    {
        const F2 y = wet * wetGain + dry * dryGain;
        wetGain += wetInc;
        dryGain += dryInc;
        return y;
    }
};

} // namespace co
