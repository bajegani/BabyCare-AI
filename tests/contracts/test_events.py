import unittest
from babycare.core.config import load
from babycare.core.events import decode, encode, validate, MAX_FRAME
from babycare.simulation.generator import audio, generate, vision


class Protocol(unittest.TestCase):
    def test_roundtrip(self):
        for event in generate(0, load()):
            self.assertEqual(decode(encode(event)), event)
        for status in ("missing", "stale", "error", "unsupported", "disabled"):
            event = audio(0, status=status)
            self.assertEqual(decode(encode(event)), event)

    def test_required(self):
        for key in audio(0):
            event = audio(0)
            del event[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(event)

    def test_invalid(self):
        for key, value in [("is_mock", False), ("is_mock", 1), ("schema_version", "2.0.0"),
                           ("source", {}), ("event_type", "vision.detection"), ("status", "error"),
                           ("missing_fields", ["cry"]), ("sequence", True), ("confidence", None),
                           ("event_id", ""), ("timestamp_utc", "wrong"), ("payload", None),
                           ("extra", True)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate({**audio(0), key: value})
        for val in (None, float("nan"), -1, 1.01, True, "0.5"):
            with self.assertRaises(ValueError):
                validate(audio(0, cry=val))

    def test_vision(self):
        for change in ({"class_id": 8}, {"class_name": "Foot"}, {"obb": [1, 1, 100, 50, 0]},
                       {"obb": [320, 240, 40, 50, 0]}):
            event = vision(0)
            event["payload"]["detections"][0].update(change)
            with self.assertRaises(ValueError):
                validate(event)
        event = vision(0)
        event["payload"]["detections"] *= 2
        with self.assertRaises(ValueError):
            validate(event)

    def test_framing(self):
        frame = encode(audio(0))
        for bad in [frame[:-1], frame+frame, b"\xff\n", b" "*MAX_FRAME+b"\n",
                    b'{"is_mock":false,'+frame[1:], b'[]\n', b'{\n']:
            with self.assertRaises(ValueError):
                decode(bad)

    def test_clock_round_trip(self):
        from babycare.core.events import seconds, utc
        for t in (0, .001, 1790000000.001, 2**34+.999, 2**37+.123, 253402300799.999):
            self.assertEqual(seconds(utc(t)), t)
        self.assertEqual(utc(253402300799.999), "9999-12-31T23:59:59.999Z")
