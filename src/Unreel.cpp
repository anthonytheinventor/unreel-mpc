// UNREEL - an MPC tape effect by anthonytheinventor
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
// Signal flow (upstream's order):
//   input gain -> input filters (input_filters.h) -> mid/side (mid_side.h) -> tone in (tone.h)
//   -> compression (compression.h) -> tape (tape_stage.h) -> tone out -> chew -> degrade
//   (chew_degrade.h) -> wow/flutter (wow_flutter.h) -> loss (loss.h) -> latency pad -> mid/side out
//   -> input filter makeup -> output gain -> dry/wet (the dry signal delayed to match) -> safety clear
//
// Control blocks: the MPC calls process() with 32 to 512 frames. The port reads the knobs, starts
// ramps and crossfades once every 64 frames counted from the start (a control block), whatever the
// host's block size, so the sound does not change with the MPC's buffer setting. A host block is cut
// at control-block boundaries.
//
// Parameter 0 ("outgain") is toggled by the MPC every time it prepares the plugin, so it is the
// harmless output level. It is read only inside process().
//
// Idle parking: with exact silence in, stages that have settled are left out and only what moves by
// itself is moved, so the output and every state stay the same to the bit (see "idle parking").

#include "mpc_plugin.h"

#include "chew_degrade.h"
#include "compression.h"
#include "input_filters.h"
#include "loss.h"
#include "mid_side.h"
#include "tape_stage.h"
#include "tone.h"
#include "wow_flutter.h"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <condition_variable>
#include <cstring>
#include <limits>
#include <mutex>
#include <thread>
#if defined(__linux__)
#include <pthread.h>
#include <sched.h>
#endif
#include <string>

namespace {

// The permanent parameter order: upstream's ids, ranges, skews and declared defaults, with outgain
// first and upstream's oversampling-factor, render and mix-group parameters left out. 46 to 48
// drive the skin; 49, upstream's oversampling mode, and 50 and 51, the rate sync menus, came later.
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
    kOsMode, kFlutterSync, kWowSync, kOsFactor, kMeterCal,
    kNumParams
};

} // namespace

class Unreel : public mpc::Plugin
{
public:
    Unreel() : mpc::Plugin(makeInfo())
    {
        using mpc::boolParam;
        using mpc::choiceParam;
        using mpc::floatParam;
        addParam(floatParam("outgain", "Output Gain", -30.0f, 30.0f, 0.0f, "dB", 1));
        addParam(floatParam("ingain", "Input Gain", -30.0f, 6.0f, 0.0f, "dB", 1));
        addParam(floatParam("drywet", "Dry/Wet", 0.0f, 1.0f, 1.0f, "%", 2));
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
        addParam(choiceParam("mode", "Mode", {"RK2", "RK4", "NR4", "STN"}, 0));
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
        addParam(floatParam("stereo_balance", "Balance", -1.0f, 1.0f, 0.0f, "%", 2));
        addParam(boolParam("stereo_makeup", "Stereo Makeup", true));
        for (const char* const* v : {kVis[0], kVis[1], kVis[2]})
        {
            mpc::Param p = floatParam(v[0], v[1], 0.0f, 1.0f, 0.0f, "", 2);
            p.automatable = false;   // display only: the skin's reels and meters
            addParam(p);
        }
        // Appended after the display parameters (parameter order is permanent). Programs leave it
        // alone, as upstream's presets do.
        addParam(choiceParam("os_mode", "Oversampling", {"Min Phase", "Linear Phase"}, 0));
        // Upstream's sync menus beside the two rate knobs (GUI/WowFlutterMenu.cpp), as settings:
        // see syncTarget and notifierMain
        addParam(choiceParam("flutter_sync", "Flutter Sync",
                             {"Free", "Tape", "1/8T", "1/8", "1/4T", "1/4", "1/2T", "1/2", "1/1T", "1/1"}, 0));
        addParam(choiceParam("wow_sync", "Wow Sync",
                             {"Free", "Tape", "1 Bar T", "1 Bar", "2 Bars T", "2 Bars", "4 Bars T", "4 Bars", "8 Bars T", "8 Bars"}, 0));
        // Upstream's oversampling factor (os_factor) around the tape stage: 2x (upstream's default)
        // or 4x. Programs leave it alone, as upstream's presets do.
        addParam(choiceParam("os_factor", "OS Factor", {"2x", "4x"}, 0));
        // The VU meters' calibration (the BACK page's METER CAL switch): the sine level in dBFS that
        // reads 0 VU. It moves the needles only, never the sound; programs leave it alone.
        addParam(choiceParam("meter_cal", "Meter Cal", {"-18 dBFS", "-14 dBFS", "-12 dBFS"}, 2));
        // Upstream's presets as programs (tools/presets: converter, rules and the review table).
        // Program 0 is upstream's Default preset, which upstream loads into every new instance; so
        // does UNREEL. "Init" (the declared defaults) is last.
#include "programs.inc"
        // The MPC shows a parameter's value text and never its separate unit label, so the unit goes
        // into the text (formatValue) and the label is cleared, so no host shows it twice (VHS Vibes')
        for (int i = 0; i < kNumParams; ++i) {
            units_[i] = params_[(size_t)i].unit;
            params_[(size_t)i].unit.clear();
        }
        setProgram(0);
        stateLoadPending_.store(false);   // nothing has run yet, so the program needs no reset

        // Upstream seeds every random generator from the clock; so does UNREEL, per instance.
        const auto t = (int64_t)std::chrono::steady_clock::now().time_since_epoch().count();
        seedRandoms(t ^ (int64_t)(intptr_t)this);
        // Tests (bit checks, counts) set UNREEL_SEED so every run repeats itself
        if (const char* s = std::getenv("UNREEL_SEED")) seedRandoms(std::atoll(s));
        for (float& v : knobNorm_) v = std::numeric_limits<float>::quiet_NaN();
        startNotifier();
    }

    ~Unreel() override { stopNotifier(); }

