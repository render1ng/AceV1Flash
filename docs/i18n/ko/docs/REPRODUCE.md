<a id="reproduce-the-results"></a>

# 결과 재현

[English](../../../REPRODUCE.md) · [简体中文](../../zh/docs/REPRODUCE.md) · [日本語](../../ja/docs/REPRODUCE.md) · 한국어

[결과](RESULTS.md)의 모든 결과는 공개 프롬프트와 공개 평가 도구로 다시 측정할 수 있습니다.

| 항목 | 위치 |
| --- | --- |
| WildSongBench: 프롬프트, 정확한 입력값, 시드 및 SongBench, PER, MuLan, AllMusicCaps, Q3O 평가 도구 | [m-a-p/WildSongBench](https://huggingface.co/datasets/m-a-p/WildSongBench)의 [재현](https://huggingface.co/datasets/m-a-p/WildSongBench#reproduce-standard-yue2) 섹션 |
| ACE Music SongBench 프롬프트 | `acemusic examples --json`, [`acemusic/data/examples.json`](../../../../acemusic/data/examples.json)에 포함된 예시 200개 |
| SongEval | [ASLP-lab/SongEval](https://github.com/ASLP-lab/SongEval) |
| AudioBox Aesthetics (PQ) | [facebookresearch/audiobox-aesthetics](https://github.com/facebookresearch/audiobox-aesthetics) |
| 사용 중인 컴퓨터의 속도 | `acemusic profile`, [컴퓨터 성능 측정](PROFILE.md) 참조 |

WildSongBench는 데이터셋의 지침을 따르되, 생성 단계를 `acemusic run`으로 대체합니다. 각 프롬프트 행 `i`마다 시드 `831001 + i`와 `831019 + i`로 두 곡을 생성합니다.

<a id="how-much-the-numbers-move"></a>

## 수치의 변동 폭

- 같은 시드를 사용해도 MLX, vLLM, C++에서는 서로 다른 곡이 생성됩니다. 전체 데이터셋의 평균을 비교합니다.
- 프롬프트를 재표본추출했을 때 SongBench 평균의 표준편차는 약 0.03이고 PER의 표준편차는 약 0.013입니다. 이 정도 차이는 동등한 수준으로 봅니다.
- YuE2 논문에서는 YuE2의 이전 디코더를 사용했습니다. 이 디코더는 같은 잠재 표현(latent)을 디코딩했을 때 SongBench 점수가 약 0.2 더 높게 나옵니다. [YuE2의 두 디코더](RESULTS.md#yue2s-two-decoders)를 참조합니다.

<a id="wsb192-loop-comparison"></a>

### WSB192 루프 비교

모델을 깊이 1, 2, 3에서 실행합니다. 모든 실행에서 악보 계획을 활성화합니다. 각 프롬프트마다 두 후보 중 PER가 낮은 후보를 선택하고, 동률이면 편집 횟수, 이어서 후보 인덱스를 기준으로 선택합니다. 선택한 동일한 오디오를 모든 지표로 평가합니다. PER는 총 편집 횟수를 참조 음소의 총수로 나누어 계산합니다. 불확실성을 추정하려면 192개의 프롬프트 인덱스를 복원 추출하여 10,000회 재표본추출합니다(시드 20261208). 각 구성에 동일한 재표본추출 인덱스를 적용하고, 재표본추출할 때마다 PER 비율을 다시 계산합니다. 2.5번째 및 97.5번째 백분위수를 보고합니다. 프롬프트 간 표본 분산은 자유도 191로 계산합니다.
