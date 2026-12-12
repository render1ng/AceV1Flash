<a id="reproduce-the-results"></a>

# 結果の再現

[English](../../../REPRODUCE.md) · [简体中文](../../zh/docs/REPRODUCE.md) · 日本語 · [한국어](../../ko/docs/REPRODUCE.md)

[結果](RESULTS.md) に掲載したすべての結果は、公開されているプロンプトと評価ツールで再測定できます。

| 対象 | 入手先・実行方法 |
| --- | --- |
| WildSongBench：プロンプト、実際に使用した入力、乱数シード、および SongBench、PER、MuLan、AllMusicCaps、Q3O の評価ツール | [m-a-p/WildSongBench](https://huggingface.co/datasets/m-a-p/WildSongBench) の[再現手順](https://huggingface.co/datasets/m-a-p/WildSongBench#reproduce-standard-yue2)セクション |
| ACE Music の SongBench 用プロンプト | `acemusic examples --json`、同梱の [`acemusic/data/examples.json`](../../../../acemusic/data/examples.json) に収録された 200 件の例 |
| SongEval | [ASLP-lab/SongEval](https://github.com/ASLP-lab/SongEval) |
| AudioBox Aesthetics (PQ) | [facebookresearch/audiobox-aesthetics](https://github.com/facebookresearch/audiobox-aesthetics) |
| 使用するマシンでの速度 | `acemusic profile`、[マシンのベンチマーク](PROFILE.md)を参照してください |

WildSongBench では、データセットの手順に従い、生成のステップを `acemusic run` に置き換えてください。各プロンプト行 `i` につき、乱数シード `831001 + i` と `831019 + i` で 2 曲を生成します。

<a id="how-much-the-numbers-move"></a>

## 測定値のばらつき

- 同じ乱数シードでも、MLX、vLLM、C++ では生成される曲が異なります。データセット全体の平均値で比較してください。
- プロンプトを再標本化したときの平均値の標準偏差は、SongBench で約 0.03、PER で約 0.013 です。この程度の差であれば、同程度とみなせます。
- YuE2 の論文では、YuE2 の以前のデコーダーを使用しています。同じ潜在表現をデコードした場合、このデコーダーでは SongBench のスコアが約 0.2 高くなります。[YuE2 の 2 つのデコーダー](RESULTS.md#yue2s-two-decoders)を参照してください。

<a id="wsb192-loop-comparison"></a>

### WSB192 のループ比較

モデルを深さ 1、2、3 で実行してください。すべての実行で楽譜の計画生成を有効にします。各プロンプトについて、2 つの生成候補のうち PER が低い方を選びます。同値の場合は編集回数、次に候補のインデックスの順で決めます。すべての評価指標で、同じ選択済みオーディオを評価してください。PER は、編集回数の合計を参照音素数の合計で割って算出します。不確実性の評価では、192 件のプロンプトのインデックスを復元抽出して再標本化する操作を 10,000 回繰り返します（乱数シード 20261208）。各回で抽出したインデックスはすべての構成で共通に使い、その都度 PER の比率を再計算します。2.5 パーセンタイル値と 97.5 パーセンタイル値を報告してください。プロンプト間の標本分散には自由度 191 を使用します。