    // The random generators, numbered as upstream creates its juce::Random objects (see
    // tools/reference/README.md): with seedRandoms(S) before the first prepare, each gets S * 1000 + n,
    // the seeds the reference renders use, so the randomized stages match them sample for sample.
    void seedRandoms(int64_t s)
    {
        degrade_.random.setSeed(s * 1000 + 1);
        chew_.random.setSeed(s * 1000 + 2);
        wow_.noiseRand.setSeed(s * 1000 + 3);   // WowProcess declares its OHProcess before driftRand
        wow_.driftRand.setSeed(s * 1000 + 4);
        degrade_.noiseRandom[0].setSeed(s * 1000 + 6);
        degrade_.noiseRandom[1].setSeed(s * 1000 + 7);
    }

    void prepare(double sampleRate, int maxBlockSize) override
    {
        (void)maxBlockSize;
        sampleRate_ = sampleRate;
        hardReset();
        // The latency for the oversampling as it stands, written where the host reads it as it
        // starts the plugin. The MPC does not compensate a plugin's latency (tested with CHIMERA MPC
        // on a One+, 2026-12-04), so UNREEL does not report later changes.
        const int latency = constantLatency(sampleRate, on(kOsMode), on(kOsFactor));
        if (effect_ != nullptr) effect_->initialDelay = latency;
    }

    // The framework calls reset() after a resume (from its own resume, after prepare) and on the
    // first block after a program or a saved state is loaded. A resume starts from silence, as
    // upstream's prepareToPlay. A load while the music plays first fades the output out over 64
    // samples (it used to cut to silence at once: a click), then starts every stage from silence
    // with the new settings; upstream's start-up ramps (the 50 ms balance ramp, Dry/Wet from 1 %)
    // bring the sound back in. Gliding to the new settings without the reset (upstream's way) was
    // tried and rejected: stages switched on by the load start with bursts up to twice the level.
    void reset() override
    {
        if (hardNext_.exchange(false)) { hardReset(); loadPhase_ = 0; loadGain_ = 1.0f; return; }
        loadPhase_ = 1;                        // fade out, then loadReset()
        loadLeft_ = kLoadFade;
        loadStep_ = -loadGain_ / (float)kLoadFade;
    }
    void requestHardReset() { hardNext_.store(true); }

    static constexpr int kLoadFade = 64;
    int loadPhase_ = 0, loadLeft_ = 0;       // 0 none, 1 fading out before a load's reset
    float loadGain_ = 1.0f, loadStep_ = 0.0f;

    // A load's reset, once the output has faded out: every stage from silence
    void loadReset()
    {
        hardReset();
        if (on(kCompOn)) comp_.primeUnity();     // the detector starts at full level, not at silence
    }

    void clearMeters()
    {
        msIn_ = msOut_ = blockSqIn_ = blockSqOut_ = 0.0f;
    }

    // ChowtapeModelAudioProcessor::prepareToPlay
    void hardReset()
    {
        const double sr = sampleRate_;
        inGain_.prepare();
        inputFilters_.prepare(sr, on(kIfiltOn));
        midSide_.prepare(sr, on(kMidSide));
        tone_.prepare(sr);
        comp_.prepare(sr, on(kCompOn));
        tape_.prepare(sr, on(kHystOn), on(kOsMode), on(kOsFactor));
        degrade_.setKnobs(on(kDegPoint1x), get(kDegDepth), get(kDegAmt), get(kDegVar), get(kDegEnv));
        degrade_.prepare(sr, on(kDegOn));
        chew_.prepare(sr, on(kChewOn), get(kChewDepth), get(kChewFreq), get(kChewVar));
        loss_.prepare(sr, on(kLossOn), get(kSpeed), get(kSpacing), get(kThick), get(kGap));
        wow_.prepare(sr, on(kFlutterOn));
        outGain_.prepare();
        dryDelay_.reset();
        padDelay_.reset();
        pad_ = -1;
        // DryWetProcessor: prepare sets the mix to the parameter divided by 100 (upstream divides the
        // 0 to 1 value as if it were percent), so a fresh instance starts almost dry and reaches the
        // knob over the first block
        dryWet_ = lastDryWet_ = get(kDryWet) / 100.0f;
        latency_ = constantLatency(sr, on(kOsMode), on(kOsFactor));
        ctrlPos_ = 0;
        clearRest();
        clearRestWaits();
        zeroRun_ = 0;
        wowZeros_ = co::WowFlutter::kDelaySize;   // the delay was just cleared to +0
        tapeLastZero_ = false;
        // have the screen drawn again once the next block has run, so the knobs show the new values
        clearMeters();
        tellHost_.store(true);
        syncBaseline_.store(true);
    }

    void process(mpc::ProcessContext& ctx) override
    {
        const int numFrames = ctx.numFrames;
        const int numOut = ctx.numOutputs;
        if (numOut < 1 || numFrames <= 0) return;

        // The meter thread may talk to the host once a block has run since the last resume. started_
        // first, suspended_ after: a suspend that comes in between is seen here, a later one clears
        // started_ itself.
        started_.store(true);
        if (suspended_.load()) started_.store(false);
        if (tellHost_.exchange(false)) redrawDue_.store(true, std::memory_order_relaxed);
        if (ctx.transport.valid) {   // for the sync menus (the helper thread reads them)
            if (ctx.transport.tempoValid && ctx.transport.bpm > 1.0) bpm_.store((float)ctx.transport.bpm, std::memory_order_relaxed);
            const int num = ctx.transport.timeSigNumerator, den = ctx.transport.timeSigDenominator;
            if (num > 0 && den > 0) barQuarters_.store(4.0f * (float)num / (float)den, std::memory_order_relaxed);
        }

        float* left = ctx.outputs[0];
        float* right = numOut > 1 ? ctx.outputs[1] : nullptr;
        const float* inL = (ctx.inputs != nullptr && ctx.numInputs > 0) ? ctx.inputs[0] : nullptr;
        const float* inR = (ctx.inputs != nullptr && ctx.numInputs > 1) ? ctx.inputs[1] : inL;

        int pos = 0;
        while (pos < numFrames) {
            if (ctrlPos_ == 0) startControlBlock();
            int n = std::min(numFrames - pos, co::kControlBlock - ctrlPos_);
            if (loadPhase_ == 1) n = std::min(n, loadLeft_);   // the fade-out ends at a piece's end
            co::F2 x[co::kControlBlock];
            for (int i = 0; i < n; ++i) {
                const float l = inL != nullptr ? inL[pos + i] : 0.0f, r = inR != nullptr ? inR[pos + i] : 0.0f;
                // a NaN or infinite sample from the plugin before UNREEL would stay in the filters
                // and mute the track: it counts as silence
                x[i] = co::F2{std::isfinite(l) ? l : 0.0f, std::isfinite(r) ? r : 0.0f};
            }
            // Idle parking: is every frame of the piece +0? Looked at in full only when the last one is.
            segZero_ = parkEnabled_ && co::isPlusZero(x[n - 1]) && co::allPlusZero(x, 2 * n);
            zeroRun_ = segZero_ ? std::min(zeroRun_ + n, kZeroRunMax) : 0;
            processSegment(x, n);
            if (loadPhase_ != 0)
                for (int i = 0; i < n; ++i) {
                    if (loadLeft_ > 0) { loadGain_ += loadStep_; --loadLeft_; }
                    x[i] = x[i] * loadGain_;
                }
            for (int i = 0; i < n; ++i) {
                left[pos + i] = x[i][0];
                if (right != nullptr) right[pos + i] = x[i][1];
            }
            ctrlPos_ += n;
            pos += n;
            if (loadPhase_ == 1 && loadLeft_ == 0) {   // faded out: reset (it starts a new control
                loadReset();                            // block); the start-up ramps bring it back
                loadPhase_ = 0;
                loadGain_ = 1.0f;
                continue;
            }
            if (ctrlPos_ == co::kControlBlock) {
                endControlBlock();
                ctrlPos_ = 0;
            }
        }
    }

