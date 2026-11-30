// render_port: renders a raw stereo float32 file through Coercivity's own code (no MPC, no VST host),
// for comparing with the upstream reference renders in tools/reference. Desktop test tool only.
//
// Part of Coercivity. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
//
// Build (Linux or WSL, from the plugin folder):
//   g++ -std=c++17 -O2 -I ../../framework -I src tools/test/render_port.cpp -o render_port
// Use:
//   render_port --in=IN.f32 --out=OUT.f32 [--block=64] [--set=id=v,id=v] [--resets] [--upstream-startup]
//   IN / OUT: interleaved stereo float32 at 44.1 kHz, no header. --set takes plain values (upstream's
//   units; the choice index for Mode), applied to the declared defaults. --block is the frames per
//   process() call. --resets prints how many times the tape solver reset itself.
//   --upstream-startup imitates the 50 ms gain ramps upstream's mid/side stage applies at the start
//   (see below), for stages the port tests before the chain has that stage itself.

#include "../../src/Coercivity.cpp"

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

namespace {

bool opt(const char* arg, const char* name, std::string& value)
{
    const size_t n = std::strlen(name);
    if (std::strncmp(arg, name, n) != 0 || arg[n] != '=') return false;
    value = arg + n + 1;
    return true;
}

} // namespace

struct PortRenderer : Coercivity {
    int tapeResets() const { return tape_.hyst.resets; }
};

int main(int argc, char** argv)
{
    std::string in, out, sets;
    int block = 64;
    bool showResets = false, upstreamStartup = false;
    for (int i = 1; i < argc; ++i) {
        std::string v;
        if (opt(argv[i], "--in", v)) in = v;
        else if (opt(argv[i], "--out", v)) out = v;
        else if (opt(argv[i], "--set", v)) sets = v;
        else if (opt(argv[i], "--block", v)) block = std::atoi(v.c_str());
        else if (std::strcmp(argv[i], "--resets") == 0) showResets = true;
        else if (std::strcmp(argv[i], "--upstream-startup") == 0) upstreamStartup = true;
        else { std::fprintf(stderr, "unknown option %s\n", argv[i]); return 1; }
    }
    if (in.empty() || out.empty() || block < 1) {
        std::fprintf(stderr, "usage: render_port --in=IN.f32 --out=OUT.f32 [--block=N] [--set=id=v,...]\n");
        return 1;
    }

    PortRenderer p;
    size_t start = 0;
    while (start < sets.size()) {
        size_t end = sets.find(',', start);
        if (end == std::string::npos) end = sets.size();
        const std::string kv = sets.substr(start, end - start);
        const size_t eq = kv.find('=');
        if (eq == std::string::npos) { std::fprintf(stderr, "bad --set item %s\n", kv.c_str()); return 1; }
        const std::string id = kv.substr(0, eq);
        int index = -1;
        for (int i = 0; i < p.numParams(); ++i)
            if (p.param(i).id == id) index = i;
        if (index < 0) { std::fprintf(stderr, "unknown parameter %s\n", id.c_str()); return 1; }
        p.set(index, (float)std::atof(kv.substr(eq + 1).c_str()));
        start = end + 1;
    }

    FILE* f = std::fopen(in.c_str(), "rb");
    if (!f) { std::fprintf(stderr, "cannot read %s\n", in.c_str()); return 1; }
    std::vector<float> x;
    float buf[4096];
    size_t got;
    while ((got = std::fread(buf, sizeof(float), 4096, f)) > 0) x.insert(x.end(), buf, buf + got);
    std::fclose(f);
    const size_t frames = x.size() / 2;

    p.internalSetSampleRate(44100.0);
    p.internalSetBlockSize(block);
    p.internalResume();

    // --upstream-startup: until the chain has these stages itself, imitate what upstream's mid/side
    // stage does at the start (its balance gains, juce::dsp::Gain, ramp from 0 to 1 over 50 ms at
    // the input and again at the output, both float SmoothedValues of 2205 steps), so that a stage
    // between them can be compared with the reference from the start.
    std::vector<float> ramp;
    if (upstreamStartup) {
        const float step = (1.0f - 0.0f) / 2205.0f;   // SmoothedValue<float>::getNextValue, as JUCE does it
        float cur = 0.0f;
        for (int i = 0; i < 2205; ++i) { cur = (i == 2204) ? 1.0f : cur + step; ramp.push_back(cur); }
    }

    std::vector<float> l(frames), r(frames);
    for (size_t i = 0; i < frames; ++i) { l[i] = x[2 * i]; r[i] = x[2 * i + 1]; }
    for (size_t i = 0; i < ramp.size() && i < frames; ++i) { l[i] *= ramp[i]; r[i] *= ramp[i]; }
    for (size_t pos = 0; pos < frames; pos += (size_t)block) {
        const int n = (int)std::min<size_t>((size_t)block, frames - pos);
        float* io[2] = {l.data() + pos, r.data() + pos};
        p.internalProcess(io, io, n);
    }
    for (size_t i = 0; i < ramp.size() && i < frames; ++i) { l[i] *= ramp[i]; r[i] *= ramp[i]; }
    for (size_t i = 0; i < frames; ++i) { x[2 * i] = l[i]; x[2 * i + 1] = r[i]; }

    f = std::fopen(out.c_str(), "wb");
    if (!f) { std::fprintf(stderr, "cannot write %s\n", out.c_str()); return 1; }
    std::fwrite(x.data(), sizeof(float), x.size(), f);
    std::fclose(f);
    if (showResets) std::printf("tape solver resets: %d\n", p.tapeResets());
    return 0;
}
