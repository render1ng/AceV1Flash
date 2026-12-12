# 摩尔线程 GPU（MUSA）

[English](../../../MUSA.md) · 简体中文 · [日本語](../../ja/docs/MUSA.md) · [한국어](../../ko/docs/MUSA.md)

MUSA 是摩尔线程的计算平台。本页介绍如何在 Linux x86-64 上为 ACE Music V1 Flash 准备 MUSA 环境：PyTorch 的 MUSA 构建、vLLM 的 MUSA 构建、MATE 算子库和本软件包。验证环境为 MTT S5000（80 GB）、MUSA SDK 5.2.0、CPython 3.12、PyTorch 2.13 和 vLLM 0.32。

本页不使用 uv，也没有锁文件可循：MUSA 的 wheel 包来自摩尔线程自己的软件源，只针对一个 Python 版本发布，因此用 pip 安装到你自己的虚拟环境中。

服务不会替你准备这个环境。`acemusic setup` 安装的是锁定版本的 NVIDIA CUDA 环境，遇到摩尔线程显卡时会停止并指向本页；`acemusic hardware` 会显示该显卡，并给出同样的说明。请先按下文准备环境，再把 `ACEMUSIC_PYTHON` 指向该解释器。

有两件事决定这张卡怎么用：

- **精度。** 目前 bfloat16 在这张卡上支持最好，本页也就是用它验证的。FP8 也能运行，通过分块缩放路径，体积更小。MTT S5000 不支持 INT4：它的解码速度约为 FP8 的一半。
- **后端。** 语言模型运行在 vLLM 的 MUSA 构建中，DiT 和音频解码器运行在 PyTorch 中，两者共用同一张卡。默认使用 `drafter/` 中发布的 DSpark 草稿模型。不需要转换为 GGUF，也不需要 C++ 程序。

## 运行要求

下表是本页验证时使用的版本。请让 PyTorch 的两个包、`torchvision`／`torchaudio` 以及 MATE 的两个包来自同一个发布系列。

| 组件 | 本页使用的版本 |
| --- | --- |
| 显卡与驱动 | MTT S5000，80 GB；`mthreads-gmi` 2.4.2，驱动 5.2.0 |
| 操作系统 | Ubuntu 22.04，x86-64 |
| Python | CPython 3.12 |
| MUSA SDK | 5.2.0 |
| PyTorch | `torch` 和 `torch_musa` 2.13.0.post1+musa5.2.0 |
| 视觉与音频 | `torchvision` 0.28.0.post1、`torchaudio` 2.11.0.post2，均为 `+musa5.2.0` |
| torchada | 0.1.117 |
| Triton | 3.6.0 |
| vLLM | 0.32.0，来自 `vllm-musa` 0.32.0-dev |
| MATE | `mate` 和 `mate-mubin` 0.2.8.post2 |
| DiT 门控 delta 规则 | `flash-linear-attention` 0.6.1 |
| DiT 卷积（可选） | `causal_conv1d` 1.7.0 |

模型约占 13 GB 磁盘空间，此外还需为环境预留空间。

## 1. 安装 MUSA SDK 5.2.0

