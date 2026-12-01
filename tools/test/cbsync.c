// cbsync: the sync menu test. A host that gives a tempo and time signature (audioMasterGetTime),
// logs the parameters the plugin reports, and checks each step (OK or WRONG): a note sync, the
// tempo changing, bars in 3/4, triplets, letting go when Rate is turned and when a program is chosen, Tape,
// and a sync kept through a saved state. Desktop test tool only (Linux; ARM builds under qemu).
//
// Part of Coercivity. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
//
// Build: aarch64-linux-gnu-gcc -O1 -I ../../framework -o cbsync tools/test/cbsync.c -ldl -lm
// Use:   qemu-aarch64 -L /usr/aarch64-linux-gnu ./cbsync "build/<folder>/VST/coercivity-arm64.so"
#include <dlfcn.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include "mpc_vst2_abi.h"

static struct AEffect* g_e;
static double g_t0;
static struct VstTimeInfo g_ti;

static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }

static VstIntPtr host(struct AEffect* e, VstInt32 op, VstInt32 i, VstIntPtr v, void* p, float o)
{
    (void)e; (void)v; (void)p;
    if (op == 1) return 2400;
    if (op == 7) return (VstIntPtr)&g_ti;   // audioMasterGetTime
    if (op == 0 && i >= 0 && i != 46 && i != 47 && i != 48)
        printf("  t=%6.3f  automate %d = %.4f\n", g_t0 > 0 ? now() - g_t0 : -1.0, i, o);
    return 0;
}

static void audio_for(double seconds)
{
    static float l[512], r[512];
    float* io[2] = {l, r};
    for (int b = 0; b < (int)(seconds * 44100.0 / 512.0); ++b) { g_e->processReplacing(g_e, io, io, 512); usleep(11600); }
}

static void expect(const char* what, int index, double want)
{
    const float got = g_e->getParameter(g_e, index);
    printf("%-44s param %d = %.4f (want %.4f) %s\n", what, index, got, want, fabs(got - want) < 2e-4 ? "OK" : "<-- WRONG");
}

int main(int argc, char** argv)
{
    if (argc < 2) return 2;
    void* h = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);
    if (!h) { fprintf(stderr, "dlopen: %s\n", dlerror()); return 2; }
    struct AEffect* (*main_)(audioMasterCallback) = (struct AEffect* (*)(audioMasterCallback))dlsym(h, "VSTPluginMain");
    g_ti.tempo = 100.0; g_ti.timeSigNumerator = 4; g_ti.timeSigDenominator = 4; g_ti.sampleRate = 44100.0;
    g_ti.flags = kVstTempoValid | kVstTimeSigValid;
    g_e = main_(host);
    g_e->dispatcher(g_e, effOpen, 0, 0, NULL, 0.0f);
    g_e->dispatcher(g_e, effSetSampleRate, 0, 0, NULL, 44100.0f);
    g_e->dispatcher(g_e, effSetBlockSize, 0, 512, NULL, 0.0f);
    g_e->dispatcher(g_e, effMainsChanged, 0, 1, NULL, 0.0f);
    g_t0 = now();
    audio_for(1.5);

    printf("Flutter Sync -> 1/4 at 100 bpm\n");
    g_e->setParameter(g_e, 50, 5.0f / 9.0f);   /* 1/4: choice 5 of 0..9 */
    audio_for(1.0);
    expect("flutter rate, 1/4 note at 100 bpm (1.667 Hz)", 27, 0.144765 * log(10.0 * 100.0 / 60.0));

    printf("tempo -> 120\n");
    g_ti.tempo = 120.0;
    audio_for(1.0);
    expect("flutter rate follows: 1/4 at 120 (2 Hz)", 27, 0.144765 * log(20.0));

    printf("Wow Sync -> 2 Bars, time signature 3/4\n");
    g_ti.timeSigNumerator = 3;
    g_e->setParameter(g_e, 51, 5.0f / 9.0f);   /* 2 Bars */
    audio_for(1.0);
    expect("wow rate, 2 bars of 3/4 at 120 (1/3 Hz)", 29, 0.664859 * log(1.0 + 1.0 / 3.0));

    printf("triplets: Flutter Sync -> 1/8T, Wow Sync -> 2 Bars T (3/4, 120 bpm)\n");
    g_e->setParameter(g_e, 50, 2.0f / 9.0f);
    g_e->setParameter(g_e, 51, 4.0f / 9.0f);
    audio_for(1.0);
    expect("flutter rate, 1/8 triplet at 120 (6 Hz)", 27, 0.144765 * log(60.0));
    expect("wow rate, 2 bars of 3/4 triplet (1/2 Hz)", 29, 0.664859 * log(1.5));

    printf("host turns Flutter Rate to 0.3\n");
    g_e->setParameter(g_e, 27, 0.3f);
    audio_for(1.0);
    expect("flutter sync let go (Free)", 50, 0.0);
    expect("flutter rate stays where it was turned", 27, 0.3);

    printf("Flutter Sync -> Tape (Speed %.2f ips)\n", 1.0 + 49.0 * pow(g_e->getParameter(g_e, 21), 1.0 / 0.553294778));
    g_e->setParameter(g_e, 50, 1.0f / 9.0f);   /* Tape */
    audio_for(1.0);
    {
        const double ips = 1.0 + 49.0 * pow(g_e->getParameter(g_e, 21), 1.0 / 0.553294778);
        expect("flutter rate at the motor frequency", 27, 0.144765 * log(10.0 * ips / (6.0 * M_PI)));
    }

    printf("host chooses program 3\n");
    g_e->dispatcher(g_e, effSetProgram, 0, 3, NULL, 0.0f);
    audio_for(1.0);
    expect("flutter sync let go after a program", 50, 0.0);
    expect("wow sync let go after a program", 51, 0.0);

    printf("Wow Sync -> 1 Bar, then save and reload the state\n");
    g_e->setParameter(g_e, 51, 3.0f / 9.0f);   /* 1 Bar */
    audio_for(1.0);
    void* chunk = NULL;
    const VstIntPtr n = g_e->dispatcher(g_e, effGetChunk, 0, 0, &chunk, 0.0f);
    void* copy = malloc((size_t)n);
    memcpy(copy, chunk, (size_t)n);
    g_e->dispatcher(g_e, effSetProgram, 0, 0, NULL, 0.0f);   // the host picks program 0, then loads the state
    g_e->dispatcher(g_e, effSetChunk, 0, n, copy, 0.0f);
    audio_for(1.0);
    expect("wow sync kept after a state load", 51, 3.0 / 9.0);
    expect("wow rate, 1 bar of 3/4 at 120 (2/3 Hz)", 29, 0.664859 * log(1.0 + 2.0 / 3.0));

    g_e->dispatcher(g_e, effMainsChanged, 0, 0, NULL, 0.0f);
    g_e->dispatcher(g_e, effClose, 0, 0, NULL, 0.0f);
    fflush(stdout);
    _exit(0);
}