    void parameterChanged(int index, float plainValue) override
    {
        (void)index;
        (void)plainValue;
    }

    // Value text (decided 2026-11-30): the 0 to 1 knobs read 0.0 to 10.0, matching the skin's
    // engraved scales; Bass and Treble read -10.0 to +10.0; Dry/Wet and Balance read percent. Only the text
    // changes: the stored values are upstream's.
    bool formatValue(int index, float plainValue, std::string& out) override
    {
        if (index < 0 || index >= kNumParams) return false;
        if (!formatNumber(index, plainValue, out)) out = param(index).display(plainValue);
        if (!units_[index].empty()) out += " " + units_[index];
        return true;
    }
    std::string units_[kNumParams];   // each parameter's unit, shown in its value text

    bool formatNumber(int index, float plainValue, std::string& out)
    {
        char buf[32];
        switch (index) {
            case kDryWet:
                std::snprintf(buf, sizeof(buf), "%.0f", (double)(plainValue * 100.0f));
                break;
            case kBalance:   // percent, as upstream shows it
                std::snprintf(buf, sizeof(buf), "%.0f", (double)(plainValue * 100.0f));
                if (std::strcmp(buf, "-0") == 0) std::snprintf(buf, sizeof(buf), "0");
                break;
            case kBass: case kTreble: {
                const float v = plainValue * 10.0f;
                std::snprintf(buf, sizeof(buf), v > 0.049f ? "+%.1f" : "%.1f", (double)v);
                if (buf[0] == '-' && std::fabs(v) < 0.05f) std::snprintf(buf, sizeof(buf), "0.0");
                break;
            }
            case kDrive: case kSat: case kWidth: case kFlutterRate: case kFlutterDepth: case kWowRate:
            case kWowDepth: case kWowVar: case kWowDrift: case kDegDepth: case kDegAmt: case kDegVar:
            case kDegEnv: case kChewDepth: case kChewFreq: case kChewVar:
                std::snprintf(buf, sizeof(buf), "%.1f", (double)(plainValue * 10.0f));
                break;
            default:
                return false;
        }
        out = buf;
        return true;
    }

protected:   // protected so the desktop test tools (tools/test) can look inside
    static constexpr const char* kVis[3][2] = {
        {"vis_reel", "Reel"}, {"vis_level_in", "Level In"}, {"vis_level_out", "Level Out"}};

    static mpc::PluginInfo makeInfo()
    {
        mpc::PluginInfo info;
        info.name           = "UNREEL";
        info.vendor         = "anthonytheinventor";   // must match plugin.json "manufacturer"
        info.uniqueId       = MPC_FOURCC(kUid[0], kUid[1], kUid[2], kUid[3]);   // must match plugin.json "uid"
        info.version        = 1000;
        info.isInstrument   = false;
        info.numInputs      = 2;
        info.numOutputs     = 2;
        info.tailSamples    = 4410;
        info.latencySamples = constantLatency(44100.0, false, false);
        return info;
    }

    static constexpr char kUid[5] = "ASpw";

    // The audio thread's parameter reads: a plain value (toPlain, a pow for a skewed knob) is worked
    // out again only when the parameter's stored value moved
    float knob(int index)
    {
        const float n = getNormalised(index);
        if (!(n == knobNorm_[index])) {   // the first read too (knobNorm_ starts as NaN)
            knobNorm_[index] = n;
            knobPlain_[index] = param(index).toPlain(n);
            ++knobEpoch_;                 // idle parking: every stage is checked again
        }
        return knobPlain_[index];
    }
    float knobNorm_[kNumParams], knobPlain_[kNumParams];
    bool on(int index) { return knob(index) >= 0.5f; }

    // The stages' latencies as upstream reports them (LossFilter, HysteresisProcessor and
    // CompressionProcessor::getLatencySamples), summed in upstream's order.
    static float lossLatency(double sr) { return (float)(int)(64.0f * ((float)sr / 44100.0f)) / 2.0f; }
    // The tape stage: its 2x or 4x filters (Min Phase or Linear Phase; JUCE's getLatencyInSamples,
    // printed by RenderHarness --os-coeffs) + upstream's allowance
    static float hystLatency(bool linear, bool quad)
    {
        if (quad) return linear ? 59.5f + 1.4f : (float)4.4326723954664624 + 1.4f;
        return linear ? (float)co::kFirLatency2x + 1.4f : (float)3.137320896310392 + 1.4f;
    }
    static constexpr float kCompLatency = 4.0f;                                // 2x filters + Thiran delay
    float upstreamLatency(bool lossOn, bool hystOn, bool compOn, bool linear, bool quad) const
    {
        return (lossOn && kLossReady ? lossLatency(sampleRate_) : 0.0f) + (hystOn ? hystLatency(linear, quad) : 0.0f)
               + (compOn ? kCompLatency : 0.0f);
    }

