# Development

English · [简体中文](i18n/zh/docs/DEVELOPMENT.md) · [日本語](i18n/ja/docs/DEVELOPMENT.md) · [한국어](i18n/ko/docs/DEVELOPMENT.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/processes-dark.svg">
  <img src="images/processes-light.svg" alt="Entry points talk to the Rust service, which drives a Python executor and two model workers" width="100%">
</picture>

<p align="center"><sub>Every entry point talks to the Rust service, which drives one Python executor and its two model workers.</sub></p>

```sh
git clone https://github.com/ACE-Music/ACE-Music-V1-Flash.git && cd ACE-Music-V1-Flash
uv sync --extra mlx                        # Apple silicon; other machines: docs/INSTALL.md
cargo build --release --locked             # the acemusic program, Rust 1.89 or later
cargo test --locked && uv run --locked --with pytest python -m pytest -q
```

| Folder | What it holds |
| --- | --- |
| `src/crates/acemusic/` | the `acemusic` program: command line, service, queue, library |
| `acemusic/` | the Python executor, the language-model stages and the three backends |
| `src/cpp/` | the C++ backend on llama.cpp and ggml, and its model converters |
| `src/web/`, `src/desktop/` | the page, and the desktop app that shows it |
| `skills/acemusic/` | the agent skill and the command, service and HTTP references |
| `src/tests/`, `src/tools/` | Python tests (`src/tests/cli/` drives the built program), build and CI helpers |

[CONTRIBUTING.md](../.github/CONTRIBUTING.md) covers checks and pull requests, [AGENTS.md](../AGENTS.md) is the map for coding agents, and the [executor protocol](ENGINE_PROTOCOL.md) and [backend guide](../acemusic/backend/README.md) describe the two internal interfaces.
