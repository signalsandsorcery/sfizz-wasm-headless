# Source & License Information

- **Repository:** `https://github.com/signalsandsorcery/sfizz-wasm-headless`
- **Upstream:** [sfztools/sfizz](https://github.com/sfztools/sfizz)
- **Engine License:** BSD-2-Clause (`LICENSE`)
- **Starter Pack License:** CC0-1.0 (synthetic `.wav` sample generator & `.sfz` definitions in `scripts/build_preset_manifest.py` and `presets/`)

## Permissive-Only Build Boundary

`scripts/build-wasm.sh` compiles `libsfizz` statically with:
`SFIZZ_JACK=OFF`, `SFIZZ_UI=OFF`, `SFIZZ_DEBUG_UI=OFF`, `SFIZZ_VST=OFF`, `SFIZZ_AU=OFF`, `SFIZZ_LV2=OFF`, `SFIZZ_RENDER=OFF`, `SFIZZ_UNRANDOMIZE=OFF`, `SFIZZ_SHARED=OFF`, `SFIZZ_TESTS=OFF`, `SFIZZ_BENCHMARKS=OFF`, `SFIZZ_USE_SNDFILE=OFF`, and `SFIZZ_THREADS=OFF`.
Only permissive (`BSD`, `MIT`, `Apache-2.0`, `Zlib`, `BSL`, `WTFPL`, `MIT-0`) dependencies (`abseil-cpp`, `atomic_queue`, `cephes`, `cpuid`, `dr_libs`, `hiir`, `jsl`, `kiss_fft`, `libaiff`, `pugixml`, `simde`, `spline`, `stb_vorbis`, `tunings`, `WavPack`) are compiled—zero LGPL or GPL code is pulled in.

## Rebuilding the WebAssembly Module

```bash
source /path/to/emsdk/emsdk_env.sh
./scripts/build-wasm.sh
node scripts/smoke-test-wasm.mjs
```

Outputs in `build-wasm/`:
- `sfizz_headless.wasm` (SIMD128 `-O3` WebAssembly binary)
- `sfizz_headless.mjs` (ES6 module factory `createSfizzHeadless`)
- `sfizz_headless.worklet.mjs` (AudioWorklet registration under `globalThis.webInstruments["sfizz-wasm"]`, ABI `0x46574901`)
- `preset-manifest.json` + `sfz-pack/` (CC0 multi-region `.sfz` starter pack: `Electric Piano`, `Warm Strings`, `Plucked Harp`, `Acoustic Bass`, `Studio Drum Kit`)

## Headless Instrument ABI (`WEB_INSTRUMENT_ABI_V1` = `0x46574901`)

| Export | Signature | Description |
|---|---|---|
| `wasm_synth_get_block_size` | `() -> int32_t` | Internal render block size (`32` frames). |
| `wasm_synth_create` | `(float sample_rate) -> void*` | Creates a new `sfizz_synth_t` wrapper instance. |
| `wasm_synth_destroy` | `(void* handle)` | Frees the instance. |
| `wasm_synth_stage_asset` | `(const char* rel_path, const uint8_t* bytes, int32_t len) -> int32_t` | Stages `.wav`/`.flac`/`.ogg` sample files under Emscripten MEMFS `/sfz/`. |
| `wasm_synth_refresh_assets` | `(void* handle)` | Re-binds any previously missing sample assets after staging. |
| `wasm_synth_set_polyphony` | `(void* handle, int32_t voices)` | Sets maximum active voice count. |
| `wasm_synth_load_preset` | `(void* handle, const uint8_t* bytes, int32_t len) -> int32_t` | Loads `.sfz` definition bytes resolved relative to `/sfz/`. |
| `wasm_synth_midi_event` | `(void* handle, uint8_t status, uint8_t data1, uint8_t data2)` | Dispatches MIDI 1.0 messages (Note On/Off, CC, Pitch Wheel, Aftertouch, Program Change). |
| `wasm_synth_process_32` | `(void* handle, float* out_l, float* out_r)` | Renders 32 stereo float32 frames. |
| `wasm_synth_last_error` | `() -> const char*` | Last load/staging diagnostic message, or `""`. |
| `wasm_synth_source_info` | `() -> const char*` | Returns `"BSD-2-Clause https://github.com/signalsandsorcery/sfizz-wasm-headless <commit>"`. |
