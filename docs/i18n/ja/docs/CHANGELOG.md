<a id="changelog"></a>

# 変更履歴

[English](../../../CHANGELOG.md) · [简体中文](../../zh/docs/CHANGELOG.md) · 日本語 · [한국어](../../ko/docs/CHANGELOG.md)

ACE Music V1 Flash の主な変更点をまとめています。バージョンは[セマンティックバージョニング](https://semver.org)に従います。

<a id="unreleased"></a>

## 未リリース

- `acemusic` プログラムで、コマンドライン、バックグラウンドサービス、Web ページ、ライブラリ、HTTP API を提供します。
- macOS、Linux、Windows では、1 行のコマンドでインストールできます（`install.sh`、`install.ps1`）。
- 3 種類のバックエンドに対応しています。Apple silicon では MLX、NVIDIA および AMD の GPU では vLLM と PyTorch、その他のデバイスでは llama.cpp と ggml を使う C++ バックエンドを利用できます。
- ストリーミング生成、ABC 記譜法の楽譜、採譜した楽譜を使ったカバーの作成、再生成、FLAC・MP3・WAV 形式へのエクスポートに対応しています。
- `acemusic profile` でコンピューターのベンチマークを実行できます。また、`skills/acemusic` にエージェント向けスキルを用意しています。
