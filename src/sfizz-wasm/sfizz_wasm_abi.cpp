// SPDX-License-Identifier: BSD-2-Clause
/*
 * sfizz Headless WebAssembly C ABI Wrapper (WEB_INSTRUMENT_ABI_V1 = 0x46574901)
 * Derived from sfizz (https://github.com/sfztools/sfizz), BSD-2-Clause License.
 * See LICENSE in the repository root.
 */

#include <algorithm>
#include <cerrno>
#include <cstdint>
#include <cstring>
#include <exception>
#include <filesystem>
#include <fstream>
#include <memory>
#include <string>

#include "sfizz.h"

#ifdef __EMSCRIPTEN__
#include <emscripten/emscripten.h>
#define WASM_EXPORT EMSCRIPTEN_KEEPALIVE

// AudioWorkletGlobalScope lacks WASI getentropy(); provide a lightweight PRNG fallback
// used strictly for non-cryptographic DSP randomization inside SFZ round-robin/noise regions.
// clang-format off
EM_JS(void, sfizz_wasm_fill_random, (unsigned char *buf, int len), {
    const view = HEAPU8.subarray(buf, buf + len);
    const c = globalThis.crypto;
    if (c && typeof c.getRandomValues === "function") {
        try { c.getRandomValues(view); return; } catch (e) {}
    }
    for (let i = 0; i < len; i++) view[i] = (Math.random() * 256) | 0;
});
// clang-format on

extern "C" int getentropy(void *buffer, size_t length)
{
    if (length > 256)
    {
        errno = EIO;
        return -1;
    }
    sfizz_wasm_fill_random(static_cast<unsigned char *>(buffer), static_cast<int>(length));
    return 0;
}
#else
#define WASM_EXPORT
#endif

namespace
{

constexpr int32_t kBlockSize = 32;
constexpr int32_t kMaxVoices = 256;
constexpr const char *kSfzRoot = "/sfz";

struct WasmSfizzInstance
{
    sfizz_synth_t *synth{nullptr};
    uint64_t loadSeq{0};
    std::string lastSfzText;

    ~WasmSfizzInstance()
    {
        if (synth)
        {
            sfizz_free(synth);
            synth = nullptr;
        }
    }
};

std::string g_lastError;

void ensureBaseDirectory()
{
    std::error_code ec;
    std::filesystem::create_directories(kSfzRoot, ec);
}

bool isSafeRelativePath(const char *rel_path)
{
    if (!rel_path || rel_path[0] == '\0')
    {
        return false;
    }
    if (rel_path[0] == '/' || rel_path[0] == '\\')
    {
        return false;
    }
    std::string p(rel_path);
    if (p.find("..") != std::string::npos)
    {
        return false;
    }
    return true;
}

template <typename F, typename R> R guarded(R onFailure, F &&fn)
{
    try
    {
        g_lastError.clear();
        return fn();
    }
    catch (const std::exception &e)
    {
        g_lastError = e.what();
    }
    catch (...)
    {
        g_lastError = "unknown C++ exception";
    }
    return onFailure;
}

} // namespace

