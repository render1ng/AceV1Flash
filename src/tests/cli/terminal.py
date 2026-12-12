"""Exercise the real CLI through a pseudo-terminal, without loading any models.

Run after cargo build: python src/tests/cli/terminal.py
Set ACEMUSIC_TERMINAL_RECORD to a folder to retain the successful ANSI transcript.
"""

import errno
import fcntl
import os
from pathlib import Path
import pty
import re
import select
import signal
import struct
import subprocess
import tempfile
import termios
import threading
import time
import unittest
import unicodedata
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from compatibility import AUDIO, BINARY, CREATED, Fixture, Handler


def terminal_frames(output):
    """Interpret the cursor/erase commands used by our panel, retaining repaint snapshots."""
    rows = [{}]
    x = y = 0
    frames = []
    for token in re.findall(r"\x1b\[[0-9;?]*[A-Za-z]|[^\x1b]", output.decode()):
        if token.startswith("\x1b["):
            if token.endswith("A"):
                frames.append([dict(row) for row in rows])
                y = max(0, y - int(token[2:-1] or 1))
            elif token.endswith("J"):
                rows[y] = {column: cell for column, cell in rows[y].items() if column < x}
                rows = rows[: y + 1]
            elif token.endswith("K"):
                rows[y] = {}
        elif token == "\r":
            x = 0
        elif token == "\n":
            y += 1
            x = 0
            if len(rows) <= y:
                rows.append({})
        else:
            rows[y][x] = token
            x += 2 if unicodedata.east_asian_width(token) in ("W", "F") else 1
    frames.append(rows)
    return frames


def screen_text(frame):
    return "\n".join("".join(char for _, char in sorted(row.items())) for row in frame)


class LiveFixture(Fixture):
    """Publish the same event sequence incrementally so the CLI has time to repaint."""

    def __init__(self, failure=False, hold=False):
        super().__init__()
        self.title = "尼龙吉他 · Western sunset"
        self.polls = 0
        self.failure = failure
        self.hold = hold

    def route(self, method, path, body):
        parsed = urlsplit(path)
        if parsed.path.endswith("/events"):
            self.polls += 1
            events = [
                {
                    "event": "metadata",
                    "metadata": {
                        "caption": "An expressive nylon-string guitar solo with a warm western feel, "
                        "gentle percussion and spacious acoustic textures.",
                        "bpm": 96,
                        "keyscale": "C major",
                        "timesignature": "4",
                        "duration": 30,
                        "language": "instrumental",
                    },
                },
                {"event": "lm_progress", "stage": "plan", "tokens": 80, "seconds": 0.8, "elapsed": 0.8},
                {"event": "stage_end", "stage": "plan", "tokens": 120, "seconds": 1.2, "elapsed": 1.2},
                {"event": "abc", "text": 'X:1\nM:4/4\nL:1/8\nK:C\n"C" CDEF GABc|\n"G" dcBA G2 G2|', "elapsed": 2.0},
                {"event": "stage_end", "stage": "abc", "tokens": 200, "seconds": 2.0, "elapsed": 3.2},
                {"event": "lm_progress", "stage": "music", "tokens": 1000, "seconds": 2.0, "elapsed": 5.2},
                {"event": "dit", "seconds": 0.8, "elapsed": 6.0},
                {"event": "first_pcm", "elapsed": 6.2},
                {"event": "decoder", "seconds": 0.4, "elapsed": 6.4},
                {"event": "audio", "end": 480000, "elapsed": 6.4},
                {"event": "warning", "message": "Fixture warning"},
                {"event": "stage_end", "stage": "music", "tokens": 2000, "seconds": 4.0, "elapsed": 7.2},
                {"event": "dit", "seconds": 1.2, "elapsed": 8.4},
                {"event": "decoder", "seconds": 0.6, "elapsed": 9.0},
                self.events()[-1],
            ]
            if not self.writes[0][1].get("abc", False):
                # Exercise the actual no-score path, rather than always supplying ABC events.
                events = [event for event in events if event.get("stage") != "abc" and event["event"] != "abc"]
            if self.failure:
                events[2] = {"event": "error", "message": "Fixture failure"}
            available = min((self.polls - 1) * 3, len(events))
            offset = int(parse_qs(parsed.query).get("since", [0])[0])
            status = "queued" if self.polls == 1 else "running"
            if available == len(events) and not self.hold:
                status = "complete"
            return 200, {"events": events[offset:available], "status": status}
        return super().route(method, path, body)


