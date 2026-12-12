"""Exercise the real CLI in a terminal against a temporary no-model service."""

import fcntl
import os
from pathlib import Path
import pty
import select
import struct
import subprocess
import sys
import termios
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import service

if os.environ.get("ACEMUSIC_TEST_BINARY"):
    service.BINARY = Path(os.environ["ACEMUSIC_TEST_BINARY"])
fixture = service.NativeService("runTest")
master = slave = None
process = None
try:
    fixture.setUp()
    arguments = fixture.background_setup()
    arguments.remove("--quiet")
    arguments.remove("--json")
    gate = fixture.root / "warmup-gate"
    env = dict(fixture.client_env(), TERM="xterm-256color", FAKE_WARMUP_GATE=str(gate), FAKE_STARTUP_PROGRESS="1")
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 32, 110, 0, 0))
    process = subprocess.Popen([str(service.BINARY), *arguments], env=env, stdout=slave, stderr=slave)
    os.close(slave)
    slave = None
    data = bytearray()
    started = time.monotonic()
    while time.monotonic() - started < 15:
        if time.monotonic() - started > 2.5:
            gate.touch()
        if select.select([master], [], [], 0.1)[0]:
            try:
                chunk = os.read(master, 65536)
            except OSError:
                break
            if not chunk:
                break
            data.extend(chunk)
        if process.poll() is not None and not select.select([master], [], [], 0.1)[0]:
            break
    assert process.wait(timeout=3) == 0
    text = data.decode()
    assert "\x1b[J" in text, text
    assert "48.0 GiB total" in text, text
    assert "warmup 4.20s" in text, text
    assert "shared with LM" in text, text
    final = text.rsplit("\x1b[J", 1)[-1]
    assert final.count("Models    ") == 1
    assert final.count("Language model") == 1
finally:
    if process is not None and process.poll() is None:
        process.kill()
        process.wait()
    if master is not None:
        os.close(master)
    if slave is not None:
        os.close(slave)
    fixture.doCleanups()
