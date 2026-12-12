<a id="the-acemusic-command"></a>

# `acemusic` コマンド

[English](../../../CLI.md) · [简体中文](../../zh/docs/CLI.md) · 日本語 · [한국어](../../ko/docs/CLI.md)

`acemusic` はターミナルから曲を作るためのコマンドです。このコンピューター上でモデルをメモリに保持するサービスと通信し、サービスが起動していなければ自動で起動します。[Web ページとデスクトップアプリ](APP.md)、[HTTP API](API.md) も同じサービスを使うため、どこで作った曲も、ほかのクライアントに表示されます。

このガイドでは、目的別にコマンドを説明します。各コマンドのすべてのオプションは、`--help` の出力から[自動生成されるリファレンス](../skills/acemusic/references/cli.md) に記載されています。

- [最初の曲を作る前に](#before-the-first-song)
- [曲を作る](#make-a-song)
- [歌詞、長さ、シード](#lyrics-length-and-seed)
- [サンプルと保存したプロンプト](#examples-and-saved-prompts)
- [ライブラリ](#the-library)
- [オーディオを保存する](#save-audio)
- [楽譜](#scores)
- [一時停止、再開、停止、再生成](#pause-continue-stop-regenerate)
- [カバー曲](#covers)
- [サービス](#the-service)
- [モデルとこのコンピューター](#models-and-this-computer)
- [速度を測定する](#measure-speed)
- [スクリプトとエージェント](#scripts-and-agents)
- [サービスを使わずに生成する](#without-the-service)
- [環境変数](#environment-variables)
- [問題が起きたとき](#when-something-fails)

<a id="before-the-first-song"></a>

## 最初の曲を作る前に

[INSTALL.md](INSTALL.md) にある 1 行のインストールコマンドで、プログラムのインストール、Python 環境の準備、モデルのダウンロードを行えます。手動で進める場合は、次の 3 つのコマンドを実行します。

```sh
acemusic setup       # the Python environment; loads no model
acemusic download    # the model files this computer loads
acemusic run "Warm jazz piano" -o piano.flac
```

`acemusic --help` はコマンドの一覧を、`acemusic COMMAND --help` は各コマンドのオプションを表示します。`acemusic --version` はバージョンを表示します。

<a id="make-a-song"></a>

## 曲を作る

```sh
acemusic run "warm indie folk, fingerpicked guitar, soft female vocal" -o folk.flac
```

曲の説明には、スタイル、楽器、雰囲気、歌声、テンポなど、どのような曲にしたいかを書きます。初回の `run` はサービスを起動し、モデルの読み込みを待ちます。以降はすぐに生成が始まります。

生成中は、モデルが作成した計画（曲の説明、テンポ、調、拍子、長さ、言語）、予定の秒数に対する生成済みの秒数を示す進捗バー、各段階の所要時間がターミナルに表示されます。曲が完成すると、`-o` で指定したファイルに保存され、そのパスが表示されます。

| オーディオの出力先 | コマンド |
| --- | --- |
| ファイル | `acemusic run "…" -o song.flac` |
| 別の形式 | `-o song.mp3`、`-o song.wav`、または `--format mp3` |
| パイプまたはリダイレクト | `acemusic run "…" > song.flac`、または `-o -` |
| ライブラリのみ | ターミナルで `-o` を付けずに `run` を実行すると、曲はライブラリに保存されます。後から `export` でファイルに保存できます。 |

オーディオは曲が完成した時点で書き出されます。生成中に聴くには、Web ページを開いて（`acemusic ps` でアドレスを確認できます）再生ボタンを押してください。

`run` の実行中に Ctrl-C を押すと、その曲の生成が停止し、サービスは動作を続けます。それまでに生成された内容はライブラリに残ります。

<a id="lyrics-length-and-seed"></a>

## 歌詞、長さ、シード

```sh
acemusic run "synth pop, bright female vocal, 118 BPM" \
  --lyrics-file lyrics.txt --duration 150 --seed 42 -o pop.flac
```

| オプション | 意味 |
| --- | --- |
| `--lyrics TEXT` | コマンドラインで歌詞を指定します。 |
| `--lyrics-file FILE` | UTF-8 ファイルから歌詞を読み込みます。`-` を指定すると標準入力から読み込むため、`cat lyrics.txt \| acemusic run "…" --lyrics-file -` として使えます。 |
| `--duration SECONDS` | 目標の長さを秒単位で指定します。上限は 600 です。省略するとモデルが決定します。目標より短く終わることもあり、結果には実際の長さが表示されます。 |
| `--seed N` | サンプリングに使う乱数シードです。同じシードで同じ曲になるのは、モデル、バックエンド、精度、同時実行数もすべて同じ場合に限ります。 |
| `--whole-song` | 音楽トークンが届くたびにウィンドウ単位でレンダリングする代わりに、すべての音楽トークンがそろってから一度にレンダリングします。 |
| `--concurrency N` | 1 から 4 を指定します。同じ同時実行数を指定してキューにあるほかの曲と、この曲を並行して生成できるようにします。N 曲を作る指定ではありません。 |

歌詞のセクションタグは、それぞれ独立した行に書きます。インストゥルメンタルにする場合は、歌詞を省略してください。

```text
[Verse]
Morning light on the kitchen floor
Coffee steam and an open door

[Chorus]
Stay a little longer
```

<a id="examples-and-saved-prompts"></a>

## サンプルと保存したプロンプト

プログラムには、30 言語のサンプルプロンプト 200 件と、インストゥルメンタル用のプロンプトが付属しています。サービスが起動していなくても利用できます。

```sh
acemusic examples                               # all of them
acemusic examples --language en --style jazz    # filter
acemusic run --example 009 -o duet.flac         # make that one
```

```text
ID    LANGUAGE   STYLE   DESCRIPTION
009   en         Jazz    Jazz with Rock Elements singing a Duet (male + female); …
```

`--language` には言語コードまたは `instrumental` を指定します。`--style` はスタイル名の一部で絞り込みます。

自分で書いた曲の説明と歌詞をプロンプトとして保存できます。保存したプロンプトは Web ページと共有されます。

```sh
acemusic prompt save "Warm jazz piano" --name "Evening piano" --language instrumental --style jazz
acemusic examples --mine                        # saved prompts; their IDs begin with m
acemusic run --example m66160a -o evening.flac
acemusic prompt rm m66160a
```

プロンプトを削除しても、それを使って作った曲は削除されません。

<a id="the-library"></a>

## ライブラリ

すべての曲は、曲の説明、歌詞、計画、シード、楽譜とともにライブラリに保存されます。

```sh
acemusic list                 # the 20 newest songs
acemusic list --limit 0       # all of them
acemusic show 71e7e6b0        # one song's details
```

```text
ID         TITLE           LENGTH   STATUS     MODIFIED
71e7e6b0   Evening piano   0:30     complete   2026-12-02 18:56
```

曲は、ID、`list` に表示される ID の先頭部分、または完全一致するタイトルで指定できます。同じタイトルの曲が複数存在することがあるため、スクリプトでは ID を使ってください。

| コマンド | 機能 |
| --- | --- |
| `acemusic show SONG` | タイトル、状態、計画、曲の説明、歌詞を表示します。 |
| `acemusic show SONG --lyrics` | 歌詞だけを表示します。`--caption` は曲の説明だけ、`--score` は楽譜だけを表示します。 |
| `acemusic edit SONG --title "New title"` | 曲のタイトルを変更します。 |
| `acemusic upload FILE` | オーディオファイルをライブラリに追加します。タイトル、曲の説明、歌詞はファイルのタグから取得します。上限は 300 MB です。 |
| `acemusic edit SONG --description "…" --lyrics-file lyrics.txt` | アップロードした曲の説明と歌詞を変更します。 |

<a id="save-audio"></a>

## オーディオを保存する

```sh
acemusic export 71e7e6b0 -o song.mp3
acemusic export 71e7e6b0 --format wav > song.wav
```

`export` は、ライブラリの曲を FLAC、MP3、WAV 形式で保存します。オーディオは 48 kHz ステレオで、ラウドネスは −16 LUFS にそろえられます。形式はファイルの拡張子で決まり、`--format` を指定した場合はそちらが優先されます。生成を停止した曲も書き出せます。その場合、ファイルには生成済みの内容が保存されます。

<a id="scores"></a>

## 楽譜

`--abc` を付けると、モデルは音楽を生成する前に [ABC 記譜法](https://abcnotation.com/) で楽譜を作成し、その楽譜に沿って音楽を生成します。

```sh
acemusic run "acoustic guitar ballad" --abc -o song.flac     # writes song.flac and song.abc
acemusic score 71e7e6b0                                      # print a saved song's score
acemusic score 71e7e6b0 -o song.mid                          # save it as MIDI
```

| `run`、`resume`、`retake`、`export` のオプション | 意味 |
| --- | --- |
| `--score-format abc\|midi\|musicxml` | オーディオファイルと同じ場所に保存する楽譜の形式です。デフォルトは ABC です。 |
| `--score-output FILE` | 楽譜の保存先を指定します。形式は拡張子（`.abc`、`.mid`、`.midi`、`.xml`、`.musicxml`）で決まります。 |

楽譜のない曲では、楽譜ファイルは保存されません。その曲に対して `acemusic score SONG` を実行すると採譜が行われ、[SheetSage2](COVER.md) が必要になります。

ABC には追加のツールは不要です。MIDI には `abc2midi`、MusicXML には `abc2xml` を使います。それぞれ自分でインストールし、`PATH` が通っていない場合は `ACEMUSIC_ABC2MIDI` と `ACEMUSIC_ABC2XML` で実行ファイルを指定してください。詳しくは[楽譜の書き出し](../skills/acemusic/references/workflows.md#score-exports) を参照してください。

手元にある楽譜に沿って曲を作るには、楽譜ファイルと長さを指定します。

```sh
acemusic run "string quartet, warm hall" --score melody.abc --duration 120 -o quartet.flac
```

<a id="pause-continue-stop-regenerate"></a>

## 一時停止、再開、停止、再生成

`run` の実行中は、曲が完成するまでそのターミナルで次の操作を行えません。以下のコマンドは、別のターミナルやスクリプトから使います。

```sh
acemusic ps                         # what is being generated
acemusic pause 71e7e6b0             # pause it; the waiting run exits with status 1
acemusic resume 71e7e6b0 -o song.flac
acemusic stop 71e7e6b0              # end it and keep what was generated
```

曲を指定しない場合、`pause`、`stop`、`resume` は生成中の曲を対象にします。`pause` と `stop` はモデルを読み込んだ状態に保ち、サービスが起動していなければ起動しません。`stop` は曲の生成を終了します。サービスを終了するには、`acemusic service stop` を使います。

`retake` は曲の冒頭を残し、それ以降を生成し直して新しい曲にします。元の曲は残ります。

```sh
acemusic retake 71e7e6b0 --at 30 --seed 43 -o variation.flac
```

カット位置は、音楽トークン 1 個分（80 ms）単位で切り捨てられます。`--at 5` なら 4.96 s の位置になります。

<a id="covers"></a>

## カバー曲

カバー曲では、元の曲のメロディーとコードを保ちながら、指定した説明に基づいて新しいアレンジを作ります。メロディーは曲の楽譜から取得します。アップロードした曲の場合は、まず SheetSage2 で採譜します。

```sh
acemusic sheetsage2                                   # is SheetSage2 set up?
acemusic sheetsage2 /path/to/sheetsage2-folder        # check a folder and remember it
acemusic run "jazz trio, brushed drums, gentle vocal" --cover original.flac -o cover.flac
acemusic run "8-bit chiptune" --cover 71e7e6b0 -o chip.flac
```

`--cover` には、オーディオファイルかライブラリ内の曲を指定します。カバー曲の長さは元の曲と同じで、歌詞を指定しなければ元の歌詞を使います。SheetSage2 のセットアップ方法は [COVER.md](COVER.md) に記載されています。

<a id="the-service"></a>

## サービス

1 つのサービスが、コマンド、Web ページ、デスクトップアプリで使うモデルを保持します。サービスが必要なコマンドを実行すると、バックグラウンドで自動的に起動します。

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

`ps` は状態を確認するだけで、サービスを起動しません。`STATE` は、モデルの読み込み中は `warming`、準備ができると `ready`、失敗すると `failed` になります。

サービスを終了する方法は 4 つあります。どの方法でも、モデルが使用していたメモリを解放します。

| 操作する場所 | 方法 |
| --- | --- |
| ターミナル | `acemusic service stop` |
| `acemusic serve` を実行しているターミナル | Ctrl-C |
| Web ページ | **設定**を開き、**サービスを停止**を選択します。 |
| デスクトップアプリ | ウィンドウを閉じるか、トレイメニューで**サービスを停止して終了**を選択します。 |

外部からサービスが終了された場合（プロセスの強制終了やコンピューターのシャットダウンなど）も、モデルのプロセスはサービスとともに終了します。

サービスは、このコンピューター内からのみ接続できる `http://127.0.0.1:23765` で待ち受けます。別のプログラムがそのポートを使っている場合は、23784 までの範囲で次の空きポートを使います。コマンドは接続先を自動的に検出します。`--port` でポートを指定した場合、それ以降のコマンドには `ACEMUSIC_HOST` が必要です。

```sh
acemusic service start --port 8776
ACEMUSIC_HOST=http://127.0.0.1:8776 acemusic ps
```

`service start` と `serve` には、モデルと実行方法を選ぶためのオプションがあります。`--models DIR`、`--out DIR`（曲の保存先）、`--backend`、`--lm-backend`、`--bits`、`--precision`、`--staged` などです。これらはその起動時にのみ適用され、保存されません。すでに起動しているサービスは、起動時のオプションを使い続けます。変更するには、まずサービスを終了してください。[サービスガイド](../skills/acemusic/references/service.md) では、各オプション、バックエンド、サービスが書き込むファイルを説明しています。

バックグラウンドで起動したサービスは、`~/.config/acemusic/service.log` にログを書き込みます。

<a id="models-and-this-computer"></a>

## モデルとこのコンピューター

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

| `download` のオプション | 意味 |
| --- | --- |
| `--models DIR` | ダウンロード先のフォルダーを指定します。モデルのフォルダーとして記憶されます。 |
| `--source huggingface\|modelscope\|auto` | ダウンロード元を指定します。`auto` は Hugging Face が応答すればそちらを使い、応答しなければ ModelScope を使います。 |
| `--precision bf16\|int8\|int4\|fp8\|mxfp8` | この GPU 向けに選ばれた精度とは別の言語モデルの精度を指定します。 |
| `--dry-run` | ダウンロード予定の内容を表示して終了します。 |

ダウンロードが中断した場合は、コマンドを再実行すると中断した位置から再開します。

`acemusic setup` はモデルを実行する Python 環境を準備します。`--with-drafter` を付けると、NVIDIA GPU で言語モデルを高速化するドラフトモデルも準備します。自分で環境を管理する開発者は、代わりにその環境のインタープリターを `ACEMUSIC_PYTHON` に設定します。

<a id="measure-speed"></a>

## 速度を測定する

```sh
acemusic profile              # four fixed songs on this computer; asks before it starts
acemusic profile --yes -o report.md
acemusic profile --full       # also compare precisions, streaming and concurrency
acemusic profile --list       # saved reports
acemusic profile --show latest
```

レポートには、曲ごとの各段階の所要時間、言語モデルの 1 秒あたりのトークン数、RTF（実時間係数）、メモリ使用量のピークが記載されます。レポートの読み方は [PROFILE.md](PROFILE.md) で説明しています。

<a id="scripts-and-agents"></a>

## スクリプトとエージェント

すべてのクライアントコマンドで `--json` を指定でき、1 つの JSON 結果を標準出力に出力します。進捗とエラーは標準エラー出力に送られます。`--quiet` は進捗を非表示にします。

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

`id` を保存し、以降のコマンドで使ってください。JSON を受け取る場合は、オーディオと JSON が同じ標準出力に混在しないよう、`-o` でオーディオをファイルに保存してください。

| 終了ステータス | 意味 |
| --- | --- |
| 0 | コマンドが成功しました。 |
| 1 | コマンドが失敗したか、完了を待っていた曲の生成が一時停止または停止されました。 |
| 2 | 引数に誤りがあります。 |
| 130 | Ctrl-C で中断されました。 |

出力の仕様の全容は [CLI ワークフロー](../skills/acemusic/references/workflows.md) に記載されています。リポジトリには、コーディングエージェントにこれらのコマンドを教える[エージェントスキル](../skills/acemusic/guide.md) も含まれています。

<a id="without-the-service"></a>

## サービスを使わずに生成する

`python -m acemusic.generate` は、サービスを使わずに 1 つのプロセスで 1 曲を作ります。開発用の機能で、曲の生成時にモデルを読み込み、終了すると解放します。`acemusic serve` のバックエンドオプションを使えます。

| オプション | 意味 |
| --- | --- |
| `--bits 4\|8\|16` | 言語モデルの精度です。 |
| `--backend`, `--lm-backend` | バックエンドを自分で指定します。 |
| `--staged` | 言語モデルの処理を最後まで実行してから、オーディオモデルを動かします。 |
| `--quiet` | モデルのプロセスのログを画面には表示せず、曲の `logs/` フォルダーに保存します。 |

<a id="environment-variables"></a>

## 環境変数

| 変数 | 意味 |
| --- | --- |
| `ACEMUSIC_HOST` | コマンドの接続先となるサービスのアドレスです。例は `http://127.0.0.1:8776` です。 |
| `ACEMUSIC_PYTHON` | 自分で用意したモデル実行環境の Python インタープリターです。管理対象の環境は使いません。 |
| `ACEMUSIC_RUNTIME_DIR` | 管理対象の Python 環境の保存先です。 |
| `ACEMUSIC_UV` | `setup` が使う `uv` プログラムです。 |
| `ACEMUSIC_MODEL_REPOSITORY` | `download` で使う別のモデルリポジトリです。 |
| `HF_TOKEN`, `HF_ENDPOINT`, `MODELSCOPE_API_TOKEN`, `MODELSCOPE_DOMAIN` | 2 つのモデルハブのアクセストークンとミラーです。 |
| `ACEMUSIC_ABC2MIDI`, `ACEMUSIC_ABC2XML` | 楽譜の変換ツールです。 |
| `ACEMUSIC_LOW_VRAM`, `ACEMUSIC_SPLIT_VOCAB`, `ACEMUSIC_DECODER_HALF`, `ACEMUSIC_AUDIO_VRAM_GIB`, `ACEMUSIC_AUTO_CONFIG` | NVIDIA ランタイムのメモリ関連の設定です。[サービスガイド](../skills/acemusic/references/service.md#launch-configuration-chosen-for-the-gpu) を参照してください。 |
| `NO_COLOR` | 値を設定すると、どの値でも色表示が無効になります。 |

設定は `~/.config/acemusic/settings.json` に保存されます（`XDG_CONFIG_HOME` が設定されている場合は、その配下に保存されます）。

<a id="when-something-fails"></a>

## 問題が起きたとき

| 表示や症状 | 対処方法 |
| --- | --- |
| `acemusic: command not found` | インストール先のディレクトリ（デフォルトは `~/.local/bin`）が `PATH` に含まれていません。このディレクトリを追加するか、フルパスでプログラムを実行してください。 |
| `ps` でサービスが起動していないと表示されます。 | 最初の曲を作る前なら正常です。`acemusic service start` で起動できます。 |
| 状態が `warming` のままです。 | モデルを読み込んでいます。進まない場合は `~/.config/acemusic/service.log` を確認してください。 |
| 状態が `failed` です。 | `service.log` と、曲の保存フォルダーの `logs/` にあるログを確認し、原因を解消してから再起動してください。 |
| モデルが見つかりません。 | `acemusic download` を実行するか、手元のフォルダーを `acemusic service start --models DIR` で指定してください。 |
| メモリ不足でプロセスが強制終了されました。 | モデルを保持しているほかのサービスを終了するか、より低い精度を選ぶか、`--staged` を付けて起動してください。 |
| `score` または `--cover` で SheetSage2 が必要だと表示されます。 | [COVER.md](COVER.md) の手順でセットアップし、`acemusic sheetsage2` で確認してください。 |
