# ACE Music V1 Flash for iPad (on-device port)

This folder holds a native version that makes songs on the iPad itself. It drops the desktop design of a Python executor, a Rust service and worker processes, because iOS cannot start processes or run Python. In their place:

```
ios/
├── core/                 C++ core library (in-process; models in memory, a C API)
│   ├── include/acemusic.h    C API that Swift calls
│   ├── src/text.*            port of contract.py · conditions.py · stage helpers (plan YAML, ABC, conditions)
│   ├── src/timeline.*        port of timeline.py (streaming windows, crossfade)
│   ├── src/lm_engine.*       acemusic-lm.cpp turned into a library (looped LM + DSpark drafter + Markov head)
│   ├── src/audio_engine.*    acemusic-audio turned into a library (DiT + audio decoder, ggml)
│   ├── src/generator.*       port of run_stages · pipeline (plan → ABC → music tokens → DiT → decoder)
│   ├── tests/                Python golden values, fake-model pipeline tests, C API tests
│   └── tools/acemusic-ios-cli.c   desktop command for testing with real models
├── scripts/
│   ├── build-xcframework.sh  builds AceMusicCore.xcframework (device + simulator, Metal)
│   └── prepare_models.sh     safetensors → iPad GGUF (Q4 LM, Q8 drafter/DiT, F16 decoder)
├── tools/quantize_dit.py     Q8_0 quantization of the DiT's linear layers (experimental)
└── app/                      SwiftUI iPad app (XcodeGen project.yml)
```

The desktop C++ backend's model code (`src/cpp/src/*.h`, `src/cpp/llama.patch`) is used unchanged. Only the code around it has been rewritten for iOS.

## Ported and not ported

| Feature | iPad |
| --- | --- |
| Text → plan → ABC score → music tokens → audio | ✅ |
| Streaming (play while the song is made, 256 + 512 frame windows) | ✅ |
| Given fields (bpm, duration, key, metre), plan retry (up to 5 times) | ✅ |
| Given ABC score (`score`) | ✅ (C API; no app screen) |
| DSpark speculative decoding, loop depth 1–3 | ✅ |
| Staged loading (one model set in memory at a time) | ✅ |
| Lyric language detection | NaturalLanguage (replaces py3langid) + script heuristic |
| Resume, retake, extend, repaint | ❌ |
| Audio upload covers (SheetSage2) | ❌ |
| Several songs at once (batching) | ❌ (one song at a time) |
| Cover art generation, web page, HTTP API | ❌ |

## Memory: what fits

| Part | Approximate size |
| --- | --- |
| Language model Q4_K_M (2B, looped) | ~1.5 GB weights + KV cache (16k context ~1 GB) |
| DSpark drafter Q8_0 | ~0.3 GB |
| DiT Q8_0 (2B) | ~2.3 GB (F16 is ~4.3 GB) |
| Audio decoder F16 | ~0.6 GB |

These are estimates from file sizes, not measurements on an iPad.

- **M-series iPad Pro / Air with 8 GB**: turn on "staged loading" (the default). Streaming playback starts only after the language model finishes, but the language model and the audio models are never in memory together.
- **iPad Pro with 16 GB**: you can turn staged loading off to play while the song is made.
- The app requests the `increased-memory-limit` and `extended-virtual-addressing` entitlements. Without them iOS limits an app to about half of memory.
- On a memory warning the app unloads its models when no song is running.

## Building on a Mac

You need a Mac with Apple silicon, Xcode 15 or newer, CMake (`brew install cmake ninja xcodegen`) and Python 3.10 or newer.

### 1. Prepare the models (once, on a Mac or desktop)

```sh
# Weights: acemusic download, or the release safetensors (lm/, dit/, decoder/, drafter/)
export MODELS=~/acemusic-models
# The patched llama.cpp and llama-quantize
cmake -S src/cpp -B src/cpp/build -DLLAMA_BUILD_TOOLS=ON
cmake --build src/cpp/build -j --target llama-quantize
export LLAMA_CPP=$PWD/src/cpp/build/_deps/llama-src
export QUANTIZE=$PWD/src/cpp/build/bin/llama-quantize
python3 -m venv .convert && . .convert/bin/activate
pip install -r "$LLAMA_CPP/requirements/requirements-convert_hf_to_gguf.txt" safetensors numpy gguf
ios/scripts/prepare_models.sh ~/acemusic-ipad    # lm.gguf dit.gguf decoder.gguf drafter.gguf manifest.json
```

`DIT_F16=1` keeps the DiT in F16, which is safer for quality and needs about 2 GB more. `LM_TYPE=Q8_0` makes an 8-bit language model.

### 2. Check on the Mac first (recommended)

Run the same core with Metal on the Mac to confirm that the models and the code work:

```sh
cmake -S ios/core -B build-core -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build-core -j
ctest --test-dir build-core          # golden, C API and pipeline tests, no models needed
./build-core/acemusic-ios-cli --lm ~/acemusic-ipad/lm.gguf --dit ~/acemusic-ipad/dit.gguf \
    --decoder ~/acemusic-ipad/decoder.gguf --drafter ~/acemusic-ipad/drafter.gguf \
    --staged --seed 42 --duration 30 -o test.wav "dreamy synth-pop, female vocals"
```

To compare with the original, make the same seed and options with the desktop `acemusic` (C++ backend) and listen to both, or compare the latents' SNR.

### 3. Build the xcframework

```sh
ios/scripts/build-xcframework.sh     # → ios/build/AceMusicCore.xcframework
```

### 4. Build the app

```sh
cd ios/app && xcodegen               # → AceMusic.xcodeproj
open AceMusic.xcodeproj
```

In Xcode, choose your Team under Signing & Capabilities. The bundle id `com.example.acemusic.app` needs changing too. The increased-memory-limit entitlement is available to ordinary developer accounts. Run it on the iPad with a Release build; a Debug build is much slower.

### 5. Put the models on the iPad

- Connect the iPad to the Mac, open Finder → iPad → Files → ACE Music, then drag the four `.gguf` files into the `Models` folder, or
- copy the folder into Files and use the app's **Settings · Models → Import model folder**.

## State of verification

Checked here (Linux, CPU):

- The core library builds against the patched llama.cpp.
- `acemusic-core-test`: text processing (plan YAML parsing, ABC prefix, conditions, timeline crossfade and so on) compared with **values generated by the original Python** (`tests/make_golden.py`).
- `acemusic-pipeline-test`: the whole pipeline with fake models. It covers streaming, staged mode, whole-song rendering, retry seeds, cancel and a given score.
- `acemusic-capi-test`: the C API's defaults and error paths.
- `quantize_dit.py`: Q8_0 conversion error and preserved metadata on a synthetic GGUF.

**Not checked here, to do on a Mac:**

- The iOS build itself (Xcode, the xcframework, the Swift code; no Swift compiler was available here)
- Running on Metal, speed, real memory use
- Song quality with real models, quality of the Q8_0 DiT
- The patched llama.cpp's Metal kernels on iOS

Common problems:

- `failed to load model`: check that the GGUF came from this repository's patched converter (`convert_lm.py`).
- The app is killed while loading: confirm the entitlements are applied and that staged loading is on.
- The drafter does not match: an error tells you the drafter and language model are incompatible. Turn the drafter off in settings or reconvert it.
