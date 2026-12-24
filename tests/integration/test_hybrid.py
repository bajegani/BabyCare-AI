"""Synthetic fixtures only, including when exercising the real-source profile."""
from contextlib import closing
from http.client import HTTPConnection
import json
from tempfile import TemporaryDirectory
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

from babycare.cli import LiveDriver, live, serving
from babycare.core.config import HOST, ROOT, load
from babycare.core.events import InvalidEvent, REAL, SYNTHETIC, decode, encode, utc
from babycare.dashboard.server import LocalHTTP, page
from babycare.dashboard.telemetry import Presentation
from babycare.fusion.engine import Engine
from babycare.simulation.generator import START, vision
from babycare.transport.client import Client
from babycare.transport.server import Loopback
from babycare.vision.replay import events, load_replay, observation
from babycare.vision.replay import MODELS, read_local
from babycare.vision.classes import NAMES, SCHEMA


def fixture(tick=0, confidence=.9):
    boxes = vision(tick, visible=confidence is not None)["payload"]["detections"]
    if boxes:
        boxes[0].update(confidence=confidence, polygon="PRIVATE_MARKER")
    return observation(dict(status="ok", model_id=MODELS["last"], provenance=REAL,
                            latency_ms=123.45, image_size=[640, 480], detections=boxes,
                            input="PRIVATE_MARKER"), tick, MODELS["last"])


