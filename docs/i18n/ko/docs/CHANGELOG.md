<a id="changelog"></a>

# 변경 이력

[English](../../../CHANGELOG.md) · [简体中文](../../zh/docs/CHANGELOG.md) · [日本語](../../ja/docs/CHANGELOG.md) · 한국어

ACE Music V1 Flash의 주요 변경 사항을 정리합니다. 버전은 [유의적 버전](https://semver.org)을 따릅니다.

<a id="unreleased"></a>

## 미출시

- `acemusic` 프로그램: 명령줄, 백그라운드 서비스, 웹 페이지, 라이브러리 및 HTTP API를 제공합니다.
- macOS, Linux 및 Windows에서 한 줄 명령으로 설치할 수 있습니다(`install.sh`, `install.ps1`).
- 세 가지 백엔드를 지원합니다: Apple silicon용 MLX, NVIDIA 및 AMD GPU용 vLLM과 PyTorch, 그 외 기기에서 llama.cpp와 ggml을 사용하는 C++.
- 스트리밍 생성, ABC 표기법의 악보, 채보한 악보를 바탕으로 한 커버, 특정 지점부터 다시 생성, FLAC, MP3 및 WAV 내보내기를 지원합니다.
- 컴퓨터 성능을 측정하는 `acemusic profile` 명령과 `skills/acemusic`의 에이전트 스킬을 제공합니다.
