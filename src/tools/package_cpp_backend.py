"""Package a cpp-runtime install and exercise the extracted programs without model weights."""

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from acemusic.backend.cpp.engine import AUDIO_PROGRAM, EXE_SUFFIX, LM_PROGRAM, Program, Tokenizer


def check_programs(folder, vocab):
    # Use the worker's actual resolver and byte protocol, including Windows pipe handling.
    os.environ["ACEMUSIC_CPP_DIR"] = str(folder)
    lm = Program([LM_PROGRAM, "--model", vocab, "--vocab-only"])
    try:
        tokenizer = Tokenizer(lm)
        sample = "Music 音乐\r\nVerse\x1a"
        if tokenizer.decode(tokenizer.encode(sample)) != sample:
            raise RuntimeError("Packaged LM failed the tokenizer round trip")
    finally:
        lm.close()

    # A missing device lists the registered backends before audio loads any weights.
    devices = subprocess.run(
        [folder / AUDIO_PROGRAM, "--device", "ci-missing-device"],
        capture_output=True,
        timeout=60,
    )
    if devices.returncode != 1 or b"CPU" not in devices.stderr.partition(b"Available:")[2].split():
        raise RuntimeError(f"Packaged audio worker could not find its CPU backend: {devices.stderr!r}")
    help_text = subprocess.run(
        [folder / ("llama-quantize" + EXE_SUFFIX), "--help"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=60,
    )
    if b"--allow-requantize" not in help_text.stdout:
        raise RuntimeError(f"Packaged quantizer could not start: {help_text.stdout!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, required=True, help="cmake --install prefix")
    parser.add_argument("--vocab", type=Path, required=True, help="llama.cpp GPT-2 test vocabulary")
    parser.add_argument("--name", required=True, help="archive basename without extension")
    parser.add_argument("--out", type=Path, default=Path("dist"))
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    archive_format = "zip" if os.name == "nt" else "gztar"
    archive = Path(shutil.make_archive(str(args.out / args.name), archive_format, args.stage))
    with TemporaryDirectory(prefix="ace cpp package ") as temporary:
        shutil.unpack_archive(archive, temporary)
        check_programs(Path(temporary), args.vocab)

    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_name(archive.name + ".sha256").write_text(
        f"{digest}  {archive.name}\n",
        encoding="ascii",
    )
    print(archive)


if __name__ == "__main__":
    main()
