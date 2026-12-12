"""Build and stage the native workers and the small vocabulary used by the package check."""

import json
from pathlib import Path
import shutil
import subprocess
import sys


def main():
    targets = json.loads(Path(__file__).with_name("targets.json").read_text())
    flags = targets[sys.argv[1]].get("flags", [])
    subprocess.run(
        [
            "cmake",
            "-S",
            "src/cpp",
            "-B",
            "build-cpp",
            "-G",
            "Ninja",
            "-DCMAKE_BUILD_TYPE=Release",
            "-DBUILD_SHARED_LIBS=OFF",
            "-DLLAMA_BUILD_TOOLS=ON",
            "-DGGML_NATIVE=OFF",
            "-DGGML_OPENMP=OFF",
            "-DLLAMA_OPENSSL=OFF",
            *flags,
        ],
        check=True,
    )
    subprocess.run(
        [
            "cmake",
            "--build",
            "build-cpp",
            "--parallel",
            "2",
            "--target",
            "acemusic-lm",
            "acemusic-audio",
            "llama-quantize",
        ],
        check=True,
    )
    subprocess.run(
        [
            "cmake",
            "--install",
            "build-cpp",
            "--component",
            "cpp-runtime",
            "--prefix",
            "cpp-stage",
        ],
        check=True,
    )
    # Cache the test vocabulary alongside the stage so a release can verify a cached build.
    shutil.copyfile("build-cpp/_deps/llama-src/models/ggml-vocab-gpt-2.gguf", "cpp-vocab.gguf")


if __name__ == "__main__":
    main()
