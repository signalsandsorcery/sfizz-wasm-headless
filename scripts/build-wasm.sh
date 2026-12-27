#!/usr/bin/env bash
# Reproducible Emscripten build script for headless sfizz WebAssembly (BSD-2-Clause).
# Disables all GPL/LGPL/plugin/CLI/UI/sndfile targets so 100% permissive code is compiled.

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="${BUILD_DIR:-${ROOT_DIR}/build-wasm}"

if ! command -v emcmake >/dev/null 2>&1; then
  EMSDK_ENV="${EMSDK:-${HOME}/emsdk}/emsdk_env.sh"
  if [ -f "${EMSDK_ENV}" ]; then
    # shellcheck source=/dev/null
    source "${EMSDK_ENV}" >/dev/null
  else
    echo "Error: emcmake not found on PATH. Source your emsdk_env.sh first." >&2
    exit 1
  fi
fi

GENERATOR_ARGS=()
if command -v ninja >/dev/null 2>&1; then
  GENERATOR_ARGS=(-G Ninja)
fi

emcmake cmake -S "${ROOT_DIR}" -B "${BUILD_DIR}" "${GENERATOR_ARGS[@]}" \
  -DCMAKE_BUILD_TYPE=Release \
  -DENABLE_LTO=OFF \
  -DSFIZZ_JACK=OFF \
  -DSFIZZ_UI=OFF \
  -DSFIZZ_DEBUG_UI=OFF \
  -DSFIZZ_VST=OFF \
  -DSFIZZ_AU=OFF \
  -DSFIZZ_LV2=OFF \
  -DSFIZZ_RENDER=OFF \
  -DSFIZZ_UNRANDOMIZE=OFF \
  -DSFIZZ_SHARED=OFF \
  -DSFIZZ_STATIC=ON \
  -DSFIZZ_INSTALL=OFF \
  -DSFIZZ_TESTS=OFF \
  -DSFIZZ_BENCHMARKS=OFF \
  -DSFIZZ_DEMOS=OFF \
  -DSFIZZ_DEVTOOLS=OFF \
  -DSFIZZ_USE_SNDFILE=OFF \
  -DSFIZZ_THREADS=OFF \
  -DSFIZZ_WASM=ON \
  -DSFIZZ_WASM_SOURCE_COMMIT="$(git -C "${ROOT_DIR}" rev-parse HEAD 2>/dev/null || echo unknown)"

cmake --build "${BUILD_DIR}" --target sfizz_headless -j"$(nproc)"

python3 "${ROOT_DIR}/scripts/build_preset_manifest.py" \
  --presets-dir "${ROOT_DIR}/presets" \
  --assets-dir "${BUILD_DIR}/sfz-pack" \
  --output "${BUILD_DIR}/preset-manifest.json"
