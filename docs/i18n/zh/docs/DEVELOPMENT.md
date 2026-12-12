<a id="development"></a>

# 开发

[English](../../../DEVELOPMENT.md) · 简体中文 · [日本語](../../ja/docs/DEVELOPMENT.md) · [한국어](../../ko/docs/DEVELOPMENT.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../../../images/processes-dark.svg">
  <img src="../../../images/processes-light.svg" alt="各个入口与 Rust 服务通信，服务驱动一个 Python 执行器和两个模型工作进程" width="100%">
</picture>

<p align="center"><sub>所有入口都与 Rust 服务通信，由服务驱动一个 Python 执行器及其两个模型工作进程。</sub></p>

```sh
git clone https://github.com/ACE-Music/ACE-Music-V1-Flash.git && cd ACE-Music-V1-Flash
uv sync --extra mlx                        # Apple silicon; other machines: docs/INSTALL.md
cargo build --release --locked             # the acemusic program, Rust 1.89 or later
cargo test --locked && uv run --locked --with pytest python -m pytest -q
```

| 文件夹 | 内容 |
| --- | --- |
| `src/crates/acemusic/` | `acemusic` 程序：命令行、服务、队列、曲库 |
| `acemusic/` | Python 执行器、语言模型的各个阶段和三个后端 |
| `src/cpp/` | 基于 llama.cpp 和 ggml 的 C++ 后端及其模型转换器 |
| `src/web/`, `src/desktop/` | 网页及用于显示该网页的桌面应用 |
| `skills/acemusic/` | 智能体技能，以及命令、服务和 HTTP 参考文档 |
| `src/tests/`, `src/tools/` | Python 测试（`src/tests/cli/` 会调用构建好的程序），以及构建和 CI 辅助工具 |

[CONTRIBUTING.md](../../../../.github/CONTRIBUTING.md) 介绍检查要求和拉取请求流程，[AGENTS.md](../../../../AGENTS.md) 帮助编程智能体了解代码结构，[执行器协议](ENGINE_PROTOCOL.md)和[后端指南](../acemusic/backend/README.md)则介绍两个内部接口。
