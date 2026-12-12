"""CLI score delivery against HTTP fixtures; never loads models.

Set ACEMUSIC_ABC2MIDI and ACEMUSIC_ABC2XML to run real converter checks too.
"""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
import xml.etree.ElementTree as ET

from compatibility import AUDIO, BINARY, FIRST, Fixture, Handler, ThreadingHTTPServer


class ScoreExport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.fixture = Fixture()
        self.server.fixture = self.fixture
        self.env = dict(
            os.environ,
            ACEMUSIC_HOST=f"http://127.0.0.1:{self.server.server_port}",
            NO_PROXY="127.0.0.1,localhost",
            no_proxy="127.0.0.1,localhost",
        )

    def invoke(self, *args, expected=0):
        result = subprocess.run(
            [str(BINARY), *args], cwd=self.folder, env=self.env, input=b"", capture_output=True, timeout=20
        )
        self.assertEqual(result.returncode, expected, result.stderr.decode())
        return result

    def test_audio_workflows_save_score_and_report_both_paths(self):
        for args in (["run", "Folk", "--abc"], ["export", FIRST], ["resume", FIRST], ["retake", FIRST, "--at", "12"]):
            with self.subTest(args=args):
                result = self.invoke(*args, "-o", "nested/音乐.flac", "--json", "--quiet")
                value = json.loads(result.stdout)
                self.assertEqual(Path(value["file"]).read_bytes(), AUDIO)
                self.assertEqual(Path(value["score_file"]), self.folder.resolve() / "nested/音乐.abc")
                self.assertEqual(Path(value["score_file"]).read_text(), "X:1\nM:4/4\nK:C\nCDEF|\n")
                self.assertEqual(value["score_format"], "abc")
                self.assertEqual(result.stderr, b"")
        # Saving an existing score must not trigger transcription.
        self.assertFalse(any(path.endswith("/score") for path, _ in self.fixture.writes))

    def test_audio_without_score_has_no_sidecar(self):
        events = self.fixture.events()
        self.fixture.events = lambda: [e for e in events if e["event"] != "abc_final"]
        result = self.invoke("export", FIRST, "-o", "song.flac", "--json")
        self.assertNotIn("score_file", json.loads(result.stdout))
        self.assertFalse((self.folder / "song.abc").exists())
        result = self.invoke("export", FIRST, "-o", "song.flac", "--score-format", "abc", expected=1)
        self.assertIn(b"no score", result.stderr)
        self.assertEqual((self.folder / "song.flac").read_bytes(), AUDIO)

    def test_piped_audio_is_unmodified(self):
        self.assertEqual(self.invoke("export", FIRST).stdout, AUDIO)
        self.assertEqual(list(self.folder.iterdir()), [])
        result = self.invoke("export", FIRST, "--score-output", "score.abc")
        self.assertEqual(result.stdout, AUDIO)
        self.assertTrue((self.folder / "score.abc").exists())

    def test_plain_result_names_audio_and_score(self):
        result = self.invoke("run", "Folk", "--abc", "-o", "song.flac")
        self.assertIn(b"Audio  ", result.stdout)
        self.assertIn(b"Score  ", result.stdout)

    def test_score_command_file_json_and_stdout(self):
        result = self.invoke("score", FIRST, "-o", "nested/score.abc", "--json")
        value = json.loads(result.stdout)
        self.assertEqual(value["format"], "abc")
        self.assertEqual(Path(value["file"]).read_text(), value["abc"] + "\n")
        self.assertEqual(self.invoke("score", FIRST, "-o", "-").stdout, (value["abc"] + "\n").encode())
        self.invoke("score", FIRST, "-o", "-", "--json", expected=1)

    def test_invalid_export_options_fail_before_generation(self):
        for args in (["--score-output", "-"], ["--score-output", "bad.pdf"], ["--score-format", "midi"]):
            self.invoke("run", "Folk", *args, expected=1)
        self.assertEqual(self.fixture.writes, [])

    def test_converter_failure_preserves_audio_and_existing_score(self):
        self.env["ACEMUSIC_ABC2MIDI"] = str(self.folder / "missing-converter")
        (self.folder / "song.mid").write_bytes(b"existing score")
        result = self.invoke("export", FIRST, "-o", "song.flac", "--score-format", "midi", expected=1)
        self.assertIn(b"ACEMUSIC_ABC2MIDI", result.stderr)
        self.assertEqual((self.folder / "song.mid").read_bytes(), b"existing score")
        self.assertEqual((self.folder / "song.flac").read_bytes(), AUDIO)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["song.flac", "song.mid"])

    def test_score_cannot_replace_audio(self):
        result = self.invoke(
            "export", FIRST, "-o", "song.flac", "--score-output", "song.flac", "--score-format", "abc", expected=1
        )
        self.assertIn(b"must be different", result.stderr)
        self.assertEqual((self.folder / "song.flac").read_bytes(), AUDIO)

    @unittest.skipUnless(os.environ.get("ACEMUSIC_ABC2MIDI"), "optional abc2midi not configured")
    def test_real_midi_conversion_and_binary_stdout(self):
        result = self.invoke("score", FIRST, "-o", "score.mid", "--json")
        value = json.loads(result.stdout)
        data = Path(value["file"]).read_bytes()
        self.assertTrue(data.startswith(b"MThd"))
        self.assertEqual(value["format"], "midi")
        result = self.invoke("score", FIRST, "--format", "midi", "-o", "-")
        self.assertTrue(result.stdout.startswith(b"MThd"))
        result = self.invoke("run", "Folk", "--abc", "-o", "song.flac", "--score-format", "midi", "--json")
        self.assertTrue(Path(json.loads(result.stdout)["score_file"]).read_bytes().startswith(b"MThd"))

    @unittest.skipUnless(os.environ.get("ACEMUSIC_ABC2XML"), "optional abc2xml not configured")
    def test_real_musicxml_conversion(self):
        result = self.invoke("score", FIRST, "-o", "乐谱.musicxml", "--json")
        value = json.loads(result.stdout)
        root = ET.parse(value["file"]).getroot()
        self.assertEqual(root.tag, "score-partwise")
        self.assertEqual([e.text for e in root.findall(".//pitch/step")], list("CDEF"))
        result = self.invoke("export", FIRST, "-o", "song.flac", "--score-output", "score.xml", "--json")
        self.assertEqual(json.loads(result.stdout)["score_format"], "musicxml")

    @unittest.skipUnless(os.environ.get("ACEMUSIC_ABC2XML"), "optional abc2xml not configured")
    def test_named_voices_ties_key_and_multibar_rests(self):
        # The model emits named voices in alternating sections, not one
        # contiguous block per voice. Both parts must remain aligned.
        source = (
            "X:1\nM:4/4\nL:1/4\nQ:1/4=120\n"
            'V: Vocal name="Vocal"\nV: Ins name="Instrument"\nK:D\n'
            "V: Vocal\nF2-F2|\nV: Ins\nD,4|\n"
            "V: Vocal\nZ2|A4|\nV: Ins\nG,4|A,4|D,4|\n"
        )
        self.fixture.events = lambda: [{"event": "abc_final", "text": source}]
        result = self.invoke("export", FIRST, "-o", "song.flac", "--score-format", "musicxml", "--json")
        root = ET.parse(json.loads(result.stdout)["score_file"]).getroot()
        parts = root.findall("part")
        self.assertEqual(len(parts), 2)
        self.assertEqual([p.findtext(".//fifths") for p in parts], ["2", "2"])
        for part in parts:
            divisions = int(part.findtext(".//divisions"))
            self.assertEqual(sum(int(n.findtext("duration", "0")) for n in part.findall(".//note")), 16 * divisions)
        self.assertEqual([e.text for e in parts[0].findall(".//pitch/step")], ["F", "F", "A"])
        self.assertEqual([e.text for e in parts[0].findall(".//pitch/alter")], ["1", "1"])
        self.assertEqual([e.get("type") for e in parts[0].findall(".//tie")], ["start", "stop"])


if __name__ == "__main__":
    unittest.main()
