"""Generate the native CLI reference from the compiled Rust parser, without loading models.

cargo build --locked
python src/tools/write_cli_reference.py [--check]
"""

import argparse
import os
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "skills/acemusic/references/cli.md"


def reference(binary=None):
    binary = binary or ROOT / "target/debug" / ("acemusic.exe" if os.name == "nt" else "acemusic")
    env = dict(os.environ, COLUMNS="100", NO_COLOR="1")

    def help_text(*arguments):
        text = subprocess.check_output(
            [str(binary), *arguments, "--help"], env=env, text=True, encoding="utf-8"
        ).rstrip()
        # On Windows the usage lines name the program with its extension.
        return text.replace("acemusic.exe", "acemusic")

    root_help = help_text()
    commands_block = root_help.split("Commands:\n", 1)[1].split("\nOptions:", 1)[0]
    commands = re.findall(r"^  ([a-z][a-z0-9-]+)\s", commands_block, re.MULTILINE)
    lines = [
        "# acemusic CLI reference\n",
        "Generated from the compiled Rust CLI. `serve` runs the native Rust HTTP service,",
        "queue, job state and library. Model execution and hyperparameters remain in Python.",
        "Install the native program separately from the Python package. `acemusic setup` prepares",
        "the shared inference environment with uv, without loading models. Optional MusicXML export uses a converter.\n",
        "`ACEMUSIC_PYTHON` explicitly selects a developer environment. Otherwise a prepared managed runtime",
        "takes precedence over shell environments. Existing wheel/source environments remain supported;",
        "a standalone native install prepares its runtime on first local service start. An already running",
        "service needs no local Python client.\n",
        "See [Service guide](service.md) and [Workflows](workflows.md) for shared behavior.\n",
        "```text\n" + root_help + "\n```\n",
    ]

    def append_command(arguments):
        # Descend into command groups so service actions have their own reference.
        help_output = help_text(*arguments)
        name = " ".join(arguments)
        lines.append(f"## {name}\n\n```text\n{help_output}\n```\n")
        if "Commands:\n" in help_output:
            block = help_output.split("Commands:\n", 1)[1].split("\nOptions:", 1)[0]
            for child in re.findall(r"^  ([a-z][a-z0-9-]+)\s", block, re.MULTILINE):
                append_command([*arguments, child])

    for name in commands:
        append_command([name])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--binary",
        type=Path,
        default=ROOT / "target/debug" / ("acemusic.exe" if os.name == "nt" else "acemusic"),
    )
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    text = reference(args.binary.resolve())
    if args.check:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != text:
            parser.exit(
                1,
                "Rust CLI reference differs; run python src/tools/write_cli_reference.py\n",
            )
        print("Rust CLI reference matches the compiled parser.")
    else:
        # LF on every platform: a Rust test compiles this file in and compares it line by line.
        OUT.write_text(text, encoding="utf-8", newline="\n")
        print(OUT)


if __name__ == "__main__":
    main()
