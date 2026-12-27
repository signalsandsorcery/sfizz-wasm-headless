#!/usr/bin/env python3
"""
sfizz Headless Wasm CC0 Multi-Region SFZ Starter Pack & Manifest Generator (Schema v1)

Synthesizes clean deterministic 48 kHz 16-bit PCM .wav samples using additive, FM,
and Karplus-Strong physical modeling for five multi-region SFZ instruments:
  1. Electric Piano (4 pitch zones x 2 velocity layers)
  2. Warm Strings   (4 stereo ensemble pitch zones)
  3. Plucked Harp   (4 Karplus-Strong physical-modeled pitch zones)
  4. Acoustic Bass  (4 woody upright bass pitch zones)
  5. Studio Drum Kit (6 GM-mapped percussive regions with hi-hat choke group)

Emits .sfz definitions, .wav sample assets, and Schema-v1 preset-manifest.json
with requiredAssets and SHA-256 digests.

All generated .wav samples and .sfz instrument definitions are dedicated to the
public domain under CC0-1.0. Engine wrapper code is BSD-2-Clause.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import struct
import wave
from pathlib import Path
from typing import Any

SAMPLE_RATE = 48000


def midi_to_hz(note: int) -> float:
    return 440.0 * (2.0 ** ((note - 69) / 12.0))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_wav_mono(path: Path, samples: list[float], sr: int = SAMPLE_RATE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    peak = max((abs(x) for x in samples), default=1.0)
    scale = 0.88 / max(peak, 1e-6) if peak > 0.88 else 1.0
    buf = bytearray(len(samples) * 2)
    for i, s in enumerate(samples):
        v = max(-1.0, min(1.0, s * scale))
        struct.pack_into("<h", buf, i * 2, int(round(v * 32767.0)))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(buf))


def write_wav_stereo(
    path: Path, left: list[float], right: list[float], sr: int = SAMPLE_RATE
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = min(len(left), len(right))
    peak = max(
        max((abs(x) for x in left[:n]), default=1.0),
        max((abs(x) for x in right[:n]), default=1.0),
    )
    scale = 0.88 / max(peak, 1e-6) if peak > 0.88 else 1.0
    buf = bytearray(n * 4)
    for i in range(n):
        vl = max(-1.0, min(1.0, left[i] * scale))
        vr = max(-1.0, min(1.0, right[i] * scale))
        struct.pack_into("<hh", buf, i * 4, int(round(vl * 32767.0)), int(round(vr * 32767.0)))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(buf))


def synth_epiano(freq: float, bright: bool, duration: float = 1.6) -> list[float]:
    n_frames = int(SAMPLE_RATE * duration)
    out = [0.0] * n_frames
    mod_index = 2.6 if bright else 0.9
    tine_ratio = 7.0 if bright else 4.0
    tine_gain = 0.22 if bright else 0.10
    two_pi = 2.0 * math.pi
    for i in range(n_frames):
        t = i / SAMPLE_RATE
        attack = min(1.0, t / 0.004)
        body_env = math.exp(-t * 2.1)
        mod_env = math.exp(-t * (6.5 if bright else 9.0))
        tine_env = math.exp(-t * 14.0)
        mod = mod_index * mod_env * math.sin(two_pi * freq * 2.0 * t)
        carrier = math.sin(two_pi * freq * t + mod)
        warm2 = 0.25 * math.sin(two_pi * freq * 2.0 * t) * math.exp(-t * 3.5)
        tine = tine_gain * tine_env * math.sin(two_pi * freq * tine_ratio * t)
        out[i] = 0.72 * attack * (body_env * (carrier + warm2) + tine)
    return out


def synth_warm_strings(freq: float, duration: float = 2.0) -> tuple[list[float], list[float]]:
    n_frames = int(SAMPLE_RATE * duration)
    left = [0.0] * n_frames
    right = [0.0] * n_frames
    detunes = [-0.0045, -0.0018, 0.0, 0.0021, 0.0049]
    pans = [0.15, 0.35, 0.50, 0.68, 0.85]
    max_harm = min(14, max(3, int((SAMPLE_RATE * 0.42) / freq)))
    phases = [0.2 * k for k in range(len(detunes))]
    two_pi = 2.0 * math.pi

    for v_idx, det in enumerate(detunes):
        vf = freq * (1.0 + det)
        pan = pans[v_idx]
        gl = math.cos(pan * math.pi * 0.5) * 0.32
        gr = math.sin(pan * math.pi * 0.5) * 0.32
        ph0 = phases[v_idx]
        for h in range(1, max_harm + 1):
            hf = vf * h
            # Warm lowpass spectral roll-off
            amp = (1.0 / (h ** 1.25)) * math.exp(-hf / 3800.0)
            w = two_pi * hf / SAMPLE_RATE
            ph = ph0 * h
            for i in range(n_frames):
                t = i / SAMPLE_RATE
                env = min(1.0, t / 0.06) * min(1.0, (duration - t) / 0.08)
                vib = 0.0012 * math.sin(two_pi * (4.8 + 0.2 * v_idx) * t)
                s = amp * env * math.sin(w * i + ph + vib * h)
                left[i] += gl * s
                right[i] += gr * s
    return left, right


def synth_karplus_harp(freq: float, duration: float = 1.8, seed: int = 101) -> list[float]:
    n_frames = int(SAMPLE_RATE * duration)
    delay_len = max(4, int(round(SAMPLE_RATE / freq)))
    rng = random.Random(seed)
    # Pluck excitation shaped with a warm lowpass window
    ring = [rng.uniform(-0.85, 0.85) for _ in range(delay_len)]
    for k in range(1, delay_len):
        ring[k] = 0.55 * ring[k] + 0.45 * ring[k - 1]

    out = [0.0] * n_frames
    damping = 0.9965
    idx = 0
    prev = ring[-1]
    for i in range(n_frames):
        curr = ring[idx]
        filtered = damping * (0.52 * curr + 0.48 * prev)
        prev = curr
        ring[idx] = filtered
        idx = (idx + 1) % delay_len
        t = i / SAMPLE_RATE
        body = 0.12 * math.exp(-t * 8.0) * math.sin(2.0 * math.pi * freq * t)
        fade = min(1.0, (duration - t) / 0.05)
        out[i] = (curr * 0.85 + body) * fade
    return out


def synth_acoustic_bass(freq: float, duration: float = 1.5) -> list[float]:
    n_frames = int(SAMPLE_RATE * duration)
    out = [0.0] * n_frames
    two_pi = 2.0 * math.pi
    harmonics = [(1, 1.0, 1.8), (2, 0.58, 2.4), (3, 0.34, 3.3), (4, 0.18, 4.8), (5, 0.09, 6.5)]
    for i in range(n_frames):
        t = i / SAMPLE_RATE
        attack = min(1.0, t / 0.005)
        val = 0.0
        for h, amp, decay in harmonics:
            if freq * h < SAMPLE_RATE * 0.45:
                val += amp * math.exp(-t * decay) * math.sin(two_pi * freq * h * t)
        # Finger-pluck woody thump transient
        thump = 0.25 * math.exp(-t * 55.0) * math.sin(two_pi * (freq * 1.5 + 95.0) * t)
        fade = min(1.0, (duration - t) / 0.04)
        out[i] = 0.62 * attack * (val + thump) * fade
    return out


def synth_drum(kind: str) -> list[float]:
    rng = random.Random(hash(kind) & 0xFFFFFFFF)
    two_pi = 2.0 * math.pi

    if kind == "kick":
        n = int(SAMPLE_RATE * 0.48)
        out = [0.0] * n
        phase = 0.0
        for i in range(n):
            t = i / SAMPLE_RATE
            f = 48.0 + 115.0 * math.exp(-t * 36.0)
            phase += two_pi * f / SAMPLE_RATE
            env = math.exp(-t * 7.5)
            click = 0.25 * math.exp(-t * 180.0) * math.sin(two_pi * 1200.0 * t)
            out[i] = 0.85 * (env * math.sin(phase) + click)
        return out

    if kind == "snare":
        n = int(SAMPLE_RATE * 0.42)
        out = [0.0] * n
        lp = 0.0
        for i in range(n):
            t = i / SAMPLE_RATE
            body = 0.52 * math.exp(-t * 18.0) * (
                math.sin(two_pi * 186.0 * t) + 0.45 * math.sin(two_pi * 332.0 * t)
            )
            noise = rng.uniform(-1.0, 1.0)
            lp = 0.35 * lp + 0.65 * noise
            wires = 0.58 * math.exp(-t * 12.5) * (noise - 0.35 * lp)
            out[i] = 0.80 * (body + wires)
        return out

    if kind in ("hat_closed", "hat_open"):
        dur = 0.14 if kind == "hat_closed" else 0.55
        decay = 38.0 if kind == "hat_closed" else 7.2
        n = int(SAMPLE_RATE * dur)
        out = [0.0] * n
        ratios = [205.3, 304.4, 369.6, 522.7, 540.0, 800.0]
        prev = 0.0
        for i in range(n):
            t = i / SAMPLE_RATE
            metal = sum(1.0 if math.sin(two_pi * r * 6.2 * t) >= 0 else -1.0 for r in ratios) / 6.0
            raw = 0.55 * metal + 0.45 * rng.uniform(-1.0, 1.0)
            hp = raw - prev
            prev = 0.82 * raw + 0.18 * prev
            out[i] = 0.68 * math.exp(-t * decay) * hp
        return out

    if kind == "tom":
        n = int(SAMPLE_RATE * 0.52)
        out = [0.0] * n
        phase = 0.0
        for i in range(n):
            t = i / SAMPLE_RATE
            f = 98.0 + 52.0 * math.exp(-t * 20.0)
            phase += two_pi * f / SAMPLE_RATE
            out[i] = 0.82 * math.exp(-t * 6.8) * math.sin(phase)
        return out

    # crash cymbal
    n = int(SAMPLE_RATE * 1.1)
    out = [0.0] * n
    ratios = [243.0, 358.7, 479.2, 628.1, 791.4, 1047.0]
    prev = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        shimmer = sum(math.sin(two_pi * r * 4.8 * t + math.sin(two_pi * r * t)) for r in ratios) / 6.0
        raw = 0.5 * shimmer + 0.5 * rng.uniform(-1.0, 1.0)
        hp = raw - prev
        prev = 0.72 * raw + 0.28 * prev
        env = min(1.0, t / 0.004) * math.exp(-t * 3.1)
        out[i] = 0.65 * env * hp
    return out


def build_starter_pack(presets_dir: Path, assets_dir: Path) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    presets_dir.mkdir(parents=True, exist_ok=True)
    assets_dir.mkdir(parents=True, exist_ok=True)

    asset_meta: dict[str, dict[str, Any]] = {}

    def register_asset(rel_path: str) -> str:
        full = assets_dir / rel_path
        raw = full.read_bytes()
        asset_meta[rel_path] = {
            "path": rel_path,
            "sizeBytes": len(raw),
            "sha256": sha256_bytes(raw),
            "license": "CC0-1.0",
        }
        return rel_path

    instruments: list[dict[str, Any]] = []

    # 1. Electric Piano (4 pitch zones x 2 velocity layers)
    ep_zones = [
        ("c2", 36, 21, 41),
        ("c3", 48, 42, 53),
        ("c4", 60, 54, 65),
        ("c5", 72, 66, 108),
    ]
    ep_assets: list[str] = []
    ep_lines = [
        "// CC0-1.0 Synthetic Multi-Region Electric Piano",
        "<global>",
        "ampeg_attack=0.003",
        "ampeg_decay=1.4",
        "ampeg_sustain=25",
        "ampeg_release=0.28",
        "fil_type=lpf_2p",
        "cutoff=2400",
        "fil_veltrack=4800",
        "",
    ]
    for label, root_key, lokey, hikey in ep_zones:
        soft_rel = f"samples/electric_piano/ep_{label}_soft.wav"
        hard_rel = f"samples/electric_piano/ep_{label}_bark.wav"
        write_wav_mono(assets_dir / soft_rel, synth_epiano(midi_to_hz(root_key), bright=False))
        write_wav_mono(assets_dir / hard_rel, synth_epiano(midi_to_hz(root_key), bright=True))
        ep_assets.append(register_asset(soft_rel))
        ep_assets.append(register_asset(hard_rel))
        ep_lines.append(
            f"<region> sample={soft_rel} pitch_keycenter={root_key} lokey={lokey} hikey={hikey} lovel=1 hivel=84"
        )
        ep_lines.append(
            f"<region> sample={hard_rel} pitch_keycenter={root_key} lokey={lokey} hikey={hikey} lovel=85 hivel=127"
        )

    instruments.append(
        {
            "id": "starter/keys/electric-piano",
            "slug": "electric-piano",
            "name": "Electric Piano",
            "category": "Keys",
            "role": "keys",
            "sfzText": "\n".join(ep_lines) + "\n",
            "requiredAssets": ep_assets,
        }
    )

    # 2. Warm Strings (4 stereo ensemble pitch zones)
    str_zones = [
        ("c2", 36, 24, 43),
        ("c3", 48, 44, 55),
        ("c4", 60, 56, 67),
        ("c5", 72, 68, 96),
    ]
    str_assets: list[str] = []
    str_lines = [
        "// CC0-1.0 Synthetic Stereo Ensemble Warm Strings",
        "<global>",
        "ampeg_attack=0.14",
        "ampeg_release=0.45",
        "fil_type=lpf_2p",
        "cutoff=3600",
        "cutoff_oncc1=4200",
        "",
    ]
    for label, root_key, lokey, hikey in str_zones:
        rel = f"samples/warm_strings/strings_{label}.wav"
        l_ch, r_ch = synth_warm_strings(midi_to_hz(root_key))
        write_wav_stereo(assets_dir / rel, l_ch, r_ch)
        str_assets.append(register_asset(rel))
        str_lines.append(
            f"<region> sample={rel} pitch_keycenter={root_key} lokey={lokey} hikey={hikey}"
        )

    instruments.append(
        {
            "id": "starter/strings/warm-strings",
            "slug": "warm-strings",
            "name": "Warm Strings",
            "category": "Strings & Pads",
            "role": "pad",
            "sfzText": "\n".join(str_lines) + "\n",
            "requiredAssets": str_assets,
        }
    )

    # 3. Plucked Harp (4 Karplus-Strong physical-modeled pitch zones)
    harp_zones = [
        ("c3", 48, 36, 52),
        ("g3", 55, 53, 59),
        ("d4", 62, 60, 67),
        ("a4", 69, 68, 96),
    ]
    harp_assets: list[str] = []
    harp_lines = [
        "// CC0-1.0 Karplus-Strong Physical-Modeled Plucked Harp",
        "<global>",
        "ampeg_attack=0.001",
        "ampeg_release=0.55",
        "",
    ]
    for idx, (label, root_key, lokey, hikey) in enumerate(harp_zones):
        rel = f"samples/plucked_harp/harp_{label}.wav"
        write_wav_mono(
            assets_dir / rel, synth_karplus_harp(midi_to_hz(root_key), seed=300 + idx)
        )
        harp_assets.append(register_asset(rel))
        harp_lines.append(
            f"<region> sample={rel} pitch_keycenter={root_key} lokey={lokey} hikey={hikey}"
        )

    instruments.append(
        {
            "id": "starter/pluck/plucked-harp",
            "slug": "plucked-harp",
            "name": "Plucked Harp",
            "category": "Plucks",
            "role": "pluck",
            "sfzText": "\n".join(harp_lines) + "\n",
            "requiredAssets": harp_assets,
        }
    )

    # 4. Acoustic Bass (4 upright bass pitch zones)
    bass_zones = [
        ("e1", 28, 21, 31),
        ("a1", 33, 32, 36),
        ("d2", 38, 37, 41),
        ("g2", 43, 42, 64),
    ]
    bass_assets: list[str] = []
    bass_lines = [
        "// CC0-1.0 Synthetic Upright Acoustic Bass",
        "<global>",
        "ampeg_attack=0.003",
        "ampeg_release=0.18",
        "fil_type=lpf_2p",
        "cutoff=1800",
        "fil_veltrack=2200",
        "",
    ]
    for label, root_key, lokey, hikey in bass_zones:
        rel = f"samples/acoustic_bass/bass_{label}.wav"
        write_wav_mono(assets_dir / rel, synth_acoustic_bass(midi_to_hz(root_key)))
        bass_assets.append(register_asset(rel))
        bass_lines.append(
            f"<region> sample={rel} pitch_keycenter={root_key} lokey={lokey} hikey={hikey}"
        )

    instruments.append(
        {
            "id": "starter/bass/acoustic-bass",
            "slug": "acoustic-bass",
            "name": "Acoustic Bass",
            "category": "Bass",
            "role": "bass",
            "sfzText": "\n".join(bass_lines) + "\n",
            "requiredAssets": bass_assets,
        }
    )

    # 5. Studio Drum Kit (6 GM-mapped percussive regions with hi-hat choke group)
    drum_defs = [
        ("kick", 36, "samples/studio_drum_kit/kick.wav", "pan=0"),
        ("snare", 38, "samples/studio_drum_kit/snare.wav", "pan=0"),
        ("hat_closed", 42, "samples/studio_drum_kit/hat_closed.wav", "group=1 off_by=1 pan=-25"),
        ("tom", 45, "samples/studio_drum_kit/tom_low.wav", "pan=20"),
        ("hat_open", 46, "samples/studio_drum_kit/hat_open.wav", "group=1 off_by=1 pan=-25"),
        ("crash", 49, "samples/studio_drum_kit/crash.wav", "pan=30"),
    ]
    drum_assets: list[str] = []
    drum_lines = [
        "// CC0-1.0 GM-Mapped Studio Drum Kit",
        "<global>",
        "loop_mode=one_shot",
        "ampeg_release=0.35",
        "",
    ]
    for kind, key_num, rel, extra in drum_defs:
        write_wav_mono(assets_dir / rel, synth_drum(kind))
        drum_assets.append(register_asset(rel))
        drum_lines.append(f"<region> sample={rel} key={key_num} {extra}")

    instruments.append(
        {
            "id": "starter/drums/studio-drum-kit",
            "slug": "studio-drum-kit",
            "name": "Studio Drum Kit",
            "category": "Drums & Percussion",
            "role": "drums",
            "sfzText": "\n".join(drum_lines) + "\n",
            "requiredAssets": drum_assets,
        }
    )

    presets: list[dict[str, Any]] = []
    for inst in instruments:
        sfz_rel = f"{inst['slug']}.sfz"
        sfz_bytes = inst["sfzText"].encode("utf-8")
        (presets_dir / sfz_rel).write_bytes(sfz_bytes)
        (assets_dir / sfz_rel).write_bytes(sfz_bytes)

        presets.append(
            {
                "id": inst["id"],
                "name": inst["name"],
                "source": "cc0-starter-pack",
                "license": "CC0-1.0",
                "category": inst["category"],
                "role": inst["role"],
                "fxpPath": sfz_rel,
                "sfzPath": sfz_rel,
                "sizeBytes": len(sfz_bytes),
                "sha256": sha256_bytes(sfz_bytes),
                "regionCount": inst["sfzText"].count("<region>"),
                "requiredAssets": inst["requiredAssets"],
                "shuffleEligible": True,
            }
        )

    return presets, asset_meta


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(
        description="Generate CC0 multi-region SFZ starter pack and Schema-v1 preset-manifest.json."
    )
    parser.add_argument(
        "--presets-dir",
        type=Path,
        default=root / "presets",
        help="Directory for human-readable .sfz definitions",
    )
    parser.add_argument(
        "--assets-dir",
        type=Path,
        default=root / "build-wasm" / "sfz-pack",
        help="Directory for generated .wav sample files and staged .sfz assets",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=root / "build-wasm" / "preset-manifest.json",
        help="Output path for Schema-v1 preset-manifest.json",
    )
    args = parser.parse_args()

    presets, asset_meta = build_starter_pack(
        args.presets_dir.resolve(), args.assets_dir.resolve()
    )

    role_counts: dict[str, int] = {}
    for p in presets:
        role_counts[p["role"]] = role_counts.get(p["role"], 0) + 1

    manifest = {
        "schemaVersion": 1,
        "engine": "sfizz-wasm-headless",
        "abi": "WEB_INSTRUMENT_ABI_V1",
        "abiCode": "0x46574901",
        "instrumentId": "sfizz-wasm",
        "engineLicense": "BSD-2-Clause",
        "starterPackLicense": "CC0-1.0",
        "memfsRoot": "/sfz",
        "stats": {
            "totalPresets": len(presets),
            "shuffleEligible": len(presets),
            "externalAssetCount": len(asset_meta),
            "roles": dict(sorted(role_counts.items())),
        },
        "assets": dict(sorted(asset_meta.items())),
        "presets": presets,
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(
        f"Wrote {args.output} ({args.output.stat().st_size / 1024:.1f} KB): "
        f"{len(presets)} CC0 SFZ instruments, {len(asset_meta)} .wav sample assets"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
