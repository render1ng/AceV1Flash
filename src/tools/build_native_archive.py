"""Package an already built native executable and its checksum; does not publish."""

import argparse
import hashlib
from pathlib import Path
import platform
import tarfile
import zipfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    windows = platform.system() == "Windows"
    # install.sh reads a tar.gz holding `acemusic`; install.ps1 a zip holding `acemusic.exe`.
    name = "acemusic.exe" if windows else "acemusic"
    parser.add_argument("--binary", type=Path, default=Path("target/release") / name)
    parser.add_argument("--out", type=Path, default=Path("dist"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    target = f"{platform.system().lower()}-{platform.machine().lower()}"
    if windows:
        archive = args.out / f"acemusic-{target}.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
            bundle.write(args.binary, arcname=name)
    else:
        archive = args.out / f"acemusic-{target}.tar.gz"
        with tarfile.open(archive, "w:gz") as bundle:
            bundle.add(args.binary, arcname=name)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_suffix(archive.suffix + ".sha256").write_text(f"{digest}  {archive.name}\n", encoding="utf-8")
    print(archive)


if __name__ == "__main__":
    main()
