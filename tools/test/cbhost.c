// cbhost: the latency report test. Logs the host calls the plugin makes while a host runs audio at
// real-time pace: resume; 2 s; Oversampling -> Linear Phase; 1.5 s; Min Phase and back within
// 0.2 s (nothing to tell); 1.5 s; Min Phase while Drive turns for 1 s; 1.5 s; suspend; close.
// Expected: initialDelay 41 at resume, IOChanged 86 then 41 about 0.5 s after each settled switch,
// none while stopped. Desktop test tool only (Linux; ARM builds run under qemu).
//
// Part of Coercivity. Copyright (C) 2026 anthonytheinventor. GPL-3.0-or-later (see LICENSE).
//
// Build: aarch64-linux-gnu-gcc -O1 -I ../../framework -o cbhost tools/test/cbhost.c -ldl
// Use:   qemu-aarch64 -L /usr/aarch64-linux-gnu ./cbhost "build/<folder>/VST/coercivity-arm64.so"
#include <dlfcn.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include "mpc_vst2_abi.h"

static struct AEffect* g_e;
static double g_t0;
static int g_running;
static int g_automate_before_1s, g_io_before_1s, g_calls_while_stopped;

static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }

static VstIntPtr host(struct AEffect* e, VstInt32 op, VstInt32 i, VstIntPtr v, void* p, float o)
{
    (void)v; (void)p;
    if (op == 1) return 2400;  // audioMasterVersion
    const double t = g_t0 > 0 ? now() - g_t0 : -1.0;
    if (op == 13)
    {
        printf("  t=%6.3f s  IOChanged  initialDelay=%d\n", t, e ? e->initialDelay : -1);
        if (t >= 0 && t < 1.0) ++g_io_before_1s;
    }
    else if (op == 0)
    {
        if (t >= 0 && t < 1.0) ++g_automate_before_1s;
    }
    else if (op == 42) printf("  t=%6.3f s  UpdateDisplay\n", t);
    if (!g_running && op != 1 && t >= 0) ++g_calls_while_stopped;
    (void)i; (void)o;
    return 0;
}

static void audio_for(double seconds)
{
    static float l[512], r[512];
    float* outs[2] = {l, r};
    float* ins[2] = {l, r};
    const int blocks = (int)(seconds * 44100.0 / 512.0);
    for (int b = 0; b < blocks; ++b)
    {
        g_e->processReplacing(g_e, ins, outs, 512);
        usleep(11600);
    }
}

int main(int argc, char** argv)
{
    if (argc < 2) return 2;
    void* h = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);
    if (!h) { fprintf(stderr, "dlopen: %s\n", dlerror()); return 2; }
    struct AEffect* (*main_)(audioMasterCallback) = (struct AEffect* (*)(audioMasterCallback))dlsym(h, "VSTPluginMain");
    g_e = main_(host);
    g_e->dispatcher(g_e, effOpen, 0, 0, NULL, 0.0f);
    g_e->dispatcher(g_e, effSetSampleRate, 0, 0, NULL, 44100.0f);
    g_e->dispatcher(g_e, effSetBlockSize, 0, 512, NULL, 0.0f);
    g_e->dispatcher(g_e, effMainsChanged, 0, 1, NULL, 0.0f);
    g_running = 1;
    g_t0 = now();
    printf("after resume: initialDelay=%d\n", g_e->initialDelay);
    audio_for(2.0);
    printf("Oversampling -> Linear Phase at t=%.3f\n", now() - g_t0);
    g_e->setParameter(g_e, 49, 1.0f);
    audio_for(1.5);
    printf("flip to Min and back within 0.2 s at t=%.3f (nothing to tell)\n", now() - g_t0);
    g_e->setParameter(g_e, 49, 0.0f);
    audio_for(0.2);
    g_e->setParameter(g_e, 49, 1.0f);
    audio_for(1.5);
    printf("Oversampling -> Min Phase, Drive turned for 1 s, at t=%.3f\n", now() - g_t0);
    g_e->setParameter(g_e, 49, 0.0f);
    for (int k = 0; k < 20; ++k) { g_e->setParameter(g_e, 16, (float)k / 20.0f); audio_for(0.05); }
    printf("Drive stopped at t=%.3f\n", now() - g_t0);
    audio_for(1.5);
    g_running = 0;
    g_e->dispatcher(g_e, effMainsChanged, 0, 0, NULL, 0.0f);
    printf("suspended at t=%.3f\n", now() - g_t0);
    usleep(500000);
    g_e->dispatcher(g_e, effClose, 0, 0, NULL, 0.0f);
    printf("automates in the first second: %d\nIOChanged in the first second: %d\ncalls while stopped: %d\n",
           g_automate_before_1s, g_io_before_1s, g_calls_while_stopped);
    fflush(stdout);
    _exit(0);
}