    // Upstream reports a latency that changes with the switches, every block. UNREEL reports the
    // latency with every stage on, and pads the processed signal by whole samples when stages are
    // off so the total stays there: switching stages never moves the sound in time. Only the
    // oversampling changes it (at 44.1 kHz: 41 samples with Min Phase, 86 with Linear Phase; at 4x,
    // 42 and 97), and the host is told (see notifierMain).
    static int constantLatency(double sr, bool linear, bool quad)
    {
        return (int)std::lround(lossLatency(sr) + hystLatency(linear, quad) + kCompLatency);
    }

    // Everything upstream does once per host block happens here, once per 64 frames.
    void startControlBlock()
    {
        inGain_.setGain(inDb_(knob(kInGain)));
        outGain_.setGain(outDb_(knob(kOutGain)));
        dryWet_ = knob(kDryWet);

        inputFilters_.startBlock(on(kIfiltOn), knob(kIfiltLow), knob(kIfiltHigh));
        midSide_.startInput(knob(kBalance));
        tone_.startIn(on(kToneOn), knob(kBass), knob(kTreble), knob(kToneFreq));
        comp_.startBlock(on(kCompOn), knob(kCompAmt), knob(kCompAttack), knob(kCompRelease));
        tape_.startBlock(on(kHystOn), (int)std::lround(knob(kMode)), on(kOsMode), on(kOsFactor), knob(kDrive), knob(kSat), knob(kWidth));
        tone_.startOut(on(kToneOn), knob(kBass), knob(kTreble), knob(kToneFreq));
        chew_.startBlock(on(kChewOn), knob(kChewDepth), knob(kChewFreq), knob(kChewVar));
        degrade_.setKnobs(on(kDegPoint1x), knob(kDegDepth), knob(kDegAmt), knob(kDegVar), knob(kDegEnv));
        degrade_.startBlock(on(kDegOn));
        wow_.startBlock(on(kFlutterOn), knob(kWowDepth), knob(kWowRate), knob(kWowVar), knob(kWowDrift),
                        knob(kFlutterDepth), knob(kFlutterRate));
        loss_.startBlock(on(kLossOn), knob(kSpeed), knob(kSpacing), knob(kThick), knob(kGap), knob(kAzimuth));

        // ChowtapeModelAudioProcessor::latencyCompensation, plus the pad. The tape stage's latency
        // follows the oversampler it runs (it switches only while the stage runs, as upstream's);
        // the total follows the switch at once.
        latency_ = constantLatency(sampleRate_, on(kOsMode), on(kOsFactor));
        const float lat = upstreamLatency(on(kLossOn), on(kHystOn), on(kCompOn), tape_.linear, tape_.quad);
        const int newPad = latency_ - (int)std::lround(lat);
        padFrom_ = pad_ < 0 ? newPad : pad_;
        pad_ = newPad;
        padFade_ = padFrom_ != pad_;
        const float dryDelay = (dryWet_ < 0.15f ? (float)std::lround(lat) : lat) + (float)pad_;
        dryRead_ = co::lagrange5Split(dryDelay);
        inputFilters_.startMakeupBlock(on(kIfiltOn), on(kIfiltMakeup), lat + (float)pad_);

        midSide_.startOutput(on(kMidSide), on(kStereoMakeup), knob(kBalance));
        inGain_.blockStart();
        outGain_.blockStart();
        dryWetStart_ = lastDryWet_;
        dryWetInc_ = (dryWet_ - lastDryWet_) / (float)co::kControlBlock;
        dryWetRamp_ = dryWet_ != lastDryWet_;
        lastDryWet_ = dryWet_;
        updateRest();
    }

    void endControlBlock()
    {
        updateMeters();
        comp_.endBlock();
        tape_.endBlock();
        wow_.endBlock();
        loss_.endBlock();
        midSide_.endBlock();
    }

    void processSegment(co::F2* x, int n)
    {
        co::F2 dry[co::kControlBlock];
        for (int i = 0; i < n; ++i) dry[i] = x[i];

        if (!segZero_) {   // the usual case: every stage runs, as it always did
            clearRest();
            wowZeros_ = wow_.active ? 0 : std::min(wowZeros_ + n, kWowZerosMax);   // bypassed, it pushes +0
            inGain_.process(x, n, ctrlPos_);
            for (int i = 0; i < n; ++i) blockSqIn_ += x[i][0] * x[i][0] + x[i][1] * x[i][1];
            inputFilters_.process(x, n, ctrlPos_);
            midSide_.processInput(x, n);
            tone_.in.process(x, n);
            comp_.process(x, n);
            tape_.process(x, n);
            tone_.out.process(x, n);
            chew_.process(x, n);
            degrade_.process(x, n, ctrlPos_);
            wow_.process(x, n, ctrlPos_);
            loss_.process(x, n, ctrlPos_);
        } else if (processParked(x, n)) {
            return;   // the whole chain at rest: x holds +0, which is what it gives
        }

        for (int i = 0; i < n; ++i) {
            // the pad, faded across the block when it changes
            padDelay_.push(x[i]);
            if (padFade_) {
                const float t = (float)(ctrlPos_ + i) / (float)co::kControlBlock;
                x[i] = padDelay_.at(padFrom_) * (1.0f - t) + padDelay_.at(pad_) * t;
            } else {
                x[i] = padDelay_.at(pad_);
            }
            // the dry signal, delayed to match
            dryDelay_.push(dry[i]);
            dry[i] = co::lagrange5(dryDelay_, dryRead_);
        }

        midSide_.processOutput(x, n);
        inputFilters_.processMakeup(x, n, ctrlPos_);
        outGain_.process(x, n, ctrlPos_);

        // DryWetProcessor
        for (int i = 0; i < n; ++i) {
            if (dryWetRamp_) {
                const float g = dryWetStart_ + dryWetInc_ * (float)(ctrlPos_ + i);
                x[i] = x[i] * g + dry[i] * (1.0f - g);
            } else {
                x[i] = x[i] * dryWet_ + dry[i] * (1.0f - dryWet_);
            }
        }

        // chowdsp::BufferMath::sanitizeBuffer: clear the block if anything is NaN, infinite or at
        // least 100 (here per piece of a control block, since earlier pieces are already out)
        bool bad = false;
        for (int i = 0; i < n; ++i)
            for (int c = 0; c < 2; ++c)
                if (!(std::fabs(x[i][c]) < 100.0f)) bad = true;
        if (bad) {
            for (int i = 0; i < n; ++i) x[i] = co::splat(0.0f);
            requestHardReset();      // the next block starts from a full reset
            stateLoadPending_.store(true, std::memory_order_release);
        }
        for (int i = 0; i < n; ++i) blockSqOut_ += x[i][0] * x[i][0] + x[i][1] * x[i][1];
    }

