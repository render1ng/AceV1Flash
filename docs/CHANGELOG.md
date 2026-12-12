# Changelog

English · [简体中文](i18n/zh/docs/CHANGELOG.md) · [日本語](i18n/ja/docs/CHANGELOG.md) · [한국어](i18n/ko/docs/CHANGELOG.md)

Notable changes to ACE Music V1 Flash. Versions follow [Semantic Versioning](https://semver.org).

## Unreleased

- The `acemusic` program: command line, background service, web page, library and HTTP API.
- One-line install for macOS, Linux and Windows (`install.sh`, `install.ps1`).
- Three backends: MLX on Apple silicon, vLLM and PyTorch on NVIDIA and AMD GPUs, C++ on llama.cpp and ggml for other devices.
- Streaming generation, scores in ABC notation, covers from a transcribed score, retakes, and FLAC, MP3 and WAV export.
- `acemusic profile` to benchmark a computer, and an agent skill in `skills/acemusic`.
