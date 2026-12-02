// RenderHarness: renders audio through upstream's ChowtapeModelAudioProcessor (AnalogTapeModel 2.11.4,
// commit 604372e) to make the reference files UNREEL is tested against. GPL-3.0, like upstream.
//
// It is built inside the upstream source tree (see build_reference.sh), never shipped.
//
// Commands
//   RenderHarness --list OUT.json
//       Every parameter (index, id, name, plain range, default, value after construction, choices),
//       every program, and the latency reported after prepare at 44.1 kHz.
//   RenderHarness --render --in IN.f32 --out OUT.f32 [--program N | --defaults] [--set id=v,id=v]
//                 [--block N] [--latency-log FILE]
//       IN.f32 / OUT.f32: interleaved stereo float32 at 44.1 kHz, no header.
//       --program N   upstream program number (0 = the first; see --list). Without it the processor
//                     keeps what its constructor loaded (upstream's Default preset).
//       --defaults    every parameter set to its declared default instead.
//       --set         plain values (dB, Hz, 0..1 for percent parameters, 0/1 for switches, the choice
//                     index for choices), applied after --program / --defaults.
//       --block N     frames per processBlock call (default 64), fixed for the whole render.
//       --latency-log one line per block: block index, reported latency in samples.
//       --prepare-twice  call prepareToPlay twice before rendering (see the note at the call).
//   RenderHarness --os-coeffs
//       The allpass coefficients of the 2x up and down filters of the hysteresis stage (double) and
//       of the compressor (float, integer latency), and their latencies.
//
// Random sources: run with CHOWTAPE_TEST_SEED=<n> so that every juce::Random gets a fixed seed
// (patched into the test build of JUCE by juce_random_seed.patch). CHOWTAPE_TEST_SEED_TRACE=1
// prints which object each seed went to.

#include "../PluginProcessor.h"

#include <cstdio>
#include <fstream>
#include <iostream>
#include <tuple>
#include <vector>