    // A piece whose input is all +0 (see "idle parking"). Returns true when the whole chain was at rest:
    // x then holds +0 and the rest of processSegment is left out too.
    bool processParked(co::F2* x, int n)
    {
        // z says every frame in x is +0 at this point of the chain. A stage at rest is left out while z
        // holds (moving only what moves by itself); a stage that runs may change, so it is checked again
        // at the next control block. The input gain (never below 0) leaves +0 at +0, and +0 adds +0 to
        // the meter.
        bool z = true;
        if (z && rest_[kPkIfilt]) parked(kPkIfilt, n);
        else {
            if (inputFilters_.active) { rest_[kPkIfilt] = false; z = false; }
            inputFilters_.process(x, n, ctrlPos_);
        }
        if (z && rest_[kPkMsIn]) parked(kPkMsIn, n);
        else {
            midSide_.processInput(x, n);   // +0 stays +0 unless mid/side is on
            if (midSide_.curMS) z = false;
        }
        if (z && rest_[kPkToneIn]) parked(kPkToneIn, n);
        else { rest_[kPkToneIn] = false; z = false; tone_.in.process(x, n); }
        if (z && rest_[kPkComp]) { comp_.restSkip(n); parked(kPkComp, n); }
        else {
            if (comp_.active) { rest_[kPkComp] = false; z = false; }
            comp_.process(x, n);
        }
        if (z && rest_[kPkTapeFull]) parked(kPkTapeFull, n);
        else if (z && rest_[kPkTapeDown]) {
            tape_.processRestDown(x, n, ctrlPos_);
            tapeLastZero_ = co::isPlusZero(x[n - 1]);
            z = false;
            parked(kPkTapeDown, n);
        } else if (z && rest_[kPkTapeFront]) {
            tape_.processRestFront(x, n, tapeRestY_);
            z = false;
            parked(kPkTapeFront, n);
        } else {
            if (tape_.active) { rest_[kPkTapeFront] = rest_[kPkTapeDown] = rest_[kPkTapeFull] = false; z = false; }
            tape_.process(x, n);
        }
        if (z && rest_[kPkToneOut]) parked(kPkToneOut, n);
        else { rest_[kPkToneOut] = false; z = false; tone_.out.process(x, n); }
        if (z && rest_[kPkChew]) { chew_.restSkip(n); parked(kPkChew, n); }
        else {
            if (chew_.active) { rest_[kPkChew] = false; z = false; }
            chew_.process(x, n);
        }
        if (z && rest_[kPkDegrade]) { degrade_.restSkip(n); parked(kPkDegrade, n); }
        else {
            if (degrade_.active) { rest_[kPkDegrade] = false; z = false; }
            degrade_.process(x, n, ctrlPos_);
        }
        if (z && rest_[kPkWow]) {
            wow_.restSkip(n, ctrlPos_);
            wowZeros_ = std::min(wowZeros_ + n, kWowZerosMax);
            parked(kPkWow, n);
        } else {
            // bypassed, the stage pushes +0 whatever comes in
            wowZeros_ = !wow_.active || z ? std::min(wowZeros_ + n, kWowZerosMax) : 0;
            if (wow_.active) { rest_[kPkWow] = false; z = false; }
            wow_.process(x, n, ctrlPos_);
        }
        if (z && rest_[kPkLoss]) { loss_.restSkip(n); parked(kPkLoss, n); }
        else {
            if (loss_.isActive) { rest_[kPkLoss] = false; z = false; }
            loss_.process(x, n, ctrlPos_);
        }
        if (z && rest_[kPkOut]) {   // x holds +0, which is what the rest of the chain gives at rest
            padDelay_.w = (padDelay_.w + n) & 127;
            dryDelay_.w = (dryDelay_.w + n) & 127;
            inputFilters_.restMakeupSkip(n);
            parked(kPkOut, n);
            return true;
        }
        rest_[kPkOut] = false;
        return false;
    }

    // GainProcessor: a ramp across one block whenever the gain changes
    struct GainStage {
        float cur = 1.0f, old = 0.0f, start = 1.0f, inc = 0.0f;
        bool ramp = false;
        void prepare() { old = cur; }
        void setGain(float g)
        {
            if (g == cur) return;
            old = cur;
            cur = g;
        }
        void blockStart()
        {
            ramp = cur != old;
            start = old;
            inc = (cur - old) / (float)co::kControlBlock;
            old = cur;
        }
        void process(co::F2* x, int n, int pos) const
        {
            if (ramp)
                for (int i = 0; i < n; ++i) x[i] = x[i] * (start + inc * (float)(pos + i));
            else
                for (int i = 0; i < n; ++i) x[i] = x[i] * cur;
        }
    };

