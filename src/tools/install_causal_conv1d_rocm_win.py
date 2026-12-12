"""Build the causal-conv1d HIP kernel from source on a ROCm Windows environment.

The published sdist assumes a Linux toolchain. Two things break on Windows with
the pip `rocm` wheels:

* torch's distutils backend splits MSVC include paths on the space in
  `C:\\Program Files\\...`, so hipcc sees `Files\\Microsoft` as an argument.
* `csrc/causal_conv1d.cpp` is hipified and then compiled by MSVC, which cannot
  parse `HIP_vector_types.h`.

This script prepares a local copy of the sdist, hipifies the host translation
unit itself and hands it to hipcc as a `.hip` file, points clang at the device
bitcode, and builds only for the architecture of the installed GPU.

Usage (Windows, ROCm pip wheels):
    python src/tools/install_causal_conv1d_rocm_win.py [--arch gfx1200] [--jobs 8] [--version 1.7.0]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

PACKAGE = "causal_conv1d"
PYPI_JSON = f"https://pypi.org/pypi/{PACKAGE}/json"


def rocm_root() -> Path:
    """The directory the ROCm wheel expanded its compiler and device bitcode into."""
    from torch.utils.cpp_extension import ROCM_HOME

    if not ROCM_HOME:
        raise SystemExit("torch has no ROCm installation (ROCM_HOME is empty)")
    return Path(ROCM_HOME)


def gpu_arch() -> str:
    import torch

    if not torch.cuda.is_available():
        return "native"
    name = getattr(torch.cuda.get_device_properties(0), "gcnArchName", "") or ""
    return name.split(":")[0] or "native"


def sdist_url(version: str) -> str:
    with urllib.request.urlopen(PYPI_JSON) as response:
        meta = json.load(response)
    files = meta["releases"].get(version) or meta["urls"]
    for entry in files:
        if entry["packagetype"] == "sdist":
            return entry["url"]
    raise SystemExit(f"no sdist published for {PACKAGE} {version}")


def download(url: str, target: Path) -> Path:
    print(f"downloading {url}")
    with urllib.request.urlopen(url) as response, target.open("wb") as out:
        shutil.copyfileobj(response, out)
    return target


def hipify_host(source: Path, work: Path) -> Path:
    """Translate the C++ host file (cuda names, <c10/cuda/...>) into its HIP form."""
    from torch.utils.hipify import hipify_python

    out = work / "hipified"
    hipify_python.hipify(
        project_directory=str(source.parent),
        output_directory=str(out),
        includes=["causal_conv1d.cpp"],
        show_progress=False,
        is_pytorch_extension=True,
    )
    translated = out / "causal_conv1d_hip.cpp"
    if not translated.exists():
        translated = out / "causal_conv1d.cpp"
    if not translated.exists():
        raise SystemExit(f"hipify produced no output under {out}")
    return translated


def build(root: Path, arch: str, jobs: int) -> None:
    env = dict(os.environ)
    rocm = rocm_root()
    # clang only learns where the device bitcode lives from this variable; the
    # Windows wheel has no /opt/rocm layout for it to guess from.
    env["HIP_DEVICE_LIB_PATH"] = str(rocm / "lib" / "llvm" / "amdgcn" / "bitcode")
    env["ROCM_PATH"] = str(rocm)
    env["HIP_PATH"] = str(rocm)
    env["PATH"] = os.pathsep.join([str(rocm / "bin"), str(Path(sys.executable).parent), env["PATH"]])
    env["MAX_JOBS"] = str(jobs)
    env["HIP_ARCHITECTURES"] = arch
    env["CAUSAL_CONV1D_FORCE_BUILD"] = "TRUE"

    command = [sys.executable, "-m", "pip", "install", "--no-build-isolation", "--no-deps", "-v", "."]
    print(f"building for {arch} with {jobs} jobs")
    result = subprocess.run(command, cwd=root, env=env)
    if result.returncode:
        raise SystemExit(f"build failed with exit code {result.returncode}")


def verify(arch: str) -> None:
    import torch
    import causal_conv1d
    from causal_conv1d import causal_conv1d_fn

    print(f"causal_conv1d {causal_conv1d.__version__} from {causal_conv1d.__file__}")
    if not torch.cuda.is_available():
        print("no GPU available; skipped the numerical check")
        return
    torch.manual_seed(0)
    batch, length, width, state = 2, 64, 8, 4
    hidden = torch.randn(batch, length, width, device="cuda", dtype=torch.bfloat16)
    weight = torch.randn(width, state, device="cuda", dtype=torch.bfloat16)
    bias = torch.randn(width, device="cuda", dtype=torch.bfloat16)
    reference = torch.nn.functional.conv1d(
        hidden.transpose(1, 2).float(),
        weight.unsqueeze(1).float(),
        bias.float(),
        padding=state - 1,
        groups=width,
    )[:, :, :length]
    kernel = causal_conv1d_fn(hidden.transpose(1, 2), weight, bias, activation="silu").float()
    expected = torch.nn.functional.silu(reference)
    error = (kernel - expected).abs().max().item()
    print(f"max abs error against the PyTorch reference: {error:.4f}")
    if error > 0.05:
        raise SystemExit("kernel output does not match the reference implementation")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--version", default="1.7.0", help="sdist version to build (default: 1.7.0)")
    parser.add_argument("--arch", default=None, help="HIP architecture, e.g. gfx1200 (default: installed GPU)")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 4, help="parallel hipcc invocations")
    parser.add_argument("--keep", action="store_true", help="keep the unpacked source tree")
    args = parser.parse_args()

    arch = args.arch or gpu_arch()
    work = Path(tempfile.mkdtemp(prefix=f"{PACKAGE}-build-"))
    try:
        archive = download(sdist_url(args.version), work / f"{PACKAGE}-{args.version}.tar.gz")
        with tarfile.open(archive) as tar:
            tar.extractall(work)
        root = next(p for p in work.iterdir() if p.is_dir())

        host = hipify_host(root / "csrc" / "causal_conv1d.cpp", work)
        shutil.copyfile(host, root / "csrc" / "causal_conv1d_host.hip")
        setup = root / "setup.py"
        text = setup.read_text(encoding="utf-8")
        patched = text.replace('"csrc/causal_conv1d.cpp"', '"csrc/causal_conv1d_host.hip"')
        if patched == text:
            raise SystemExit("setup.py does not list csrc/causal_conv1d.cpp; the sdist layout changed")
        # The sdist asks for C++17 after torch's own -std=c++20, and the last flag
        # wins. torch 2.14 headers need C++20 (strong_ordering, requires, starts_with).
        text2 = patched.replace('"-std=c++17"', '"-std=c++20"')
        if text2 == patched:
            raise SystemExit("setup.py has no -std=c++17 flag to raise; the sdist layout changed")
        setup.write_text(text2, encoding="utf-8")

        build(root, arch, args.jobs)
        if args.keep:
            print(f"source tree kept in {root}")
    finally:
        if not args.keep:
            shutil.rmtree(work, ignore_errors=True)

    verify(arch)


if __name__ == "__main__":
    main()