namespace
{
constexpr double kSampleRate = 44100.0;

std::vector<juce::RangedAudioParameter*> rangedParams (juce::AudioProcessor& p)
{
    std::vector<juce::RangedAudioParameter*> out;
    for (auto* param : p.getParameters())
        if (auto* r = dynamic_cast<juce::RangedAudioParameter*> (param))
            out.push_back (r);
    return out;
}

juce::String jsonEscape (const juce::String& s)
{
    return s.replace ("\\", "\\\\").replace ("\"", "\\\"");
}

int listCommand (ChowtapeModelAudioProcessor& proc, const juce::File& outFile)
{
    juce::String json = "{\n  \"parameters\": [\n";
    auto params = rangedParams (proc);
    for (size_t i = 0; i < params.size(); ++i)
    {
        auto* r = params[i];
        const auto& range = r->getNormalisableRange();
        json << "    {\"index\": " << (int) i << ", \"id\": \"" << jsonEscape (r->getParameterID())
             << "\", \"name\": \"" << jsonEscape (r->getName (128)) << "\""
             << ", \"min\": " << juce::String (range.start, 9) << ", \"max\": " << juce::String (range.end, 9)
             << ", \"interval\": " << juce::String (range.interval, 9) << ", \"skew\": " << juce::String (range.skew, 9)
             << ", \"symmetricSkew\": " << (range.symmetricSkew ? "true" : "false")
             << ", \"default\": " << juce::String (r->convertFrom0to1 (r->getDefaultValue()), 9)
             << ", \"value\": " << juce::String (r->convertFrom0to1 (r->getValue()), 9)
             << ", \"steps\": " << r->getNumSteps();
        if (auto* c = dynamic_cast<juce::AudioParameterChoice*> (r))
        {
            json << ", \"choices\": [";
            for (int k = 0; k < c->choices.size(); ++k)
                json << (k ? ", " : "") << "\"" << jsonEscape (c->choices[k]) << "\"";
            json << "]";
        }
        json << "}" << (i + 1 < params.size() ? "," : "") << "\n";
    }
    json << "  ],\n  \"programs\": [\n";
    for (int i = 0; i < proc.getNumPrograms(); ++i)
        json << "    {\"index\": " << i << ", \"name\": \"" << jsonEscape (proc.getProgramName (i)) << "\"}"
             << (i + 1 < proc.getNumPrograms() ? "," : "") << "\n";
    json << "  ],\n";
    proc.prepareToPlay (kSampleRate, 64);
    json << "  \"latencyAfterPrepare\": " << proc.getLatencySamples() << "\n}\n";
    proc.releaseResources();
    if (! outFile.replaceWithText (json))
        return 1;
    std::cout << "wrote " << outFile.getFullPathName() << " (" << (int) params.size() << " parameters, "
              << proc.getNumPrograms() << " programs)" << std::endl;
    return 0;
}

bool setPlain (ChowtapeModelAudioProcessor& proc, const juce::String& id, float plain)
{
    for (auto* r : rangedParams (proc))
        if (r->getParameterID() == id)
        {
            r->setValueNotifyingHost (r->convertTo0to1 (plain));
            return true;
        }
    std::cerr << "unknown parameter id: " << id << std::endl;
    return false;
}

int renderCommand (ChowtapeModelAudioProcessor& proc, const juce::ArgumentList& args)
{
    const auto inPath = args.getValueForOption ("--in");
    const auto outPath = args.getValueForOption ("--out");
    if (inPath.isEmpty() || outPath.isEmpty())
    {
        std::cerr << "--render needs --in and --out" << std::endl;
        return 1;
    }
    const int block = args.containsOption ("--block") ? args.getValueForOption ("--block").getIntValue() : 64;
    if (block < 1 || block > 8192)
        return 1;

    if (args.containsOption ("--program"))
    {
        const int prog = args.getValueForOption ("--program").getIntValue();
        if (prog < 0 || prog >= proc.getNumPrograms())
        {
            std::cerr << "program out of range" << std::endl;
            return 1;
        }
        proc.setCurrentProgram (prog);
    }
    if (args.containsOption ("--defaults"))
        for (auto* r : rangedParams (proc))
            r->setValueNotifyingHost (r->getDefaultValue());

    if (args.containsOption ("--set"))
    {
        for (auto& kv : juce::StringArray::fromTokens (args.getValueForOption ("--set"), ",", ""))
        {
            const auto id = kv.upToFirstOccurrenceOf ("=", false, false).trim();
            const auto v = kv.fromFirstOccurrenceOf ("=", false, false).trim().getFloatValue();
            if (! setPlain (proc, id, v))
                return 1;
        }
    }

    // --print-values: every parameter's plain value as the processor holds it after the settings
    if (args.containsOption ("--print-values"))
        for (auto* r : rangedParams (proc))
            std::printf ("%s=%.9g\n", r->paramID.toRawUTF8(), (double) r->convertFrom0to1 (r->getValue()));

    // Read input.
    std::ifstream in (inPath.toStdString(), std::ios::binary | std::ios::ate);
    if (! in)
    {
        std::cerr << "cannot read " << inPath << std::endl;
        return 1;
    }
    const auto bytes = (size_t) in.tellg();
    in.seekg (0);
    std::vector<float> inter (bytes / sizeof (float));
    in.read (reinterpret_cast<char*> (inter.data()), (std::streamsize) (inter.size() * sizeof (float)));
    const int numFrames = (int) (inter.size() / 2);

    proc.setPlayConfigDetails (2, 2, kSampleRate, block);
    proc.prepareToPlay (kSampleRate, block);
    // --prepare-twice: a second prepare, as some hosts do. Upstream's Degrade level detector gets
    // negative time constants on an instance's first prepare (cookParams runs before the
    // detector's prepare sets its sample-rate factor); a second prepare hides that.
    if (args.containsOption ("--prepare-twice"))
        proc.prepareToPlay (kSampleRate, block);

    std::unique_ptr<std::ofstream> latLog;
    if (args.containsOption ("--latency-log"))
        latLog = std::make_unique<std::ofstream> (args.getValueForOption ("--latency-log").toStdString());

    juce::AudioBuffer<float> buf (2, block);
    juce::MidiBuffer midi;
    std::vector<float> outInter (inter.size(), 0.0f);
    int blockIndex = 0;
    for (int start = 0; start < numFrames; start += block, ++blockIndex)
    {
        const int n = juce::jmin (block, numFrames - start);
        buf.setSize (2, n, false, false, true);
        for (int ch = 0; ch < 2; ++ch)
        {
            auto* w = buf.getWritePointer (ch);
            for (int i = 0; i < n; ++i)
                w[i] = inter[(size_t) (start + i) * 2 + (size_t) ch];
        }
        proc.processBlock (buf, midi);
        for (int ch = 0; ch < 2; ++ch)
        {
            const auto* r = buf.getReadPointer (ch);
            for (int i = 0; i < n; ++i)
                outInter[(size_t) (start + i) * 2 + (size_t) ch] = r[i];
        }
        if (latLog)
            *latLog << blockIndex << " " << proc.getLatencySamples() << "\n";
    }
    proc.releaseResources();

    std::ofstream out (outPath.toStdString(), std::ios::binary);
    out.write (reinterpret_cast<const char*> (outInter.data()), (std::streamsize) (outInter.size() * sizeof (float)));
    std::cout << "rendered " << numFrames << " frames in blocks of " << block << ", final latency "
              << proc.getLatencySamples() << " -> " << outPath << std::endl;
    return out.good() ? 0 : 1;
}

// The half-band filters of the 2x oversampler the hysteresis uses (chowdsp::VariableOversampling,
// 2x, MinPhase = juce::dsp::Oversampling with filterHalfBandPolyphaseIIR, maximum quality, no
// integer latency): JUCE designs one with transition width 0.10 * 0.5 and -90 dB for the way up and
// 0.12 * 0.5 and -75 dB for the way down. Printed in the order Oversampling2TimesPolyphaseIIR uses
// them: every direct-path allpass coefficient, then the delayed path's from its second section on.
template <typename T>
void printPolyphase (const char* name, T transitionWidth, T stopbandDb)
{
    auto s = juce::dsp::FilterDesign<T>::designIIRLowpassHalfBandPolyphaseAllpassMethod (transitionWidth, stopbandDb);
    std::vector<double> c;
    for (int i = 0; i < s.directPath.size(); ++i)
        c.push_back (s.directPath.getObjectPointer (i)->coefficients[0]);
    for (int i = 1; i < s.delayedPath.size(); ++i)
        c.push_back (s.delayedPath.getObjectPointer (i)->coefficients[0]);
    std::printf ("%s: %d stages, %d direct\n", name, (int) c.size(), (int) s.directPath.size());
    for (auto v : c)
        std::printf ("  %.17g\n", v);
}

int osCoeffsCommand()
{
    std::printf ("hysteresis (double, no integer latency)\n");
    printPolyphase<double> ("up", 0.10 * 0.5, -90.0);
    printPolyphase<double> ("down", 0.12 * 0.5, -75.0);
    juce::dsp::Oversampling<double> os (2, 1, juce::dsp::Oversampling<double>::filterHalfBandPolyphaseIIR, true, false);
    std::printf ("latency (base-rate samples): %.17g\n", os.getLatencyInSamples());

    // Linear phase (chowdsp OSMode::LinPhase = filterHalfBandFIREquiripple), double, maximum quality
    std::printf ("hysteresis linear phase (double)\n");
    for (auto [name, tw, db] : { std::tuple<const char*, double, double> { "up", 0.10 * 0.5, -90.0 },
                                 std::tuple<const char*, double, double> { "down", 0.12 * 0.5, -75.0 } })
    {
        auto c = juce::dsp::FilterDesign<double>::designFIRLowpassHalfBandEquirippleMethod (tw, db);
        const auto n = c->getFilterOrder() + 1;
        std::printf ("%s: %d taps\n", name, (int) n);
        for (size_t k = 0; k < n; ++k)
            std::printf ("  %.17g\n", c->getRawCoefficients()[k]);
    }
    juce::dsp::Oversampling<double> osl (2, 1, juce::dsp::Oversampling<double>::filterHalfBandFIREquiripple, true, false);
    std::printf ("latency (base-rate samples): %.17g\n", osl.getLatencyInSamples());

    // 4x (os_factor 2): JUCE chains two 2x stages. The first (base rate <-> 2x) is the 2x design
    // above; the second (2x <-> 4x) uses transition width 0.10 / 0.12 and -80 / -65 dB.
    std::printf ("hysteresis 4x, second stage (double)\n");
    printPolyphase<double> ("up2", 0.10, -80.0);
    printPolyphase<double> ("down2", 0.12, -65.0);
    juce::dsp::Oversampling<double> os4 (2, 2, juce::dsp::Oversampling<double>::filterHalfBandPolyphaseIIR, true, false);
    std::printf ("latency 4x (base-rate samples): %.17g\n", os4.getLatencyInSamples());
    std::printf ("hysteresis 4x linear phase, second stage (double)\n");
    for (auto [name, tw, db] : { std::tuple<const char*, double, double> { "up2", 0.10, -80.0 },
                                 std::tuple<const char*, double, double> { "down2", 0.12, -65.0 } })
    {
        auto c = juce::dsp::FilterDesign<double>::designFIRLowpassHalfBandEquirippleMethod (tw, db);
        const auto n = c->getFilterOrder() + 1;
        std::printf ("%s: %d taps\n", name, (int) n);
        for (size_t k = 0; k < n; ++k)
            std::printf ("  %.17g\n", c->getRawCoefficients()[k]);
    }
    juce::dsp::Oversampling<double> osl4 (2, 2, juce::dsp::Oversampling<double>::filterHalfBandFIREquiripple, true, false);
    std::printf ("latency 4x linear (base-rate samples): %.17g\n", osl4.getLatencyInSamples());

    // The compressor's oversampler: float, with integer latency (a Thiran fractional delay after the
    // way down). The design runs in float, so its coefficients can differ from the double ones.
    std::printf ("compression (float, integer latency)\n");
    printPolyphase<float> ("up", 0.10f * 0.5f, -90.0f);
    printPolyphase<float> ("down", 0.12f * 0.5f, -75.0f);
    juce::dsp::Oversampling<float> osu (2, 1, juce::dsp::Oversampling<float>::filterHalfBandPolyphaseIIR, true, false);
    std::printf ("latency without the fractional delay: %.9g\n", (double) osu.getLatencyInSamples());
    juce::dsp::Oversampling<float> osf (2, 1, juce::dsp::Oversampling<float>::filterHalfBandPolyphaseIIR, true, true);
    osf.initProcessing (64);
    std::printf ("latency with it: %.9g\n", (double) osf.getLatencyInSamples());
    return 0;
}
} // namespace

