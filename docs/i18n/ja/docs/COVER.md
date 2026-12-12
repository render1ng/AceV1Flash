<a id="make-a-cover"></a>

# カバーを作成する

[English](../../../COVER.md) · [简体中文](../../zh/docs/COVER.md) · 日本語 · [한국어](../../ko/docs/COVER.md)

カバーでは、元の曲のメロディーとコードを保ちながら、スタイル、楽器、歌声、歌詞など、それ以外の要素をすべて変えます。モデルは入力された説明に基づいて新しい曲の構成を計画し、自分で楽譜を書く代わりに、指定された楽譜に沿って音楽を作ります。楽譜のテンポ、調、拍子も計画に取り込まれます。

**画面での操作**：ライブラリの **オーディオをアップロード** で曲をアップロードするか、生成済みの曲を選びます。曲を開いて **カバーを作成** を押してください。アップロードした曲のファイルにタグがあれば、タイトル、歌詞、説明（コメント）が読み込まれます。タグがなければ空欄になり、曲の画面で入力できます。初回は SheetSage2 のインストール方法（下記）が表示され、フォルダーの指定を求められます。**確認** を押すと、SheetSage2 を一度実行して動作を確認します。その後、SheetSage2 が曲を楽譜に変換します。楽譜は曲とともに保存され、楽譜パネルに表示されます。そこで再生や編集ができます。このモデルで楽譜付きで生成した曲は、生成時の楽譜を使います。続いて、ライブラリから「作曲」パネルの **参照曲** に曲をドラッグします。歌詞欄が空であれば、その曲の歌詞が入力されます。説明を書いて **生成** を押すと、楽譜に沿った、元の曲と同じ長さのカバーが生成されます。

ここからは、同じ操作をコマンドラインで行う方法を説明します。

**1. SheetSage2 をインストールして、曲を楽譜に変換します。** [SheetSage2](https://huggingface.co/m-a-p/SheetSage2) は、ご自身でダウンロードして実行してください。このリポジトリには含まれていません。Hugging Face 上の SheetSage2 のリポジトリと、そのエンコーダーである [MERT-v2-FullSong](https://huggingface.co/m-a-p/MERT-v2-FullSong) へのアクセス権（合計約 2.7 GB）、Python 3.10 または 3.11、FFmpeg が必要です。重みのライセンスは CC BY-NC 4.0（非商用）です。専用のフォルダーを用意し、画面で想定されている次の構成にしてください。

```sh
mkdir sheetsage2 && cd sheetsage2
hf download m-a-p/SheetSage2 --local-dir SheetSage2
hf download m-a-p/MERT-v2-FullSong --local-dir MERT-v2-FullSong
python3.11 -m venv .venv
.venv/bin/pip install torch==2.8.0 torchaudio==2.8.0 -r SheetSage2/requirements.txt
.venv/bin/python SheetSage2/infer.py song.mp3 --output cover-score
```

Windows では、対応する手順は `py -3.11 -m venv .venv`、`.venv\Scripts\pip install ...`、`.venv\Scripts\python SheetSage2\infer.py ...` です。

サービスはこの環境で、曲ごとに 1 つのプロセスを起動して SheetSage2 を実行します（`acemusic/cover/sheetsage2_runner.py`）。そのため、SheetSage2 の依存パッケージがこのパッケージの依存関係と混ざることはありません。GPU で実行する場合、音楽モデルが使う分とは別にメモリが必要です。SheetSage2 自体の測定では、H100 でのピーク使用量は約 6 GB です。

NVIDIA では、SheetSage2 のモデルカードに従って、PyTorch を CUDA 用のインデックスからインストールしてください。Mac では PyPI の PyTorch が使え、`--device mps` を指定すると GPU を使用します。M5 Max での測定では、読み込みに 3～23 秒かかった後、60 秒の曲の処理に Metal で 9～11 秒、CPU で 23 秒かかりました。どちらも同じ楽譜が得られました（FFmpeg は Homebrew の 7.0 を使用）。

上記のフルモードでは、モデルの学習に使われた形式の楽譜を出力します。ボーカルの声部と器楽の声部に、コード名が付いた形式です。このモデルで生成した曲を採譜したところ、ボーカルの 31 小節中 30 小節で生成時の楽譜が再現されました。`--melody-only` を指定するとコードが省かれ、伴奏の自由度が高くなります。曲を聴きながら楽譜を確認してください。採譜の誤りはカバーにも引き継がれます。

**2. カバーを生成します。** `cover-score/score.abc` を使います。

```sh
acemusic run "Acoustic folk, fingerpicked guitar, soft female vocal" \
  --score cover-score/score.abc --duration 185 --lyrics-file lyrics.txt -o cover.flac
```

`acemusic run "…" --cover song.mp3` は、両方の手順をまとめて実行します。曲をアップロードし、SheetSage2 で採譜して（事前に `acemusic sheetsage2 FOLDER` で設定が必要です）、元の曲と同じ長さのカバーを生成します。

`--duration` には元の曲の長さを指定してください。この方法で生成したカバーを再び採譜したところ、ボーカルの音高は 31 小節中 30 小節で、コードはすべての小節で保持されていました。画面では、インポートした楽譜や編集した楽譜からカバーを作ることもできます。**オーディオを生成** を押すと、その楽譜とフォームの内容を使って新しい曲が生成されます。HTTP では、`POST /api/library/upload` がリクエスト本文としてオーディオファイルを受け取り、ライブラリに追加します。`POST /api/sessions/{id}/score` は曲の楽譜を返し、楽譜がない場合は SheetSage2 で採譜します。返された ABC は、`/api/sessions` のほかのフィールドとともに `score` として送ります。
