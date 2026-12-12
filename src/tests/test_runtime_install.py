"""Exercise native setup with a fake uv; no downloads, dependencies or models.

The fixture writes a stand-in interpreter after a successful sync. This checks
process invocation, environment isolation, retries and concurrent installation.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
BINARY = ROOT / "target/debug/acemusic"

FAKE_UV = r"""
import json, os, pathlib, sys, time
root = pathlib.Path(os.environ["FIXTURE_ROOT"])
if "--version" in sys.argv:
    print("uv 0.13.12")
    sys.exit(0)
with (root / "calls.jsonl").open("a") as out:
    out.write(json.dumps({"args": sys.argv[1:], "env": dict(os.environ)}) + "\n")
print("fixture dependency progress", file=sys.stderr, flush=True)
time.sleep(0.15)
if os.environ.get("FIXTURE_FAIL"):
    print("fixture download failed", file=sys.stderr)
    sys.exit(2)
python = pathlib.Path(os.environ["UV_PROJECT_ENVIRONMENT"]) / "bin/python"
python.parent.mkdir(parents=True, exist_ok=True)
python.write_text("#!/bin/sh\necho 'fixture environment verified'\n")
python.chmod(0o755)
"""


@unittest.skipUnless(os.name == "posix", "the fake interpreter uses a POSIX executable script")
class RuntimeInstallTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(prefix="acemusic runtime 中文 ")
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.uv = self.root / "fake uv"
        self.uv.write_text(f"#!{sys.executable}\n" + FAKE_UV, encoding="utf-8")
        self.uv.chmod(0o755)
        # Linux setup probes nvidia-smi even when using the fake environment.
        gpu = self.root / "nvidia-smi"
        gpu.write_text("#!/bin/sh\necho '0, NVIDIA fixture, 24576, 24576, 580.0'\n")
        gpu.chmod(0o755)
        self.env = dict(
            os.environ,
            PATH=str(self.root) + os.pathsep + os.environ["PATH"],
            ACEMUSIC_RUNTIME_DIR=str(self.root / "runtime"),
            ACEMUSIC_UV=str(self.uv),
            FIXTURE_ROOT=str(self.root),
        )

    def command(self, *args, **environment):
        return subprocess.Popen(
            [str(BINARY), "setup", "--json", *args],
            cwd=self.root,
            env=dict(self.env, **environment),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )

    def complete(self, process, success=True):
        stdout, stderr = process.communicate(timeout=30)
        self.assertEqual(process.returncode == 0, success, stderr)
        return stdout, stderr

    def calls(self):
        return [json.loads(line) for line in (self.root / "calls.jsonl").read_text().splitlines()]

    def test_reuses_verified_environment_and_preserves_unrelated_files(self):
        keep = self.root / "song.flac"
        keep.write_bytes(b"existing song")
        stdout, stderr = self.complete(self.command())
        result = json.loads(stdout)
        self.assertTrue(result["ready"])
        self.assertTrue(Path(result["python"]).is_file())
        self.assertIn("fixture dependency progress", stderr)
        again, _ = self.complete(self.command())
        self.assertEqual(json.loads(again), result)
        self.assertEqual(len(self.calls()), 1)
        self.assertEqual(keep.read_bytes(), b"existing song")

    def test_setup_with_existing_drafter_needs_no_hub(self):
        models = self.root / "models"
        for name in ("lm", "drafter"):
            folder = models / name
            folder.mkdir(parents=True)
            (folder / "config.json").write_text("{}")
            (folder / "model.safetensors").write_bytes(b"fixture")
        stdout, _ = self.complete(
            self.command(
                "--with-drafter",
                "--models",
                str(models),
                "--precision",
                "bf16",
                XDG_CONFIG_HOME=str(self.root / "config"),
                HF_ENDPOINT="http://127.0.0.1:1",
                MODELSCOPE_ENDPOINT="http://127.0.0.1:1",
            )
        )
        self.assertEqual(json.loads(stdout)["models"], str(models))
        saved = json.loads((self.root / "config/acemusic/settings.json").read_text())
        self.assertEqual(saved["models"], str(models))

    def test_failed_install_can_retry_and_does_not_publish_ready_marker(self):
        _, stderr = self.complete(self.command(FIXTURE_FAIL="1"), success=False)
        self.assertIn("fixture download failed", stderr)
        self.assertEqual(list((self.root / "runtime").glob("*/ready")), [])
        self.complete(self.command())
        self.assertEqual(len(self.calls()), 2)

    def test_missing_ready_marker_revalidates_without_installing_again(self):
        stdout, _ = self.complete(self.command())
        python = Path(json.loads(stdout)["python"])
        marker = python.parents[2] / "ready"
        marker.unlink()
        _, stderr = self.complete(self.command())
        self.assertIn("restored its ready marker", stderr)
        self.assertTrue(marker.is_file())
        self.assertEqual(len(self.calls()), 1)

    def test_incomplete_environment_is_repaired_instead_of_marked_ready(self):
        stdout, _ = self.complete(self.command())
        python = Path(json.loads(stdout)["python"])
        (python.parents[2] / "ready").unlink()
        python.write_text("#!/bin/sh\nexit 1\n")
        self.complete(self.command())
        self.assertEqual(len(self.calls()), 2)

    def test_two_clients_share_one_install_and_ignore_activated_environment(self):
        first = self.command(VIRTUAL_ENV="/unrelated/venv", PYTHONPATH="/unrelated/modules")
        second = self.command()
        self.complete(first)
        self.complete(second)
        calls = self.calls()
        self.assertEqual(len(calls), 1)
        self.assertNotIn("VIRTUAL_ENV", calls[0]["env"])
        self.assertNotIn("PYTHONPATH", calls[0]["env"])
        self.assertIn("--managed-python", calls[0]["args"])
        self.assertIn("--no-editable", calls[0]["args"])
        # The lock as it is: no resolution with the user's uv configuration (a mirror index).
        self.assertIn("--frozen", calls[0]["args"])
        self.assertNotIn("--locked", calls[0]["args"])
        self.assertTrue(calls[0]["env"]["UV_PROJECT_ENVIRONMENT"].startswith(str(self.root)))


if __name__ == "__main__":
    unittest.main()
