// Coercivity - an MPC tape effect by anthonytheinventor
//
// A port of Chowdhury DSP's CHOW Tape Model (AnalogTapeModel, GPL-3.0,
// https://github.com/jatinchowdhury18/AnalogTapeModel, release 2.11.4,
// commit 604372e) to the MPC Plugin SDK. Modified from AnalogTapeModel,
// 2026-11-30 (GPL-3.0 section 5a).
//
// Copyright (C) 2026 anthonytheinventor
// Portions copyright (C) Jatin Chowdhury and the AnalogTapeModel contributors.
//
// This program is free software: you can redistribute it and/or modify it
// under the terms of the GNU General Public License as published by the Free
// Software Foundation, either version 3 of the License, or (at your option)
// any later version. This program is distributed in the hope that it will be
// useful, but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU General
// Public License for more details: <https://www.gnu.org/licenses/>.
//
// Current state: pass-through with the output gain (parameter 0). The tape
// chain and the other 45 parameters come in the next phases of the port.
//
// Parameter 0 ("outgain") is toggled by the MPC every time it prepares the
// plugin, so it is the harmless output level, as in the upstream layout.

#include "mpc_plugin.h"

#include <cmath>

namespace {

enum ParamIndex
{
    kOutGain = 0,   // dB, upstream id "outgain"
    kNumParams
};

constexpr int kMaxChannels = 2;

} // namespace

class Coercivity : public mpc::Plugin
{
public:
    Coercivity() : mpc::Plugin(makeInfo())
    {
        addParam(mpc::floatParam("outgain", "Output Gain", -30.0f, 30.0f, 0.0f, "dB", 1));
    }

    void prepare(double sampleRate, int maxBlockSize) override
    {
        (void)sampleRate;
        (void)maxBlockSize;
        reset();
    }

    void reset() override { gain_ = target(); }

    void process(mpc::ProcessContext& ctx) override
    {
        const int numFrames   = ctx.numFrames;
        const int numChannels = mpc::clamp(ctx.numOutputs, 0, kMaxChannels);

        // Linear ramp to the new gain across the block (no zipper noise).
        const float g0   = gain_;
        const float g1   = target();
        const float step = numFrames > 0 ? (g1 - g0) / (float)numFrames : 0.0f;

        for (int ch = 0; ch < numChannels; ++ch)
        {
            const float* in = (ctx.inputs != nullptr && ch < ctx.numInputs) ? ctx.inputs[ch] : nullptr;
            float* out = ctx.outputs[ch];
            float g = g0;
            for (int i = 0; i < numFrames; ++i)
            {
                g += step;
                out[i] = (in != nullptr ? in[i] : 0.0f) * g;
            }
        }
        gain_ = g1;
    }

    void parameterChanged(int index, float plainValue) override
    {
        (void)index;
        (void)plainValue;
    }

private:
    static mpc::PluginInfo makeInfo()
    {
        mpc::PluginInfo info;
        info.name         = "Coercivity";
        info.vendor       = "anthonytheinventor";   // must match plugin.json "manufacturer"
        info.uniqueId     = MPC_FOURCC(kUid[0], kUid[1], kUid[2], kUid[3]);   // must match plugin.json "uid"
        info.version      = 1000;
        info.isInstrument = false;
        info.numInputs    = 2;
        info.numOutputs   = 2;
        info.tailSamples  = 1;
        return info;
    }

    static constexpr char kUid[5] = "ASpw";

    float target() const { return std::pow(10.0f, get(kOutGain) / 20.0f); }

    float gain_ = 1.0f;
};

MPC_PLUGIN_ENTRY(Coercivity)
