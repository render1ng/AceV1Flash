# Moore Threads GPUs (MUSA)

English · [简体中文](i18n/zh/docs/MUSA.md) · [日本語](i18n/ja/docs/MUSA.md) · [한국어](i18n/ko/docs/MUSA.md)

MUSA is Moore Threads' compute platform. This page prepares a MUSA environment for ACE Music V1 Flash on Linux x86-64: PyTorch's MUSA build, vLLM's MUSA build, the MATE operator library and this package. It was checked on an MTT S5000 (80 GB) with MUSA SDK 5.2.0, CPython 3.12, PyTorch 2.13 and vLLM 0.32.

Nothing here uses uv, and there is no lock file to follow: the MUSA wheels come from Moore Threads' own package index and are pinned to one Python version, so they are installed with pip into a virtual environment you own.

The service does not prepare this environment for you. `acemusic setup` installs the locked NVIDIA CUDA environment and stops on a Moore Threads card, naming this page; `acemusic hardware` shows the card and says the same. Prepare the environment below, then point `ACEMUSIC_PYTHON` at its interpreter.

Two things decide how the card is used:

- **Precision.** bfloat16 has the best support on this platform and is what this page was checked with. FP8 also runs and is smaller, through the block-scaled path. INT4 is not supported on an MTT S5000: it decodes at about half the FP8 rate.
- **Backend.** The language model runs in vLLM's MUSA build and the DiT and audio decoder in PyTorch, both on the same card. The released DSpark drafter in `drafter/` is used by default. Nothing is converted to GGUF and no C++ program is needed.

## What you need

The versions this page was checked with. Keep the PyTorch pair, `torchvision`/`torchaudio` and the MATE pair from the same release family.

| Component | Version used here |
| --- | --- |
| GPU and driver | MTT S5000, 80 GB; `mthreads-gmi` 2.4.2, driver 5.2.0 |
| OS | Ubuntu 22.04, x86-64 |
| Python | CPython 3.12 |
| MUSA SDK | 5.2.0 |
| PyTorch | `torch` and `torch_musa` 2.13.0.post1+musa5.2.0 |
| Vision and audio | `torchvision` 0.28.0.post1, `torchaudio` 2.11.0.post2, both `+musa5.2.0` |
| torchada | 0.1.117 |
| Triton | 3.6.0 |
| vLLM | 0.32.0, from `vllm-musa` 0.32.0-dev |
| MATE | `mate` and `mate-mubin` 0.2.8.post2 |
| DiT gated delta rule | `flash-linear-attention` 0.6.1 |
| DiT convolution (optional) | `causal_conv1d` 1.7.0 |

About 13 GB of disk for the models, plus the environment.

## 1. MUSA SDK 5.2.0

Install the driver, the toolkit and muDNN as Moore Threads' [installation guide](https://docs.mthreads.com/musa-sdk/version-5.2.0/install_guide) describes. With the APT source configured, the packages are:

```sh
sudo apt install mthreads-driver musa-toolkit mudnn
sudo usermod -aG render,video "$USER"
sudo reboot
```

After the reboot, check that the driver and the toolkit answer, and that `MUSA_HOME` and the library path are set:

```sh
mthreads-gmi
musa_version_query
echo "$MUSA_HOME" "$LD_LIBRARY_PATH"
```

`mthreads-gmi` prints the card, the driver version and the total card memory. `acemusic hardware` finds the card through the driver's own entries under `/sys/class/drm`, and the benchmark reads its memory samples and driver version from `mthreads-gmi`.

