"""Synthetic confidence and uncertainty cases on the C3-A processing clock."""
from itertools import permutations
import json
from math import inf, nan, nextafter
import unittest
from unittest.mock import patch

from babycare.core.config import load
from babycare.core.events import SCHEMAS, decode, utc, validate_shape
from babycare.fusion.engine import Engine
from babycare.simulation.generator import START, audio, pose, sample, speech, vision


def frame(tick, detection=.96, confidence=.95):
    event = vision(tick)
    event["confidence"] = confidence
    event["payload"]["detections"][0]["confidence"] = detection
    return event


def sound(tick, confidence=.95, **scores):
    return dict(audio(tick, **scores), confidence=confidence)


def send(engine, tick, *events):
    for event in events:
        result = engine.ingest(event, START + tick)
        if result != "accepted":
            raise AssertionError(result)


def observe(*events, config=None):
    engine = Engine(load(config))
    send(engine, 0, *events)
    return engine.snapshot(START)


class ConfidenceReview(unittest.TestCase):
    def test_f02_zero_or_weak_box_cannot_confirm_visibility(self):
        for score in (0, .001):
            with self.subTest(score=score):
                state = observe(frame(0, detection=score), audio(0, whimper=1))
                self.assertFalse(state["visible"])
                self.assertEqual(state["state"], "EVIDENCE_UNCERTAIN")

    def test_f02_zero_vision_event_cannot_confirm_strong_box(self):
        state = observe(frame(0, detection=1, confidence=0), audio(0))
        self.assertFalse(state["visible"])
        self.assertEqual(state["state"], "EVIDENCE_UNCERTAIN")

    def test_f02_weak_audio_cannot_confirm_attention(self):
        for label in ("cry", "sobbing"):
            with self.subTest(label=label):
                state = observe(vision(0), sound(0, confidence=.001, **{label: 1}))
                self.assertEqual(state["state"], "EVIDENCE_UNCERTAIN")
                self.assertIn("cry or sobbing", state["reason"].lower())

    def test_f02_zero_confidence_whimper_cannot_complete_pair(self):
        engine = Engine(load())
        send(engine, 0, vision(0), audio(0, whimper=1))
        send(engine, 1, vision(1))
        send(engine, 2, vision(2))
        send(engine, 3, vision(3), sound(3, confidence=0, whimper=1))
        state = engine.snapshot(START + 3)
        self.assertEqual(state["robot"], "IDLE")
        self.assertEqual(state["state"], "EVIDENCE_UNCERTAIN")

    def test_f02_weak_intermediate_vision_breaks_continuity(self):
        engine = Engine(load())
        send(engine, 0, vision(0), audio(0, whimper=1))
        send(engine, 1, frame(1, detection=.001))
        send(engine, 2, vision(2))
        send(engine, 3, vision(3), audio(3, whimper=1))
        state = engine.snapshot(START + 3)
        self.assertEqual(state["state"], "WHIMPER_CANDIDATE")
        self.assertEqual(state["robot"], "IDLE")


INVALID = (None, True, False, "0.5", -.001, 1.001, nan, inf, -inf)
LOW = nextafter(.5, 0)