class Terminal(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.fixture = LiveFixture()
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.env = dict(
            os.environ,
            TERM="xterm-256color",
            ACEMUSIC_HOST=f"http://127.0.0.1:{self.server.server_port}",
            NO_PROXY="127.0.0.1",
            no_proxy="127.0.0.1",
        )
        self.env.pop("NO_COLOR", None)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def invoke(self, flags=(), width=100, interrupt=False, resize=False, pipe=False):
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, width, 0, 0))
        args = [str(BINARY), "run", "尼龙吉他", "-o", "song.flac", *flags]
        chunks = []
        changed = False
        process = subprocess.Popen(
            args,
            cwd=self.folder,
            env=self.env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE if pipe else slave,
            stderr=slave,
        )
        os.close(slave)
        deadline = time.monotonic() + 12
        try:
            while time.monotonic() < deadline:
                if select.select([master], [], [], 0.1)[0]:
                    try:
                        data = os.read(master, 65536)
                    except OSError as error:
                        if error.errno == errno.EIO:
                            break
                        raise
                    if not data:
                        break
                    chunks.append(data)
                    if b"\x1b[2K" in data and not changed:
                        if interrupt:
                            process.send_signal(signal.SIGINT)
                        if resize:
                            fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 38, 0, 0))
                        changed = True
                elif process.poll() is not None:
                    break
            # The PTY may close just before waitpid observes the process exit.
            process.wait(timeout=max(0.1, deadline - time.monotonic()))
            stdout = process.stdout.read() if pipe else b""
            if process.stdout:
                process.stdout.close()
            return process.wait(), b"".join(chunks), stdout
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            os.close(master)

    def test_live_progress_and_export(self):
        code, output, _ = self.invoke(flags=["--abc"])
        self.assertEqual(code, 0, output.decode())
        for expected in (
            "acemusic",
            "尼龙吉他",
            "96 BPM",
            "C major",
            "Queued",
            "Caption",
            "nylon-string",
            "acoustic textures.",
            "Meter",
            "Language",
            "instrumental",
            "10.0 / 30.0 s   33%",
            "Fixture warning",
            "100.0 tok/s",
            "500.0 tok/s",
            "1.00 s/win",
            "0.50 s/win",
            "First audio 6.20 s",
            "Audio ready",
            "Audio  ",
            "Score  ",
        ):
            self.assertIn(expected, output.decode())
        self.assertNotIn(b"Plan: {", output)
        screen = screen_text(terminal_frames(output)[-1])
        self.assertEqual(screen.count("First audio"), 1)
        self.assertNotIn("Score ·", output.decode())
        self.assertNotIn("Sheet music and playback", output.decode())
        self.assertNotIn("/?session=", output.decode())
        # The result is the only place file paths appear; progress must not
        # duplicate them with separate Saved / Score saved messages.
        for extension in ("flac", "abc"):
            path = str(self.folder.resolve() / f"song.{extension}")
            self.assertEqual(output.decode().count(path), 1)
        self.assertNotIn('"G" dcBA G2 G2|', screen)
        self.assertNotIn("ABC", screen)
        self.assertNotIn("Queued", screen)
        self.assertEqual((self.folder / "song.flac").read_bytes(), AUDIO)
        self.assertEqual(self.server.fixture.writes[0][1]["streaming"], True)
        self.assertEqual(len(self.server.fixture.writes), 1)
        if folder := os.environ.get("ACEMUSIC_TERMINAL_RECORD"):
            Path(folder).mkdir(parents=True, exist_ok=True)
            (Path(folder) / "run.ansi").write_bytes(output)

    def test_no_color_keeps_progress(self):
        self.env["NO_COLOR"] = "1"
        code, output, _ = self.invoke(width=100, resize=True)
        self.assertEqual(code, 0)
        self.assertIn(b"\x1b[2K", output)
        self.assertIsNone(re.search(rb"\x1b\[[0-9;]*m", output))
        self.assertIn("█", output.decode())
        self.assertIn(b"10.0 / 30.0 s", output)

    def test_music_tokens_update_before_completion_without_abc(self):
        code, output, _ = self.invoke()
        self.assertEqual(code, 0)
        frames = [screen_text(frame) for frame in terminal_frames(output)]
        self.assertTrue(
            any("1000 tok" in frame and "500.0 tok/s" in frame and "Audio ready" not in frame for frame in frames)
        )
        self.assertIn("2000 tok", frames[-1])
        self.assertIn("not enabled", frames[-1])
        self.assertNotIn("Score ·", frames[-1])

    def test_plain_modes_have_no_terminal_sequences(self):
        for flags, term, pipe in (
            (["--json"], "xterm", False),
            (["--quiet"], "xterm", False),
            ([], "dumb", False),
            ([], "xterm", True),
        ):
            with self.subTest(flags=flags, term=term, pipe=pipe):
                self.server.fixture = Fixture()
                self.env["TERM"] = term
                code, output, stdout = self.invoke(flags=flags, pipe=pipe)
                self.assertEqual(code, 0)
                self.assertNotIn(b"\x1b", output + stdout)

    def test_ctrl_c_clears_progress_and_stops_own_song(self):
        self.server.fixture = LiveFixture(hold=True)
        code, output, _ = self.invoke(interrupt=True)
        self.assertEqual(code, 130)
        self.assertIn(f"/api/sessions/{CREATED}/stop", str(self.server.fixture.writes))
        self.assertIn(b"\x1b[2KStopped song", output)
        self.assertFalse((self.folder / "song.flac").exists())

    def test_error_clears_progress_without_success(self):
        self.server.fixture = LiveFixture(failure=True)
        code, output, _ = self.invoke()
        self.assertEqual(code, 1)
        screen = screen_text(terminal_frames(output)[-1])
        self.assertIn("Error: Fixture failure", screen)
        self.assertNotIn("Queued", screen)
        self.assertNotIn(b"Audio ready", output)
        self.assertFalse((self.folder / "song.flac").exists())

    def test_paused_and_stopped_do_not_look_completed(self):
        for status in ("paused", "stopped"):
            with self.subTest(status=status):
                self.server.fixture = Fixture()
                self.server.fixture.status = status
                code, output, _ = self.invoke()
                self.assertEqual(code, 1)
                self.assertIn(status.capitalize().encode(), output)
                self.assertNotIn(b"Audio ready", output)
                self.assertFalse((self.folder / "song.flac").exists())


if __name__ == "__main__":
    unittest.main()
