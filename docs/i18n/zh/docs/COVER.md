<a id="make-a-cover"></a>

# 翻唱一首歌

[English](../../../COVER.md) · 简体中文 · [日本語](../../ja/docs/COVER.md) · [한국어](../../ko/docs/COVER.md)

翻唱会保留歌曲的旋律和和弦，改变其余一切：风格、乐器、人声、歌词。模型先根据你的描述构思新歌，再按你提供的乐谱继续生成音乐，省去自行编写乐谱的步骤。乐谱的速度、调性和拍号也会写入构思。

**在网页上操作**：点击曲库中的**上传音频**来上传歌曲（也可以选择你生成的歌曲），打开歌曲，点击**翻唱**。如果上传文件的标签中包含标题、歌词和描述（注释），歌曲会自动读取这些内容；没有的字段则留空，你可以在歌曲视图中填写。首次使用时，页面会显示 SheetSage2 的安装方法（见下文），并要求你填写其文件夹路径；点击**检查**会试运行一次，确认能否使用。随后，SheetSage2 会将歌曲转成乐谱，与歌曲一起保存，并在乐谱面板中打开，供你播放和编辑。如果歌曲由本模型生成且带有乐谱，就直接使用它自己的乐谱。接着，将歌曲从曲库拖到创作区的**参考歌曲**上（如果歌词栏为空，会自动填入该歌曲的歌词），写好描述，再点击**生成**：翻唱会遵循乐谱，时长与参考歌曲相同。

本节其余部分介绍如何在命令行中完成同样的操作。

**1. 安装 SheetSage2，将歌曲转成乐谱。** [SheetSage2](https://huggingface.co/m-a-p/SheetSage2) 需要你自行下载和运行，本仓库不包含它。你需要有权访问 Hugging Face 上的 SheetSage2 仓库及其 [MERT-v2-FullSong](https://huggingface.co/m-a-p/MERT-v2-FullSong) 编码器（两者合计约 2.7 GB），并安装 Python 3.10 或 3.11 和 FFmpeg。其权重采用 CC BY-NC 4.0 许可（仅限非商业用途）。请使用独立的文件夹，按页面要求组织目录：

```sh
mkdir sheetsage2 && cd sheetsage2
hf download m-a-p/SheetSage2 --local-dir SheetSage2
hf download m-a-p/MERT-v2-FullSong --local-dir MERT-v2-FullSong
python3.11 -m venv .venv
.venv/bin/pip install torch==2.8.0 torchaudio==2.8.0 -r SheetSage2/requirements.txt
.venv/bin/python SheetSage2/infer.py song.mp3 --output cover-score
```

在 Windows 上，对应命令为 `py -3.11 -m venv .venv`、`.venv\Scripts\pip install ...` 和 `.venv\Scripts\python SheetSage2\infer.py ...`。

服务会在该环境中运行 SheetSage2，每首歌使用一个进程（`acemusic/cover/sheetsage2_runner.py`），因此它的依赖与本软件包的依赖相互隔离。在 GPU 上运行时，除了音乐模型占用的显存，还需要为它预留显存：据 SheetSage2 自身测量，在 H100 上的峰值约为 6 GB。

使用 NVIDIA 显卡时，请按 SheetSage2 模型卡的说明，从 PyTorch 的 CUDA 源安装 PyTorch。在 Mac 上，从 PyPI 安装的 PyTorch 即可使用，通过 `--device mps` 启用 GPU：在 M5 Max 上，一首 60 秒的歌曲在加载 3 到 23 秒之后，在 Metal 上处理耗时 9 到 11 秒，在 CPU 上耗时 23 秒，两者得到的乐谱相同（使用 Homebrew 安装的 FFmpeg 7.0）。

上面的完整模式会输出与模型训练时相同的乐谱格式：一个人声声部、一个器乐声部，并带有和弦名称。将本模型生成的一首歌转成乐谱后，31 个人声小节中有 30 个还原了原始乐谱。`--melody-only` 会省略和弦，让伴奏有更多发挥空间。检查乐谱时请一边听原曲：转谱错误也会带入翻唱。

**2. 生成翻唱**，使用 `cover-score/score.abc`：

```sh
acemusic run "Acoustic folk, fingerpicked guitar, soft female vocal" \
  --score cover-score/score.abc --duration 185 --lyrics-file lyrics.txt -o cover.flac
```

`acemusic run "…" --cover song.mp3` 可以一次完成以上两步：上传歌曲，用 SheetSage2 转成乐谱（需先通过 `acemusic sheetsage2 FOLDER` 完成设置），再生成与原曲时长相同的翻唱。

将 `--duration` 设为原曲时长。按这种方式生成翻唱后，再将其转成乐谱，31 个小节中有 30 个保留了原曲的人声音高，所有小节都保留了和弦。在网页上，也可以用导入或编辑后的乐谱发起翻唱：点击**生成音频**，即可根据表单内容生成新歌。通过 HTTP 操作时，`POST /api/library/upload` 接收以音频文件为请求体的上传，并将其加入曲库；`POST /api/sessions/{id}/score` 返回歌曲的乐谱（如果没有乐谱，则用 SheetSage2 转谱）；然后将这份 ABC 作为 `score` 字段，与其他字段一起提交到 `/api/sessions`。
