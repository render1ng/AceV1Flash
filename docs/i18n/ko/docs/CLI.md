<a id="the-acemusic-command"></a>

# `acemusic` 명령

[English](../../../CLI.md) · [简体中文](../../zh/docs/CLI.md) · [日本語](../../ja/docs/CLI.md) · 한국어

`acemusic`은 터미널에서 곡을 만듭니다. 이 컴퓨터에서 모델을 메모리에 유지하는 서비스와 통신하며, 서비스가 실행 중이 아니면 자동으로 시작합니다. 같은 서비스가 [웹 페이지와 데스크톱 앱](APP.md), [HTTP API](API.md)에도 사용되므로 한 곳에서 만든 곡을 다른 곳에서도 볼 수 있습니다.

이 가이드는 작업별로 명령을 설명합니다. 모든 명령의 전체 옵션은 `--help` 출력을 바탕으로 [자동 생성된 참조 문서](../skills/acemusic/references/cli.md)에 정리되어 있습니다.

- [첫 곡을 만들기 전에](#before-the-first-song)
- [곡 만들기](#make-a-song)
- [가사, 길이, 시드](#lyrics-length-and-seed)
- [예시와 저장한 프롬프트](#examples-and-saved-prompts)
- [라이브러리](#the-library)
- [오디오 저장](#save-audio)
- [악보](#scores)
- [일시 중지, 재개, 중지, 다시 생성](#pause-continue-stop-regenerate)
- [커버](#covers)
- [서비스](#the-service)
- [모델과 이 컴퓨터](#models-and-this-computer)
- [속도 측정](#measure-speed)
- [스크립트와 에이전트](#scripts-and-agents)
- [서비스 없이 실행](#without-the-service)
- [환경 변수](#environment-variables)
- [문제가 발생했을 때](#when-something-fails)

<a id="before-the-first-song"></a>

## 첫 곡을 만들기 전에

[INSTALL.md](INSTALL.md)의 한 줄 설치 명령은 프로그램 설치, Python 환경 준비, 모델 다운로드를 수행합니다. 직접 진행하려면 다음 세 명령을 실행합니다.

```sh
acemusic setup       # the Python environment; loads no model
acemusic download    # the model files this computer loads
acemusic run "Warm jazz piano" -o piano.flac
```

`acemusic --help`는 명령 목록을, `acemusic COMMAND --help`는 해당 명령의 옵션을 표시합니다. `acemusic --version`은 버전을 출력합니다.

<a id="make-a-song"></a>

## 곡 만들기

```sh
acemusic run "warm indie folk, fingerpicked guitar, soft female vocal" -o folk.flac
```

설명에는 원하는 곡의 스타일, 악기, 분위기, 보컬, 템포를 적습니다. 처음 `run`을 실행하면 서비스가 시작되고 모델이 로드될 때까지 기다립니다. 이후에는 바로 생성을 시작합니다.

생성 중에는 모델이 작성한 계획(설명, 템포, 조성, 박자, 길이, 언어), 계획된 길이 대비 생성된 길이(초)를 나타내는 진행률 표시줄, 각 단계의 소요 시간이 터미널에 표시됩니다. 곡이 완성되면 `-o`로 지정한 파일에 저장되고 명령이 경로를 출력합니다.

| 오디오 저장 위치 | 명령 |
| --- | --- |
| 파일 | `acemusic run "…" -o song.flac` |
| 다른 형식 | `-o song.mp3`, `-o song.wav` 또는 `--format mp3` |
| 파이프 또는 리디렉션 | `acemusic run "…" > song.flac` 또는 `-o -` |
| 라이브러리에만 저장 | 터미널에서 `-o` 없이 `run`을 실행하면 곡이 라이브러리에 보관됩니다. 나중에 `export`로 저장할 수 있습니다. |

오디오는 곡이 완성되면 파일에 기록됩니다. 생성 중에 들으려면 웹 페이지를 열고(`acemusic ps`가 주소를 출력합니다) 재생 버튼을 누릅니다.

`run` 실행 중에 Ctrl-C를 누르면 해당 곡의 생성이 중지되고 서비스는 계속 실행됩니다. 그때까지 생성된 부분은 라이브러리에 남습니다.

<a id="lyrics-length-and-seed"></a>

## 가사, 길이, 시드

```sh
acemusic run "synth pop, bright female vocal, 118 BPM" \
  --lyrics-file lyrics.txt --duration 150 --seed 42 -o pop.flac
```

| 옵션 | 의미 |
| --- | --- |
| `--lyrics TEXT` | 명령줄에서 직접 지정하는 가사 |
| `--lyrics-file FILE` | UTF-8 파일에서 읽어 오는 가사입니다. `-`를 지정하면 표준 입력에서 읽으므로 `cat lyrics.txt \| acemusic run "…" --lyrics-file -`로 사용할 수 있습니다. |
| `--duration SECONDS` | 목표 길이이며 최대 600초입니다. 생략하면 모델이 결정합니다. 곡이 목표 길이보다 일찍 끝날 수 있으며, 결과에는 실제 길이가 표시됩니다. |
| `--seed N` | 샘플링 시드입니다. 모델, 백엔드, 정밀도, 동시 생성 수가 모두 같을 때만 같은 시드로 같은 곡을 만들 수 있습니다. |
| `--whole-song` | 토큰이 도착하는 대로 윈도우 단위로 렌더링하지 않고, 모든 음악 토큰이 생성된 뒤 오디오를 한 번에 렌더링합니다. |
| `--concurrency N` | 1부터 4까지 지정합니다. 같은 동시 생성 수를 요청한 대기 중인 다른 곡들과 이 곡을 함께 생성할 수 있도록 합니다. N곡을 만드는 옵션은 아닙니다. |

가사에는 구간 태그를 별도 줄에 적습니다. 연주곡을 만들려면 가사를 생략합니다.

```text
[Verse]
Morning light on the kitchen floor
Coffee steam and an open door

[Chorus]
Stay a little longer
```

<a id="examples-and-saved-prompts"></a>

## 예시와 저장한 프롬프트

프로그램에는 30개 언어의 보컬곡과 연주곡을 아우르는 예시 프롬프트 200개가 포함되어 있습니다. 서비스 없이도 사용할 수 있습니다.

```sh
acemusic examples                               # all of them
acemusic examples --language en --style jazz    # filter
acemusic run --example 009 -o duet.flac         # make that one
```

```text
ID    LANGUAGE   STYLE   DESCRIPTION
009   en         Jazz    Jazz with Rock Elements singing a Duet (male + female); …
```

`--language`에는 언어 코드 또는 `instrumental`을 지정합니다. `--style`은 스타일 이름의 일부로 검색합니다.

직접 작성한 설명과 가사를 프롬프트로 저장할 수 있습니다. 저장한 프롬프트는 웹 페이지에서도 함께 사용합니다.

```sh
acemusic prompt save "Warm jazz piano" --name "Evening piano" --language instrumental --style jazz
acemusic examples --mine                        # saved prompts; their IDs begin with m
acemusic run --example m66160a -o evening.flac
acemusic prompt rm m66160a
```

프롬프트를 삭제해도 그 프롬프트로 만든 곡은 삭제되지 않습니다.

<a id="the-library"></a>

## 라이브러리

모든 곡은 설명, 가사, 계획, 시드, 악보와 함께 라이브러리에 보관됩니다.

```sh
acemusic list                 # the 20 newest songs
acemusic list --limit 0       # all of them
acemusic show 71e7e6b0        # one song's details
```

```text
ID         TITLE           LENGTH   STATUS     MODIFIED
71e7e6b0   Evening piano   0:30     complete   2026-12-02 18:56
```

곡은 ID, `list`에 표시되는 ID의 앞부분, 또는 정확한 제목으로 지정합니다. 제목은 중복될 수 있으므로 스크립트에서는 ID를 사용해야 합니다.

| 명령 | 기능 |
| --- | --- |
| `acemusic show SONG` | 제목, 상태, 계획, 설명, 가사 표시 |
| `acemusic show SONG --lyrics` | 가사만 표시합니다. `--caption`은 설명만, `--score`는 악보만 표시합니다. |
| `acemusic edit SONG --title "New title"` | 곡 제목 변경 |
| `acemusic upload FILE` | 오디오 파일을 라이브러리에 추가합니다. 제목, 설명, 가사는 파일의 태그에서 가져옵니다. 최대 300 MB까지 지원합니다. |
| `acemusic edit SONG --description "…" --lyrics-file lyrics.txt` | 업로드한 곡의 설명과 가사 변경 |

<a id="save-audio"></a>

## 오디오 저장

```sh
acemusic export 71e7e6b0 -o song.mp3
acemusic export 71e7e6b0 --format wav > song.wav
```

`export`는 라이브러리의 곡을 FLAC, MP3 또는 WAV로 저장합니다. 오디오는 48 kHz 스테레오이며 라우드니스는 −16 LUFS로 맞춥니다. `--format`을 지정하지 않으면 파일 확장자에 따라 형식이 결정됩니다. 생성이 중지된 곡도 내보낼 수 있으며, 그때까지 생성된 부분이 파일에 저장됩니다.

<a id="scores"></a>

## 악보

`--abc`를 사용하면 모델이 음악을 생성하기 전에 [ABC 표기법](https://abcnotation.com/)으로 악보를 작성하고, 그 악보를 따라 음악을 만듭니다.

```sh
acemusic run "acoustic guitar ballad" --abc -o song.flac     # writes song.flac and song.abc
acemusic score 71e7e6b0                                      # print a saved song's score
acemusic score 71e7e6b0 -o song.mid                          # save it as MIDI
```

| `run`, `resume`, `retake`, `export`에서 사용하는 옵션 | 의미 |
| --- | --- |
| `--score-format abc\|midi\|musicxml` | 오디오와 함께 저장할 악보의 형식입니다. 기본값은 ABC입니다. |
| `--score-output FILE` | 악보 저장 위치입니다. 확장자(`.abc`, `.mid`, `.midi`, `.xml`, `.musicxml`)에 따라 형식이 결정됩니다. |

악보가 없는 곡에는 악보 파일이 저장되지 않습니다. 이런 곡에 `acemusic score SONG`을 실행하면 채보하며, 이때 [SheetSage2](COVER.md)가 필요합니다.

ABC에는 별도 도구가 필요하지 않습니다. MIDI에는 `abc2midi`, MusicXML에는 `abc2xml`을 사용합니다. 직접 설치해야 하며, `PATH`에 없으면 `ACEMUSIC_ABC2MIDI`와 `ACEMUSIC_ABC2XML`로 경로를 지정합니다. 자세한 내용은 [악보 내보내기](../skills/acemusic/references/workflows.md#score-exports)를 참조합니다.

이미 가지고 있는 악보를 따라 곡을 만들려면 파일과 길이를 지정합니다.

```sh
acemusic run "string quartet, warm hall" --score melody.abc --duration 120 -o quartet.flac
```

<a id="pause-continue-stop-regenerate"></a>

## 일시 중지, 재개, 중지, 다시 생성

`run`은 곡이 완성될 때까지 터미널을 점유합니다. 다음 명령은 다른 터미널이나 스크립트에서 실행합니다.

```sh
acemusic ps                         # what is being generated
acemusic pause 71e7e6b0             # pause it; the waiting run exits with status 1
acemusic resume 71e7e6b0 -o song.flac
acemusic stop 71e7e6b0              # end it and keep what was generated
```

곡을 지정하지 않으면 `pause`, `stop`, `resume`은 현재 생성 중인 곡에 적용됩니다. `pause`와 `stop`은 모델을 로드된 상태로 유지하며, 서비스가 실행 중이 아니면 시작하지 않습니다. `stop`은 곡 생성을 끝냅니다. 서비스를 종료하려면 `acemusic service stop`을 사용합니다.

`retake`는 곡의 앞부분을 유지하고 나머지를 다시 생성해 새 곡으로 만듭니다. 원본은 그대로 남습니다.

```sh
acemusic retake 71e7e6b0 --at 30 --seed 43 -o variation.flac
```

자르는 위치는 음악 토큰 하나의 길이인 80 ms 단위로 내림 처리합니다. 따라서 `--at 5`를 지정하면 4.96초 지점에서 자릅니다.

<a id="covers"></a>

## 커버

커버는 곡의 멜로디와 코드를 유지하면서 입력한 설명에 따라 새로운 편곡을 만듭니다. 멜로디는 곡의 악보에서 가져오며, 업로드한 곡은 SheetSage2가 먼저 채보합니다.

```sh
acemusic sheetsage2                                   # is SheetSage2 set up?
acemusic sheetsage2 /path/to/sheetsage2-folder        # check a folder and remember it
acemusic run "jazz trio, brushed drums, gentle vocal" --cover original.flac -o cover.flac
acemusic run "8-bit chiptune" --cover 71e7e6b0 -o chip.flac
```

`--cover`에는 오디오 파일이나 라이브러리의 곡을 지정합니다. 커버의 길이는 원곡과 같으며, 가사를 따로 지정하지 않으면 원곡의 가사를 사용합니다. SheetSage2 설정 방법은 [COVER.md](COVER.md)에 설명되어 있습니다.

<a id="the-service"></a>

## 서비스

하나의 서비스가 명령, 웹 페이지, 데스크톱 앱에서 사용할 모델을 메모리에 유지합니다. 서비스가 필요한 명령을 실행하면 백그라운드에서 서비스가 시작됩니다.

```sh
acemusic ps                 # is it running, and what is it doing?
acemusic service start      # start it now and wait until the models are ready
acemusic service stop       # shut it down and free the models' memory
acemusic serve              # run it in this terminal; Ctrl-C shuts it down
```

```text
HOST                     STATE   LANGUAGE MODEL   AUDIO     SHEETSAGE2      NOW
http://127.0.0.1:23765   ready   mlx              mlx gpu   not installed   idle
```

`ps`는 상태만 확인하며 서비스를 시작하지 않습니다. `STATE`는 모델을 로드하는 동안 `warming`이며, 준비되면 `ready`, 실패하면 `failed`입니다.

서비스를 중지하는 방법은 네 가지이며, 모두 모델이 사용하는 메모리를 해제합니다.

| 실행 위치 | 방법 |
| --- | --- |
| 터미널 | `acemusic service stop` |
| `acemusic serve`를 실행 중인 터미널 | Ctrl-C |
| 웹 페이지 | **설정**을 연 다음 **서비스 중지** 선택 |
| 데스크톱 앱 | 창을 닫거나 트레이 메뉴에서 **서비스 중지 후 종료** 선택 |

프로세스 강제 종료나 컴퓨터 종료 등 외부 요인으로 서비스가 종료되면 모델 프로세스도 함께 종료됩니다.

서비스는 이 컴퓨터의 `http://127.0.0.1:23765`에서만 연결을 받습니다. 다른 프로그램이 이 포트를 사용 중이면 23784까지의 범위에서 다음으로 사용 가능한 포트를 선택하며, 명령은 해당 포트를 자동으로 찾습니다. `--port`로 포트를 지정한 경우 이후 명령에는 `ACEMUSIC_HOST`가 필요합니다.

```sh
acemusic service start --port 8776
ACEMUSIC_HOST=http://127.0.0.1:8776 acemusic ps
```

`service start`와 `serve`에는 모델과 실행 방식을 선택하는 옵션이 있습니다. `--models DIR`, `--out DIR`(곡을 보관할 위치), `--backend`, `--lm-backend`, `--bits`, `--precision`, `--staged` 등이 있습니다. 이 옵션은 해당 실행에만 적용되며 저장되지 않습니다. 이미 실행 중인 서비스는 시작할 때 지정한 옵션을 유지하므로, 변경하려면 먼저 서비스를 중지해야 합니다. [서비스 가이드](../skills/acemusic/references/service.md)는 각 옵션과 백엔드, 서비스가 기록하는 파일을 설명합니다.

백그라운드에서 시작한 서비스는 `~/.config/acemusic/service.log`에 로그를 기록합니다.

<a id="models-and-this-computer"></a>

## 모델과 이 컴퓨터

```sh
acemusic hardware             # the GPU and the configuration chosen for it
acemusic download --dry-run   # what would be downloaded, and how much is missing
acemusic download             # download it
```

```text
System    macos aarch64
Memory    48 GiB
GPU 0     Apple M5 Max · 48.0 GiB unified memory

Recommended (Apple Max and Ultra class)
  Language model   4-bit unless --bits or the page asks for another
  Generation       streamed
```

| `download`에서 사용하는 옵션 | 의미 |
| --- | --- |
| `--models DIR` | 다운로드할 폴더입니다. 모델 폴더로 설정이 저장됩니다. |
| `--source huggingface\|modelscope\|auto` | 다운로드 소스입니다. `auto`는 Hugging Face가 응답하면 이를 사용하고, 응답하지 않으면 ModelScope를 사용합니다. |
| `--precision bf16\|int8\|int4\|fp8\|mxfp8` | 이 GPU에 맞춰 선택된 값과 다른 언어 모델 정밀도를 지정합니다. |
| `--dry-run` | 다운로드할 항목을 표시하고 종료합니다. |

다운로드가 중단되면 명령을 다시 실행할 때 중단된 지점부터 이어서 받습니다.

`acemusic setup`은 모델 실행에 필요한 Python 환경을 준비합니다. `--with-drafter`를 추가하면 NVIDIA GPU에서 언어 모델의 속도를 높이는 드래프트 모델도 준비합니다. 환경을 직접 관리하는 개발자는 `ACEMUSIC_PYTHON`에 해당 환경의 인터프리터를 지정합니다.

<a id="measure-speed"></a>

## 속도 측정

```sh
acemusic profile              # four fixed songs on this computer; asks before it starts
acemusic profile --yes -o report.md
acemusic profile --full       # also compare precisions, streaming and concurrency
acemusic profile --list       # saved reports
acemusic profile --show latest
```

보고서에는 곡별로 각 단계의 소요 시간, 언어 모델의 초당 토큰 수, 실시간 계수, 최대 메모리 사용량이 표시됩니다. 보고서를 읽는 방법은 [PROFILE.md](PROFILE.md)에 설명되어 있습니다.

<a id="scripts-and-agents"></a>

## 스크립트와 에이전트

모든 클라이언트 명령은 `--json`을 지원합니다. 이 옵션을 사용하면 표준 출력에 JSON 결과 하나를 출력하고, 진행 상황과 오류는 표준 오류로 출력합니다. `--quiet`는 진행 상황을 숨깁니다.

```sh
acemusic run "Acoustic folk, soft female vocal, 96 BPM" \
  --duration 120 --abc --seed 42 -o folk.flac --json --quiet > result.json
```

```json
{
  "id": "cccccccccccccccccccccccccccccccc",
  "title": "Morning light",
  "seconds": 30.0,
  "file": "/home/me/folk.flac",
  "format": "flac",
  "plan": {"bpm": 96, "keyscale": "C major", "timesignature": 4, "duration": 30},
  "seed": 42,
  "score_file": "/home/me/folk.abc",
  "score_format": "abc"
}
```

`id`를 보관해 두었다가 이후 명령에서 사용합니다. JSON을 읽을 때는 `-o`로 오디오를 파일에 저장해 두 출력이 표준 출력에 섞이지 않도록 합니다.

| 종료 코드 | 의미 |
| --- | --- |
| 0 | 명령 실행 성공 |
| 1 | 실행에 실패했거나, 완료를 기다리던 곡이 일시 중지 또는 중지됨 |
| 2 | 잘못된 인수 |
| 130 | Ctrl-C로 중단됨 |

출력 규약 전체는 [CLI 작업 흐름](../skills/acemusic/references/workflows.md)에 설명되어 있습니다. 저장소에는 코딩 에이전트가 이 명령들을 익힐 수 있는 [에이전트 스킬](../skills/acemusic/guide.md)도 포함되어 있습니다.

<a id="without-the-service"></a>

## 서비스 없이 실행

`python -m acemusic.generate`는 서비스 없이 하나의 프로세스에서 한 곡을 만듭니다. 개발용 실행 방식으로, 해당 곡을 위해 모델을 로드하고, 생성이 끝나면 모델을 메모리에서 해제합니다. `acemusic serve`의 백엔드 옵션을 사용할 수 있습니다.

| 옵션 | 의미 |
| --- | --- |
| `--bits 4\|8\|16` | 언어 모델 정밀도 |
| `--backend`, `--lm-backend` | 백엔드 직접 선택 |
| `--staged` | 언어 모델의 실행을 모두 마친 뒤 오디오 모델을 시작합니다. |
| `--quiet` | 모델 프로세스의 로그를 터미널에 함께 출력하지 않고 곡의 `logs/` 폴더에만 보관합니다. |

<a id="environment-variables"></a>

## 환경 변수

| 변수 | 의미 |
| --- | --- |
| `ACEMUSIC_HOST` | 명령이 통신할 서비스의 주소입니다. 예: `http://127.0.0.1:8776` |
| `ACEMUSIC_PYTHON` | 직접 관리하는 모델 환경의 Python 인터프리터입니다. 관리형 환경을 건너뜁니다. |
| `ACEMUSIC_RUNTIME_DIR` | 관리형 Python 환경의 위치 |
| `ACEMUSIC_UV` | `setup`에서 사용할 `uv` 프로그램 |
| `ACEMUSIC_MODEL_REPOSITORY` | `download`에서 사용할 다른 모델 저장소 |
| `HF_TOKEN`, `HF_ENDPOINT`, `MODELSCOPE_API_TOKEN`, `MODELSCOPE_DOMAIN` | 두 모델 허브의 액세스 토큰과 미러 |
| `ACEMUSIC_ABC2MIDI`, `ACEMUSIC_ABC2XML` | 악보 변환 도구 |
| `ACEMUSIC_LOW_VRAM`, `ACEMUSIC_SPLIT_VOCAB`, `ACEMUSIC_DECODER_HALF`, `ACEMUSIC_AUDIO_VRAM_GIB`, `ACEMUSIC_AUTO_CONFIG` | NVIDIA 런타임의 메모리 관련 스위치입니다. [서비스 가이드](../skills/acemusic/references/service.md#launch-configuration-chosen-for-the-gpu)를 참조합니다. |
| `NO_COLOR` | 값을 지정하면 어떤 값이든 색상 표시가 꺼집니다. |

설정은 `~/.config/acemusic/settings.json`에 저장됩니다. `XDG_CONFIG_HOME`이 설정되어 있으면 그 아래에 저장됩니다.

<a id="when-something-fails"></a>

## 문제가 발생했을 때

| 증상 | 해결 방법 |
| --- | --- |
| `acemusic: command not found` | 설치 디렉터리(기본값: `~/.local/bin`)가 `PATH`에 없습니다. 추가하거나 프로그램의 전체 경로로 실행합니다. |
| `ps`가 서비스가 실행 중이 아니라고 표시함 | 첫 곡을 만들기 전이라면 정상입니다. `acemusic service start`로 시작합니다. |
| 상태가 계속 `warming`임 | 모델을 로드하는 중입니다. 진행이 멈췄다면 `~/.config/acemusic/service.log`를 확인합니다. |
| 상태가 `failed`임 | `service.log`와 곡 폴더의 `logs/`에 있는 로그를 확인하고, 원인을 해결한 뒤 다시 시작합니다. |
| 모델을 찾을 수 없음 | `acemusic download`를 실행하거나, 이미 모델이 있는 폴더를 `acemusic service start --models DIR`로 지정합니다. |
| 메모리 부족으로 프로세스가 종료됨 | 모델을 메모리에 유지하는 다른 서비스를 중지하거나, 더 낮은 정밀도를 선택하거나, `--staged`로 시작합니다. |
| `score` 또는 `--cover`에서 SheetSage2를 요구함 | [COVER.md](COVER.md)의 안내대로 설정하고 `acemusic sheetsage2`로 확인합니다. |
