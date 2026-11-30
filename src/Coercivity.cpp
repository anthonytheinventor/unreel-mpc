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
// Signal flow (upstream's order; the stages marked "later" pass the signal through for now):
//   input gain (later) -> input filters (later) -> mid/side (later) -> tone in (later)
//   -> compression (later) -> TAPE (tape_stage.h) -> tone out (later) -> chew (later)
//   -> degrade (later) -> wow/flutter (later) -> loss (later) -> output gain -> dry/wet (later)
//
// Control blocks: the MPC calls process() with 32 to 512 frames. The port reads the knobs, starts
// ramps and crossfades once every 64 frames counted from the start (a control block), whatever the
// host's block size, so the sound does not change with the MPC's buffer setting. A host block is cut
// at control-block boundaries.
//
// Parameter 0 ("outgain") is toggled by the MPC every time it prepares the plugin, so it is the
// harmless output level. It is read only inside process().

#include "mpc_plugin.h"

#include "tape_stage.h"

#include <algorithm>
#include <cmath>

namespace {

// The permanent parameter order: upstream's ids, ranges, skews and declared defaults, with outgain
// first and upstream's oversampling and mix-group parameters left out. 46 to 48 drive the skin.
enum ParamIndex
{
    kOutGain = 0, kInGain, kDryWet,
    kIfiltOn, kIfiltLow, kIfiltHigh, kIfiltMakeup,
    kToneOn, kBass, kTreble, kToneFreq,
    kCompOn, kCompAmt, kCompAttack, kCompRelease,
    kHystOn, kDrive, kSat, kWidth, kMode,
    kLossOn, kSpeed, kSpacing, kThick, kGap, kAzimuth,
    kFlutterOn, kFlutterRate, kFlutterDepth, kWowRate, kWowDepth, kWowVar, kWowDrift,
    kDegPoint1x, kDegOn, kDegDepth, kDegAmt, kDegVar, kDegEnv,
    kChewOn, kChewDepth, kChewFreq, kChewVar,
    kMidSide, kBalance, kStereoMakeup,
    kVisReel, kVisLevelIn, kVisLevelOut,
    kNumParams
};

} // namespace

class Coercivity : public mpc::Plugin
{
public:
    Coercivity() : mpc::Plugin(makeInfo())
    {
        using mpc::boolParam;
        using mpc::choiceParam;
        using mpc::floatParam;
        addParam(floatParam("outgain", "Output Gain", -30.0f, 30.0f, 0.0f, "dB", 1));
        addParam(floatParam("ingain", "Input Gain", -30.0f, 6.0f, 0.0f, "dB", 1));
        addParam(floatParam("drywet", "Dry/Wet", 0.0f, 1.0f, 1.0f, "", 2));
        addParam(boolParam("ifilt_onoff", "Input Filters", false));
        addParam(floatParam("ifilt_low", "Low Cut", 20.0f, 2000.0f, 20.0f, "Hz", 0, 0.321978778f));
        addParam(floatParam("ifilt_high", "High Cut", 2000.0f, 22000.0f, 22000.0f, "Hz", 0, 0.756470799f));
        addParam(boolParam("ifilt_makeup", "Cut Makeup", false));
        addParam(boolParam("tone_onoff", "Tone", true));
        addParam(floatParam("h_bass", "Bass", -1.0f, 1.0f, 0.0f, "", 2));
        addParam(floatParam("h_treble", "Treble", -1.0f, 1.0f, 0.0f, "", 2));
        addParam(floatParam("h_tfreq", "Transition", 100.0f, 4000.0f, 500.0f, "Hz", 0, 0.304376751f));
        addParam(boolParam("comp_onoff", "Compression", false));
        addParam(floatParam("comp_amt", "Comp Amount", 0.0f, 9.0f, 0.0f, "dB", 1, 0.630929768f));
        addParam(floatParam("comp_attack", "Comp Attack", 0.1f, 50.0f, 5.0f, "ms", 1, 0.428533584f));
        addParam(floatParam("comp_release", "Comp Release", 10.0f, 1000.0f, 200.0f, "ms", 0, 0.289064825f));
        addParam(boolParam("hyst_onoff", "Tape", true));
        addParam(floatParam("drive", "Drive", 0.0f, 1.0f, 0.5f, "", 2));
        addParam(floatParam("sat", "Saturation", 0.0f, 1.0f, 0.5f, "", 2));
        addParam(floatParam("width", "Bias", 0.0f, 1.0f, 0.5f, "", 2));
        addParam(choiceParam("mode", "Mode", {"RK2", "RK4", "NR4"}, 0));
        addParam(boolParam("loss_onoff", "Loss", true));
        addParam(floatParam("speed", "Speed", 1.0f, 50.0f, 30.0f, "ips", 2, 0.553294778f));
        addParam(floatParam("spacing", "Spacing", 0.1f, 20.0f, 0.1f, "um", 2, 0.992784381f));
        addParam(floatParam("thick", "Thickness", 0.1f, 50.0f, 0.1f, "um", 2, 0.573484123f));
        addParam(floatParam("gap", "Gap", 1.0f, 50.0f, 1.0f, "um", 2, 0.409033954f));
        addParam(floatParam("azimuth", "Azimuth", -75.0f, 75.0f, 0.0f, "deg", 1));
        addParam(boolParam("flutter_onoff", "Wow/Flutter", true));
        addParam(floatParam("rate", "Flutter Rate", 0.0f, 1.0f, 0.3f, "", 2));
        addParam(floatParam("depth", "Flutter Depth", 0.0f, 1.0f, 0.0f, "", 2));
        addParam(floatParam("wow_rate", "Wow Rate", 0.0f, 1.0f, 0.25f, "", 2));
        addParam(floatParam("wow_depth", "Wow Depth", 0.0f, 1.0f, 0.0f, "", 2));
        addParam(floatParam("wow_var", "Wow Variance", 0.0f, 1.0f, 0.0f, "", 2));
        addParam(floatParam("wow_drift", "Wow Drift", 0.0f, 1.0f, 0.0f, "", 2));
        addParam(boolParam("deg_point1x", "Degrade 0.1x", false));
        addParam(boolParam("deg_onoff", "Degrade", false));
        addParam(floatParam("deg_depth", "Deg Depth", 0.0f, 1.0f, 0.0f, "", 2));
        addParam(floatParam("deg_amt", "Deg Amount", 0.0f, 1.0f, 0.0f, "", 2));
        addParam(floatParam("deg_var", "Deg Variance", 0.0f, 1.0f, 0.0f, "", 2));
        addParam(floatParam("deg_env", "Deg Envelope", 0.0f, 1.0f, 0.0f, "", 2));
        addParam(boolParam("chew_onoff", "Chew", false));
        addParam(floatParam("chew_depth", "Chew Depth", 0.0f, 1.0f, 0.0f, "", 2));
        addParam(floatParam("chew_freq", "Chew Freq", 0.0f, 1.0f, 0.0f, "", 2));
        addParam(floatParam("chew_var", "Chew Variance", 0.0f, 1.0f, 0.0f, "", 2));
        addParam(boolParam("mid_side", "Mid/Side", false));
        addParam(floatParam("stereo_balance", "Balance", -1.0f, 1.0f, 0.0f, "", 2));
        addParam(boolParam("stereo_makeup", "Stereo Makeup", true));
        for (const char* const* v : {kVis[0], kVis[1], kVis[2]})
        {
            mpc::Param p = floatParam(v[0], v[1], 0.0f, 1.0f, 0.0f, "", 2);
            p.automatable = false;   // display only: the skin's reels and meters
            addParam(p);
        }
    }

