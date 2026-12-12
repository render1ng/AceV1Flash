<a id="acknowledgements-and-third-party-code"></a>

# 謝辞とサードパーティのコード

[English](../../../ACKNOWLEDGEMENTS.md) · [简体中文](../../zh/docs/ACKNOWLEDGEMENTS.md) · 日本語 · [한국어](../../ko/docs/ACKNOWLEDGEMENTS.md)

<a id="acknowledgements"></a>

## 謝辞

ACE Music V1 Flash は、多くの方々の成果に支えられています。以下のプロジェクトに携わった皆様に感謝します。

| プロジェクト | このモデルに取り入れたもの |
| --- | --- |
| [Towards Looped Models Done Right](https://arxiv.org/abs/2610.23036)、[Part II](https://arxiv.org/abs/2610.06833)、[xLLM-Loop](https://github.com/ifm-ai/xllm-loop) | 入力層、複数回通過する共有コア（各通過の前に再帰的な書き込みを実行）、出力層からなるループ型 Transformer |
| [Qwen3.5](https://huggingface.co/Qwen/Qwen3.5-2B-Base) | ループを組み込む土台となる 2B 言語モデルのアーキテクチャ |
| [DSpark](https://arxiv.org/abs/2607.05147)（[DeepSpec](https://github.com/deepseek-ai/DeepSpec) に収録） | 複数のトークンを一度に提案するドラフトモデル |
| [YuE2](https://arxiv.org/abs/2609.33757)（[コード](https://github.com/multimodal-art-projection/YuE)） | ABC 記譜法の楽譜を使った曲の計画、音楽トークナイザーの学習方法、WildSongBench |
| [εar-VAE2](https://github.com/Eps-Acoustic-Revolution-Lab/EAR_VAE2) と [εar-VAE](https://github.com/Eps-Acoustic-Revolution-Lab/EAR_VAE) | DiT が書き込み、オーディオデコーダーが読み取る、48 kHz ステレオの潜在表現（128 チャンネル、毎秒 25 フレーム） |
| [SheetSage2](https://arxiv.org/abs/2610.05336) と [MERT-v2](https://huggingface.co/m-a-p/MERT-v2-FullSong) | カバーの基準となる楽譜への採譜（MERT-v2 は、その基盤となる音楽エンコーダー） |
| [ACE-Step 1.5](https://github.com/ace-step/ACE-Step-1.5) | このプロジェクトの出発点となった、言語モデルで曲を計画してから DiT に渡す、ローカルで動作するプロジェクト |
| [flash-linear-attention](https://github.com/fla-org/flash-linear-attention) | PyTorch バックエンドのゲート付きデルタルールのカーネル |
| [MLX](https://github.com/ml-explore/mlx)、[vLLM](https://github.com/vllm-project/vllm)、[llama.cpp](https://github.com/ggml-org/llama.cpp) | 言語モデルを実行する 3 つのランタイム |

<a id="third-party-code"></a>

## サードパーティのコード

C++ バックエンドは、[llama.cpp](https://github.com/ggml-org/llama.cpp) とその ggml ライブラリ（MIT）を基盤としています。これらはビルド時に固定のリビジョンでダウンロードされます。`src/cpp/src` の一部は、[acestep.cpp](https://github.com/ServeurpersoCom/acestep.cpp)（MIT、`src/cpp/src/acestep.cpp.LICENSE` を参照）をもとに改変しています。Web ページでは、[abcjs](https://github.com/paulrosen/abcjs)（MIT）で楽譜を表示します。カバーの生成には、利用者自身でインストールする [SheetSage2](https://huggingface.co/m-a-p/SheetSage2)（CC BY-NC 4.0）を使用します。
