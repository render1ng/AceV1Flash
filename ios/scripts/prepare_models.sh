#!/usr/bin/env bash
# Converts the released safetensors weights into the four GGUF files the iPad app loads,
# at the sizes that fit an iPad: Q4_K_M language model, Q8_0 drafter, Q8_0 DiT matrices
# (experimental, see ios/tools/quantize_dit.py) and a float16 audio decoder.
#
#   MODELS=/path/to/models LLAMA_CPP=/path/to/patched/llama.cpp QUANTIZE=/path/to/llama-quantize \
#       ios/scripts/prepare_models.sh [OUT_DIR]
#
# MODELS holds lm/, dit/, decoder/ and optionally drafter/ (as `acemusic download` fetches them).
# LLAMA_CPP is the patched llama.cpp tree (ios/build/llama.cpp after build-xcframework.sh, or
# src/cpp/build/_deps/llama-src); install its requirements/requirements-convert_hf_to_gguf.txt
# into the Python that runs this script. QUANTIZE is llama-quantize built from the same tree:
#   cmake -S src/cpp -B src/cpp/build -DLLAMA_BUILD_TOOLS=ON && cmake --build src/cpp/build --target llama-quantize
# Set DIT_F16=1 to keep the DiT in float16 (better tested, about 2 GB more memory).
# Set LM_TYPE=Q8_0 for an 8-bit language model.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
IOS="$(dirname "$HERE")"
ROOT="$(dirname "$IOS")"
: "${MODELS:?set MODELS to the directory with lm/, dit/, decoder/}"
: "${LLAMA_CPP:?set LLAMA_CPP to the patched llama.cpp source tree}"
: "${QUANTIZE:?set QUANTIZE to the llama-quantize executable}"
PYTHON="${PYTHON:-python3}"
LM_TYPE="${LM_TYPE:-Q4_K_M}"
OUT="${1:-$MODELS/ipad}"
WORK="$OUT/.work"
mkdir -p "$OUT" "$WORK"

echo "== language model"
"$PYTHON" "$LLAMA_CPP/convert_hf_to_gguf.py" "$MODELS/lm" --outfile "$WORK/lm-24.gguf" --outtype f16
"$PYTHON" "$ROOT/src/cpp/convert/convert_lm.py" --gguf "$WORK/lm-24.gguf" --lm "$MODELS/lm" --out "$WORK/lm-f16.gguf"
"$QUANTIZE" "$WORK/lm-f16.gguf" "$OUT/lm.gguf" "$LM_TYPE"

if [ -d "$MODELS/drafter" ]; then
    echo "== drafter"
    "$PYTHON" "$LLAMA_CPP/convert_hf_to_gguf.py" "$MODELS/drafter" --target-model-dir "$MODELS/lm" \
        --outfile "$WORK/drafter-f16.gguf"
    "$QUANTIZE" --tensor-type markov_w1=f16 --tensor-type markov_w2=f16 \
        --tensor-type ctx_mix=f16 --tensor-type conf_proj=f16 \
        "$WORK/drafter-f16.gguf" "$OUT/drafter.gguf" Q8_0
fi

echo "== DiT"
if [ "${DIT_F16:-0}" = 1 ]; then
    "$PYTHON" "$ROOT/src/cpp/convert/convert_dit.py" --dit "$MODELS/dit" --out "$OUT/dit.gguf"
else
    "$PYTHON" "$ROOT/src/cpp/convert/convert_dit.py" --dit "$MODELS/dit" --out "$WORK/dit-f16.gguf"
    "$PYTHON" "$IOS/tools/quantize_dit.py" --dit "$WORK/dit-f16.gguf" --out "$OUT/dit.gguf"
fi

echo "== audio decoder"
"$PYTHON" "$ROOT/src/cpp/convert/convert_audio_decoder.py" --decoder "$MODELS/decoder" --out "$OUT/decoder.gguf" --f16

rm -rf "$WORK"

# A manifest the app shows and checks: file names, sizes and SHA-256.
"$PYTHON" - "$OUT" <<'PY'
import hashlib, json, sys
from pathlib import Path
out = Path(sys.argv[1])
files = {}
for name in ("lm.gguf", "drafter.gguf", "dit.gguf", "decoder.gguf"):
    path = out / name
    if not path.exists():
        continue
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 24), b""):
            digest.update(block)
    files[name] = {"bytes": path.stat().st_size, "sha256": digest.hexdigest()}
(out / "manifest.json").write_text(json.dumps({"format": 1, "files": files}, indent=2) + "\n")
for name, info in files.items():
    print(f"{name:14s} {info['bytes'] / 2**30:6.2f} GiB")
PY
echo "Copy $OUT to the iPad (Finder file sharing or the Files app), then choose it in the app."