    // ----- idle parking ----------------------------------------------------------------------------
    // With silence in, every stage still computes. A stage "at rest" is one where +0 in gives +0 out
    // (the tape's front: a fixed value out) and leaves every state as it is, apart from what moves by
    // itself (random generators, the wow and flutter phases and drift, ramps the stage starts itself,
    // ring positions, counters). While its input is +0 (z in processSegment) such a stage is left out
    // and only those things are moved, the same way process () moves them, so its state is the same to
    // the bit as if it had run, and so is the output: the moment anything else comes in, it simply runs
    // again from there. Rest is checked at the start of a control block, after the knobs are read, for
    // each stage in the chain's order once every stage before it is at rest and the input has been +0
    // for a block; it holds until the stage runs (a frame that is not +0 reaches it) or a knob moves (any
    // parameter the audio reads; checked here with knobEpoch_). A reset clears it. Which checks prove
    // what is written beside each stage's restFlags () and restState ().
    // The tape's remanence keeps its DC blocker moving by about 1e-9 forever, so with the tape on, the
    // stages after it run on that: the saving there is the tape's front and the stages before it.
    enum ParkStage
    {
        kPkIfilt, kPkMsIn, kPkToneIn, kPkComp, kPkTapeFront, kPkTapeDown, kPkTapeFull, kPkToneOut, kPkChew,
        kPkDegrade, kPkWow, kPkLoss, kPkOut, kPkCount
    };
    static constexpr int kZeroRunMax = 1 << 20, kWowZerosMax = 1 << 20;
    bool parkEnabled_ = true;        // tests turn it off to compare
    bool rest_[kPkCount] = {};
    bool segZero_ = false;           // every input frame of the piece being processed is +0
    bool tapeLastZero_ = false;      // the tape's down side was at rest and its last output was +0
    unsigned knobEpoch_ = 0, restEpoch_ = 0;
    // A stage whose state did not pass is looked at again after a wait that doubles, up to kRestWaitMax
    // control blocks (45 ms), so a stage that settles late costs little meanwhile; any frame that is not
    // +0, and any knob, starts the waits over.
    static constexpr int kRestWaitMax = 31;
    int restWait_[kPkCount] = {}, restBackoff_[kPkCount] = {};
    bool restWaiting_ = false;
    int zeroRun_ = 0;                // input frames that were +0, up to now
    int wowZeros_ = 0;               // +0 frames pushed into the wow delay since anything else
    co::F2 tapeRestY_ = co::splat(0.0f);   // the solver's output at rest
#ifdef UNREEL_PARK_STATS
    long long parkFrames_[kPkCount] = {};
    void parked(int k, int n) { parkFrames_[k] += n; }
#else
    void parked(int, int) {}
#endif

    void clearRest()
    {
        for (bool& r : rest_) r = false;
    }
    void clearRestWaits()
    {
        for (int k = 0; k < kPkCount; ++k) restWait_[k] = restBackoff_[k] = 0;
        restWaiting_ = false;
    }

    // At the start of a control block, after the stages have read the knobs
    void updateRest()
    {
        if (restEpoch_ != knobEpoch_) {
            restEpoch_ = knobEpoch_;
            clearRest();
            clearRestWaits();
        }
        // Look only once the input has been +0 for a block. Without a look the flags still hold: what
        // they test changes only with a knob, and the counters they test only drop when a frame that
        // is not +0 comes in, which then runs the stages and clears them.
        if (!parkEnabled_ || zeroRun_ < co::kControlBlock) {
            if (restWaiting_) clearRestWaits();
            return;
        }
        bool chain = true;   // every stage before is at rest (a stage further on is not looked at before)
        auto stage = [&](int k, bool flags, auto state) {
            if (chain && flags) {
                if (!rest_[k]) {
                    if (restWait_[k] > 0) {
                        --restWait_[k];
                    } else if (state()) {
                        rest_[k] = true;
                        restBackoff_[k] = 0;
                    } else {
                        restBackoff_[k] = std::min(2 * restBackoff_[k] + 1, kRestWaitMax);
                        restWait_[k] = restBackoff_[k];
                        restWaiting_ = true;
                    }
                }
            } else {
                rest_[k] = false;
            }
            chain = rest_[k];
        };
        stage(kPkIfilt, inputFilters_.restFlags(), [&] { return inputFilters_.restState(); });
        stage(kPkMsIn, midSide_.restIn(), [] { return true; });
        stage(kPkToneIn, tone_.in.restFlags(), [&] { return tone_.in.restState(); });
        stage(kPkComp, comp_.restFlags(), [&] { return comp_.restState(); });
        stage(kPkTapeFront, tape_.restFlags(), [&] { return tape_.restFront(tapeRestY_); });
        stage(kPkTapeDown, tape_.restFlags(), [&] { return tape_.restDown(tapeRestY_); });
        stage(kPkTapeFull, tape_.restFlags(), [&] { return (!tape_.active || tapeLastZero_) && tape_.restFull(); });
        stage(kPkToneOut, tone_.out.restFlags(), [&] { return tone_.out.restState(); });
        stage(kPkChew, chew_.restFlags(), [&] { return chew_.restState(); });
        stage(kPkDegrade, degrade_.restFlags(), [&] { return degrade_.restState(); });
        stage(kPkWow, wow_.restFlags(wowZeros_), [&] { return wow_.restState(); });
        stage(kPkLoss, loss_.restFlags(), [&] { return loss_.restState(); });
        // The rest of the chain: the pad and the dry delay hold only +0 (the dry one has seen only +0 for
        // longer than it is long), the makeup adds +0 (input_filters.h), and with no ramp or fade +0
        // goes through the gains as +0; the dry/wet mix of +0 with the dry delay's zero (either sign) is
        // +0. The sanitizer and the meter see +0.
        stage(kPkOut,
              !padFade_ && !dryWetRamp_ && !outGain_.ramp && zeroRun_ >= 128 && midSide_.restOut()
                  && inputFilters_.restMakeupFlags(),
              [&] { return co::allPlusZero(padDelay_.buf, 2 * 128) && inputFilters_.restMakeupState(); });
    }

    static constexpr bool kLossReady = true;

    double sampleRate_ = 44100.0;
    int ctrlPos_ = 0;
    GainStage inGain_, outGain_;
    co::DbMemo inDb_, outDb_;
    co::InputFilters inputFilters_;
    co::MidSide midSide_;
    co::ToneControl tone_;
    co::Compression comp_;
    co::TapeStage tape_;
    co::Chew chew_;
    co::Degrade degrade_;
    co::WowFlutter wow_;
    co::Loss loss_;
    co::DelayBuffer<128> padDelay_;
    co::DelayBuffer<128> dryDelay_;
    co::FracDelay dryRead_;
    int latency_ = 41, pad_ = -1, padFrom_ = 0;
    bool padFade_ = false;
    float dryWet_ = 1.0f, lastDryWet_ = 1.0f, dryWetStart_ = 1.0f, dryWetInc_ = 0.0f;
    bool dryWetRamp_ = false;