    void prepare(double sampleRate, int maxBlockSize) override
    {
        (void)maxBlockSize;
        sampleRate_ = sampleRate;
        reset();
    }

    void reset() override
    {
        tape_.prepare(sampleRate_, get(kHystOn) >= 0.5f);
        ctrlPos_ = 0;
        gain_ = outGainTarget();
    }

    void process(mpc::ProcessContext& ctx) override
    {
        const int numFrames = ctx.numFrames;
        const int numOut = ctx.numOutputs;
        if (numOut < 1 || numFrames <= 0) return;

        float* left = ctx.outputs[0];
        float* right = numOut > 1 ? ctx.outputs[1] : nullptr;
        const float* inL = (ctx.inputs != nullptr && ctx.numInputs > 0) ? ctx.inputs[0] : nullptr;
        const float* inR = (ctx.inputs != nullptr && ctx.numInputs > 1) ? ctx.inputs[1] : inL;
        if (inL != left) {
            if (inL != nullptr) std::copy(inL, inL + numFrames, left);
            else std::fill(left, left + numFrames, 0.0f);
        }
        if (right != nullptr && inR != right) {
            if (inR != nullptr) std::copy(inR, inR + numFrames, right);
            else std::fill(right, right + numFrames, 0.0f);
        }

        float spare[co::kControlBlock];   // stands in for a missing right channel
        int pos = 0;
        while (pos < numFrames) {
            if (ctrlPos_ == 0) startControlBlock();
            const int seg = std::min(numFrames - pos, co::kControlBlock - ctrlPos_);
            float* l = left + pos;
            float* r = right != nullptr ? right + pos : spare;
            if (right == nullptr) std::copy(l, l + seg, spare);

            tape_.process(l, r, seg);

            for (int i = 0; i < seg; ++i) {
                gain_ += gainStep_;
                l[i] *= gain_;
                if (right != nullptr) r[i] *= gain_;
            }

            ctrlPos_ += seg;
            pos += seg;
            if (ctrlPos_ == co::kControlBlock) {
                tape_.endBlock();
                ctrlPos_ = 0;
            }
        }
    }

    void parameterChanged(int index, float plainValue) override
    {
        (void)index;
        (void)plainValue;
    }

protected:   // protected so the desktop test tools (tools/test) can look inside
    static constexpr const char* kVis[3][2] = {
        {"vis_reel", "Reel"}, {"vis_level_in", "Level In"}, {"vis_level_out", "Level Out"}};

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
        info.tailSamples  = 4410;
        return info;
    }

    static constexpr char kUid[5] = "ASpw";

    // Everything upstream does once per host block happens here, once per 64 frames.
    void startControlBlock()
    {
        tape_.startBlock(get(kHystOn) >= 0.5f, (int)std::lround(get(kMode)),
                         get(kDrive), get(kSat), get(kWidth));
        const float g1 = outGainTarget();
        gainStep_ = (g1 - gain_) / (float)co::kControlBlock;
    }

    float outGainTarget() const { return std::pow(10.0f, get(kOutGain) / 20.0f); }

    double sampleRate_ = 44100.0;
    co::TapeStage tape_;
    int ctrlPos_ = 0;
    float gain_ = 1.0f;
    float gainStep_ = 0.0f;
};

MPC_PLUGIN_ENTRY(Coercivity)