class ScoreValidation(unittest.TestCase):
    def test_invalid_values_rejected_before_clock_or_state_change(self):
        engine = Engine(load())
        send(engine, 0, audio(0, cry=1))
        before = engine.snapshot(START)
        for value in INVALID:
            bad_pose = pose(1)
            bad_pose["payload"]["keypoints"][0]["quality"] = value
            events = [frame(1, detection=value), frame(1, confidence=value),
                      sound(1, confidence=value), bad_pose, dict(speech(1), confidence=value)]
            events.extend(audio(1, **{name: value}) for name in ("cry", "sobbing", "whimper"))
            for i, event in enumerate(events):
                with self.subTest(value=value, field=i):
                    with self.assertRaises(ValueError):
                        engine.ingest(event, START + 1)
                    with self.assertRaises(ValueError):
                        decode((json.dumps(event) + "\n").encode())
        self.assertEqual(engine.snapshot(START), before)

    def test_thresholds_are_strictly_positive_finite_and_at_most_one(self):
        for key in ("min_baby_confidence", "min_audio_confidence", "min_vision_confidence", "threshold"):
            for value in (*INVALID, 0):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    load({key: value})
            self.assertEqual(load({key: 1})[key], 1)
            self.assertEqual(load({key: .001})[key], .001)
        with self.assertRaises(ValueError):
            load({"calibration": "verified"})

    def test_engine_thresholds_are_stable_across_inputs_and_snapshots(self):
        config = load()
        engine = Engine(config)
        config["min_baby_confidence"] = 0
        with self.assertRaises(ValueError):
            Engine(config)
        with self.assertRaises(TypeError):
            engine.config["min_baby_confidence"] = 0
        send(engine, 0, frame(0, detection=0), audio(0))
        state = engine.snapshot(START)
        state["confidence_thresholds"].clear()
        state["evidence"].clear()
        again = engine.snapshot(START)
        self.assertEqual(again["confidence_thresholds"]["min_baby_confidence"], .5)
        self.assertEqual(again["evidence"]["vision"], "uncertain")
        self.assertEqual(again["calibration"], "experimental")
        self.assertFalse(again["calibrated"])


