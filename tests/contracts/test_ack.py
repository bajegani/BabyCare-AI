"""Wire-level acknowledgements bind the entire immutable request."""
import json
import unittest

from babycare.core.events import encode
from babycare.simulation.generator import audio
from babycare.transport.wire import MAX_ACK, RESULTS, acknowledgement, verify


class AckContract(unittest.TestCase):
    frame = encode(audio(0))

    def test_round_trip(self):
        for result in RESULTS:
            reply = acknowledgement(self.frame, result)
            self.assertLessEqual(len(reply), MAX_ACK)
            self.assertEqual(reply.count(b"\n"), 1)
            self.assertTrue(reply.endswith(b"\n"))
            self.assertEqual(verify(reply, self.frame), result)

    def test_all_event_fields_bound(self):
        reply = acknowledgement(self.frame, "accepted")
        for changed in [dict(audio(0), **change) for change in (
                dict(event_id="different"), dict(session_id="other"), dict(sequence=2),
                dict(worker_generation=1), dict(confidence=.2))] + [audio(0, cry=.9)]:
            with self.assertRaises(ConnectionError):
                verify(reply, encode(changed))

    def test_strict_shape_and_types(self):
        reply = acknowledgement(self.frame, "accepted")
        fields = json.loads(reply)
        bad = [reply[:-1], reply + b"\n", reply.rjust(MAX_ACK + 1),
               b"accepted\n", b"[]\n", b"\xff\n", b'{"ack":1,' + reply[1:]]
        for change in (dict(ack=True), dict(ack=1.0), dict(ack=2), dict(result=[]),
                       dict(result="success"), dict(extra=None), dict(sha256=None)):
            bad.append(json.dumps(dict(fields, **change)).encode() + b"\n")
        for data in bad:
            with self.subTest(data=data), self.assertRaises(ConnectionError):
                verify(data, self.frame)
