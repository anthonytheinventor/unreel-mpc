#!/usr/bin/env bash
# Build upstream's processor with the render harness (Linux; tested on Ubuntu 24.04, GCC 13).
# Usage: build_reference.sh <work dir>   (clones AnalogTapeModel there if it is missing)
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
work="${1:?work dir}"
mkdir -p "$work"
cd "$work"
if [ ! -d AnalogTapeModel ]; then
    git clone https://github.com/jatinchowdhury18/AnalogTapeModel.git
fi
cd AnalogTapeModel
git checkout -q 604372e
git submodule update --init --recursive --depth 1

python3 "$here/apply_patches.py" "$PWD"
mkdir -p Plugin/Source/RenderHarness
cp "$here/RenderHarness.cpp" "$here/CMakeLists.txt" Plugin/Source/RenderHarness/

# JUCE at upstream's pin predates GCC 13's header clean-up: force the two headers it assumes.
export CXXFLAGS="-include utility -include cstdint"
cmake -S Plugin -B Plugin/build -G Ninja -DCMAKE_BUILD_TYPE=Release -DCHOWTAPE_BUILD_CLAP=OFF -DBUILD_HEADLESS=ON
cmake --build Plugin/build --target ChowTapeModel_RenderHarness -j8
echo "$PWD/Plugin/build/Source/RenderHarness/ChowTapeModel_RenderHarness_artefacts/Release/ChowTapeModel_RenderHarness"
