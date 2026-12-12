<a id="development"></a>

# 開発

[English](../../../DEVELOPMENT.md) · [简体中文](../../zh/docs/DEVELOPMENT.md) · 日本語 · [한국어](../../ko/docs/DEVELOPMENT.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../../../images/processes-dark.svg">
  <img src="../../../images/processes-light.svg" alt="各エントリーポイントは Rust サービスと通信し、サービスが Python 実行プロセスと2つのモデルワーカーを制御します" width="100%">
</picture>

<p align="center"><sub>すべてのエントリーポイントは Rust サービスと通信し、サービスが1つの Python 実行プロセスと、その配下にある2つのモデルワーカーを制御します。</sub></p>

```sh
git clone https://github.com/ACE-Music/ACE-Music-V1-Flash.git && cd ACE-Music-V1-Flash
uv sync --extra mlx                        # Apple silicon; other machines: docs/INSTALL.md
cargo build --release --locked             # the acemusic program, Rust 1.89 or later
cargo test --locked && uv run --locked --with pytest python -m pytest -q
```

| フォルダー | 内容 |
| --- | --- |
| `src/crates/acemusic/` | `acemusic` プログラム（コマンドライン、サービス、キュー、ライブラリ） |
| `acemusic/` | Python 実行プロセス、言語モデルの各処理段階、3つのバックエンド |
| `src/cpp/` | llama.cpp と ggml を基盤とする C++ バックエンドと、そのモデル変換ツール |
| `src/web/`, `src/desktop/` | Web ページと、それを表示するデスクトップアプリ |
| `skills/acemusic/` | エージェント用スキルと、コマンド、サービス、HTTP のリファレンス |
| `src/tests/`, `src/tools/` | Python テスト（`src/tests/cli/` はビルド済みプログラムを実行します）、ビルドと CI の補助ツール |

[CONTRIBUTING.md](../../../../.github/CONTRIBUTING.md) ではチェック項目とプルリクエストについて説明し、[AGENTS.md](../../../../AGENTS.md) ではコーディングエージェント向けにリポジトリの構成を案内しています。[実行プロセスのプロトコル](ENGINE_PROTOCOL.md) と[バックエンドガイド](../acemusic/backend/README.md) では、2つの内部インターフェースについて説明しています。
