import unittest
from babycare.core.config import load
from babycare.core.events import SCHEMAS, validate_shape
from babycare.fusion.engine import Engine
from babycare.simulation.generator import START, audio, pose, sample, speech, vision


# Rows are independent decision oracles, not produced by the engine.
NORMAL = "MONITORING"
CANDIDATE = "WHIMPER_CANDIDATE"
ALERT = "ATTENTION_REQUIRED"
DEGRADED = "SENSOR_DEGRADED"
STALE = "DATA_STALE"
UNAVAILABLE = "AUDIO_UNAVAILABLE"
REQUEST = "SIMULATED_LULLABY_REQUEST"
V = vision(0)
W = audio(0, whimper=.15)
A = audio(0)
HIDDEN = vision(0, False)
MISSING = vision(0, status="missing")
SCENARIOS = [
    ("startup", [], 0, UNAVAILABLE),
    ("only_pose", [pose(0)], 0, UNAVAILABLE),
    ("only_vision", [V], 0, UNAVAILABLE),
    ("only_audio", [A], 0, DEGRADED),
    ("missing_vision", [MISSING, W], 0, DEGRADED),
    ("normal", [V, A], 0, NORMAL),
    ("absent", [HIDDEN, A], 0, NORMAL),
    ("hidden_whimper", [HIDDEN, W], 0, NORMAL),
    ("visible_whimper", [V, W], 0, CANDIDATE),
    ("below_whimper", [V, audio(0, whimper=.149)], 0, NORMAL),
    ("cry_boundary", [V, audio(0, cry=.15)], 0, ALERT),
    ("below_cry", [V, audio(0, cry=.149)], 0, NORMAL),
    ("sob_boundary", [V, audio(0, sobbing=.15)], 0, ALERT),
    ("below_sob", [V, audio(0, sobbing=.149)], 0, NORMAL),
    ("cry_without_vision", [audio(0, cry=.9)], 0, ALERT),
    ("hidden_cry", [HIDDEN, audio(0, cry=1)], 0, ALERT),
    ("sob_missing_vision", [MISSING, audio(0, sobbing=1)], 0, ALERT),
    ("cry_priority", [V, audio(0, cry=1, whimper=1)], 0, ALERT),
    ("stale_vision_cry", [V, audio(0, cry=.8)], 3, ALERT),
    ("vision_fresh", [V, A], 1.999, NORMAL),
    ("vision_expired", [V, A], 2, STALE),
    ("audio_fresh", [A, vision(9)], 9.999, NORMAL),
    ("audio_expired", [A, vision(9)], 10, STALE),
    ("expired_alert", [V, audio(0, cry=1)], 10, STALE),
    ("worker_failure", [V, W, audio(1, status="error")], 1, UNAVAILABLE),
    ("missing_audio", [V, audio(0, status="missing")], 0, UNAVAILABLE),
    ("unsupported_audio", [V, audio(0, status="unsupported")], 0, UNAVAILABLE),
    ("disabled_audio", [V, audio(0, status="disabled")], 0, UNAVAILABLE),
    ("stale_status", [V, audio(0, status="stale")], 0, STALE),
    ("speech_command", [V, A, speech(0, "go")], 0, NORMAL),
    ("confirm", [V, W, vision(1), vision(2), vision(3), audio(3, whimper=.3)], 3, REQUEST),
    ("interrupted", [V, W, vision(3), audio(3), vision(6), audio(6, whimper=1)], 6, CANDIDATE),
    ("skipped_window", [V, W, vision(6), audio(6, whimper=.5)], 6, CANDIDATE),
    ("sensor_loss", [V, W, vision(1, status="missing"), vision(3), audio(3, whimper=.3)], 3, CANDIDATE),
    ("late_confirmation", [V, W, audio(3, whimper=.9)], 3, STALE),
    ("recover", [MISSING, A, vision(1)], 1, NORMAL),
    ("silence_after_cry", [V, audio(0, cry=.8), vision(3), audio(3)], 3, NORMAL),
    ("pose_speech_only", [pose(0), speech(0)], 0, UNAVAILABLE)
]


class Decisions(unittest.TestCase):
    def test_scenarios(self):
        self.assertEqual(sorted(row[0] for row in SCENARIOS), """
            absent audio_expired audio_fresh below_cry below_sob below_whimper confirm
            cry_boundary cry_priority cry_without_vision disabled_audio expired_alert hidden_cry
            hidden_whimper interrupted late_confirmation missing_audio missing_vision normal
            only_audio only_pose only_vision pose_speech_only recover sensor_loss
            silence_after_cry skipped_window sob_boundary sob_missing_vision speech_command
            stale_status stale_vision_cry startup unsupported_audio visible_whimper
            vision_expired vision_fresh worker_failure""".split())
        for name, events, tick, expected in SCENARIOS:
            with self.subTest(scenario=name):
                engine = Engine(load())
                for event in events:
                    self.assertEqual(engine.ingest(event, START + event["sequence"]-1), "accepted")
                state = engine.snapshot(START+tick)
                self.assertEqual(state["state"], expected)
                self.assertEqual(state["physical"], "BLOCKED")
                validate_shape({k: state[k] for k in ("state", "reason", "is_mock")}, SCHEMAS["fusion"])

    def test_health(self):
        engine = Engine(load())
        for event in (V, A, pose(0), speech(0)):
            engine.ingest(event, START)
        self.assertFalse(engine.snapshot(START)["degraded"])
        for event in (vision(10), audio(10), pose(10)):
            engine.ingest(event, START+10)
        state = engine.snapshot(START+10)
        self.assertEqual(state["health"]["speech"], "stale")
        self.assertTrue(state["degraded"])
        self.assertEqual(state["state"], NORMAL)

    def test_order_and_duplicates(self):
        engine = Engine(load())
        engine.ingest(audio(2), START+2)
        self.assertEqual(engine.ingest(audio(2, cry=1), START+2), "duplicate")
        self.assertEqual(engine.ingest(audio(1), START+2), "out_of_order")
        self.assertEqual(engine.ingest({**audio(3), "event_id": "audio-2"}, START+3), "duplicate")
        self.assertEqual(engine.ingest(vision(0), START+3), "stale")
        self.assertEqual(engine.snapshot(START+3)["count"], 1)
        self.assertEqual(engine.snapshot(START+3)["audio"]["cry"], .01)
        with self.assertRaises(ValueError):
            engine.ingest(audio(4), START+3)
        with self.assertRaises(ValueError):
            engine.ingest({**audio(3), "session_id": "other"}, START+3)

    def test_heartbeat_does_not_refresh_data(self):
        engine = Engine(load())
        engine.ingest(A, START)
        self.assertEqual(engine.ingest(sample("audio", 9, {}, heartbeat=True), START+9), "heartbeat")
        self.assertEqual(engine.snapshot(START+10)["health"]["audio"], "stale")
