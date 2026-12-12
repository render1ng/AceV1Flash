<a id="the-acemusic-command"></a>

# `acemusic` 命令

[English](../../../CLI.md) · 简体中文 · [日本語](../../ja/docs/CLI.md) · [한국어](../../ko/docs/CLI.md)

`acemusic` 用于在终端中生成歌曲。它连接本机服务，由服务将模型常驻内存；如果服务尚未运行，命令会自动启动它。[网页和桌面应用](APP.md)以及 [HTTP API](API.md) 也使用同一个服务，因此在任一客户端生成的歌曲，都会显示在其他客户端中。

本指南按任务介绍各组命令。[自动生成的参考文档](../skills/acemusic/references/cli.md)来自 `--help` 的输出，列出了每个命令的全部选项。

- [生成第一首歌之前](#before-the-first-song)
- [生成歌曲](#make-a-song)
- [歌词、时长和随机种子](#lyrics-length-and-seed)
- [示例与已保存的提示词](#examples-and-saved-prompts)
- [曲库](#the-library)
- [保存音频](#save-audio)
- [乐谱](#scores)
- [暂停、继续、停止、重新生成](#pause-continue-stop-regenerate)
- [翻唱](#covers)
- [服务](#the-service)
- [模型与本机配置](#models-and-this-computer)
- [测速](#measure-speed)
- [脚本与智能体](#scripts-and-agents)
- [不使用服务](#without-the-service)
- [环境变量](#environment-variables)
- [故障排查](#when-something-fails)

<a id="before-the-first-song"></a>

## 生成第一首歌之前

[INSTALL.md](INSTALL.md) 中的单行安装命令会安装程序、准备 Python 环境并下载模型。手动完成这些步骤时，运行以下三个命令：

```sh
acemusic setup       # the Python environment; loads no model
acemusic download    # the model files this computer loads
acemusic run "Warm jazz piano" -o piano.flac
```

`acemusic --help` 列出所有命令，`acemusic COMMAND --help` 列出某个命令的选项。`acemusic --version` 输出版本号。

<a id="make-a-song"></a>

## 生成歌曲

```sh
acemusic run "warm indie folk, fingerpicked guitar, soft female vocal" -o folk.flac
```

描述用于说明你想要的歌曲效果：风格、乐器、情绪、人声和速度。首次执行 `run` 会启动服务，并等待模型加载；之后再运行会立即开始。

生成过程中，终端会显示模型写出的构思（描述、速度、调性、拍号、时长、语言）、对比已生成时长与计划时长的进度条，以及各阶段的耗时。歌曲完成后会保存到 `-o` 指定的文件中，命令随后输出文件路径。

| 音频输出位置 | 命令 |
| --- | --- |
| 文件 | `acemusic run "…" -o song.flac` |
| 其他格式 | `-o song.mp3`、`-o song.wav`，或 `--format mp3` |
| 管道或重定向 | `acemusic run "…" > song.flac`，或 `-o -` |
| 仅保存在曲库中 | 在终端中运行 `run` 时，不加 `-o` 会将歌曲保存在曲库中；之后可用 `export` 保存到文件 |

歌曲完成后才会写出音频。要边生成边听，打开网页（`acemusic ps` 会输出地址），然后点击播放。

在 `run` 运行期间按 Ctrl-C 会停止生成这首歌，服务仍会继续运行。已生成的部分保留在曲库中。

<a id="lyrics-length-and-seed"></a>

## 歌词、时长和随机种子

```sh
acemusic run "synth pop, bright female vocal, 118 BPM" \
  --lyrics-file lyrics.txt --duration 150 --seed 42 -o pop.flac
```

| 选项 | 含义 |
| --- | --- |
| `--lyrics TEXT` | 直接在命令行中提供歌词 |
| `--lyrics-file FILE` | 从 UTF-8 文件读取歌词；设为 `-` 时从标准输入读取，因此可以使用 `cat lyrics.txt \| acemusic run "…" --lyrics-file -` |
| `--duration SECONDS` | 目标时长，最大为 600。未指定时由模型决定。歌曲可能提前结束，结果会报告实际时长。 |
| `--seed N` | 采样的随机种子。只有模型、后端、精度和并发数都相同时，相同的随机种子才会生成相同的歌曲。 |
| `--whole-song` | 等全部音乐 token 生成完毕后，一次性渲染音频，不随 token 的生成逐窗口渲染 |
| `--concurrency N` | 1 到 4。允许服务将这首歌与队列中指定了相同并发数的其他歌曲一起生成。此选项不会生成 N 首歌。 |

歌词中的段落标签要单独占一行。生成纯音乐时不填歌词。

```text
[Verse]
Morning light on the kitchen floor
Coffee steam and an open door

[Chorus]
Stay a little longer
```

<a id="examples-and-saved-prompts"></a>

## 示例与已保存的提示词

程序内置 200 条示例提示词，涵盖 30 种语言，也包括纯音乐。这些提示词无需服务即可使用。

```sh
acemusic examples                               # all of them
acemusic examples --language en --style jazz    # filter
acemusic run --example 009 -o duet.flac         # make that one
```

```text
ID    LANGUAGE   STYLE   DESCRIPTION
009   en         Jazz    Jazz with Rock Elements singing a Duet (male + female); …
```

`--language` 接受语言代码或 `instrumental`；`--style` 按风格名称的部分文字匹配。

你可以把自己的描述和歌词保存为提示词。保存后也能在网页中使用。

```sh
acemusic prompt save "Warm jazz piano" --name "Evening piano" --language instrumental --style jazz
acemusic examples --mine                        # saved prompts; their IDs begin with m
acemusic run --example m66160a -o evening.flac
acemusic prompt rm m66160a
```

删除提示词不会删除用它生成的歌曲。

<a id="the-library"></a>

## 曲库

每首歌都会保存在曲库中，同时保留描述、歌词、构思、随机种子和乐谱。

```sh
acemusic list                 # the 20 newest songs
acemusic list --limit 0       # all of them
acemusic show 71e7e6b0        # one song's details
```

```text
ID         TITLE           LENGTH   STATUS     MODIFIED
71e7e6b0   Evening piano   0:30     complete   2026-12-02 18:56
```

你可以用歌曲 ID、`list` 显示的 ID 前缀，或完整标题来指定歌曲。标题可能重复，因此脚本中应使用 ID。

| 命令 | 功能 |
| --- | --- |
| `acemusic show SONG` | 显示标题、状态、构思、描述和歌词 |
| `acemusic show SONG --lyrics` | 仅显示歌词；`--caption` 仅显示描述，`--score` 仅显示乐谱 |
| `acemusic edit SONG --title "New title"` | 重命名歌曲 |
| `acemusic upload FILE` | 将音频文件添加到曲库。标题、描述和歌词取自文件标签。文件最大为 300 MB。 |
| `acemusic edit SONG --description "…" --lyrics-file lyrics.txt` | 修改已上传歌曲的描述和歌词 |

<a id="save-audio"></a>

## 保存音频

```sh
acemusic export 71e7e6b0 -o song.mp3
acemusic export 71e7e6b0 --format wav > song.wav
```

`export` 将曲库中的歌曲保存为 FLAC、MP3 或 WAV 文件，音频为 48 kHz 立体声，响度统一到 −16 LUFS。默认根据文件扩展名确定格式，也可用 `--format` 指定。已停止生成的歌曲同样可以导出，文件中包含已生成的部分。

<a id="scores"></a>

## 乐谱

加上 `--abc` 后，模型会先用 [ABC 记谱法](https://abcnotation.com/)写出乐谱，再按乐谱生成音乐。

```sh
acemusic run "acoustic guitar ballad" --abc -o song.flac     # writes song.flac and song.abc
acemusic score 71e7e6b0                                      # print a saved song's score
acemusic score 71e7e6b0 -o song.mid                          # save it as MIDI
```

| `run`、`resume`、`retake`、`export` 的选项 | 含义 |
| --- | --- |
| `--score-format abc\|midi\|musicxml` | 与音频一同保存的乐谱文件格式，默认为 ABC |
| `--score-output FILE` | 乐谱的保存路径；格式由扩展名决定（`.abc`、`.mid`、`.midi`、`.xml`、`.musicxml`） |

没有乐谱的歌曲不会保存乐谱文件。对这类歌曲运行 `acemusic score SONG` 会将音频转成乐谱，这需要 [SheetSage2](COVER.md)。

ABC 无需额外工具。MIDI 使用 `abc2midi`，MusicXML 使用 `abc2xml`。你需要自行安装这两个工具；如果它们不在 `PATH` 中，可用 `ACEMUSIC_ABC2MIDI` 和 `ACEMUSIC_ABC2XML` 指定路径。详见[乐谱导出](../skills/acemusic/references/workflows.md#score-exports)。

要按已有乐谱生成歌曲，提供乐谱文件和时长：

```sh
acemusic run "string quartet, warm hall" --score melody.abc --duration 120 -o quartet.flac
```

<a id="pause-continue-stop-regenerate"></a>

## 暂停、继续、停止、重新生成

`run` 会一直占用终端，直到歌曲生成完成。以下命令可在另一个终端或脚本中运行。

```sh
acemusic ps                         # what is being generated
acemusic pause 71e7e6b0             # pause it; the waiting run exits with status 1
acemusic resume 71e7e6b0 -o song.flac
acemusic stop 71e7e6b0              # end it and keep what was generated
```

未指定歌曲时，`pause`、`stop` 和 `resume` 会作用于正在生成的歌曲。`pause` 和 `stop` 会让模型保持加载状态；服务未运行时，这两个命令也不会启动服务。`stop` 结束歌曲生成；要关闭服务，使用 `acemusic service stop`。

`retake` 保留歌曲的开头，重新生成后续部分，并保存为一首新歌。原歌曲仍然保留。

```sh
acemusic retake 71e7e6b0 --at 30 --seed 43 -o variation.flac
```

切点会向下对齐到完整的音乐 token 边界，每个 token 为 80 ms。例如，`--at 5` 的实际切点是 4.96 s。

<a id="covers"></a>

## 翻唱

翻唱会保留歌曲的旋律与和弦，并根据你的描述重新编曲。旋律取自歌曲的乐谱；对于上传的歌曲，SheetSage2 会先将其转成乐谱。

```sh
acemusic sheetsage2                                   # is SheetSage2 set up?
acemusic sheetsage2 /path/to/sheetsage2-folder        # check a folder and remember it
acemusic run "jazz trio, brushed drums, gentle vocal" --cover original.flac -o cover.flac
acemusic run "8-bit chiptune" --cover 71e7e6b0 -o chip.flac
```

`--cover` 接受音频文件或曲库中的歌曲。翻唱歌曲与原曲时长相同；如果你没有提供歌词，也会沿用原曲歌词。SheetSage2 的设置方法见 [COVER.md](COVER.md)。

<a id="the-service"></a>

## 服务

命令行、网页和桌面应用共用一个服务，由它将模型常驻内存。需要服务的命令会在后台启动它。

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

`ps` 只查看状态，不会启动服务。模型加载时，`STATE` 为 `warming`；其他状态为 `ready` 或 `failed`。

以下四种方式都能停止服务，并释放模型占用的内存：

| 操作入口 | 操作方法 |
| --- | --- |
| 终端 | `acemusic service stop` |
| 运行 `acemusic serve` 的终端 | Ctrl-C |
| 网页 | 打开**设置**，再点击**停止服务** |
| 桌面应用 | 关闭窗口，或在托盘菜单中选择**停止服务并退出** |

如果服务因外部原因结束（如进程被终止或电脑关机），它的模型进程也会随之结束。

服务仅监听本机，地址为 `http://127.0.0.1:23765`。如果该端口已被其他程序占用，服务会依次寻找下一个空闲端口，最多到 23784；命令会自动找到它。用 `--port` 指定端口后，后续命令需要设置 `ACEMUSIC_HOST`：

```sh
acemusic service start --port 8776
ACEMUSIC_HOST=http://127.0.0.1:8776 acemusic ps
```

`service start` 和 `serve` 可通过选项指定模型及其运行方式，包括 `--models DIR`、`--out DIR`（歌曲保存位置）、`--backend`、`--lm-backend`、`--bits`、`--precision`、`--staged` 等。这些选项仅对本次启动生效，不会保存。运行中的服务会继续使用启动时的选项；要更改选项，需先停止服务。[服务指南](../skills/acemusic/references/service.md)介绍了各个选项、后端，以及服务写入的文件。

后台启动的服务会将日志写入 `~/.config/acemusic/service.log`。

<a id="models-and-this-computer"></a>

## 模型与本机配置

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

| `download` 的选项 | 含义 |
| --- | --- |
| `--models DIR` | 下载目标文件夹；程序会将其记为模型文件夹 |
| `--source huggingface\|modelscope\|auto` | 下载来源。设为 `auto` 时，优先使用能正常响应的 Hugging Face，否则使用 ModelScope。 |
| `--precision bf16\|int8\|int4\|fp8\|mxfp8` | 指定其他语言模型精度，替代为当前 GPU 自动选择的精度 |
| `--dry-run` | 显示将要下载的内容后退出 |

下载中断后，再次运行命令会从中断处继续。

`acemusic setup` 准备模型运行所需的 Python 环境。加上 `--with-drafter` 还会准备草稿模型，用于加速 NVIDIA GPU 上的语言模型。自行管理环境的开发者可将 `ACEMUSIC_PYTHON` 设为自己环境中的 Python 解释器路径。

<a id="measure-speed"></a>

## 测速

```sh
acemusic profile              # four fixed songs on this computer; asks before it starts
acemusic profile --yes -o report.md
acemusic profile --full       # also compare precisions, streaming and concurrency
acemusic profile --list       # saved reports
acemusic profile --show latest
```

报告会逐首列出各阶段耗时、语言模型每秒生成的 token 数、实时因子和内存峰值。[PROFILE.md](PROFILE.md) 介绍了如何阅读报告。

<a id="scripts-and-agents"></a>

## 脚本与智能体

每个客户端命令都支持 `--json`，使用后会向标准输出写入一个 JSON 结果；进度和错误信息写入标准错误。`--quiet` 可隐藏进度。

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

保留 `id`，以便在后续命令中使用。读取 JSON 时，用 `-o` 将音频保存到文件，避免音频和 JSON 共用标准输出。

| 退出状态码 | 含义 |
| --- | --- |
| 0 | 命令成功 |
| 1 | 命令失败，或等待生成的歌曲被暂停或停止 |
| 2 | 参数错误 |
| 130 | 被 Ctrl-C 中断 |

完整的输出约定见 [CLI 工作流](../skills/acemusic/references/workflows.md)。仓库还提供了[智能体技能](../skills/acemusic/guide.md)，帮助编程智能体使用这些命令。

<a id="without-the-service"></a>

## 不使用服务

`python -m acemusic.generate` 不通过服务，在单个进程中生成一首歌。它用于开发：模型为这首歌加载，生成结束后即释放。它支持 `acemusic serve` 的后端选项。

| 选项 | 含义 |
| --- | --- |
| `--bits 4\|8\|16` | 语言模型精度 |
| `--backend`、`--lm-backend` | 自行选择后端 |
| `--staged` | 先让语言模型运行完毕，再启动音频模型 |
| `--quiet` | 仅将模型进程的日志保存在歌曲的 `logs/` 文件夹中，不同时输出到终端 |

<a id="environment-variables"></a>

## 环境变量

| 变量 | 含义 |
| --- | --- |
| `ACEMUSIC_HOST` | 命令连接的服务地址，例如 `http://127.0.0.1:8776` |
| `ACEMUSIC_PYTHON` | 自行管理的模型环境中的 Python 解释器；设置后跳过程序管理的环境 |
| `ACEMUSIC_RUNTIME_DIR` | 程序管理的 Python 环境所在位置 |
| `ACEMUSIC_UV` | `setup` 使用的 `uv` 程序 |
| `ACEMUSIC_MODEL_REPOSITORY` | 为 `download` 指定其他模型仓库 |
| `HF_TOKEN`、`HF_ENDPOINT`、`MODELSCOPE_API_TOKEN`、`MODELSCOPE_DOMAIN` | 两个模型平台的访问令牌和镜像地址 |
| `ACEMUSIC_ABC2MIDI`、`ACEMUSIC_ABC2XML` | 乐谱转换工具 |
| `ACEMUSIC_LOW_VRAM`、`ACEMUSIC_SPLIT_VOCAB`、`ACEMUSIC_DECODER_HALF`、`ACEMUSIC_AUDIO_VRAM_GIB`、`ACEMUSIC_AUTO_CONFIG` | NVIDIA 运行时的内存相关开关；见[服务指南](../skills/acemusic/references/service.md#launch-configuration-chosen-for-the-gpu) |
| `NO_COLOR` | 设为任意值即可关闭彩色输出 |

设置保存在 `~/.config/acemusic/settings.json` 中（如果设置了 `XDG_CONFIG_HOME`，则保存在该目录下）。

<a id="when-something-fails"></a>

## 故障排查

| 现象 | 处理方法 |
| --- | --- |
| `acemusic: command not found` | 安装目录未加入 `PATH`，默认目录为 `~/.local/bin`。将其加入 `PATH`，或使用完整路径运行程序。 |
| `ps` 显示服务未运行 | 生成第一首歌之前，这是正常情况。运行 `acemusic service start` 即可启动。 |
| 状态一直为 `warming` | 模型正在加载。如果一直没有进展，查看 `~/.config/acemusic/service.log`。 |
| 状态为 `failed` | 查看 `service.log` 和歌曲目录下 `logs/` 中的日志，解决问题后再启动。 |
| 找不到模型 | 运行 `acemusic download`，或用 `acemusic service start --models DIR` 指定已有的模型文件夹 |
| 进程因内存不足被终止 | 停止其他加载了模型的服务，选择更低精度，或使用 `--staged` 启动 |
| `score` 或 `--cover` 提示需要 SheetSage2 | 按 [COVER.md](COVER.md) 完成设置，再用 `acemusic sheetsage2` 检查 |
