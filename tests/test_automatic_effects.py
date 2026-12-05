import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

import auto_mattes
import lab
from spiral_pulse import bass_envelope
from visual_fx import integrate


class AutomaticEffectsTests(unittest.TestCase):
    def test_auto_project_accepts_one_candle_plate_without_mattes(self):
        with tempfile.TemporaryDirectory() as work:
            project = Path(work) / "episode"
            lab.init(project, layers=True)
            for name in ("candle.mp4", "bg_1.mp4", "bg_2.mp4", "bg_3.mp4", "music_1.wav",
                         "music_2.wav", "music_3.wav", "logo_herb.png"):
                (project / "input" / name).write_bytes(b"fixture")
            _, cfg, files = lab.load(project)
            self.assertEqual(cfg["candle_composite"], "auto")
            self.assertTrue(lab.automatic_masks(cfg, files))

    def test_dark_holes_are_opaque_and_fire_does_not_stick(self):
        first = np.zeros((96, 96, 3), np.uint8)
        first[42:89, 29:65] = (34, 26, 13)
        first[52:72, 39:55] = 0
        second = first.copy()
        first[20:40, 35:45] = (255, 141, 33)
        second[20:40, 49:59] = (255, 141, 33)
        prior = np.zeros((96, 96), np.float32)
        prior[20:89, 29:65] = 0.9
        with patch.object(auto_mattes, "saliency", return_value=prior):
            matte = auto_mattes.VideoMatte(np.stack([first, second, first, second]))
        frame = np.frombuffer(matte.frame(second), np.uint8).reshape((3, 96, 96))
        self.assertEqual(frame[0, 60, 45], 255)
        self.assertLess(frame[0, 30, 40], 15)
        self.assertGreater(frame[1, 30, 52], 190)
        self.assertLess(frame[1, 30, 40], 10)

    def test_relighting_and_sharpness_leave_alpha_unchanged(self):
        wax = Image.new("RGBA", (32, 32), (55, 39, 23, 0))
        wax.paste((55, 39, 23, 255), (6, 6, 26, 26))
        spiral = Image.new("RGBA", (24, 24), "#ffbd5eff")
        result = integrate(wax, Image.new("RGB", wax.size, "#9e7d55"), spiral, 10, 0.15, 0.25)
        self.assertEqual(result.getchannel("A").tobytes(), wax.getchannel("A").tobytes())
        self.assertGreater(result.getpixel((6, 15))[0], wax.getpixel((6, 15))[0])

    def test_bass_envelope_moves_on_bass_and_ignores_high_tones(self):
        time = np.arange(24000, dtype=np.float32) / 8000
        high = (0.25 * np.sin(2 * np.pi * 850 * time)).astype(np.float32)
        kick = (0.65 * np.exp(-((time - 1.1) / 0.075) ** 2) * np.sin(2 * np.pi * 62 * time)).astype(np.float32)
        with tempfile.TemporaryDirectory() as cache, patch.dict("os.environ", {"NUMBA_CACHE_DIR": cache}):
            silent = bass_envelope(high)
            moving = bass_envelope(high + kick)
        self.assertLess(float(silent.max()), 0.08)
        self.assertAlmostEqual(float(moving.max()), 1, places=5)
        self.assertLess(float(moving[-10:].max()), 0.07)