extern "C"
{

    WASM_EXPORT int32_t wasm_synth_get_block_size() { return kBlockSize; }

    WASM_EXPORT void *wasm_synth_create(float sample_rate)
    {
        if (!(sample_rate > 0.0f))
        {
            sample_rate = 48000.0f;
        }

        return guarded(static_cast<void *>(nullptr), [sample_rate]() -> void * {
            ensureBaseDirectory();
            auto inst = std::make_unique<WasmSfizzInstance>();
            inst->synth = sfizz_create_synth();
            if (!inst->synth)
            {
                g_lastError = "sfizz_create_synth returned nullptr";
                return nullptr;
            }
            sfizz_set_sample_rate(inst->synth, sample_rate);
            sfizz_set_samples_per_block(inst->synth, kBlockSize);
            sfizz_set_num_voices(inst->synth, 32);
            return static_cast<void *>(inst.release());
        });
    }

    WASM_EXPORT void wasm_synth_destroy(void *handle)
    {
        if (!handle)
        {
            return;
        }
        auto *inst = static_cast<WasmSfizzInstance *>(handle);
        delete inst;
    }

    WASM_EXPORT int32_t wasm_synth_stage_asset(const char *rel_path, const uint8_t *bytes,
                                               int32_t len)
    {
        if (!isSafeRelativePath(rel_path) || !bytes || len < 0)
        {
            g_lastError = "invalid asset path or buffer";
            return 0;
        }

        return guarded(0, [=]() -> int32_t {
            ensureBaseDirectory();
            std::string normalized(rel_path);
            std::replace(normalized.begin(), normalized.end(), '\\', '/');

            std::filesystem::path fullPath = std::filesystem::path(kSfzRoot) / normalized;
            std::error_code ec;
            if (fullPath.has_parent_path())
            {
                std::filesystem::create_directories(fullPath.parent_path(), ec);
                if (ec)
                {
                    g_lastError = ec.message();
                    return 0;
                }
            }

            std::ofstream out(fullPath, std::ios::binary | std::ios::trunc);
            if (!out.is_open())
            {
                g_lastError = "failed to open MEMFS file for writing";
                return 0;
            }
            if (len > 0)
            {
                out.write(reinterpret_cast<const char *>(bytes), static_cast<std::streamsize>(len));
            }
            return out.good() ? 1 : 0;
        });
    }

    WASM_EXPORT void wasm_synth_refresh_assets(void *handle)
    {
        if (!handle)
        {
            return;
        }
        auto *inst = static_cast<WasmSfizzInstance *>(handle);
        if (!inst->synth || inst->lastSfzText.empty())
        {
            return;
        }
        guarded(0, [inst]() -> int {
            if (sfizz_get_num_missing_files(inst->synth) > 0)
            {
                std::string virtualPath =
                    std::string(kSfzRoot) + "/instrument_" + std::to_string(++inst->loadSeq) + ".sfz";
                sfizz_load_string(inst->synth, virtualPath.c_str(), inst->lastSfzText.c_str());
            }
            return 1;
        });
    }

    WASM_EXPORT void wasm_synth_set_polyphony(void *handle, int32_t voices)
    {
        if (!handle || voices < 1)
        {
            return;
        }
        auto *inst = static_cast<WasmSfizzInstance *>(handle);
        if (!inst->synth)
        {
            return;
        }
        if (voices > kMaxVoices)
        {
            voices = kMaxVoices;
        }
        sfizz_set_num_voices(inst->synth, static_cast<int>(voices));
    }

    WASM_EXPORT int32_t wasm_synth_load_preset(void *handle, const uint8_t *bytes, int32_t len)
    {
        if (!handle || !bytes || len <= 0)
        {
            g_lastError = "invalid handle or empty preset bytes";
            return 0;
        }

        auto *inst = static_cast<WasmSfizzInstance *>(handle);
        if (!inst->synth)
        {
            return 0;
        }

        return guarded(0, [=]() -> int32_t {
            ensureBaseDirectory();

            // Strip optional UTF-8 BOM if present
            const char *textStart = reinterpret_cast<const char *>(bytes);
            int32_t textLen = len;
            if (textLen >= 3 && static_cast<uint8_t>(textStart[0]) == 0xEF &&
                static_cast<uint8_t>(textStart[1]) == 0xBB &&
                static_cast<uint8_t>(textStart[2]) == 0xBF)
            {
                textStart += 3;
                textLen -= 3;
            }

            std::string sfzText(textStart, static_cast<size_t>(textLen));
            inst->lastSfzText = sfzText;

            sfizz_all_sound_off(inst->synth);
            std::string virtualPath =
                std::string(kSfzRoot) + "/instrument_" + std::to_string(++inst->loadSeq) + ".sfz";
            const bool loaded =
                sfizz_load_string(inst->synth, virtualPath.c_str(), sfzText.c_str());
            if (!loaded)
            {
                g_lastError = "sfizz_load_string failed";
                return 0;
            }

            const int numRegions = sfizz_get_num_regions(inst->synth);
            if (numRegions <= 0)
            {
                g_lastError = "loaded SFZ definition contains 0 regions";
                return 0;
            }

            const unsigned int missing = sfizz_get_num_missing_files(inst->synth);
            if (missing > 0)
            {
                const char *firstMissing = sfizz_get_missing_file(inst->synth, 0);
                g_lastError = std::string("missing sample asset: ") +
                              (firstMissing ? firstMissing : "unknown");
            }
            return 1;
        });
    }

    WASM_EXPORT void wasm_synth_midi_event(void *handle, uint8_t status, uint8_t data1,
                                           uint8_t data2)
    {
        if (!handle)
        {
            return;
        }
        auto *inst = static_cast<WasmSfizzInstance *>(handle);
        sfizz_synth_t *synth = inst->synth;
        if (!synth)
        {
            return;
        }

        const uint8_t msgType = status & 0xF0;
        const int d1 = static_cast<int>(data1 & 0x7F);
        const int d2 = static_cast<int>(data2 & 0x7F);

        switch (msgType)
        {
        case 0x80: // Note Off
            sfizz_send_note_off(synth, 0, d1, d2);
            break;
        case 0x90: // Note On (velocity 0 = Note Off)
            if (d2 == 0)
            {
                sfizz_send_note_off(synth, 0, d1, 0);
            }
            else
            {
                sfizz_send_note_on(synth, 0, d1, d2);
            }
            break;
        case 0xA0: // Polyphonic Aftertouch
            sfizz_send_poly_aftertouch(synth, 0, d1, d2);
            break;
        case 0xB0: // Control Change
            if (d1 == 120)
            {
                sfizz_all_sound_off(synth);
            }
            else
            {
                sfizz_send_cc(synth, 0, d1, d2);
            }
            break;
        case 0xC0: // Program Change
            sfizz_send_program_change(synth, 0, d1);
            break;
        case 0xD0: // Channel Aftertouch
            sfizz_send_channel_aftertouch(synth, 0, d1);
            break;
        case 0xE0: // Pitch Wheel (-8192..+8191)
        {
            const int pitch = ((d2 << 7) | d1) - 8192;
            sfizz_send_pitch_wheel(synth, 0, pitch);
            break;
        }
        default:
            break;
        }
    }

    WASM_EXPORT void wasm_synth_process_32(void *handle, float *out_l, float *out_r)
    {
        if (!handle || !out_l || !out_r)
        {
            return;
        }
        auto *inst = static_cast<WasmSfizzInstance *>(handle);
        if (!inst->synth)
        {
            std::memset(out_l, 0, kBlockSize * sizeof(float));
            std::memset(out_r, 0, kBlockSize * sizeof(float));
            return;
        }

        float *channels[2] = {out_l, out_r};
        sfizz_render_block(inst->synth, channels, 2, kBlockSize);
    }

    WASM_EXPORT const char *wasm_synth_last_error() { return g_lastError.c_str(); }

    WASM_EXPORT const char *wasm_synth_source_info()
    {
#ifndef SFIZZ_WASM_SOURCE_COMMIT
#define SFIZZ_WASM_SOURCE_COMMIT "unknown"
#endif
#ifndef SFIZZ_WASM_SOURCE_URL
#define SFIZZ_WASM_SOURCE_URL "https://github.com/signalsandsorcery/sfizz-wasm-headless"
#endif
        return "BSD-2-Clause " SFIZZ_WASM_SOURCE_URL " " SFIZZ_WASM_SOURCE_COMMIT;
    }

} // extern "C"