    // ----- the skin's reels and meters ---------------------------------------------------------
    // The audio thread keeps a reel position and two level envelopes (cheap, once per control
    // block); a helper thread turns them into the three display parameters every 50 ms and asks
    // the MPC to draw them. The pattern is VHS Vibes': the helper never calls the host while the
    // host has the plugin suspended or is closing it, and it never runs inside process().
    static constexpr int kReelFrames = 30;     // one spoke-to-spoke step (120 degrees) of the reels
    static constexpr int kMeterFrames = 47;    // the VU needle from -20 to +3 VU in half steps
    static constexpr float kZeroVuDbfs[3] = {-18.0f, -14.0f, -12.0f};   // Meter Cal's choices
    static constexpr float kStepsPerSecondAt15 = 1.5f;   // spoke steps per second at 15 ips
    static constexpr float kMeterTau = 0.1f;             // seconds, on the mean square
    static constexpr int kWarmUpLooks = 20;              // looks (1 s) after a resume before the helper calls the host

    void startNotifier()
    {
        try { notifier_ = std::thread(&Unreel::notifierMain, this); }
        catch (...) { mpc::log("UNREEL: could not start the meter thread; the reels and meters stand still"); }
    }

    void stopNotifier()
    {
        goQuiet();
        {
            std::lock_guard<std::mutex> lock(quitMutex_);
            quit_.store(true);
        }
        quitCv_.notify_all();
        if (notifier_.joinable()) notifier_.join();
    }

public:
    // The host suspended or resumed the plugin (from the entry point's dispatcher). Any thread.
    void goQuiet() { suspended_.store(true); started_.store(false); }
    void resume() { suspended_.store(false); }
    // The host wrote a parameter (from the entry point's setParameter): the helper then asks for a
    // redraw instead of sending parameter changes for a few looks, so it does not compete with a
    // knob being turned.
    void hostWrote() { knobMoved_.store(true, std::memory_order_relaxed); }
    // The host chose a program (the sync menus let go: a program brings its own rates), or loaded a
    // saved state (they keep what was saved; the state supersedes a program chosen just before it)
    void programChosen() { programChosen_.store(true); }
    void stateLoaded() { programChosen_.store(false); syncBaseline_.store(true); }
    void holdSync(bool on) { syncHeld_.store(on); }

protected:
    // Audio thread, once per control block
    void updateMeters()
    {
        const float dt = (float)co::kControlBlock / (float)sampleRate_;
        reelPos_ += kStepsPerSecondAt15 * (get(kSpeed) / 15.0f) * dt;
        reelPos_ -= std::floor(reelPos_);
        const float a = 1.0f - std::exp(-dt / kMeterTau);
        const float inv = 1.0f / (2.0f * (float)co::kControlBlock);
        msIn_ += a * (blockSqIn_ * inv - msIn_);
        msOut_ += a * (blockSqOut_ * inv - msOut_);
        blockSqIn_ = blockSqOut_ = 0.0f;
        visReel_.store(reelPos_, std::memory_order_relaxed);
        visIn_.store(msIn_, std::memory_order_relaxed);
        visOut_.store(msOut_, std::memory_order_relaxed);
    }

    static int meterFrame(float meanSquare, float zeroVuDbfs)
    {
        // RMS of a sine reads 3 dB under its peak; the meter shows the sine's level, as a VU does
        const float db = 10.0f * std::log10(std::max(meanSquare, 1.0e-12f)) + 3.0103f;
        const float vu = db - zeroVuDbfs;
        return std::min(std::max((int)std::lround((vu + 20.0f) * 2.0f), 0), kMeterFrames - 1);
    }

    // ----- the rate sync menus ---------------------------------------------------------------
    // Upstream's menus set the Rate knob once: to the tape's motor ("Tape": the capstan's turn at
    // the Speed knob's ips; wow at the square root of that frequency, as upstream) or to a note
    // length at the host's tempo. Upstream's note lengths are a quarter of their names (its "quarter
    // note" lasts a sixteenth, its "one bar" one beat); UNREEL uses the named lengths, with the
    // bar from the time signature, and adds triplets (T: two thirds of the length; a bar triplet is
    // two thirds of the bars). Here the menu also keeps the knob there: the helper thread sets
    // Rate again when the tempo or Speed changes, and the menu goes back to Free once Rate is
    // turned, automated or set by a program.
    struct SyncLink {
        int sync, rate;
        bool flutter;
        int lastSel = 0;            // the menu choice last acted on
        float lastWritten = -1.0f;  // the Rate value the helper last wrote (normalized)
    };

    float syncTarget(bool flutter, int choice) const
    {
        float freq;
        if (choice == 1) {   // Tape: the motor's frequency, speed / (6 pi)
            const float motor = get(kSpeed) / (6.0f * 3.14159265358979f);
            freq = flutter ? motor : std::sqrt(motor);
        } else {
            const float quarter = 60.0f / std::max(bpm_.load(std::memory_order_relaxed), 1.0f);
            // the note lengths from short to long, each triplet (two thirds) just before its straight value
            const int k = choice - 2;
            const float steps = (float)(1 << (k / 2));          // 1, 2, 4, 8
            const float triplet = (k % 2 == 0) ? 2.0f / 3.0f : 1.0f;
            const float period = (flutter ? quarter * 0.5f * steps   // 1/8, 1/4, 1/2, 1/1 note
                                          : quarter * barQuarters_.load(std::memory_order_relaxed) * steps)   // 1 to 8 bars
                                 * triplet;
            freq = 1.0f / period;
        }
        // WowFlutterMenu's flutterFreqToParam and wowFreqToParam (the inverses of the rate knobs' curves)
        const float v = flutter ? 0.144765f * std::log(10.0f * freq) : 0.664859f * std::log(freq + 1.0f);
        return std::min(std::max(v, 0.0f), 1.0f);
    }