class Hybrid(unittest.TestCase):
    def setUp(self):
        self.engine = Engine(load(), hybrid=True)

    def test_optional_dependencies_and_missing_files(self):
        with patch.dict(sys.modules, {"torch": None, "PIL": None}):
            with self.assertRaises(ValueError):
                read_local(ROOT / "runtime/cache/nonexistent-fixture", 128)
            self.assertEqual(Engine(load()).ingest(vision(0), START), "accepted")

    def test_local_file_constraints(self):
        with TemporaryDirectory() as temp:
            path = Path(temp).resolve() / "mock.json"
            path.write_text('{"a":1,"a":2}')
            with self.assertRaises(ValueError):
                read_local(path, 128)
            path.write_text('{"a":1}')
            link = path.with_suffix(".link")
            link.symlink_to(path)
            for target, limit in [(link, 128), (path, 3)]:
                with self.assertRaises(ValueError):
                    read_local(target, limit)

    def test_synthetic_report_binding(self):
        key, run, origin = "last", "c4-20000101T000000Z", "PRIVATE_MARKER"
        with TemporaryDirectory() as temp:
            folder = Path(temp).resolve() / "reports" / run
            folder.mkdir(parents=True)
            row = dict(status="ok", model_id=origin, provenance=REAL,
                       latency_ms=3, input=origin, **vision(0)["payload"])
            report = dict(sha256="a"*64, model_id=origin, class_schema=SCHEMA, names=NAMES, records=[row])
            cfg = dict(private=str(folder.parents[1]), model_ids={key: origin}, sha256={key: "a"*64})
            with patch("babycare.vision.replay.settings", return_value=cfg):
                for update in [{}, dict(names=[]), dict(sha256="b"*64), dict(model_id="wrong"),
                               dict(records=[]), dict(records=[row]*65), dict(records=[dict(row, model_id="other")])]:
                    (folder / "last.json").write_text(json.dumps(dict(report, **update)))
                    if update:
                        with self.assertRaises(ValueError):
                            load_replay(run, key)
                    else:
                        event, = load_replay(run, key)
                        self.assertEqual(event["source"]["model_id"], MODELS[key])
                        self.assertNotIn(origin, json.dumps(event))

    def test_invalid_predictions(self):
        for change in (dict(obb=[0, 0, 4, 3, 0]), dict(confidence=2), dict(class_id=8)):
            event = fixture()
            event["payload"]["detections"][0].update(change)
            with self.assertRaises(ValueError):
                encode(event, hybrid=True)

    def test_profile_separation(self):
        frame = encode(fixture(), hybrid=True)
        self.assertEqual(decode(frame, hybrid=True), fixture())
        with self.assertRaises(ValueError):
            decode(frame)
        with self.assertRaises(InvalidEvent):
            Engine(load()).ingest(fixture(), START)
        with self.assertRaises(InvalidEvent):
            self.engine.ingest(vision(0), START)
        for event in events(0, load(), fixture()):
            event["is_mock"] = not event["is_mock"]
            with self.assertRaises(ValueError):
                encode(event, hybrid=True)
        for change in (dict(provenance=SYNTHETIC), dict(provenance="AUGMENTED_IMAGE"),
                       dict(latency_ms=-1), dict(latency_ms=float("nan")), dict(model_id="unknown")):
            event = fixture()
            event["source"].update(change)
            with self.assertRaises(ValueError):
                encode(event, hybrid=True)

    def test_replay_time_and_staleness(self):
        event = fixture()
        self.assertEqual(event["capture_time_utc"], utc(START))
        with self.assertRaises(InvalidEvent):
            self.engine.ingest(event, START-1)
        self.assertEqual(self.engine.ingest(event, START+2), "stale")
        self.assertEqual(self.engine.ingest(fixture(3), START+3), "accepted")
        self.assertEqual(self.engine.snapshot(START+5)["evidence"]["vision"], "stale")
        self.assertEqual(self.engine.snapshot(START+13)["workers"]["vision"]["state"], "timed_out")
        self.engine.ingest(fixture(14), START+14)
        self.assertEqual(self.engine.snapshot(START+14)["workers"]["vision"]["state"], "running")

    def test_synthetic_missing_empty_low_and_delayed(self):
        engine = Engine(load())
        for tick, (event, expected) in enumerate([(vision(0, status="missing"), "unavailable"),
                                                   (vision(1, False), "no_detection"),
                                                   (vision(2), "uncertain")]):
            if tick == 2:
                event["payload"]["detections"][0]["confidence"] = .1
            engine.ingest(event, START+tick)
            self.assertEqual(engine.snapshot(START+tick)["evidence"]["vision"], expected)
        self.assertEqual(engine.ingest(vision(3), START+5), "stale")

    def test_bounded_and_no_private_export(self):
        with self.assertRaises(ValueError):
            live(self.engine, 2, [fixture()])
        with self.assertRaises(ValueError):
            Engine(load(), Mock(), hybrid=True)
        with self.assertRaises(ValueError):
            load_replay("../images", "last")
        self.assertNotIn(b"PRIVATE_MARKER", encode(fixture(), hybrid=True))

    def test_hybrid_transport_and_dashboard(self):
        driver = LiveDriver(self.engine, [fixture()])
        with serving(Loopback(driver.accept, hybrid=True)) as tcp, \
                closing(Client(tcp.server_address[1], hybrid=True)) as client:
            state = driver.step(tcp, client, 0)
            frame = Presentation().live(driver, state, tcp, client)
        self.assertEqual(frame["inference"]["latency_ms"], 123.45)
        self.assertEqual(frame["provenance"], dict(vision=REAL, audio=SYNTHETIC,
                                                   pose=SYNTHETIC, speech=SYNTHETIC))
        self.assertEqual(frame["mode"], "HYBRID DEMO")
        self.assertEqual(frame["points"], [])
        self.assertEqual(frame["transport"]["accepted"], 4)
        self.assertIn("Synthetic audio, pose, and speech", page())
        with serving(LocalHTTP(0, frame)) as web:
            for path, code in [("/state", 200), ("/images/fixture.jpg", 404), ("/predictions/", 404)]:
                with closing(HTTPConnection(HOST, web.server_port, timeout=3)) as http:
                    http.request("GET", path)
                    response = http.getresponse()
                    self.assertEqual(response.status, code)
                    body = response.read()
                    self.assertNotIn(b"PRIVATE_MARKER", body)
                    if code == 200:
                        self.assertEqual(json.loads(body), frame)

    def test_no_actuation_even_with_supported_windows(self):
        with patch.object(self.engine.robot, "request") as request:
            for tick in range(16):
                for event in events(tick, self.engine.config, fixture(tick)):
                    self.engine.ingest(event, START+tick)
                state = self.engine.snapshot(START+tick)
                if tick in (0, 3):
                    self.assertIn("synthetic audio", state["reason"])
                    self.assertEqual(state["state"], "ATTENTION_REQUIRED")
                if tick in (6, 9):
                    self.assertEqual(state["state"], "WHIMPER_CANDIDATE")
                self.assertEqual((state["physical"], state["robot"]), ("BLOCKED", "IDLE"))
                self.assertTrue(state["is_mock"])
            request.assert_not_called()
        for key in ("physical_enabled", "real_playback", "autonomous_motion", "external_connections"):
            with self.assertRaises(ValueError):
                Engine(dict(load(), **{key: True}), hybrid=True)