int main (int argc, char* argv[])
{
    juce::ScopedJuceInitialiser_GUI scopedJuce;
    juce::ArgumentList args (argc, argv);

    auto proc = std::make_unique<ChowtapeModelAudioProcessor>();

    if (args.containsOption ("--list"))
        return listCommand (*proc, juce::File (args.getValueForOption ("--list")));
    if (args.containsOption ("--render"))
        return renderCommand (*proc, args);
    if (args.containsOption ("--os-coeffs"))
        return osCoeffsCommand();
    if (args.containsOption ("--bump"))
    {
        // the loss stage's head bump for --bump=speedIps,gapMicrons (LossFilter::calcHeadBumpFilter)
        auto v = juce::StringArray::fromTokens (args.getValueForOption ("--bump"), ",", "");
        const float speedIps = v[0].getFloatValue(), gapMeters = v[1].getFloatValue() * (float) 1.0e-6;
        auto bumpFreq = speedIps * 0.0254f / (gapMeters * 500.0f);
        auto gain = juce::jmax (1.5f * (1000.0f - std::abs (bumpFreq - 100.0f)) / 1000.0f, 1.0f);
        auto c = juce::dsp::IIR::Coefficients<float>::makePeakFilter (kSampleRate, bumpFreq, 2.0f, gain);
        std::printf ("freq %.9g gain %.9g:", (double) bumpFreq, (double) gain);
        for (auto x : c->coefficients)
            std::printf (" %.9g", (double) x);
        std::printf ("\n");
        return 0;
    }

    std::cerr << "usage: RenderHarness --list OUT.json | --render --in IN.f32 --out OUT.f32 [options]" << std::endl;
    return 1;
}
