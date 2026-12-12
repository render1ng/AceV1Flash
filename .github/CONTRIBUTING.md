# Contributing

Thanks for helping with ACE Music V1 Flash. [Development](../docs/DEVELOPMENT.md) shows how to build it and how the parts fit together.

## Before you open a pull request

Run the checks that cover what you changed.

| You changed | Run |
| --- | --- |
| Rust (`src/crates/acemusic/`) | `cargo fmt --check`, `cargo clippy --locked --all-targets -- -D warnings`, `cargo test --locked` |
| Python (`acemusic/`, `src/tools/`, `src/tests/`) | `ruff format --check .`, `python -m unittest discover -s src/tests -t src` |
| What the command line prints or accepts | `python src/tests/cli/compatibility.py`, `python src/tests/cli/service.py`, then `python src/tools/write_cli_reference.py` to refresh the reference |
| C++ (`src/cpp/`) | `clang-format --dry-run --Werror` on the files you touched, `cmake -S src/cpp -B src/cpp/build && cmake --build src/cpp/build -j 8` |
| A README figure | `python docs/images/figures.py` writes the light and the dark version |

The tests in `src/tests/cli/` run the built program, so `cargo build --locked` comes first.

## Where things go

- `src/crates/acemusic/` holds the service and the command line. It owns HTTP, the queue and the library and never imports a model.
- `acemusic/` holds the model side: the executor, `lm/` for the language model, `backend/` for MLX, PyTorch and C++, `host/` for what depends on the computer.
- `src/tools/` is what the build and CI run; `src/tools/dev/` is for profiling and comparison scripts you run by hand.
- `src/tests/` has the Python unit tests; `src/tests/cli/` drives the built program against recorded references.
- Documents for users live in `docs/` and `skills/acemusic/references/`; the README stays short and links to them.

## Pull requests

- One change per pull request, with a description of what it does and what you ran to check it.
- Measured numbers come with the machine and the command that produced them.
- Never commit model weights, generated audio or credentials.
