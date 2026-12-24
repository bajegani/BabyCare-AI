"""Synthetic V2 showcase regression checks."""
import json
import unittest
from babycare.cli import replay
from babycare.core.config import load
from babycare.dashboard.server import page
from babycare.dashboard.telemetry import Presentation
from babycare.fusion.engine import Engine
from babycare.vision.classes import NAMES
from babycare.vision.visualization import COLORS, PALETTE


class Visualization(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        engine = Engine(load())
        display = Presentation()
        cls.frames = [display.frame(engine, s) for s in replay(engine, 120, showcase=True)]

    def test_palette_contrast_and_parity(self):
        def luminance(code):
            channels = [v / 255 for v in bytes.fromhex(code[1:])]
            return sum(k * (v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4)
                       for k, v in zip((.2126, .7152, .0722), channels))

        self.assertEqual(len(set(COLORS)), 8)
        self.assertEqual(tuple(name for name, _ in PALETTE), NAMES)
        for color in COLORS:
            self.assertGreater((luminance(color)+.05)/(luminance("#0B1929")+.05), 4.5)
        for html in (page(), page([])):
            self.assertIn("const palette=" + json.dumps(PALETTE) + ";", html)

    def test_grid(self):
        for frame in self.frames[:6]:
            self.assertEqual(tuple(d["class_name"] for d in frame["detections"]), NAMES)
            self.assertEqual(frame["points"], [])
            self.assertEqual(frame["image_size"], [1280, 960])

    def test_anchors(self):
        self.assertEqual(self.frames[9]["state"], "SIMULATED_LULLABY_REQUEST")
        self.assertEqual(self.frames[32]["evidence"]["vision"], "uncertain")
        self.assertEqual(self.frames[42]["state"], "ATTENTION_REQUIRED")
        self.assertEqual(self.frames[100]["health"]["audio"], "stale")

    def test_simulation_lock(self):
        for f in self.frames:
            self.assertTrue(f["is_mock"])
            self.assertEqual(f["physical"], "BLOCKED")
            self.assertNotIn("inference", f)

    def test_default_unchanged(self):
        regular = list(replay(Engine(load()), 36))
        self.assertEqual(len(regular[0]["detections"]), 1)
        self.assertEqual(regular[32]["evidence"]["vision"], "supported")
