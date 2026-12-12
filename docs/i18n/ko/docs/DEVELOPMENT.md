<a id="development"></a>

# 개발

[English](../../../DEVELOPMENT.md) · [简体中文](../../zh/docs/DEVELOPMENT.md) · [日本語](../../ja/docs/DEVELOPMENT.md) · 한국어

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../../../images/processes-dark.svg">
  <img src="../../../images/processes-light.svg" alt="각 진입점은 Rust 서비스와 통신하며, Rust 서비스는 Python 실행기와 모델 워커 두 개를 구동합니다" width="100%">
</picture>

<p align="center"><sub>모든 진입점은 Rust 서비스와 통신하며, Rust 서비스는 Python 실행기 하나와 그에 속한 모델 워커 두 개를 구동합니다.</sub></p>

```sh
git clone https://github.com/ACE-Music/ACE-Music-V1-Flash.git && cd ACE-Music-V1-Flash
uv sync --extra mlx                        # Apple silicon; other machines: docs/INSTALL.md
cargo build --release --locked             # the acemusic program, Rust 1.89 or later
cargo test --locked && uv run --locked --with pytest python -m pytest -q
```

| 폴더 | 내용 |
| --- | --- |
| `src/crates/acemusic/` | `acemusic` 프로그램: 명령줄, 서비스, 대기열, 라이브러리 |
| `acemusic/` | Python 실행기, 언어 모델의 처리 단계, 세 가지 백엔드 |
| `src/cpp/` | llama.cpp 및 ggml 기반 C++ 백엔드와 모델 변환기 |
| `src/web/`, `src/desktop/` | 웹 페이지와 이를 표시하는 데스크톱 앱 |
| `skills/acemusic/` | 에이전트 스킬과 명령, 서비스, HTTP 참조 문서 |
| `src/tests/`, `src/tools/` | Python 테스트(`src/tests/cli/`는 빌드된 프로그램을 실행합니다), 빌드 및 CI 도우미 |

[CONTRIBUTING.md](../../../../.github/CONTRIBUTING.md)는 검사 항목과 풀 리퀘스트를 안내하고, [AGENTS.md](../../../../AGENTS.md)는 코딩 에이전트를 위한 저장소 안내를 제공합니다. [실행기 프로토콜](ENGINE_PROTOCOL.md)과 [백엔드 가이드](../acemusic/backend/README.md)는 두 내부 인터페이스를 설명합니다.
