# The `acemusic` command

English · [简体中文](i18n/zh/docs/CLI.md) · [日本語](i18n/ja/docs/CLI.md) · [한국어](i18n/ko/docs/CLI.md)

`acemusic` makes songs from a terminal. It talks to a service on this computer that keeps the models in memory, and starts that service by itself when it is not running. The same service serves the [page and the desktop app](APP.md) and the [HTTP API](API.md), so a song made in one shows up in the others.

This guide goes through the commands by task. Every option of every command is in the [generated reference](../skills/acemusic/references/cli.md), which is the output of `--help`.

- [Before the first song](#before-the-first-song)
- [Make a song](#make-a-song)
- [Lyrics, length and seed](#lyrics-length-and-seed)
- [Examples and saved prompts](#examples-and-saved-prompts)
- [The library](#the-library)
- [Save audio](#save-audio)
- [Scores](#scores)
- [Pause, continue, stop, regenerate](#pause-continue-stop-regenerate)
- [Covers](#covers)
- [The service](#the-service)
- [Models and this computer](#models-and-this-computer)
- [Measure speed](#measure-speed)
- [Scripts and agents](#scripts-and-agents)
- [Without the service](#without-the-service)
- [Environment variables](#environment-variables)
- [When something fails](#when-something-fails)

## Before the first song

The one-line installer in [INSTALL.md](INSTALL.md) installs the program, prepares its Python environment and downloads the models. Done by hand, these are three commands:

```sh
acemusic setup       # the Python environment; loads no model
acemusic download    # the model files this computer loads
acemusic run "Warm jazz piano" -o piano.flac
```

`acemusic --help` lists the commands and `acemusic COMMAND --help` one command's options. `acemusic --version` prints the version.

## Make a song

```sh
acemusic run "warm indie folk, fingerpicked guitar, soft female vocal" -o folk.flac
```

The description says what the song should sound like: style, instruments, mood, voice, tempo. The first `run` starts the service and waits while the models load; later ones start at once.

While it works, the terminal shows the plan the model wrote (caption, tempo, key, metre, length, language), a progress bar of generated seconds against planned seconds, and the time each stage took. When the song is finished it is saved to the file given with `-o`, and the command prints the path.

| Where the audio goes | Command |
| --- | --- |
| A file | `acemusic run "…" -o song.flac` |
| Another format | `-o song.mp3`, `-o song.wav`, or `--format mp3` |
| A pipe or a redirect | `acemusic run "…" > song.flac`, or `-o -` |
| Only the library | on a terminal, `run` without `-o` keeps the song in the library; save it later with `export` |

The audio is written when the song is complete. To listen while it is being made, open the page (`acemusic ps` prints its address) and press play.

Ctrl-C during `run` stops that song and leaves the service running. What was generated so far stays in the library.

## Lyrics, length and seed

```sh
acemusic run "synth pop, bright female vocal, 118 BPM" \
  --lyrics-file lyrics.txt --duration 150 --seed 42 -o pop.flac
```

| Option | Meaning |
| --- | --- |
| `--lyrics TEXT` | Lyrics given on the command line |
| `--lyrics-file FILE` | Lyrics from a UTF-8 file; `-` reads them from standard input, so `cat lyrics.txt \| acemusic run "…" --lyrics-file -` works |
| `--duration SECONDS` | Target length, up to 600. Without it the model decides. A song can end before the target; the result reports the real length. |
| `--seed N` | Sampling seed. The same seed gives the same song only with the same models, backend, precision and concurrency. |
| `--whole-song` | Render the audio once after all music tokens, instead of in windows as they arrive |
| `--concurrency N` | 1 to 4. Lets the service generate this song together with other queued songs that ask for the same number. It does not make N songs. |

Lyrics use section tags on their own lines. Leave the lyrics out for an instrumental.

```text
[Verse]
Morning light on the kitchen floor
Coffee steam and an open door

[Chorus]
Stay a little longer
```

## Examples and saved prompts

The program carries 200 example prompts in 30 languages, plus instrumentals. They work without the service.

```sh
acemusic examples                               # all of them
acemusic examples --language en --style jazz    # filter
acemusic run --example 009 -o duet.flac         # make that one
```

```text
ID    LANGUAGE   STYLE   DESCRIPTION
009   en         Jazz    Jazz with Rock Elements singing a Duet (male + female); …
```

`--language` takes a language code or `instrumental`; `--style` matches part of a style name.

Keep your own description and lyrics as a prompt. Saved prompts are shared with the page.

```sh
acemusic prompt save "Warm jazz piano" --name "Evening piano" --language instrumental --style jazz
acemusic examples --mine                        # saved prompts; their IDs begin with m
acemusic run --example m66160a -o evening.flac
acemusic prompt rm m66160a
```

Deleting a prompt does not delete songs made from it.

## The library

Every song is kept in the library, with its description, lyrics, plan, seed and score.

```sh
acemusic list                 # the 20 newest songs
acemusic list --limit 0       # all of them
acemusic show 71e7e6b0        # one song's details
```

```text
ID         TITLE           LENGTH   STATUS     MODIFIED
71e7e6b0   Evening piano   0:30     complete   2026-12-02 18:56
```

A song is named by its ID, by the start of its ID as `list` shows it, or by its exact title. Titles can repeat, so scripts should use IDs.

| Command | What it does |
| --- | --- |
| `acemusic show SONG` | Title, status, plan, description and lyrics |
| `acemusic show SONG --lyrics` | Only the lyrics; `--caption` only the description, `--score` only the score |
| `acemusic edit SONG --title "New title"` | Rename a song |
| `acemusic upload FILE` | Add an audio file to the library. Title, description and lyrics come from the file's tags. Up to 300 MB. |
| `acemusic edit SONG --description "…" --lyrics-file lyrics.txt` | Change an uploaded song's description and lyrics |

## Save audio

```sh
acemusic export 71e7e6b0 -o song.mp3
acemusic export 71e7e6b0 --format wav > song.wav
```

`export` saves a song from the library as FLAC, MP3 or WAV: 48 kHz stereo, loudness-matched to −16 LUFS. The format follows the file extension unless `--format` names one. A stopped song can be exported too; the file holds what was generated.

## Scores

With `--abc` the model writes a musical score in [ABC notation](https://abcnotation.com/) before the music and then follows it.

```sh
acemusic run "acoustic guitar ballad" --abc -o song.flac     # writes song.flac and song.abc
acemusic score 71e7e6b0                                      # print a saved song's score
acemusic score 71e7e6b0 -o song.mid                          # save it as MIDI
```

| Option on `run`, `resume`, `retake`, `export` | Meaning |
| --- | --- |
| `--score-format abc\|midi\|musicxml` | Format of the score saved beside the audio; ABC by default |
| `--score-output FILE` | Where to save the score; the format follows the extension (`.abc`, `.mid`, `.midi`, `.xml`, `.musicxml`) |

A song without a score gets no score file. `acemusic score SONG` on such a song transcribes it, which needs [SheetSage2](COVER.md).

ABC needs no extra tool. MIDI uses `abc2midi` and MusicXML uses `abc2xml`; install them yourself and, when they are not on `PATH`, name them with `ACEMUSIC_ABC2MIDI` and `ACEMUSIC_ABC2XML`. The details are in [Score exports](../skills/acemusic/references/workflows.md#score-exports).

To make a song that follows a score you already have, give the file and a length:

```sh
acemusic run "string quartet, warm hall" --score melody.abc --duration 120 -o quartet.flac
```

## Pause, continue, stop, regenerate

`run` holds its terminal until the song is finished. These commands are for a second terminal or a script.

```sh
acemusic ps                         # what is being generated
acemusic pause 71e7e6b0             # pause it; the waiting run exits with status 1
acemusic resume 71e7e6b0 -o song.flac
acemusic stop 71e7e6b0              # end it and keep what was generated
```

Without a song, `pause`, `stop` and `resume` act on the song being generated. `pause` and `stop` keep the models loaded and never start a service that is not running. `stop` ends a song; to shut the service down, use `acemusic service stop`.

`retake` keeps the beginning of a song and writes the rest again, as a new song. The original stays.

```sh
acemusic retake 71e7e6b0 --at 30 --seed 43 -o variation.flac
```

The cut is rounded down to a whole music token, 80 ms: `--at 5` cuts at 4.96 s.

## Covers

A cover keeps a song's melody and chords and writes a new arrangement from your description. The melody comes from the song's score; for an uploaded song, SheetSage2 transcribes it first.

```sh
acemusic sheetsage2                                   # is SheetSage2 set up?
acemusic sheetsage2 /path/to/sheetsage2-folder        # check a folder and remember it
acemusic run "jazz trio, brushed drums, gentle vocal" --cover original.flac -o cover.flac
acemusic run "8-bit chiptune" --cover 71e7e6b0 -o chip.flac
```

`--cover` takes an audio file or a song in the library. The cover has the length of the original and, unless you give lyrics, its lyrics. Setting up SheetSage2 is described in [COVER.md](COVER.md).

## The service

One service holds the models for the command, the page and the desktop app. A command that needs it starts it in the background.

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

`ps` only looks; it never starts the service. `STATE` is `warming` while the models load, `ready`, or `failed`.

There are four ways to stop the service, and each frees the models' memory:

| From | How |
| --- | --- |
| A terminal | `acemusic service stop` |
| The terminal that runs `acemusic serve` | Ctrl-C |
| The page | **Settings**, then **Stop the service** |
| The desktop app | close the window, or **Stop service and quit** in the tray menu |

If the service is ended from outside (the process is killed, or the computer shuts down), its model processes end with it.

The service listens on this computer only, at `http://127.0.0.1:23765`. When another program holds that port it takes the next free one up to 23784, and the commands find it by themselves. `--port` names a port; later commands then need `ACEMUSIC_HOST`:

```sh
acemusic service start --port 8776
ACEMUSIC_HOST=http://127.0.0.1:8776 acemusic ps
```

`service start` and `serve` take options that choose the models and how they run: `--models DIR`, `--out DIR` (where songs are kept), `--backend`, `--lm-backend`, `--bits`, `--precision`, `--staged` and more. They apply to that launch and are not saved. A service that is already running keeps the options it started with; stop it first to change them. The [service guide](../skills/acemusic/references/service.md) explains each option, the backends and the files the service writes.

A service started in the background logs to `~/.config/acemusic/service.log`.

## Models and this computer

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

| Option on `download` | Meaning |
| --- | --- |
| `--models DIR` | Folder to download into; it is remembered as the models folder |
| `--source huggingface\|modelscope\|auto` | Where to download from. `auto` uses Hugging Face when it answers, else ModelScope. |
| `--precision bf16\|int8\|int4\|fp8\|mxfp8` | Another language-model precision than the one chosen for this GPU |
| `--dry-run` | Show what would be downloaded and stop |

A download that is interrupted continues where it stopped when the command is run again.

`acemusic setup` prepares the Python environment the models run in. `--with-drafter` also prepares the draft model that speeds up the language model on NVIDIA GPUs. Developers who manage their own environment set `ACEMUSIC_PYTHON` to its interpreter instead.

## Measure speed

```sh
acemusic profile              # four fixed songs on this computer; asks before it starts
acemusic profile --yes -o report.md
acemusic profile --full       # also compare precisions, streaming and concurrency
acemusic profile --list       # saved reports
acemusic profile --show latest
```

The report gives, for each song, the time of every stage, the language model's tokens per second, the realtime factor and the memory peak. [PROFILE.md](PROFILE.md) explains how to read it.

## Scripts and agents

Every client command takes `--json`, which prints one JSON result on standard output; progress and errors go to standard error. `--quiet` hides the progress.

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

Keep the `id` and use it in later commands. Save audio with `-o` when you read JSON, so the two do not share standard output.

| Exit status | Meaning |
| --- | --- |
| 0 | The command succeeded |
| 1 | It failed, or the song it waited for was paused or stopped |
| 2 | The arguments are wrong |
| 130 | Interrupted with Ctrl-C |

The output contracts, in full, are in [CLI workflows](../skills/acemusic/references/workflows.md). The repository also carries an [agent skill](../skills/acemusic/SKILL.md) that teaches a coding agent these commands.

## Without the service

`python -m acemusic.generate` makes one song in one process, without the service. It is for development: the models load for that song and are gone when it ends. It takes the backend options of `acemusic serve`.

| Option | Meaning |
| --- | --- |
| `--bits 4\|8\|16` | Language-model precision |
| `--backend`, `--lm-backend` | Choose the backend yourself |
| `--staged` | Run the language model to the end before the audio models start |
| `--quiet` | Keep the model processes' logs in the song's `logs/` folder instead of also printing them |

## Environment variables

| Variable | Meaning |
| --- | --- |
| `ACEMUSIC_HOST` | Address of the service the commands talk to, for example `http://127.0.0.1:8776` |
| `ACEMUSIC_PYTHON` | Python interpreter of your own model environment; skips the managed one |
| `ACEMUSIC_RUNTIME_DIR` | Where the managed Python environment lives |
| `ACEMUSIC_UV` | The `uv` program `setup` uses |
| `ACEMUSIC_MODEL_REPOSITORY` | Another model repository for `download` |
| `HF_TOKEN`, `HF_ENDPOINT`, `MODELSCOPE_API_TOKEN`, `MODELSCOPE_DOMAIN` | Access token and mirror for the two hubs |
| `ACEMUSIC_ABC2MIDI`, `ACEMUSIC_ABC2XML` | The score converters |
| `ACEMUSIC_LOW_VRAM`, `ACEMUSIC_SPLIT_VOCAB`, `ACEMUSIC_DECODER_HALF`, `ACEMUSIC_AUDIO_VRAM_GIB`, `ACEMUSIC_AUTO_CONFIG` | Memory switches of the NVIDIA runtime; see the [service guide](../skills/acemusic/references/service.md#launch-configuration-chosen-for-the-gpu) |
| `NO_COLOR` | Any value turns colours off |

Settings are saved in `~/.config/acemusic/settings.json` (under `XDG_CONFIG_HOME` when it is set).

## When something fails

| What you see | What to do |
| --- | --- |
| `acemusic: command not found` | The install directory, `~/.local/bin` by default, is not on `PATH`. Add it, or run the program by its full path. |
| `ps` says the service is not running | Normal before the first song. `acemusic service start` starts it. |
| The state stays `warming` | The models are loading. If nothing moves, read `~/.config/acemusic/service.log`. |
| The state is `failed` | Read `service.log` and the logs in the songs folder's `logs/`; fix the cause before starting again. |
| The models are not found | `acemusic download`, or `acemusic service start --models DIR` for a folder you already have |
| A process was killed for memory | Stop other services that hold models, choose a smaller precision, or start with `--staged` |
| `score` or `--cover` asks for SheetSage2 | Set it up as in [COVER.md](COVER.md) and check with `acemusic sheetsage2` |
