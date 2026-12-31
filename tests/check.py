"""Synthetic regression checks. Run with the bundled interpreter via scripts/test.py."""

import unittest
import wave
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import analysis
import aup
import device
import matching
import numpy as np
import online
import speech
from export import removed_preview, save


class Editor(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)

    def test_script_optional(self):
        rows = [
            [{"word": t} for t in line.split()]
            for line in [
                "aaj hum seekhenge",
                "aaj hum seekhenge teen naye shabd",
                "ye alag baat hai",
                "haan",
                "haan",
            ]
        ]
        s = [(0, 1.6), (2, 4.4), (5, 7), (8, 8.65), (9, 9.6)]
        keep, _ = matching.unscripted(
            rows,
            s,
            np.ones((5, 3)),
            [(1, 0.21), (2, 0.58), (2, 1), (4, 0.28), (4, 1)],
            np.array([0.4, 0.72, 0.4, 0.8, 0.8]),
        )
        self.assertEqual(keep.tolist(), [False, True, True, True, True])

    def test_script_reader(self):
        dest = self.tmp / "note.docx"
        with zipfile.ZipFile(dest, "w") as z:
            z.writestr(
                "word/document.xml",
                '<r xmlns:w="urn:word"><w:p><w:t>नमस्ते</w:t><w:t> world</w:t></w:p></r>',
            )
        self.assertEqual(matching.read_script(dest), "नमस्ते world")

    def test_audio_round_trip(self):
        rate = 44100
        for channels in (1, 2):
            x = np.tile(
                np.sin(np.arange(310000, dtype="f") * 0.16)[:, None] * 0.32,
                (1, channels),
            )
            dest = self.tmp / f"Sample{channels}.aup3"
            aup.project_file(dest, x, rate, lambda f: None)
            _, n, fs, ch = aup.inspect(dest)
            self.assertEqual((n, fs, ch), (len(x), rate, channels))
            track, mono, *_ = aup.read(dest, self.tmp, lambda p: None)
            np.testing.assert_array_equal(track, x)
            del track, mono
            cuts = [(0, 0, len(x) / rate, 0)]
            cfg = dict(normalize=True, wav=True, report=True)
            out = Path(save(dest, cfg, x, rate, cuts, lambda *a: None, self.tmp))
            second = Path(save(dest, cfg, x, rate, cuts, lambda *a: None, self.tmp))
            self.assertNotEqual(out, second)
            self.assertTrue(out.with_suffix(".csv").exists())
            with wave.open(str(out.with_suffix(".wav"))) as f:
                self.assertEqual(f.getnframes(), n)
            self.assertAlmostEqual(float(np.max(abs(x))), 10 ** (-1 / 20), places=5)
            Path(str(dest) + "-wal").write_bytes(b"busy")
            with self.assertRaisesRegex(ValueError, "close"):
                aup.inspect(dest)

    def test_removed_preview(self):
        x = np.r_[np.zeros(16000, "f"), np.ones(16000, "f") * 0.2]
        removed_preview(self.tmp, x, [(0, 1), (1, 2)], [(0, 0, 1, 0)])
        with wave.open(str(self.tmp / "removed.wav")) as f:
            self.assertGreater(np.max(np.frombuffer(f.readframes(16000), "<i2")), 3000)

    def test_runtime(self):
        x = np.zeros(32000, "f")
        p = analysis.vad(x, lambda v: None)
        self.assertEqual(len(p), 63)
        self.assertFalse(analysis.detect(p, 2))
        self.assertEqual(speech.transcribe(x, [(0, 1)], lambda *a: None, 1), [[]])

    def test_gpu_unavailable(self):
        events = []
        with patch("subprocess.run", side_effect=OSError("Simulated unavailable GPU")):
            p = device.analyse(
                np.zeros(16000, "f"),
                {"device": "gpu"},
                self.tmp,
                lambda **v: events.append(v),
                lambda f: None,
            )
        self.assertEqual(events[-1]["deviceName"], "CPU")
        self.assertEqual(len(p), 32)

    def test_online_fallback(self):
        with patch.object(
            online, "call", side_effect=OSError("Simulated network error")
        ):
            keep, partial, mode = online.review(
                np.zeros(16000, "f"),
                [(0, 1)],
                "",
                [[]],
                np.array([True]),
                np.array([0.6]),
                [[]],
                "fake",
                "gemini-test",
                lambda *a: None,
            )
        self.assertEqual(keep.tolist(), [True])
        self.assertFalse(partial)
        self.assertIn("incomplete", mode)

    def test_online_bounds(self):
        with patch.object(
            online,
            "call",
            return_value=dict(
                keep=[1], cut=[0, 99, -1], trim=[[1, 0.1, 0.75], [2, -1, 8]]
            ),
        ):
            keep, partial, _ = online.review(
                np.zeros(48000, "f"),
                [(0, 1), (1, 2), (2, 3)],
                "test",
                [[], [], []],
                np.array([True, False, True]),
                np.array([0.9, 0.3, 0.81]),
                [[], [], []],
                "fake",
                "gemini-test",
                lambda *a: None,
            )
        self.assertEqual(keep.tolist(), [True, True, True])
        self.assertEqual(list(partial), [1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
