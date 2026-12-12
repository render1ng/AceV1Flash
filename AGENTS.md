# AGENTS.md

Notes for coding agents working in this repository or using what it builds. People should start with the [README](README.md).

## What this is

ACE Music V1 Flash makes full songs on a local machine. Three models run in sequence: a looped language model writes a plan, an optional musical score (ABC) and music tokens; a DiT turns the tokens into an audio latent; an audio decoder makes 48 kHz stereo. A resident service holds the models; the web page and the `acemusic` command line are its clients.

## Using it

The `acemusic` command is the agent interface: `acemusic run "description" --lyrics-file words.txt -o song.flac --json`. Every command, its JSON output and the HTTP API are described in the skill at [skills/acemusic/SKILL.md](skills/acemusic/SKILL.md) and its [references](skills/acemusic/references/). Install that skill into an agent with any of:

```sh
npx skills add ACE-Music/ACE-Music-V1-Flash
gemini skills install https://github.com/ACE-Music/ACE-Music-V1-Flash.git --path skills/acemusic
```

and in Claude Code, `/plugin marketplace add ACE-Music/ACE-Music-V1-Flash`, then `/plugin install acemusic@acemusic`.

## Working on it

| Where | What |
| --- | --- |
| `src/crates/acemusic/` | The `acemusic` program: command line and service (HTTP, queue, song state, JSON/JSONL files, library, model-process supervision) |
| `src/crates/acemusic/src/client.rs`, `client/` | The command line. `client.rs` holds what every command shares; each group of commands has its file: `songs.rs`, `output.rs`, `prompts.rs`, `service_control.rs`, `cover.rs`, `profile.rs`. A new command is a method there and a line in `Client::execute` |
| `src/crates/acemusic/src/daemon/` | The service. `api.rs` is the HTTP routes, `proxy.rs` the proxy mode, `web_files.rs` the page files compiled into the program, `store.rs` and `library.rs` the songs on disk, `launch.rs` and `engine.rs` the model processes |
| `src/crates/acemusic/src/runtime.rs` | uv-based Python environment preparation shared by CLI and desktop; setup never loads models |
| `src/desktop/` | Tauri 2 shell and setup screen; opens the existing web page from the same service |
| `acemusic/engine.py` | Local model executor; no business queue, HTTP or public state writes |
| `acemusic/session.py`, `artwork.py` | A song's computation state (token cursors, latents, audio) and its drawn cover |
| `acemusic/lm/`, `options.py` | The language model's stages (`stages.py`), prompt format (`contract.py`), loop (`flash_loop.py`) and request options |
| `acemusic/host/` | Hardware facts, UTF-8 streams, logging and load reports |
| `acemusic/pipeline.py`, `timeline.py` | Workers and streaming windows |
| `acemusic/backend/{mlx,pytorch,cpp}` | The three backends; `backend/README.md` covers PyTorch, vLLM, Windows, low memory and C++ |
| `acemusic/cover/library.py`, `sheetsage2_runner.py` | Uploads and SheetSage2 scores for covers |
| `src/web/` | The page, compiled into the `acemusic` program by `daemon/web_files.rs`; `acemusic/data/examples.json` is the example list it shows |
| `src/cpp/` | The C++ programs and model converters; `tools/acemusic-lm.cpp` is the language-model process and `tools/lm-report.h` its start-up report |
| `skills/acemusic/` | The agent skill; `references/cli.md` is generated from the parser (see below) |

- Tests: `cargo build --locked`, then `python -m unittest discover -s tests` (no models needed; some tests call `target/debug/acemusic`).
- Desktop builds: `python src/tools/build_desktop.py --debug --no-bundle`; requires the Tauri CLI and platform build dependencies. After staging the sidecar, run `cargo clippy --locked --manifest-path src/desktop/src-tauri/Cargo.toml --all-targets -- -D warnings` and `cargo test --locked --manifest-path src/desktop/src-tauri/Cargo.toml`. See `docs/desktop.md`. The default Cargo member remains the CLI.
- Python installs do not build Rust. Native builds embed the matching Python sources and `uv.lock`; run `uv lock` after dependency changes. Never run managed runtime setup or real model acceptance merely to check desktop compilation; use the fake-uv tests.
- After changing the command line's options, run `python src/tools/write_cli_reference.py`: it rewrites `skills/acemusic/references/cli.md` from the parser, and a test fails until it matches.
- For Rust CLI changes: `cargo build --locked`, `cargo clippy --locked --all-targets -- -D warnings`, and `python src/tests/cli/compatibility.py` (local HTTP fixtures, no models). For service changes also run `cargo test --locked`, `python src/tests/cli/service.py`, and `ACEMUSIC_TEST_PYTHON=/path/to/inference/python python src/tests/cli/http_parity.py`. These compare the Rust program with replies recorded in `src/tests/cli/golden/` from the original implementation, using one shared model fixture; a reply that differs fails. To change a behavior on purpose, edit the affected reference file with the change and say why in the commit message. Opt-in real model acceptance: `ACEMUSIC_PYTHON=/path/to/python python src/tests/cli/real_service.py`. Regenerate its reference with `python src/tools/write_cli_reference.py`; `--check` verifies it.
- A backend change is checked against a reference implementation with numbers (for example SNR of latents or audio against the MLX or PyTorch output for the same inputs), and a new song is listened to before it is called right.
- Speed and memory figures in the documentation are measured; say where and how.
- Model weights are not in the repository; they are read from `models/` or `--models DIR`, and `acemusic download` fetches them (`src/crates/acemusic/src/fetch.rs`; its tests use a local HTTP fixture and download nothing).
