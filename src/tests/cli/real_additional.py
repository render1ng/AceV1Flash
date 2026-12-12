"""Opt-in real model checks for legacy data, model reload, transcription and restart.

Run after real_service.py, with the same model environment. Existing song files are
copied into an isolated output directory; original libraries are never modified.
"""

import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import time
import urllib.request

repo = Path(__file__).resolve().parents[3]
root = Path(os.environ.get("ACEMUSIC_TEST_OUT", repo / "outputs/rust-production-validation/additional"))
root.mkdir(parents=True, exist_ok=True)
out = root / "migration"
out.mkdir(exist_ok=True)
(out / "versions").mkdir(exist_ok=True)
# Point at a real original-Python song directory, containing state.npz and its audio.
legacy = Path(os.environ["ACEMUSIC_TEST_LEGACY"]).resolve()
copy = out / "versions" / legacy.name
if not copy.exists():
    shutil.copytree(legacy, copy)
original = hashlib.sha256((copy / "state.npz").read_bytes()).hexdigest()
python = Path(os.environ["ACEMUSIC_PYTHON"])
binary = Path(os.environ.get("ACEMUSIC_TEST_BINARY", repo / "target/debug/acemusic"))
env = dict(
    os.environ,
    ACEMUSIC_PYTHON=str(python),
    XDG_CONFIG_HOME=str(root / "config-extra"),
    HF_HUB_OFFLINE="1",
)
if os.environ.get("ACEMUSIC_TEST_DISCOVER_PYTHON"):
    # Exercise installed-binary discovery from outside the source checkout.
    env.pop("ACEMUSIC_PYTHON", None)
    env.pop("VIRTUAL_ENV", None)
port = 8779
host = f"http://127.0.0.1:{port}"
log = (root / "additional-service.log").open("wb")
p = subprocess.Popen(
    [
        str(binary),
        "serve",
        "--out",
        str(out),
        "--models",
        str(repo / "models"),
        "--port",
        str(port),
    ],
    env=env,
    stdout=log,
    stderr=log,
    cwd=root,
)
results = []


def http(path, data=None):
    request = urllib.request.Request(
        host + path,
        data=None if data is None else json.dumps(data).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=180) as response:
        return json.load(response)


def wait_ready():
    for _ in range(1800):
        try:
            state = http("/api/info")
            if state["readiness"] == "failed":
                raise AssertionError(state)
            if state["readiness"] == "ready":
                return
        except OSError:
            pass
        time.sleep(0.1)
    raise AssertionError("startup timed out")


def done(label):
    results.append(label)
    (root / "additional-results.json").write_text(json.dumps(results, indent=2))
    print(label, flush=True)


try:
    wait_ready()
    assert http(f"/api/sessions/{legacy.name}")["id"] == legacy.name
    assert hashlib.sha256((copy / "state.npz").read_bytes()).hexdigest() == original
    done("Legacy NPZ and event import; original checkpoint unchanged")
    # Reload the same precision to validate process replacement without doubling memory.
    http("/api/model/initialize", {"weight_bits": 4})
    wait_ready()
    done("MLX precision reload and warmup")
    # Actual transcription uses an existing separately installed, already authorized environment.
    folder = os.environ["ACEMUSIC_TEST_SHEETSAGE2"]
    assert http("/api/cover/setup", {"folder": folder})["ready"]
    content = Path(
        os.environ.get(
            "ACEMUSIC_TEST_AUDIO",
            repo / "outputs/rust-production-validation/real-service/first.flac",
        )
    ).read_bytes()
    request = urllib.request.Request(
        host + "/api/library/upload",
        data=content,
        headers={
            "Content-Type": "application/octet-stream",
            "X-Filename": "source.flac",
        },
    )
    with urllib.request.urlopen(request) as response:
        upload = json.load(response)
    score = http(f"/api/sessions/{upload['id']}/score", {})
    assert score["abc"] and score["source"] == "sheetsage2"
    (root / "transcribed.abc").write_text(score["abc"])
    done("SheetSage2 setup, upload and real transcription")
    song = http(
        "/api/sessions",
        {
            "caption": "Instrumental piano",
            "duration": 12,
            "score": score["abc"],
            "seed": 1133,
        },
    )
    for _ in range(1800):
        state = http(f"/api/sessions/{song['id']}")["status"]
        if state in ("complete", "failed"):
            break
        time.sleep(0.1)
    assert state == "complete", state
    done("Cover generation from transcribed score")
    key = song["id"]
    with urllib.request.urlopen(host + f"/api/sessions/{key}/pcm?start=0&end=48000&mix=track") as response:
        assert len(response.read()) == 48000 * 8
    assert http(f"/api/sessions/{key}/metrics", {"kind": "audio_playable", "seconds": 0.1})["recorded"]
    done("Web PCM playback range and browser metrics")
    http(
        "/api/settings",
        {"models": str(repo / "models"), "audio": str(root / "settings-restarted")},
    )
    time.sleep(1)
    wait_ready()
    assert http("/api/settings")["audio"] == str(root / "settings-restarted")
    done("Settings persisted by Rust; same-port restart with new library")
    assert not list(root.rglob("service.sqlite3"))
finally:
    if p.poll() is None:
        p.send_signal(signal.SIGTERM)
        p.wait(timeout=45)
    log.close()
    print("Shutdown", p.returncode, flush=True)