    void notifierMain()
    {
        // The helper thread runs at the normal (non-real-time) priority, whatever thread created it
        // (CHIMERA MPC 1.0.1's Gen 2 safeguards: normal priority, a quiet first second, latency set
        // in prepare)
#if defined(__linux__)
        {
            sched_param sp{};
            sp.sched_priority = 0;
            pthread_setschedparam(pthread_self(), SCHED_OTHER, &sp);
        }
#endif
        auto speaking = [this] { return started_.load() && !suspended_.load(); };
        int warm = 0;                                     // looks since the host last resumed the plugin
        int knobLooks = 0;
        bool unshown = false;
        SyncLink links[2] = {{kFlutterSync, kFlutterRate, true}, {kWowSync, kWowRate, false}};
        auto tell = [&](int index) { if (speaking()) notifyHostParameterChanged(index); };
        for (;;) {
            {
                std::unique_lock<std::mutex> lock(quitMutex_);
                if (quitCv_.wait_for(lock, std::chrono::milliseconds(50), [this] { return quit_.load(); })) break;
            }
            if (!speaking()) { warm = 0; continue; }
            if (warm < kWarmUpLooks) { ++warm; continue; }   // a quiet first second: no host calls yet
            if (redrawDue_.exchange(false, std::memory_order_relaxed)) unshown = true;   // a load: redraw it all
            if (knobMoved_.exchange(false, std::memory_order_relaxed)) knobLooks = 4;
            else if (knobLooks > 0) --knobLooks;
            const int reel = std::min((int)(visReel_.load(std::memory_order_relaxed) * (float)kReelFrames), kReelFrames - 1);
            const int cal = std::min(std::max((int)std::lround(getNormalised(kMeterCal) * 2.0f), 0), 2);
            const float zero = kZeroVuDbfs[cal];
            const int frames[3] = {reel, meterFrame(visIn_.load(std::memory_order_relaxed), zero),
                                   meterFrame(visOut_.load(std::memory_order_relaxed), zero)};
            const int counts[3] = {kReelFrames, kMeterFrames, kMeterFrames};
            for (int k = 0; k < 3; ++k) {
                const float norm = (float)frames[k] / (float)(counts[k] - 1);
                // compared with the value held, so a program or a state that wrote these is redrawn
                if (getNormalised(kVisReel + k) == norm) continue;
                setNormalised(kVisReel + k, norm);
                if (unshown || knobLooks > 0 || !speaking()) unshown = true;
                else notifyHostParameterChanged(kVisReel + k);
            }
            if (unshown && speaking()) {
                unshown = false;
                requestDisplayUpdate();
            }
            // The sync menus
            if (syncHeld_.load()) continue;   // a state is being loaded: look again in 50 ms
            if (programChosen_.exchange(false)) {
                for (SyncLink& l : links) {
                    if (getInt(l.sync) != 0) { setNormalised(l.sync, 0.0f); tell(l.sync); }
                    l.lastSel = 0;
                }
            }
            if (syncBaseline_.exchange(false)) {   // a load or a resume: what is there now is the starting point
                for (SyncLink& l : links) { l.lastSel = getInt(l.sync); l.lastWritten = getNormalised(l.rate); }
            }
            if (knobLooks == 0) {
                for (SyncLink& l : links) {
                    const int sel = getInt(l.sync);
                    if (sel == 0) { l.lastSel = 0; continue; }
                    const float rate = getNormalised(l.rate);
                    if (sel == l.lastSel && rate != l.lastWritten) {   // Rate moved by someone else: let go
                        setNormalised(l.sync, 0.0f);
                        tell(l.sync);
                        l.lastSel = 0;
                        continue;
                    }
                    const float target = syncTarget(l.flutter, sel);
                    if (sel != l.lastSel || target != rate) {
                        setNormalised(l.rate, target);
                        l.lastWritten = getNormalised(l.rate);
                        l.lastSel = sel;
                        tell(l.rate);
                    }
                }
            }
        }
    }

    float reelPos_ = 0.0f, msIn_ = 0.0f, msOut_ = 0.0f, blockSqIn_ = 0.0f, blockSqOut_ = 0.0f;
    std::atomic<float> visReel_{0.0f}, visIn_{0.0f}, visOut_{0.0f};
    std::atomic<bool> started_{false}, suspended_{false}, quit_{false}, knobMoved_{false};
    std::atomic<bool> tellHost_{false};
    std::atomic<bool> hardNext_{true};     // the next reset() is a full one (a resume, or the first)
    std::atomic<bool> syncHeld_{false};    // a state is being loaded: the sync logic waits    // reset() ran (a load, or a resume): redraw after the next block
    std::atomic<bool> redrawDue_{false};   // the helper asks the MPC to draw the screen again
    std::atomic<float> bpm_{120.0f};        // the host's tempo (upstream's default until the host gives one)
    std::atomic<float> barQuarters_{4.0f};  // quarter notes in a bar, from the time signature
    std::atomic<bool> programChosen_{false}, syncBaseline_{false};
    std::mutex quitMutex_;
    std::condition_variable quitCv_;
    std::thread notifier_;
};

// The framework's dispatcher and setParameter, with two additions for the meter thread: it falls
// quiet when the host suspends the plugin, and it hears when the host writes a parameter.
static VstIntPtr unreelDispatcher(AEffect* e, VstInt32 opcode, VstInt32 index, VstIntPtr value, void* ptr, float opt)
{
    Unreel* p = static_cast<Unreel*>(static_cast<mpc::Plugin*>(e->object));
    if (p != nullptr && opcode == effMainsChanged) {
        if (value != 0) p->resume();
        else p->goQuiet();
    }
    if (p != nullptr && opcode == effSetProgram) p->programChosen();
    if (p != nullptr && opcode == effMainsChanged && value != 0) p->requestHardReset();
    if (p != nullptr && opcode == effSetChunk) {
        p->stateLoaded();
        p->holdSync(true);       // the helper reads nothing half-loaded
        const VstIntPtr r = mpc::detail::dispatcher(e, opcode, index, value, ptr, opt);
        p->holdSync(false);      // (stateLoaded's baseline is taken at the helper's next look)
        return r;
    }
    return mpc::detail::dispatcher(e, opcode, index, value, ptr, opt);
}

static void unreelSetParameter(AEffect* e, VstInt32 index, float value)
{
    Unreel* p = static_cast<Unreel*>(static_cast<mpc::Plugin*>(e->object));
    if (p != nullptr) p->hostWrote();
    mpc::detail::setParameter(e, index, value);
}

// The framework's MPC_PLUGIN_ENTRY with the dispatcher and setParameter above. Keep it last.
extern "C" MPC_EXPORT AEffect* VSTPluginMain(audioMasterCallback host)
{
    if (host != nullptr && host(nullptr, audioMasterVersion, 0, 0, nullptr, 0.0f) == 0) return nullptr;   // VST1-only host
    AEffect* e = mpc::detail::createEffect(new Unreel(), host);
    if (e != nullptr) {
        e->dispatcher = &unreelDispatcher;
        e->setParameter = &unreelSetParameter;
    }
    return e;
}

