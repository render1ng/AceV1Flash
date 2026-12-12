<a id="acknowledgements-and-third-party-code"></a>

# 致谢与第三方代码

[English](../../../ACKNOWLEDGEMENTS.md) · 简体中文 · [日本語](../../ja/docs/ACKNOWLEDGEMENTS.md) · [한국어](../../ko/docs/ACKNOWLEDGEMENTS.md)

<a id="acknowledgements"></a>

## 致谢

ACE Music V1 Flash 建立在前人的工作之上。感谢以下项目的贡献者：

| 项目 | 本模型采用的成果 |
| --- | --- |
| [Towards Looped Models Done Right](https://arxiv.org/abs/2610.23036)、[Part II](https://arxiv.org/abs/2610.06833) 和 [xLLM-Loop](https://github.com/ifm-ai/xllm-loop) | 循环 Transformer：入口层、多次经过的共享核心（每次进入前执行一次循环写入）以及出口层 |
| [Qwen3.5](https://huggingface.co/Qwen/Qwen3.5-2B-Base) | 作为基础的 2B 语言模型架构，循环机制在其中实现 |
| [DSpark](https://arxiv.org/abs/2607.05147)（包含在 [DeepSpec](https://github.com/deepseek-ai/DeepSpec) 中） | 一次提出多个候选 token 的草稿模型 |
| [YuE2](https://arxiv.org/abs/2609.33757)（[代码](https://github.com/multimodal-art-projection/YuE)） | 用 ABC 记谱法的乐谱规划歌曲的方法、音乐 tokenizer 的训练方法以及 WildSongBench |
| [εar-VAE2](https://github.com/Eps-Acoustic-Revolution-Lab/EAR_VAE2) 和 [εar-VAE](https://github.com/Eps-Acoustic-Revolution-Lab/EAR_VAE) | 48 kHz 立体声音频的潜在表示，128 个通道、每秒 25 帧，由 DiT 写入、音频解码器读取 |
| [SheetSage2](https://arxiv.org/abs/2610.05336) 和 [MERT-v2](https://huggingface.co/m-a-p/MERT-v2-FullSong) | 将歌曲转成翻唱所依据的乐谱；MERT-v2 是其底层的音乐编码器 |
| [ACE-Step 1.5](https://github.com/ace-step/ACE-Step-1.5) | 本项目的前身：在本地运行，由语言模型做构思，再交给 DiT 生成 |
| [flash-linear-attention](https://github.com/fla-org/flash-linear-attention) | PyTorch 后端的门控 delta 规则计算内核 |
| [MLX](https://github.com/ml-explore/mlx)、[vLLM](https://github.com/vllm-project/vllm)、[llama.cpp](https://github.com/ggml-org/llama.cpp) | 语言模型使用的三种运行时 |

<a id="third-party-code"></a>

## 第三方代码

C++ 后端基于 [llama.cpp](https://github.com/ggml-org/llama.cpp) 及其 ggml 库（MIT），构建时会下载固定版本。`src/cpp/src` 中的部分代码改编自 [acestep.cpp](https://github.com/ServeurpersoCom/acestep.cpp)（MIT，参见 `src/cpp/src/acestep.cpp.LICENSE`）。网页使用 [abcjs](https://github.com/paulrosen/abcjs)（MIT）渲染乐谱。翻唱使用 [SheetSage2](https://huggingface.co/m-a-p/SheetSage2)（CC BY-NC 4.0），需要你自行安装。
