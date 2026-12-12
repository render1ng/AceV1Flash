# Moore Threads GPU（MUSA）

[English](../../../MUSA.md) · [简体中文](../../zh/docs/MUSA.md) · 日本語 · [한국어](../../ko/docs/MUSA.md)

MUSA は Moore Threads の計算プラットフォームです。このページでは、Linux x86-64 上で ACE Music V1 Flash 用の MUSA 環境を準備します。PyTorch の MUSA ビルド、vLLM の MUSA ビルド、MATE 演算ライブラリ、および本パッケージを導入します。検証環境は MTT S5000（80 GB）、MUSA SDK 5.2.0、CPython 3.12、PyTorch 2.13、vLLM 0.32 です。

ここでは uv を使わず、従うべきロックファイルもありません。MUSA の wheel は Moore Threads 自身のパッケージインデックスから配布され、単一の Python バージョン向けに固定されているため、自分で用意した仮想環境に pip で導入します。

サービスがこの環境を用意することはありません。`acemusic setup` は固定された NVIDIA CUDA 環境を導入するため、Moore Threads のカードでは停止し、このページを案内します。`acemusic hardware` もカードを表示し、同じ説明を出します。以下で環境を準備し、そのインタープリターを `ACEMUSIC_PYTHON` に指定してください。

カードの使い方は次の二点で決まります。

- **精度。** 現在このプラットフォームで最も対応が進んでいるのは bfloat16 で、このページもそれで検証しています。FP8 もブロック単位のスケーリング経路で動作し、より小さくできます。MTT S5000 では INT4 には対応していません。デコード速度は FP8 のおよそ半分になります。
- **バックエンド。** 言語モデルは vLLM の MUSA ビルド、DiT と音声デコーダーは PyTorch で動作し、同じカードを共有します。`drafter/` にある公開済みの DSpark ドラフトモデルを既定で使用します。GGUF への変換も C++ プログラムも不要です。

## 必要なもの

以下はこのページの検証時のバージョンです。PyTorch の 2 パッケージ、`torchvision`／`torchaudio`、MATE の 2 パッケージは同じリリース系列から揃えてください。

| コンポーネント | ここで使用したバージョン |
| --- | --- |
| GPU とドライバー | MTT S5000、80 GB；`mthreads-gmi` 2.4.2、ドライバー 5.2.0 |
| OS | Ubuntu 22.04、x86-64 |
| Python | CPython 3.12 |
| MUSA SDK | 5.2.0 |
| PyTorch | `torch` と `torch_musa` 2.13.0.post1+musa5.2.0 |
| 画像と音声 | `torchvision` 0.28.0.post1、`torchaudio` 2.11.0.post2（いずれも `+musa5.2.0`） |
| torchada | 0.1.117 |
| Triton | 3.6.0 |
| vLLM | 0.32.0（`vllm-musa` 0.32.0-dev 由来） |
| MATE | `mate` と `mate-mubin` 0.2.8.post2 |
| DiT のゲート付きデルタ則 | `flash-linear-attention` 0.6.1 |
| DiT の畳み込み（任意） | `causal_conv1d` 1.7.0 |

モデルに約 13 GB のディスクを使用し、さらに環境用の領域が必要です。

## 1. MUSA SDK 5.2.0

