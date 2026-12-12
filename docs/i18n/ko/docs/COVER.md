<a id="make-a-cover"></a>

# 커버 만들기

[English](../../../COVER.md) · [简体中文](../../zh/docs/COVER.md) · [日本語](../../ja/docs/COVER.md) · 한국어

커버는 곡의 멜로디와 코드를 유지하면서 스타일, 악기, 보컬, 가사 등 나머지를 모두 바꿉니다. 모델은 입력한 설명을 바탕으로 새 곡을 계획한 다음, 직접 악보를 쓰는 대신 제공된 악보를 따라 음악을 만듭니다. 악보의 템포, 조성, 박자는 곡의 계획에 반영됩니다.

**웹 페이지에서**: 라이브러리의 **오디오 업로드**로 곡을 업로드하거나 직접 만든 곡을 선택한 다음, 곡을 열고 **커버 만들기**를 누릅니다. 업로드한 곡은 파일 태그에 제목, 가사, 설명(comment)이 있으면 해당 정보를 가져옵니다. 없으면 빈칸으로 남으며, 곡 화면에서 직접 입력할 수 있습니다. 처음에는 페이지에 SheetSage2 설치 방법(아래 참고)이 표시되고 폴더 경로를 입력하도록 안내합니다. **확인**을 누르면 SheetSage2를 한 번 실행해 정상 작동 여부를 확인합니다. 이후 SheetSage2가 곡을 악보로 변환합니다. 악보는 곡과 함께 보관되며, 악보 패널에서 열어 재생하고 편집할 수 있습니다. 이 모델이 악보를 사용해 만든 곡은 원래 악보를 사용합니다. 그런 다음 라이브러리의 곡을 작곡 패널의 **참고곡**으로 끌어다 놓습니다(가사 입력란이 비어 있으면 해당 곡의 가사가 채워집니다). 설명을 입력하고 **생성**을 누르면 악보를 따르면서 원곡과 길이가 같은 커버가 만들어집니다.

이하에서는 명령줄로 같은 작업을 수행하는 방법을 설명합니다.

**1. SheetSage2를 설치하고 곡을 악보로 변환합니다.** [SheetSage2](https://huggingface.co/m-a-p/SheetSage2)는 직접 다운로드하고 실행해야 하며, 이 저장소에는 포함되어 있지 않습니다. Hugging Face에 있는 SheetSage2 저장소와 [MERT-v2-FullSong](https://huggingface.co/m-a-p/MERT-v2-FullSong) 인코더에 접근할 수 있어야 합니다(합계 약 2.7 GB). Python 3.10 또는 3.11과 FFmpeg도 필요합니다. 가중치에는 비상업적 용도의 CC BY-NC 4.0 라이선스가 적용됩니다. 별도 폴더를 만들고 페이지에서 요구하는 구조로 배치합니다.

```sh
mkdir sheetsage2 && cd sheetsage2
hf download m-a-p/SheetSage2 --local-dir SheetSage2
hf download m-a-p/MERT-v2-FullSong --local-dir MERT-v2-FullSong
python3.11 -m venv .venv
.venv/bin/pip install torch==2.8.0 torchaudio==2.8.0 -r SheetSage2/requirements.txt
.venv/bin/python SheetSage2/infer.py song.mp3 --output cover-score
```

Windows에서는 같은 단계에 `py -3.11 -m venv .venv`, `.venv\Scripts\pip install ...`, `.venv\Scripts\python SheetSage2\infer.py ...`를 사용합니다.

서비스는 해당 환경에서 곡마다 별도 프로세스로 SheetSage2를 실행합니다(`acemusic/cover/sheetsage2_runner.py`). 따라서 SheetSage2의 의존성이 이 패키지의 의존성과 섞이지 않습니다. GPU에서는 음악 모델이 사용하는 메모리 외에 추가 메모리가 필요합니다. SheetSage2 자체 측정에 따르면 H100에서 최대 약 6 GB를 사용합니다.

NVIDIA에서는 SheetSage2 모델 카드의 안내에 따라 CUDA 인덱스에서 PyTorch를 설치합니다. Mac에서는 PyPI의 PyTorch를 사용할 수 있으며, `--device mps`로 GPU를 사용합니다. M5 Max에서 60초 길이의 곡을 처리할 때 로딩에 3~23초가 걸렸고, 로딩 후 처리 시간은 Metal에서 9~11초, CPU에서 23초였습니다. 두 경우 모두 같은 악보가 나왔습니다(Homebrew의 FFmpeg 7.0 사용).

위와 같은 전체 모드는 보컬 성부와 악기 성부에 코드명이 포함된 악보를 작성하며, 이는 모델이 학습한 악보 형식입니다. 이 모델이 만든 곡을 채보했을 때 보컬 31마디 중 30마디에서 원래 악보가 재현되었습니다. `--melody-only`는 코드를 제외하므로 반주를 더 자유롭게 만들 수 있습니다. 악보를 검토하면서 곡도 함께 듣습니다. 채보 오류는 커버에도 반영됩니다.

**2. 커버를 생성합니다**. `cover-score/score.abc`를 사용합니다.

```sh
acemusic run "Acoustic folk, fingerpicked guitar, soft female vocal" \
  --score cover-score/score.abc --duration 185 --lyrics-file lyrics.txt -o cover.flac
```

`acemusic run "…" --cover song.mp3`는 두 단계를 한 번에 수행합니다. 곡을 업로드한 다음 SheetSage2로 채보하고(`acemusic sheetsage2 FOLDER`로 미리 설정해야 합니다), 원곡과 길이가 같은 커버를 만듭니다.

`--duration`에는 원곡의 길이를 지정합니다. 이 방식으로 만든 커버를 다시 채보했을 때 31마디 중 30마디에서 보컬 음높이가 유지되었고, 코드는 모든 마디에서 유지되었습니다. 웹 페이지에서는 가져오거나 편집한 악보로도 커버를 만들 수 있습니다. **오디오 생성**을 누르면 입력 양식의 내용을 바탕으로 새 곡을 만듭니다. HTTP에서는 `POST /api/library/upload`가 요청 본문으로 오디오 파일을 받아 라이브러리에 추가합니다. `POST /api/sessions/{id}/score`는 곡의 악보를 반환하며, 악보가 없으면 SheetSage2로 채보합니다. 반환된 ABC는 `score` 필드에 넣어 다른 필드와 함께 `/api/sessions`로 보냅니다.