class ConfidenceDecisions(unittest.TestCase):
    def test_each_gate_includes_equality_independently(self):
        for score in (0, .01, LOW, .5, nextafter(.5, 1), 1):
            for source, camera, microphone in (
                    ("vision", frame(0, detection=score), audio(0, whimper=.15)),
                    ("vision", frame(0, confidence=score), audio(0, whimper=.15)),
                    ("audio", vision(0), sound(0, confidence=score, whimper=.15))):
                with self.subTest(source=source, score=score):
                    s = observe(camera, microphone, pose(0), speech(0))
                    self.assertFalse(s["degraded"])
                    self.assertEqual(s["health"][source], "ok")
                    self.assertEqual(s["evidence"][source], "supported" if score >= .5 else "uncertain")
                    self.assertEqual(s["state"], "WHIMPER_CANDIDATE" if score >= .5 else "EVIDENCE_UNCERTAIN")
                    validate_shape({k: s[k] for k in ("state", "reason", "is_mock")}, SCHEMAS["fusion"])

    def test_custom_gates_do_not_rescale_class_scores(self):
        cfg = dict(min_baby_confidence=.7, min_vision_confidence=.3,
                   min_audio_confidence=.8, threshold=.4)
        camera = frame(0, detection=.7, confidence=.3)
        microphone = sound(0, confidence=.8, cry=.4)
        self.assertEqual(observe(camera, microphone, config=cfg)["state"], "ATTENTION_REQUIRED")
        self.assertEqual(observe(camera, sound(0, .8, cry=.399, whimper=.4),
                                 config=cfg)["state"], "WHIMPER_CANDIDATE")
        self.assertEqual(observe(camera, sound(0, .799, cry=1), config=cfg)["state"],
                         "EVIDENCE_UNCERTAIN")
        for weak in (frame(0, .699, 1), frame(0, 1, .299)):
            self.assertFalse(observe(weak, microphone, config=cfg)["visible"])

    def test_no_detection_is_distinct_from_weak_or_unavailable(self):
        for camera, expected in ((vision(0, False), "no_detection"),
                                 (dict(vision(0, False), confidence=0), "uncertain"),
                                 (frame(0, detection=0), "uncertain"),
                                 (vision(0, status="error"), "unavailable")):
            with self.subTest(expected=expected):
                s = observe(camera, audio(0, whimper=1))
                self.assertEqual(s["evidence"]["vision"], expected)
                self.assertFalse(s["visible"])
                self.assertEqual(s["robot"], "IDLE")
                self.assertNotIn("absent", s["reason"].lower())

    def test_non_baby_and_multiple_boxes_never_average(self):
        weak = frame(0, detection=0)["payload"]["detections"][0]
        head = dict(weak, class_id=1, class_name="Head", confidence=1)
        strong = dict(weak, confidence=.5, obb=[310, 240, 218, 112, 0])
        for boxes, expected in (([head], "no_detection"), ([weak, head], "uncertain"),
                                ([strong, weak], "supported"), ([weak, strong], "supported")):
            with self.subTest(expected=expected):
                camera = vision(0)
                camera["payload"]["detections"] = boxes
                s = observe(camera, audio(0))
                self.assertEqual(s["evidence"]["vision"], expected)

    def test_supported_cry_or_sobbing_overrides_conflicting_evidence(self):
        for camera in (None, vision(0, False), frame(0, detection=0),
                       frame(0, confidence=.1), vision(0, status="missing"), vision(0)):
            for label in ("cry", "sobbing"):
                with self.subTest(label=label, camera=camera):
                    signal = sound(0, .5, whimper=1, **{label: .15})
                    s = observe(signal, *(() if camera is None else (camera,)))
                    self.assertEqual(s["state"], "ATTENTION_REQUIRED")
                    self.assertEqual(s["robot"], "IDLE")
                    self.assertFalse(s["timeline"][-1]["request_emitted"])

    def test_stale_and_unavailable_take_precedence_over_scores(self):
        engine = Engine(load())
        self.assertEqual(engine.snapshot(START)["evidence"],
                         {"vision": "unavailable", "audio": "unavailable"})
        send(engine, 0, frame(0, detection=0), sound(0, .1, cry=1))
        self.assertEqual(engine.snapshot(START + 2)["evidence"],
                         {"vision": "stale", "audio": "uncertain"})
        stale = engine.snapshot(START + 10)
        self.assertEqual(stale["evidence"], {"vision": "stale", "audio": "stale"})
        self.assertEqual(stale["state"], "DATA_STALE")
        self.assertEqual(stale["audio"], {})
        send(engine, 10, audio(10, status="missing"), vision(10))
        self.assertEqual(engine.snapshot(START + 10)["state"], "AUDIO_UNAVAILABLE")
        send(engine, 11, audio(11, sobbing=.15))
        self.assertEqual(engine.snapshot(START + 12)["state"], "ATTENTION_REQUIRED")

    def test_low_confidence_quiet_audio_does_not_assert_normality(self):
        state = observe(vision(0), sound(0, .1, cry=0, whimper=0, sobbing=0))
        self.assertEqual(state["state"], "EVIDENCE_UNCERTAIN")
        self.assertNotIn("cry", state["reason"])
        self.assertEqual(state["timeline"][-1]["audio_evidence"], "uncertain")

    def test_informational_inputs_cannot_resolve_uncertainty(self):
        s = observe(frame(0, detection=.01), audio(0, whimper=1),
                    dict(pose(0), confidence=1), dict(speech(0, "SYNTHETIC_MOVE"), confidence=1))
        self.assertEqual(s["state"], "EVIDENCE_UNCERTAIN")
        self.assertNotIn("SYNTHETIC_MOVE", str(s))
        self.assertEqual(s["timeline"][-1]["vision_evidence"], "uncertain")
        self.assertEqual(s["robot"], "IDLE")


