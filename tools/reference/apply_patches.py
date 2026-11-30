"""Patch a checkout of AnalogTapeModel (commit 604372e) for the reference build only.

1. JUCE's default-constructed juce::Random takes a fixed seed when CHOWTAPE_TEST_SEED is set:
   seed = CHOWTAPE_TEST_SEED * 1000 + n, where n counts default-constructed Randoms in order.
   CHOWTAPE_TEST_SEED_TRACE=1 prints each seed with a backtrace, to see which object got it.
   Without the variable, JUCE behaves as upstream (seed from the clock).
2. The auto-update check (a GitHub API request at construction) is compiled out.
3. The render harness directory is added to the build.

Usage: python3 apply_patches.py <path to AnalogTapeModel>. Idempotent.
"""
import pathlib
import sys

root = pathlib.Path(sys.argv[1])

rnd = root / "Plugin/modules/JUCE/modules/juce_core/maths/juce_Random.cpp"
src = rnd.read_text()
old = """Random::Random()  : seed (1)
{
    setSeedRandomly();
}"""
new = """}  // namespace juce (reference-build patch)
#include <cstdio>
#include <cstdlib>
#include <execinfo.h>
namespace juce {
static std::atomic<int> chowtapeTestSeedCounter { 0 };

Random::Random()  : seed (1)
{
    if (const char* s = std::getenv ("CHOWTAPE_TEST_SEED"))
    {
        const int n = chowtapeTestSeedCounter++;
        seed = (int64) std::atoll (s) * 1000 + n;
        if (std::getenv ("CHOWTAPE_TEST_SEED_TRACE") != nullptr)
        {
            std::fprintf (stderr, "juce::Random #%d seed %lld\\n", n, (long long) seed);
            void* frames[10];
            const int count = backtrace (frames, 10);
            backtrace_symbols_fd (frames, count, 2);
        }
        return;
    }
    setSeedRandomly();
}"""
if "chowtapeTestSeedCounter" not in src:
    assert old in src, "juce_Random.cpp: constructor not found"
    rnd.write_text(src.replace(old, new))

cm = root / "Plugin/CMakeLists.txt"
src = cm.read_text()
if "CHOWDSP_AUTO_UPDATE=1" in src:
    cm.write_text(src.replace("CHOWDSP_AUTO_UPDATE=1", "CHOWDSP_AUTO_UPDATE=0"))

scm = root / "Plugin/Source/CMakeLists.txt"
src = scm.read_text()
if "RenderHarness" not in src:
    scm.write_text(src + "\nadd_subdirectory(RenderHarness)\n")

print("patched", root)