To use only some of several cards, set `MUSA_VISIBLE_DEVICES` before starting the service, as in the [installation guide](https://docs.mthreads.com/musa-sdk/version-5.2.0/install_guide#5-%E9%85%8D%E7%BD%AE%E5%85%B6%E4%BB%96%E9%80%89%E9%A1%B9). The model processes inherit it from the service's shell.

## 2. A CPython 3.12 environment

The MUSA PyTorch wheels are published for CPython 3.12 only. Create the environment with 3.12 and activate it, so that every command below, and later the service, use the same interpreter:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

Activating matters for more than `pip`: torchada builds a small extension on first import and needs `ninja` and a compiler on `PATH`, which an activated environment has.

## 3. PyTorch, Triton and torchada

Install the MUSA wheels from Moore Threads' index. Use that index alone for this step, and install without dependencies: the same package names exist on public PyPI as unrelated CUDA projects, and an unpinned `torch` would resolve to one of them.

```sh
export MUSA_PIP_INDEX_URL=https://dl.mthreads.com/repo/api/pypi/pypi/simple

python -m pip install --no-deps --index-url "${MUSA_PIP_INDEX_URL}" \
  torch==2.13.0.post1+musa5.2.0 torch_musa==2.13.0.post1+musa5.2.0 \
  torchvision==0.28.0.post1+musa5.2.0 torchaudio==2.11.0.post2+musa5.2.0

python -m pip uninstall -y triton
python -m pip install --index-url "${MUSA_PIP_INDEX_URL}" triton==3.6.0
```

The MUSA Triton is published under the name `triton`, so a CUDA Triton has to be removed first. `vllm-musa`'s `requirements/musa_private.txt` pins the Triton build its release was assembled with; follow that file when it names a different version. `torchada` is an ordinary public package; it is what lets this code base's CUDA calls reach a MUSA device:

```sh
python -m pip install --index-url https://pypi.org/simple \
  torchada==0.1.117 ninja "setuptools>=80.10.2,<81"
```

## 4. vLLM for MUSA

Clone the matching branch of [vllm-musa](https://github.com/MooreThreads/vllm-musa) and install its MUSA dependencies first, then the ordinary build dependencies, then the engine itself. The order matters: `setup.py` resolves the MUSA stack while it builds.

```sh
git clone --branch v0.32.0-dev --single-branch https://github.com/MooreThreads/vllm-musa.git
cd vllm-musa

export MUSA_PIP_INDEX_URL=https://dl.mthreads.com/repo/api/pypi/pypi/simple
export PYPI_INDEX_URL=https://pypi.org/simple

python -m pip install --no-deps --index-url "${MUSA_PIP_INDEX_URL}" -r requirements/musa_private.txt
python -m pip install --index-url "${PYPI_INDEX_URL}" -r requirements/build.txt -r requirements/common.txt
python -m pip install --index-url "${MUSA_PIP_INDEX_URL}" --extra-index-url "${PYPI_INDEX_URL}" -r requirements/musa_private.txt
python -m pip install . --no-build-isolation -v
```

The build fetches its pinned upstream commits from GitHub, through `https://gh-proxy.org/` by default; `VLLM_MUSA_GIT_PROXY=0` fetches from GitHub directly. `requirements/musa_private.txt` is the authority on which MUSA wheels a release expects.

## 5. MATE

The DiT and the language model dispatch some attention and GEMM work to [MATE](https://mate-docs.mthreads.com/latest/install.html), which ships prebuilt kernels through `mate-mubin`. Install both from the MUSA index:

```sh
python -m pip install --index-url "${MUSA_PIP_INDEX_URL}" mate mate-mubin
mate check
```

`mate download-mubin` fetches the whole kernel payload for an offline host; `mate install-mubin-wheel` installs the wheel matching the running MATE version. Without either, MATE downloads the kernel objects it needs on first use.

## 6. This package

Install this project from its source directory, without dependencies, and then add the pure-Python ones. `--no-deps` keeps pip from replacing the MUSA stack: this package declares `numpy>=2.3`, `scipy>=1.18` and `py3langid>=0.3`, while the MUSA environment carries older numeric builds that the wheels were made for.

```sh
python -m pip install --no-deps --no-build-isolation -e .

python -m pip install --index-url https://pypi.org/simple \
  pyyaml soundfile tinytag loguru "transformers>=5.20" "safetensors>=0.8" "py3langid>=0.3,<0.4"

python -m pip install --index-url https://pypi.org/simple \
  "flash-linear-attention>=0.6,<0.7" "compressed-tensors>=0.17"
```

`flash-linear-attention` carries the Triton kernel for the DiT's gated delta rule; `compressed-tensors` is needed to load a quantized language model, and vLLM installs it too.

`causal_conv1d` is optional and speeds up the DiT's convolution and the language model's short convolution; without it both run the slower PyTorch path. Its MUSA build is published in its own repository: [xushengyuan/causal-conv1d-musa](https://github.com/xushengyuan/causal-conv1d-musa).

Nothing else from the `pytorch` extra is needed: PyTorch is already installed, and the `vllm` extra must not be used, since it would install a CUDA build over the MUSA one.

## 7. Check the stack

Run these four checks in the activated environment. The first prints the MUSA runtime, the second proves that `torch.cuda` now points at the MUSA device, the third loads the compatibility layer this package installs, and the fourth reports the vLLM platform.

```sh
python -c "import torch, torch_musa; print(torch.__version__, torch_musa.__version__, torch.musa.is_available())"

python -c "from acemusic.host.accelerator import enable_gpu_compatibility; print(enable_gpu_compatibility()); import torch; print(torch.cuda.get_device_name(0), torch.device('cuda').type)"

python -c "from vllm.platforms import current_platform; print(current_platform.is_musa(), current_platform.get_device_capability())"

python -c "from vllm_musa import musa_platform_plugin; print('MUSA plugin loaded')"
```

`enable_gpu_compatibility()` returning `True` and `torch.device('cuda').type` printing `musa` are the expected answers; the code base asks `is_gpu_type()` rather than comparing with `"cuda"`, so both spellings take the same path.

## 8. Build and run

Build the program with Rust, as on any other machine, and start the service with the interpreter from step 2. The service starts vLLM and PyTorch on this card by itself, and uses the released DSpark drafter in `drafter/` when it is installed — the configuration the speed measurements used. The KV cache and the memory share are not chosen for this card, so pass them:

```sh
cargo build --release --locked

export ACEMUSIC_PYTHON="$PWD/.venv/bin/python"
export MUSA_VISIBLE_DEVICES=0

./target/release/acemusic service start --models /path/to/models --out /path/to/songs \
  --gpu-memory-utilization 0.5 --kv-cache-memory-bytes 4294967296
```

`--gpu-memory-utilization` and `--kv-cache-memory-bytes` size vLLM against the DiT and decoder that share the card; the values above suit an 80 GB card holding one song at a time. The DiT and the decoder run through the same CUDA code paths as on an NVIDIA GPU, without a separate setting.

`--drafter DIR` selects another draft model; `ACEMUSIC_AUTO_CONFIG=0` leaves every choice to you, including whether the drafter is used. The service's log line names the drafter it applied.

`acemusic hardware` lists the card and names the steps below; `acemusic setup` refuses on purpose and points here.

To run the language model alone from Python, `python -m acemusic.generate` uses vLLM when it imports; add `--drafter /path/to/models/drafter` there, since only the service adds it by default. `acemusic service start` and `acemusic serve` need the same `--backend pytorch --lm-backend vllm` only when automatic configuration is off.

## 9. Precision

bfloat16 is the best-supported precision here: `lm/` holds the released weights, no conversion is needed, and it is the configuration this page was checked with. Use it unless the footprint forces something smaller.

FP8 also runs and is smaller and faster, through the block-scaled path. Convert a checkpoint with the same tool as on other platforms: `--fp8-block` writes float8 weights with one scale per 128×128 tile and dynamic per-token scales, the layout the MUSA GEMM path reads; projections smaller than one tile row stay bfloat16.

```sh
python src/tools/quantize_lm.py --source /path/to/lm --out /path/to/models/lm-fp8 --fp8-block
```

Then start the service with `--precision fp8`, or with `--target /path/to/models/lm-fp8`. A quantized checkpoint is loaded as quantized: the language-model plugin lowers vLLM's capability gate to the number this card reports, so the compressed checkpoint reaches the FP8 kernels instead of being dequantized to bfloat16 in memory. FP8 support is newer than the bfloat16 path on this platform, so measure it on your songs instead of assuming the saving.

INT4 (`lm-int4`) is not supported on an MTT S5000: it loads through the Triton W4A16 kernel, but the 4-bit path unpacks every nibble in Triton and multiplies in BF16, so it decodes at about half the FP8 rate.

## 10. What the code does on this card

These are the places where the code base treats MUSA separately; nothing else is device-specific.

- `acemusic/host/accelerator.py` imports `torch_musa` and `torchada` before the first `import torch` in every plain-PyTorch worker, and sets `TORCHADA_FORCE_CUDA_AVAILABLE=1` so that `torch.cuda.is_available()` answers as it does on CUDA. The vLLM worker does not: vLLM's MUSA build activates the device through its own platform plugin.
- `is_gpu_type()` accepts both `cuda` and `musa`, so the float16 audio decoder, low-VRAM mode, compilation, the DiT kernels and the graph capture all keep their CUDA behaviour.
- The DiT's gated delta rule is capped to 16-token chunks, the size flash-linear-attention computes correctly here.
- TorchInductor stays off for the audio decoder unless `ACEMUSIC_COMPILE=1`.
- The vLLM worker sets the environment Moore Threads' build expects, including a spawned worker process, and leaves `VLLM_PLUGINS` alone so that this project's plugin is not dropped.
- `daemon/launch.rs` starts vLLM and PyTorch explicitly on this card and adds `--drafter MODELS/drafter` when that folder holds the released drafter, so no plan row is needed for the default configuration. `acemusic hardware` reports that no plan is measured for the card.
- `acemusic/profile` recognises the platform, reads the driver through `mthreads-gmi`, and understands `MUSA_VISIBLE_DEVICES`.

Measured throughput and memory for the three precisions, and the 4-song speed row with the drafter, are in the [backend README](../acemusic/backend/README.md#run-the-pytorch-and-vllm-backends) and [Results](RESULTS.md#speed).

## 11. Troubleshooting

- **`Failed to load torchada C++ ops: Ninja is required`.** The environment is not activated, so `ninja` is not on `PATH`. Activate it, or `python -m pip install ninja`. Without the extension torchada still redirects the device, so this is a warning rather than a fault.
- **`torch.device('cuda').type` prints `musa`.** This is correct: torchada maps the CUDA spelling onto the MUSA device, which is why the code asks `is_gpu_type()`.
- **`acemusic hardware` recommends no plan, `acemusic setup` refuses.** Both are intended on this card: the environment is prepared here, and the service still starts vLLM and PyTorch and uses `drafter/` by default. Follow this page and pass the memory flags from step 8.
- **The service starts on the wrong device.** Export `MUSA_VISIBLE_DEVICES` in the shell that starts the service; the model processes inherit it.
- **vLLM cannot find this project's plugin.** `VLLM_PLUGINS` must stay unset: this project appends its own plugin to the allowlist, and a value written by hand can drop either it or the platform's plugins.
- **The first song is slow.** The first run compiles Triton and MATE kernels for this card; later runs read their caches.
