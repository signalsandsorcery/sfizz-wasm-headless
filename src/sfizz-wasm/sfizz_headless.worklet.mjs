// sfizz Headless WebAssembly SFZ Sampler Engine: AudioWorklet registration (BSD-2-Clause)
//
// Load with audioWorklet.addModule() before the host's processor module.
// Registers globalThis.webInstruments["sfizz-wasm"] under WEB_INSTRUMENT_ABI_V1 (0x46574901).
import createSfizzHeadless from "./sfizz_headless.mjs";

if (typeof globalThis.performance === "undefined" || typeof globalThis.performance?.now !== "function") {
  const start = Date.now();
  Object.defineProperty(globalThis, "performance", {
    value: { now: () => Date.now() - start, timeOrigin: start },
    configurable: true,
    writable: true,
  });
}
if (typeof globalThis.crypto?.getRandomValues !== "function") {
  Object.defineProperty(globalThis, "crypto", {
    value: {
      getRandomValues(view) {
        const bytes = new Uint8Array(view.buffer, view.byteOffset, view.byteLength);
        for (let i = 0; i < bytes.length; i++) bytes[i] = (Math.random() * 256) | 0;
        return view;
      },
    },
    configurable: true,
    writable: true,
  });
}

const registry = (globalThis.webInstruments ??= {});
registry["sfizz-wasm"] = {
  abi: 0x46574901, // WEB_INSTRUMENT_ABI_V1
  kind: "emscripten",
  license: "BSD-2-Clause",
  create: createSfizzHeadless,
};