class ConfidenceContinuity(unittest.TestCase):
    def test_intervening_uncertain_audio_breaks_pair_until_two_new_windows(self):
        engine = Engine(load())
        send(engine, 0, vision(0), audio(0, whimper=1))
        send(engine, 1, vision(1), sound(1, .1, whimper=1))
        send(engine, 2, vision(2))
        send(engine, 3, audio(3, whimper=1), vision(3))
        self.assertEqual(engine.snapshot(START + 3)["state"], "WHIMPER_CANDIDATE")
        send(engine, 4, vision(4))
        send(engine, 5, vision(5))
        send(engine, 6, audio(6, whimper=.15), vision(6))
        self.assertEqual(engine.snapshot(START + 6)["state"], "SIMULATED_LULLABY_REQUEST")

    def test_weak_frame_blocks_delayed_audio_from_borrowing_later_support(self):
        engine = Engine(load())
        send(engine, 0, vision(0))
        send(engine, 1, frame(1, confidence=0))
        send(engine, 2, vision(2))
        send(engine, 3, vision(3), audio(0, whimper=1), audio(3, whimper=1))
        self.assertEqual(engine.snapshot(START + 3)["state"], "WHIMPER_CANDIDATE")
        self.assertEqual(engine.snapshot(START + 3)["robot"], "IDLE")

    def test_rejected_updates_and_contact_cannot_change_support(self):
        engine = Engine(load())
        send(engine, 2, sound(2, 0, cry=1), frame(2, detection=.1))
        for event, expected in ((audio(2, cry=1), "duplicate"), (vision(2), "duplicate"),
                                (audio(1), "out_of_order"), (vision(1), "out_of_order"),
                                (sample("audio", 3, {}, heartbeat=True), "heartbeat")):
            self.assertEqual(engine.ingest(event, START + 3), expected)
        s = engine.snapshot(START + 3)
        self.assertEqual(s["evidence"], {"audio": "uncertain", "vision": "uncertain"})
        self.assertEqual(s["count"], 2)

    @patch("socket.socket", side_effect=AssertionError("unexpected socket"))
    @patch("subprocess.Popen", side_effect=AssertionError("unexpected process"))
    def test_confirmation_orders_at_and_below_threshold(self, process, sock):
        for level in (LOW, .5):
            events = (frame(3, detection=level), sound(3, .5, whimper=.15),
                      pose(3), speech(3, "move"))
            for group in permutations(events):
                engine = Engine(load())
                send(engine, 0, vision(0), audio(0, whimper=1))
                send(engine, 1, vision(1))
                send(engine, 2, vision(2))
                with patch.object(engine.robot, "request", wraps=engine.robot.request) as request:
                    send(engine, 3, *group)
                    state = engine.snapshot(START + 3)
                    self.assertEqual(engine.ingest(group[0], START + 3), "duplicate")
                    self.assertEqual(engine.snapshot(START + 3), state)
                    self.assertTrue(state["is_mock"])
                    self.assertEqual(state["physical"], "BLOCKED")
                    self.assertEqual(sum(r["request_emitted"] for r in state["timeline"]), int(level == .5))
                    if level == .5:
                        request.assert_called_once_with(START + 3, "simulate_lullaby", True)
                    else:
                        self.assertEqual(state["state"], "EVIDENCE_UNCERTAIN")
                        request.assert_not_called()
        process.assert_not_called()
        sock.assert_not_called()

    def test_uncertain_audio_supersedes_provisional_request_in_same_group(self):
        engine = Engine(load())
        send(engine, 0, vision(0), audio(0, whimper=1))
        send(engine, 1, vision(1))
        send(engine, 2, vision(2))
        send(engine, 3.5, vision(3), audio(3, whimper=1))
        self.assertIsNotNone(engine.pending)
        weak = sound(4, .1, cry=1)
        weak["timestamp_utc"] = weak["capture_time_utc"] = utc(START + 3.5)
        send(engine, 3.5, weak)
        s = engine.snapshot(START + 3.5)
        self.assertEqual(s["state"], "EVIDENCE_UNCERTAIN")
        self.assertFalse(any(row["request_emitted"] for row in s["timeline"]))
        self.assertEqual(s["robot"], "IDLE")

    def test_mixed_confidence_replay_is_repeatable_and_bounded(self):
        def replay():
            engine = Engine(load())
            for tick in range(600):
                send(engine, tick, frame(tick, detection=(0, .5, 1)[tick % 3]),
                     sound(tick, (1, .1, .5, 0)[tick % 4], cry=.15 if tick % 5 == 0 else 0))
                yield engine.snapshot(START + tick)
            self.assertEqual(len(engine.sensors.ids), 1024)
            self.assertEqual(len(engine.sensors.data), 2)
            self.assertEqual(len(engine.timeline), 12)
            self.assertLessEqual(len(engine.whimpers), 2)

        states = set()
        for first, second in zip(replay(), replay(), strict=True):
            self.assertEqual(first, second)
            states.add(first["state"])
        self.assertEqual(states, {"EVIDENCE_UNCERTAIN", "ATTENTION_REQUIRED", "MONITORING"})
