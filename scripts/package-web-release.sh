#!/usr/bin/env bash
# Packages the headless sfizz WebAssembly build and its CC0 SFZ starter pack into a deterministic web release bundle.
#
#   scripts/package-web-release.sh <version> [out-dir]

set -euo pipefail

VERSION="${1:?usage: package-web-release.sh <version> [out-dir]}"
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_TARGET="${2:-${ROOT_DIR}/dist-web}"
mkdir -p "${OUT_TARGET}"
OUT_DIR="$(cd "${OUT_TARGET}" && pwd)"
BUILD_DIR="${BUILD_DIR:-${ROOT_DIR}/build-wasm}"
NAME="sfizz-web-${VERSION}"
STAGE="${OUT_DIR}/${NAME}"

for f in sfizz_headless.mjs sfizz_headless.wasm sfizz_headless.worklet.mjs; do
  [ -f "${BUILD_DIR}/${f}" ] || { echo "missing ${BUILD_DIR}/${f}: run scripts/build-wasm.sh first" >&2; exit 1; }
done

rm -rf "${STAGE}"
mkdir -p "${STAGE}/plugins" "${STAGE}/patches"
cp "${BUILD_DIR}"/sfizz_headless.{mjs,wasm,worklet.mjs} "${STAGE}/plugins/"

python3 "${ROOT_DIR}/scripts/build_preset_manifest.py" \
  --presets-dir "${ROOT_DIR}/presets" \
  --assets-dir "${BUILD_DIR}/sfz-pack" \
  --output "${STAGE}/patches/preset-manifest.json"

python3 - "${STAGE}/patches" "${BUILD_DIR}/sfz-pack" <<'EOF'
import hashlib, json, os, shutil, sys

dest, data = sys.argv[1], sys.argv[2]
with open(os.path.join(dest, "preset-manifest.json"), encoding="utf-8") as f:
    m = json.load(f)

files = {}
for p in m["presets"]:
    rel_patch = p.get("fxpPath") or p.get("sfzPath")
    files[rel_patch] = p["sha256"]
    for a in p.get("requiredAssets", []):
        files[a] = m["assets"][a]["sha256"]

for rel, want in sorted(files.items()):
    if os.path.isabs(rel) or ".." in rel.split("/"):
        sys.exit(f"unsafe path in manifest: {rel}")
    src = os.path.join(data, rel)
    with open(src, "rb") as f:
        got = hashlib.sha256(f.read()).hexdigest()
    if got != want:
        sys.exit(f"hash mismatch for {rel}: manifest {want}, file {got}")
    out = os.path.join(dest, rel)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    shutil.copyfile(src, out)
print(f"copied {len(files)} verified SFZ + sample files ({len(m['presets'])} presets)")
EOF

cp "${ROOT_DIR}/LICENSE" "${STAGE}/LICENSE"
COMMIT="$(git -C "${ROOT_DIR}" rev-parse HEAD 2>/dev/null || echo unknown)"
EMCC="$(emcc --version 2>/dev/null | head -1 || echo unknown)"
cat > "${STAGE}/SOURCE.md" <<EOF
# sfizz-web ${VERSION}

Headless WebAssembly build of sfizz (BSD-2-Clause) with a deterministic CC0-1.0 multi-region SFZ starter pack.
Copyright SFZTools and contributors. Independent WebAssembly build by Signals & Sorcery.

- Source: https://github.com/signalsandsorcery/sfizz-wasm-headless/tree/${COMMIT}
- Commit: ${COMMIT}
- Compiler: ${EMCC}

Rebuild from that commit:

    ./scripts/build-wasm.sh
    ./scripts/package-web-release.sh ${VERSION}
EOF

(cd "${STAGE}" && find . -type f ! -name SHA256SUMS -print0 | LC_ALL=C sort -z | xargs -0 sha256sum > SHA256SUMS)
tar --sort=name --owner=0 --group=0 --numeric-owner --mtime='@0' -C "${OUT_DIR}" -czf "${OUT_DIR}/${NAME}.tar.gz" "${NAME}"
(cd "${OUT_DIR}" && sha256sum "${NAME}.tar.gz" > "${NAME}.tar.gz.sha256")
echo "${OUT_DIR}/${NAME}.tar.gz"
