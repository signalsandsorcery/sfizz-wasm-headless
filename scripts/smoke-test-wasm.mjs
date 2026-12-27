#!/usr/bin/env node
/**
 * Headless sfizz WebAssembly Smoke Test & Quantum Benchmark (WEB_INSTRUMENT_ABI_V1)
 *
 * Verifies:
 *  - AudioWorklet registry globalThis.webInstruments["sfizz-wasm"] (ABI 0x46574901, BSD-2-Clause)
 *  - wasm_synth_source_info() returning "BSD-2-Clause https://github.com/signalsandsorcery/sfizz-wasm-headless <commit>"
 *  - Staging CC0 .wav sample assets into Emscripten MEMFS (/sfz/samples/...) via wasm_synth_stage_asset
 *  - Loading all 5 multi-region .sfz instruments (Electric Piano, Warm Strings, Plucked Harp,
 *    Acoustic Bass, Studio Drum Kit) via wasm_synth_load_preset
 *  - Real-time MIDI Note On / CC / Note Off rendering with zero NaN/Inf samples, non-zero stereo RMS,
 *    and sub-budget 128-frame Web Audio quantum render timing
 */

import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { performance } from "node:perf_hooks";
import { fileURLToPath, pathToFileURL } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT = path.resolve(__dirname, "..");
const BUILD_DIR = path.join(ROOT, "build-wasm");

const WASM_JS =
  process.env.SFIZZ_WASM_JS || path.join(BUILD_DIR, "sfizz_headless.mjs");
const WORKLET_JS = path.join(BUILD_DIR, "sfizz_headless.worklet.mjs");
const MANIFEST_PATH = path.join(BUILD_DIR, "preset-manifest.json");
const ASSETS_DIR = path.join(BUILD_DIR, "sfz-pack");

if (!fs.existsSync(MANIFEST_PATH)) {
  execFileSync(
    "python3",
    [
      path.join(ROOT, "scripts", "build_preset_manifest.py"),
      "--presets-dir",
      path.join(ROOT, "presets"),
      "--assets-dir",
      ASSETS_DIR,
      "--output",
      MANIFEST_PATH,
    ],
    { stdio: "inherit" }
  );
}

await import(pathToFileURL(WORKLET_JS).href);
const regEntry = globalThis.webInstruments?.["sfizz-wasm"];
if (!regEntry || regEntry.abi !== 0x46574901 || regEntry.license !== "BSD-2-Clause") {
  throw new Error(`Expected globalThis.webInstruments["sfizz-wasm"] with BSD-2-Clause ABI 0x46574901`);
}

const { default: createSfizzHeadless } = await import(pathToFileURL(WASM_JS).href);

const SAMPLE_RATE = 48000;
const QUANTUM_FRAMES = 128;
const BUDGET_MS = (QUANTUM_FRAMES / SAMPLE_RATE) * 1000;

function allocCString(Module, str) {
  const len = Module.lengthBytesUTF8(str) + 1;
  const ptr = Module._malloc(len);
  Module.stringToUTF8(str, ptr, len);
  return ptr;
}

function stageAsset(Module, relPath, absPath) {
  const bytes = fs.readFileSync(absPath);
  const pathPtr = allocCString(Module, relPath);
  const bufPtr = Module._malloc(bytes.length);
  Module.HEAPU8.set(bytes, bufPtr);
  const ok = Module._wasm_synth_stage_asset(pathPtr, bufPtr, bytes.length);
  Module._free(bufPtr);
  Module._free(pathPtr);
  return ok !== 0;
}

function loadSfzPreset(Module, synth, absPath) {
  const bytes = fs.readFileSync(absPath);
  const bufPtr = Module._malloc(bytes.length);
  Module.HEAPU8.set(bytes, bufPtr);
  const ok = Module._wasm_synth_load_preset(synth, bufPtr, bytes.length);
  Module._free(bufPtr);
  return ok !== 0;
}

function renderNotes(Module, synth, outLPtr, outRPtr, blockSize, role, numQuanta = 375) {
  const subBlocks = QUANTUM_FRAMES / blockSize;
  let sumSqL = 0;
  let sumSqR = 0;
  let peak = 0;
  let badSamples = 0;
  let totalFrames = 0;

  let notes = [
    [60, 100],
    [64, 72],
    [67, 110],
  ];
  if (role === "bass") {
    notes = [
      [33, 108],
      [40, 96],
    ];
  } else if (role === "drums") {
    notes = [
      [36, 115],
      [38, 108],
      [42, 95],
      [49, 90],
    ];
  }

  for (const [note, vel] of notes) {
    Module._wasm_synth_midi_event(synth, 0x90, note, vel);
  }

  const t0 = performance.now();
  for (let q = 0; q < numQuanta; q++) {
    if (q === 120) {
      Module._wasm_synth_midi_event(synth, 0xb0, 1, 96);
      if (role === "drums") {
        // Trigger open hat then closed hat to exercise group=1 off_by=1 choke
        Module._wasm_synth_midi_event(synth, 0x90, 46, 100);
      }
    }
    if (q === 160 && role === "drums") {
      Module._wasm_synth_midi_event(synth, 0x90, 42, 105);
    }
    if (q === 260) {
      for (const [note] of notes) {
        Module._wasm_synth_midi_event(synth, 0x80, note, 0);
      }
    }

    for (let s = 0; s < subBlocks; s++) {
      Module._wasm_synth_process_32(synth, outLPtr, outRPtr);
      const lIdx = outLPtr >> 2;
      const rIdx = outRPtr >> 2;
      for (let i = 0; i < blockSize; i++) {
        const l = Module.HEAPF32[lIdx + i];
        const r = Module.HEAPF32[rIdx + i];
        if (!Number.isFinite(l) || !Number.isFinite(r)) {
          badSamples++;
        } else {
          sumSqL += l * l;
          sumSqR += r * r;
          const a = Math.max(Math.abs(l), Math.abs(r));
          if (a > peak) peak = a;
        }
        totalFrames++;
      }
    }
  }
  const elapsedMs = performance.now() - t0;

  return {
    rmsL: Math.sqrt(sumSqL / totalFrames),
    rmsR: Math.sqrt(sumSqR / totalFrames),
    peak,
    badSamples,
    msPerQuantum: elapsedMs / numQuanta,
  };
}