按摩尔线程的[安装指南](https://docs.mthreads.com/musa-sdk/version-5.2.0/install_guide)安装驱动、工具包和 muDNN。配置好 APT 源后，软件包为：

```sh
sudo apt install mthreads-driver musa-toolkit mudnn
sudo usermod -aG render,video "$USER"
sudo reboot
```

重启后确认驱动和工具包可用，并确认 `MUSA_HOME` 与库路径已设置：

```sh
mthreads-gmi
musa_version_query
echo "$MUSA_HOME" "$LD_LIBRARY_PATH"
```

`mthreads-gmi` 会显示显卡型号、驱动版本和显存总量。`acemusic hardware` 通过驱动在 `/sys/class/drm` 下的条目识别显卡，而基准测试的内存采样和驱动版本则来自 `mthreads-gmi`。

如果多张卡中只使用其中几张，请在启动服务前设置 `MUSA_VISIBLE_DEVICES`，参见[安装指南](https://docs.mthreads.com/musa-sdk/version-5.2.0/install_guide#5-%E9%85%8D%E7%BD%AE%E5%85%B6%E4%BB%96%E9%80%89%E9%A1%B9)。模型进程会从服务的 shell 继承该变量。

## 2. 创建 CPython 3.12 环境

MUSA 的 PyTorch wheel 包只针对 CPython 3.12 发布。请用 3.12 创建环境并激活，使下文每条命令以及之后的服务都使用同一个解释器：

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

激活不只是为了 `pip`：torchada 首次导入时会构建一个小扩展，需要 `PATH` 上有 `ninja` 和编译器，而激活后的环境具备这两者。

## 3. 安装 PyTorch、Triton 和 torchada

从摩尔线程的软件源安装 MUSA 的 wheel 包。这一步只使用该源，并且不带依赖安装：同样的包名在公共 PyPI 上是无关的 CUDA 项目，未固定版本的 `torch` 会解析到其中之一。

```sh
export MUSA_PIP_INDEX_URL=https://dl.mthreads.com/repo/api/pypi/pypi/simple

python -m pip install --no-deps --index-url "${MUSA_PIP_INDEX_URL}" \
  torch==2.13.0.post1+musa5.2.0 torch_musa==2.13.0.post1+musa5.2.0 \
  torchvision==0.28.0.post1+musa5.2.0 torchaudio==2.11.0.post2+musa5.2.0

python -m pip uninstall -y triton
python -m pip install --index-url "${MUSA_PIP_INDEX_URL}" triton==3.6.0
```

MUSA 版 Triton 以 `triton` 为包名发布，因此必须先卸载 CUDA 版 Triton。`vllm-musa` 的 `requirements/musa_private.txt` 固定了其发布版构建时使用的 Triton 版本，如果那里写的是别的版本，请以该文件为准。`torchada` 是普通的公共软件包；正是它让本代码库中的 CUDA 调用能作用到 MUSA 设备：

```sh
python -m pip install --index-url https://pypi.org/simple \
  torchada==0.1.117 ninja "setuptools>=80.10.2,<81"
```

## 4. 安装适用于 MUSA 的 vLLM

克隆 [vllm-musa](https://github.com/MooreThreads/vllm-musa) 对应分支，先安装它的 MUSA 依赖，再安装常规构建依赖，最后安装引擎本身。顺序很重要：`setup.py` 在构建过程中会解析 MUSA 版本栈。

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

构建会从 GitHub 拉取固定的上游提交，默认经 `https://gh-proxy.org/` 转发；设置 `VLLM_MUSA_GIT_PROXY=0` 可直连 GitHub。某个发布版需要哪些 MUSA wheel 包，以 `requirements/musa_private.txt` 为准。

## 5. 安装 MATE

DiT 和语言模型会把部分注意力和 GEMM 计算交给 [MATE](https://mate-docs.mthreads.com/latest/install.html)，它通过 `mate-mubin` 提供预编译内核。请从 MUSA 软件源安装这两个包：

```sh
python -m pip install --index-url "${MUSA_PIP_INDEX_URL}" mate mate-mubin
mate check
```

`mate download-mubin` 可为离线机器预先下载全部内核产物；`mate install-mubin-wheel` 安装与当前 MATE 版本匹配的 wheel 包。两者都没有时，MATE 会在首次使用时按需下载内核对象。

## 6. 安装本软件包

先不带依赖安装本项目的源码目录，再手动补上纯 Python 依赖。`--no-deps` 可避免 pip 替换 MUSA 版本栈：本软件包声明 `numpy>=2.3`、`scipy>=1.18` 和 `py3langid>=0.3`，而 MUSA 环境携带的是 wheel 包所针对的较旧数值库版本。

```sh
python -m pip install --no-deps --no-build-isolation -e .

python -m pip install --index-url https://pypi.org/simple \
  pyyaml soundfile tinytag loguru "transformers>=5.20" "safetensors>=0.8" "py3langid>=0.3,<0.4"

python -m pip install --index-url https://pypi.org/simple \
  "flash-linear-attention>=0.6,<0.7" "compressed-tensors>=0.17"
```

`flash-linear-attention` 提供 DiT 门控 delta 规则的 Triton 内核；`compressed-tensors` 用于加载量化语言模型，vLLM 也会安装它。

`causal_conv1d` 是可选项，可加速 DiT 的卷积和语言模型的短卷积；没有它时两者走较慢的 PyTorch 路径。它的 MUSA 构建在独立仓库发布：[xushengyuan/causal-conv1d-musa](https://github.com/xushengyuan/causal-conv1d-musa)。

`pytorch` 额外项中的其他内容都不需要：PyTorch 已经安装，并且不能使用 `vllm` 额外项，因为它会在 MUSA 构建之上安装 CUDA 构建。

## 7. 验证环境

在已激活的环境中运行下面四项检查。第一项显示 MUSA 运行时；第二项证明 `torch.cuda` 现已指向 MUSA 设备；第三项加载本软件包提供的兼容层；第四项报告 vLLM 平台。

```sh
python -c "import torch, torch_musa; print(torch.__version__, torch_musa.__version__, torch.musa.is_available())"

python -c "from acemusic.host.accelerator import enable_gpu_compatibility; print(enable_gpu_compatibility()); import torch; print(torch.cuda.get_device_name(0), torch.device('cuda').type)"

python -c "from vllm.platforms import current_platform; print(current_platform.is_musa(), current_platform.get_device_capability())"

python -c "from vllm_musa import musa_platform_plugin; print('MUSA plugin loaded')"
```

预期结果是 `enable_gpu_compatibility()` 返回 `True`，且 `torch.device('cuda').type` 输出 `musa`；代码库使用 `is_gpu_type()` 判断而不是与 `"cuda"` 比较，因此两种写法走同一条路径。

## 8. 构建并运行

和在其他机器上一样用 Rust 构建程序，然后用第 2 步的解释器启动服务。在这张卡上，服务会自行选择 vLLM 和 PyTorch，并在 `drafter/` 存在时使用其中发布的 DSpark 草稿模型——即测速时使用的配置。这张卡不会为你选择 KV 缓存和显存占比，请自行传入：

```sh
cargo build --release --locked

export ACEMUSIC_PYTHON="$PWD/.venv/bin/python"
export MUSA_VISIBLE_DEVICES=0

./target/release/acemusic service start --models /path/to/models --out /path/to/songs \
  --gpu-memory-utilization 0.5 --kv-cache-memory-bytes 4294967296
```

`--gpu-memory-utilization` 和 `--kv-cache-memory-bytes` 决定与 DiT、解码器共用显卡时 vLLM 的规模；上面的取值适合一次只生成一首歌的 80 GB 显卡。DiT 和解码器走与 NVIDIA GPU 相同的 CUDA 代码路径，无需额外设置。

`--drafter DIR` 可选择其他草稿模型；`ACEMUSIC_AUTO_CONFIG=0` 会把所有选择交回给你，包括是否使用草稿模型。服务日志会写明实际启用的草稿模型。

`acemusic hardware` 会列出显卡，并指向本页的步骤；`acemusic setup` 会按设计拒绝执行并指向本页。

若只想在 Python 中运行语言模型，`python -m acemusic.generate` 在能导入 vLLM 时会使用它；草稿模型需自行加上 `--drafter /path/to/models/drafter`，因为只有服务会默认启用。对 `acemusic service start` 和 `acemusic serve` 仅在关闭自动配置时才需要 `--backend pytorch --lm-backend vllm`。

## 9. 精度

目前这里支持最好的精度是 bfloat16：`lm/` 存放发布权重，无需转换，本页也就是用它验证的。除非显存不够，否则请用它。

FP8 也能运行，通过分块缩放路径，体积更小、速度更快。用与其他平台相同的工具转换检查点：`--fp8-block` 写出 float8 权重，每 128×128 的块一个缩放系数，并按 token 动态计算激活缩放，这正是 MUSA 的 GEMM 路径所读取的布局；不足一行块的投影保持 bfloat16。

```sh
python src/tools/quantize_lm.py --source /path/to/lm --out /path/to/models/lm-fp8 --fp8-block
```

然后用 `--precision fp8` 启动服务，或使用 `--target /path/to/models/lm-fp8`。量化检查点会按量化方式加载：语言模型插件把 vLLM 的能力门槛降到这张卡上报的数值，因此压缩检查点会进入 FP8 内核，而不是在显存中被反量化为 bfloat16。FP8 在这张卡上的支持比 bfloat16 路径新，因此请用自己的歌曲实测，而不要直接假定它会更快。

MTT S5000 不支持 INT4（`lm-int4`）：它能通过 Triton 的 W4A16 内核加载，但 4 位路径在 Triton 中逐个解包半字节并以 BF16 相乘，解码速度约为 FP8 的一半。

## 10. 代码在这张卡上的特殊处理

以下是代码库针对 MUSA 单独处理的地方，其余部分与设备无关。

- `acemusic/host/accelerator.py` 在每个纯 PyTorch 工作进程中，于第一次 `import torch` 之前导入 `torch_musa` 和 `torchada`，并设置 `TORCHADA_FORCE_CUDA_AVAILABLE=1`，使 `torch.cuda.is_available()` 的答案与 CUDA 上一致。vLLM 工作进程不做这件事：vLLM 的 MUSA 构建通过自己的平台插件激活设备。
- `is_gpu_type()` 同时接受 `cuda` 和 `musa`，因此 float16 音频解码器、低显存模式、编译、DiT 内核和图捕获都保持原有 CUDA 行为。
- DiT 的门控 delta 规则被限制为 16 token 的分块，这是 flash-linear-attention 在此平台能正确计算的尺寸。
- 除非设置 `ACEMUSIC_COMPILE=1`，音频解码器的 TorchInductor 保持关闭。
- vLLM 工作进程会设置摩尔线程构建所需的环境变量，包括以 spawn 方式启动工作进程，并且不设置 `VLLM_PLUGINS`，以免本项目的插件被排除。
- `daemon/launch.rs` 在这张卡上显式启动 vLLM 和 PyTorch，并在 `MODELS/drafter` 包含发布草稿模型时加上 `--drafter`，因此默认配置不需要计划行。`acemusic hardware` 会报告该卡没有测得的计划。
- `acemusic/profile` 能识别该平台，通过 `mthreads-gmi` 读取驱动信息，并识别 `MUSA_VISIBLE_DEVICES`。

MTT S5000 上三种精度的实测吞吐和显存，以及带草稿模型的 4 首歌曲速度行，见[后端 README](../acemusic/backend/README.md)和[结果](RESULTS.md#speed)。

## 11. 故障排查

- **出现 `Failed to load torchada C++ ops: Ninja is required`。** 环境未激活，`PATH` 上没有 `ninja`。请激活环境，或执行 `python -m pip install ninja`。缺少该扩展时 torchada 仍会重定向设备，所以这是警告而非故障。
- **`torch.device('cuda').type` 输出 `musa`。** 这是正常的：torchada 把 CUDA 写法映射到 MUSA 设备，这也是代码改用 `is_gpu_type()` 的原因。
- **`acemusic hardware` 没有推荐计划，`acemusic setup` 拒绝执行。** 在这张卡上都是预期行为：环境在本页准备，而服务仍会启动 vLLM 和 PyTorch，并默认使用 `drafter/`。请按本页操作，并传入第 8 步的内存参数。
- **服务启动在错误的设备上。** 在启动服务的 shell 中导出 `MUSA_VISIBLE_DEVICES`，模型进程会继承它。
- **vLLM 找不到本项目的插件。** `VLLM_PLUGINS` 必须保持未设置：本项目会把自己的插件追加到白名单，手工设置的值可能排除它或平台的插件。
- **第一首歌很慢。** 首次运行会为这张卡编译 Triton 和 MATE 内核，之后会读取缓存。