Moore Threads の[インストールガイド](https://docs.mthreads.com/musa-sdk/version-5.2.0/install_guide)に従って、ドライバー、ツールキット、muDNN を導入します。APT のソースを設定した後、パッケージは次のとおりです。

```sh
sudo apt install mthreads-driver musa-toolkit mudnn
sudo usermod -aG render,video "$USER"
sudo reboot
```

再起動後、ドライバーとツールキットが応答すること、`MUSA_HOME` とライブラリパスが設定されていることを確認します。

```sh
mthreads-gmi
musa_version_query
echo "$MUSA_HOME" "$LD_LIBRARY_PATH"
```

`mthreads-gmi` はカード名、ドライバーのバージョン、カードの総メモリを表示します。`acemusic hardware` はドライバーが `/sys/class/drm` に公開する情報からカードを見つけ、ベンチマークはメモリのサンプルとドライバーのバージョンを `mthreads-gmi` から読み取ります。

複数のカードのうち一部だけを使う場合は、サービスを起動する前に `MUSA_VISIBLE_DEVICES` を設定します（[インストールガイド](https://docs.mthreads.com/musa-sdk/version-5.2.0/install_guide#5-%E9%85%8D%E7%BD%AE%E5%85%B6%E4%BB%96%E9%80%89%E9%A1%B9)を参照）。モデルのプロセスはサービスのシェルからこの変数を継承します。

## 2. CPython 3.12 の環境

MUSA の PyTorch wheel は CPython 3.12 向けにのみ配布されています。3.12 で環境を作成して有効化し、以下のすべてのコマンドと、その後のサービスが同じインタープリターを使うようにします。

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

有効化が重要なのは `pip` のためだけではありません。torchada は初回インポート時に小さな拡張をビルドするため、`PATH` 上に `ninja` とコンパイラーが必要で、有効化した環境にはそれらがあります。

## 3. PyTorch、Triton、torchada

MUSA の wheel を Moore Threads のインデックスから導入します。この手順ではそのインデックスだけを使い、依存関係なしで導入します。同じパッケージ名は公開 PyPI では無関係な CUDA プロジェクトとして存在し、バージョンを固定しない `torch` はそちらに解決されるためです。

```sh
export MUSA_PIP_INDEX_URL=https://dl.mthreads.com/repo/api/pypi/pypi/simple

python -m pip install --no-deps --index-url "${MUSA_PIP_INDEX_URL}" \
  torch==2.13.0.post1+musa5.2.0 torch_musa==2.13.0.post1+musa5.2.0 \
  torchvision==0.28.0.post1+musa5.2.0 torchaudio==2.11.0.post2+musa5.2.0

python -m pip uninstall -y triton
python -m pip install --index-url "${MUSA_PIP_INDEX_URL}" triton==3.6.0
```

MUSA の Triton は `triton` という名前で配布されるため、CUDA の Triton を先に削除する必要があります。`vllm-musa` の `requirements/musa_private.txt` には、そのリリースのビルドに使われた Triton が固定されています。別のバージョンが記載されている場合はそのファイルに従ってください。`torchada` は通常の公開パッケージで、このコードベースの CUDA 呼び出しを MUSA デバイスに届ける役割を担います。

```sh
python -m pip install --index-url https://pypi.org/simple \
  torchada==0.1.117 ninja "setuptools>=80.10.2,<81"
```

## 4. MUSA 向け vLLM

[vllm-musa](https://github.com/MooreThreads/vllm-musa) の対応ブランチをクローンし、まず MUSA の依存関係、次に通常のビルド依存関係、最後にエンジン本体を導入します。順序が重要です。`setup.py` はビルド中に MUSA スタックを解決します。

```sh
git clone --branch v0.32.0-dev --single-branch https://github.com/MooreThreads/vllm-musa.git
cd vllm-musa

export MUSA_PIP_INDEX_URL=https://dl.mthreads.com/repo/api/pypi/pypi/simple
export PYPI_INDEX_URL=https://pypi.org/simple

python -m pip install --no-deps --index-url "${MUSA_PIP_INDEX_URL}" -r requirements/musa_private.txt
python -m pip install --index-url "${PYPI_INDEX_URL}" -r requirements/build.txt -r requirements/common.txt
python -m pip install --index-url "${MUSA_PIP_INDEX_URL}" --extra-index-url "${PYPI_INDEX_URL}" -r requirements/musa_private.txt
python -m pip install . --no-build-isolation -v
```

ビルドは固定された上流コミットを GitHub から取得し、既定では `https://gh-proxy.org/` を経由します。`VLLM_MUSA_GIT_PROXY=0` を設定すると GitHub へ直接取得します。あるリリースがどの MUSA wheel を必要とするかは `requirements/musa_private.txt` が基準です。

## 5. MATE

DiT と言語モデルは、一部のアテンションと GEMM の処理を [MATE](https://mate-docs.mthreads.com/latest/install.html) に委ねます。MATE は `mate-mubin` を通じてビルド済みカーネルを提供します。両方を MUSA インデックスから導入します。

```sh
python -m pip install --index-url "${MUSA_PIP_INDEX_URL}" mate mate-mubin
mate check
```

`mate download-mubin` はオフラインのホスト向けにカーネル一式を取得します。`mate install-mubin-wheel` は実行中の MATE のバージョンに合う wheel を導入します。どちらもない場合、MATE は初回利用時に必要なカーネルオブジェクトを取得します。

## 6. 本パッケージ

本プロジェクトのソースディレクトリを依存関係なしで導入し、その後に純 Python の依存関係を追加します。`--no-deps` は pip が MUSA スタックを置き換えるのを防ぎます。本パッケージは `numpy>=2.3`、`scipy>=1.18`、`py3langid>=0.3` を宣言していますが、MUSA 環境は wheel が対象とする古い数値ライブラリを保持しています。

```sh
python -m pip install --no-deps --no-build-isolation -e .

python -m pip install --index-url https://pypi.org/simple \
  pyyaml soundfile tinytag loguru "transformers>=5.20" "safetensors>=0.8" "py3langid>=0.3,<0.4"

python -m pip install --index-url https://pypi.org/simple \
  "flash-linear-attention>=0.6,<0.7" "compressed-tensors>=0.17"
```

`flash-linear-attention` は DiT のゲート付きデルタ則の Triton カーネルを提供します。`compressed-tensors` は量子化された言語モデルを読み込むために必要で、vLLM も導入します。

`causal_conv1d` は任意で、DiT の畳み込みと言語モデルの短い畳み込みを高速化します。ない場合はどちらも遅い PyTorch 経路で動作します。その MUSA ビルドは独立したリポジトリーで配布されています：[xushengyuan/causal-conv1d-musa](https://github.com/xushengyuan/causal-conv1d-musa)。

`pytorch` エクストラのその他の項目は不要です。PyTorch は導入済みで、`vllm` エクストラは MUSA ビルドの上に CUDA ビルドを導入するため使えません。

## 7. 環境の確認

有効化した環境で次の 4 つの確認を実行します。1 つ目は MUSA ランタイムを表示し、2 つ目は `torch.cuda` が MUSA デバイスを指していることを示し、3 つ目は本パッケージが導入する互換レイヤーを読み込み、4 つ目は vLLM のプラットフォームを報告します。

```sh
python -c "import torch, torch_musa; print(torch.__version__, torch_musa.__version__, torch.musa.is_available())"

python -c "from acemusic.host.accelerator import enable_gpu_compatibility; print(enable_gpu_compatibility()); import torch; print(torch.cuda.get_device_name(0), torch.device('cuda').type)"

python -c "from vllm.platforms import current_platform; print(current_platform.is_musa(), current_platform.get_device_capability())"

python -c "from vllm_musa import musa_platform_plugin; print('MUSA plugin loaded')"
```

`enable_gpu_compatibility()` が `True` を返し、`torch.device('cuda').type` が `musa` を出力するのが期待される結果です。コードベースは `"cuda"` との比較ではなく `is_gpu_type()` で判定するため、どちらの表記も同じ経路を通ります。

## 8. ビルドと実行

他のマシンと同様に Rust でプログラムをビルドし、手順 2 のインタープリターでサービスを起動します。このカードではサービスが vLLM と PyTorch を自ら選び、`drafter/` にある公開済みの DSpark ドラフトモデルを使用します。これは速度測定で使われた構成です。KV キャッシュとメモリ比率はこのカード向けに選ばれないため、明示的に渡します。

```sh
cargo build --release --locked

export ACEMUSIC_PYTHON="$PWD/.venv/bin/python"
export MUSA_VISIBLE_DEVICES=0

./target/release/acemusic service start --models /path/to/models --out /path/to/songs \
  --gpu-memory-utilization 0.5 --kv-cache-memory-bytes 4294967296
```

`--gpu-memory-utilization` と `--kv-cache-memory-bytes` は、カードを共有する DiT とデコーダーを考慮して vLLM の規模を決めます。上記の値は、1 曲ずつ生成する 80 GB のカードに適しています。DiT とデコーダーは NVIDIA GPU と同じ CUDA 経路で動作し、追加の設定は要りません。

`--drafter DIR` で別のドラフトモデルを指定できます。`ACEMUSIC_AUTO_CONFIG=0` にすると、ドラフトモデルを使うかどうかを含めてすべての選択を自分で行います。サービスのログには実際に適用したドラフトモデルが表示されます。

`acemusic hardware` はカードを一覧し、このページの手順を示します。`acemusic setup` は意図的に拒否し、このページを案内します。

Python から言語モデルだけを実行する場合、`python -m acemusic.generate` は vLLM をインポートできればそれを使います。ドラフトモデルはサービスだけが既定で追加するため、`--drafter /path/to/models/drafter` を自分で渡してください。`acemusic service start` と `acemusic serve` に `--backend pytorch --lm-backend vllm` が必要なのは、自動設定を切った場合だけです。

## 9. 精度

ここで最も対応が進んでいる精度は bfloat16 です。`lm/` に公開済みの重みがあり、変換も不要で、このページもそれで検証しています。メモリ量の制約がない限りこれを使ってください。

FP8 もブロック単位のスケーリング経路で動作し、より小さく高速です。他のプラットフォームと同じツールでチェックポイントを変換します。`--fp8-block` は float8 の重みを 128×128 のタイルごとに 1 つのスケールで書き出し、トークンごとに動的な活性スケールを使います。これは MUSA の GEMM 経路が読むレイアウトです。1 タイル行に満たない射影は bfloat16 のまま残ります。

```sh
python src/tools/quantize_lm.py --source /path/to/lm --out /path/to/models/lm-fp8 --fp8-block
```

その後、`--precision fp8` でサービスを起動するか、`--target /path/to/models/lm-fp8` を指定します。量子化されたチェックポイントは量子化されたまま読み込まれます。言語モデルのプラグインが vLLM の能力判定をこのカードの報告値まで下げるため、圧縮されたチェックポイントはメモリ上で bfloat16 に逆量子化されずに FP8 カーネルへ届きます。このプラットフォームでは FP8 の対応は bfloat16 経路より新しいため、速くなると決めつけず、自分の曲で測定してください。

MTT S5000 では INT4（`lm-int4`）には対応していません。Triton の W4A16 カーネル経由で読み込めますが、4 ビット経路が Triton で 1 ニブルずつ展開し BF16 で乗算するため、デコード速度は FP8 のおよそ半分です。

## 10. このカードでコードが行うこと

以下はコードベースが MUSA を個別に扱う箇所です。それ以外はデバイスに依存しません。

- `acemusic/host/accelerator.py` は、純粋な PyTorch の各ワーカーで最初の `import torch` より前に `torch_musa` と `torchada` をインポートし、`TORCHADA_FORCE_CUDA_AVAILABLE=1` を設定して `torch.cuda.is_available()` が CUDA と同じ答えを返すようにします。vLLM のワーカーはこれを行いません。vLLM の MUSA ビルドは独自のプラットフォームプラグインでデバイスを有効化します。
- `is_gpu_type()` は `cuda` と `musa` の両方を受け付けるため、float16 の音声デコーダー、低 VRAM モード、コンパイル、DiT カーネル、グラフキャプチャーは CUDA の挙動を保ちます。
- DiT のゲート付きデルタ則は 16 トークンのチャンクに制限されます。これは flash-linear-attention がこのプラットフォームで正しく計算できるサイズです。
- `ACEMUSIC_COMPILE=1` を設定しない限り、音声デコーダーの TorchInductor は無効のままです。
- vLLM のワーカーは Moore Threads のビルドが期待する環境変数を設定し、ワーカープロセスの spawn を含みます。`VLLM_PLUGINS` には触れないため、本プロジェクトのプラグインが外れることはありません。
- `daemon/launch.rs` はこのカードで vLLM と PyTorch を明示的に起動し、`MODELS/drafter` に公開済みのドラフトモデルがあれば `--drafter` を追加します。そのため既定の構成に計画行は不要です。`acemusic hardware` はこのカードに測定済みの計画がないと報告します。
- `acemusic/profile` はこのプラットフォームを認識し、`mthreads-gmi` からドライバー情報を読み、`MUSA_VISIBLE_DEVICES` を理解します。

MTT S5000 での 3 つの精度の実測スループットとメモリ、およびドラフトモデルを使った 4 曲の速度行は、[バックエンド README](../acemusic/backend/README.md) と [結果](RESULTS.md#speed) にあります。

## 11. トラブルシューティング

- **`Failed to load torchada C++ ops: Ninja is required` が出る。** 環境が有効化されておらず、`PATH` に `ninja` がありません。有効化するか、`python -m pip install ninja` を実行してください。拡張がない場合も torchada はデバイスをリダイレクトするため、これは警告であり故障ではありません。
- **`torch.device('cuda').type` が `musa` を出力する。** 正常です。torchada は CUDA の表記を MUSA デバイスに割り当てており、コードが `is_gpu_type()` を使う理由でもあります。
- **`acemusic hardware` が計画を推奨せず、`acemusic setup` が拒否する。** このカードではいずれも想定どおりです。環境はこのページで準備し、サービスは vLLM と PyTorch を起動して `drafter/` を既定で使います。このページに従い、手順 8 のメモリ関連のフラグを渡してください。
- **サービスが誤ったデバイスで起動する。** サービスを起動するシェルで `MUSA_VISIBLE_DEVICES` をエクスポートしてください。モデルのプロセスが継承します。
- **vLLM が本プロジェクトのプラグインを見つけられない。** `VLLM_PLUGINS` は未設定のままにしてください。本プロジェクトは自身のプラグインを許可リストに追加するため、手で設定した値はそれを外すか、プラットフォームのプラグインを外す可能性があります。
- **最初の曲が遅い。** 初回実行ではこのカード向けに Triton と MATE のカーネルをコンパイルします。以降はキャッシュを読みます。