async function main() {
  console.log(`Loading Wasm module: ${WASM_JS}`);
  const Module = await createSfizzHeadless();

  const sourceInfo = Module.UTF8ToString(Module._wasm_synth_source_info());
  console.log(`Source info: ${sourceInfo}`);
  if (
    !sourceInfo.startsWith(
      "BSD-2-Clause https://github.com/signalsandsorcery/sfizz-wasm-headless "
    )
  ) {
    throw new Error(`Unexpected wasm_synth_source_info: ${sourceInfo}`);
  }

  const blockSize = Module._wasm_synth_get_block_size();
  if (blockSize !== 32) {
    throw new Error(`Expected BLOCK_SIZE=32, got ${blockSize}`);
  }

  const manifest = JSON.parse(fs.readFileSync(MANIFEST_PATH, "utf-8"));
  const requiredPresets = [
    "Electric Piano",
    "Warm Strings",
    "Plucked Harp",
    "Acoustic Bass",
    "Studio Drum Kit",
  ];
  for (const name of requiredPresets) {
    if (!manifest.presets.some((p) => p.name === name)) {
      throw new Error(`Missing required starter instrument in manifest: ${name}`);
    }
  }

  const synth = Module._wasm_synth_create(SAMPLE_RATE);
  if (!synth) {
    throw new Error("wasm_synth_create returned null");
  }
  Module._wasm_synth_set_polyphony(synth, 32);

  const outLPtr = Module._malloc(blockSize * 4);
  const outRPtr = Module._malloc(blockSize * 4);

  let failures = 0;
  const stagedSet = new Set();

  for (const preset of manifest.presets) {
    for (const assetRel of preset.requiredAssets) {
      if (!stagedSet.has(assetRel)) {
        const assetAbs = path.join(ASSETS_DIR, assetRel);
        if (!stageAsset(Module, assetRel, assetAbs)) {
          throw new Error(`Failed to stage sample asset into MEMFS /sfz/${assetRel}`);
        }
        stagedSet.add(assetRel);
      }
    }
    Module._wasm_synth_refresh_assets(synth);

    const sfzAbs = path.join(ROOT, "presets", preset.sfzPath);
    if (!loadSfzPreset(Module, synth, sfzAbs)) {
      const err = Module.UTF8ToString(Module._wasm_synth_last_error());
      console.error(`[FAIL] Could not load SFZ ${preset.sfzPath}: ${err}`);
      failures++;
      continue;
    }

    const lastErr = Module.UTF8ToString(Module._wasm_synth_last_error());
    if (lastErr) {
      console.error(`[FAIL] SFZ load reported error on ${preset.name}: ${lastErr}`);
      failures++;
      continue;
    }

    const res = renderNotes(Module, synth, outLPtr, outRPtr, blockSize, preset.role);
    const ok =
      res.badSamples === 0 &&
      res.rmsL > 1e-3 &&
      res.rmsR > 1e-3 &&
      res.msPerQuantum < BUDGET_MS;

    console.log(
      `[${preset.name.padEnd(18)}] ok=${ok} assets=${preset.requiredAssets.length} ` +
        `regions=${preset.regionCount} rmsL=${res.rmsL.toFixed(4)} rmsR=${res.rmsR.toFixed(4)} ` +
        `peak=${res.peak.toFixed(4)} bad=${res.badSamples} avg=${res.msPerQuantum.toFixed(3)}ms/128f ` +
        `(budget ${BUDGET_MS.toFixed(2)}ms)`
    );
    if (!ok) failures++;
  }

  Module._free(outLPtr);
  Module._free(outRPtr);
  Module._wasm_synth_destroy(synth);

  if (failures > 0) {
    console.error(`\nsfizz Wasm smoke test FAILED with ${failures} error(s).`);
    process.exit(1);
  }
  console.log(`\nAll ${manifest.presets.length} sfizz CC0 SFZ starter instruments PASSED (${stagedSet.size} .wav samples staged).`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
