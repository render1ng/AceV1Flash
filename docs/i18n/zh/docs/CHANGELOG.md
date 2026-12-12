<a id="changelog"></a>

# 变更日志

[English](../../../CHANGELOG.md) · 简体中文 · [日本語](../../ja/docs/CHANGELOG.md) · [한국어](../../ko/docs/CHANGELOG.md)

ACE Music V1 Flash 的主要变更。版本号遵循[语义化版本](https://semver.org)规范。

<a id="unreleased"></a>

## 未发布

- `acemusic` 程序：命令行、后台服务、网页、曲库和 HTTP API。
- macOS、Linux 和 Windows 均可通过一行命令安装（`install.sh`、`install.ps1`）。
- 三种后端：Apple 芯片使用 MLX；NVIDIA 和 AMD GPU 使用 vLLM 和 PyTorch；其他设备使用基于 llama.cpp 和 ggml 的 C++ 后端。
- 支持流式生成、ABC 记谱法乐谱、根据转出的乐谱翻唱、从某处重新生成，以及导出 FLAC、MP3 和 WAV。
- 提供 `acemusic profile`，用于为电脑测速；`skills/acemusic` 中提供了智能体技能。
