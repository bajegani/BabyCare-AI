from contextlib import closing
import unittest
from unittest.mock import Mock, patch

from babycare.core.events import encode
from babycare.simulation.generator import audio
from babycare.transport.client import Client, DeliveryUncertain
from babycare.transport.wire import MAX_ACK, acknowledgement, read_frame


class Deadlines(unittest.TestCase):
    def test_timeout_limits(self):
        for value in (0, -1, True, float("nan"), 4, "1"):
            with self.assertRaises(ValueError):
                Client(40000, timeout=value)

    @patch("babycare.transport.wire.monotonic", side_effect=[0, 0, .6, .6, 1.1])
    def test_slow_trickle_has_one_budget(self, clock):
        sock = Mock()
        sock.recv.side_effect = [b"a", b"b\n"]
        with self.assertRaises(TimeoutError):
            read_frame(sock, 3, 1)
        sock.settimeout.assert_called_with(.4)
        sock.recv.assert_called_with(2)

    def test_boundary_and_trailing_bytes(self):
        sock = Mock()
        sock.recv.side_effect = [b"a", b"b\n", b"\nx"]
        self.assertEqual(read_frame(sock, 3, 1), b"ab\n")
        with self.assertRaises(ConnectionError):
            read_frame(sock, 3, 1)


@patch("babycare.transport.client.socket.create_connection")
class Retry(unittest.TestCase):
    event = audio(0)
    frame = encode(event)

    def test_connect_failures_are_definite(self, connect):
        connect.side_effect = TimeoutError()
        client = Client(40000, timeout=.25)
        with self.assertRaises(TimeoutError):
            client.send(self.event)
        self.assertEqual(connect.call_count, 2)
        self.assertEqual(client.stats["timeouts"], 2)
        self.assertEqual(client.stats["uncertain"], 0)

    def test_partial_write_then_refusal(self, connect):
        first = Mock()
        first.sendall.side_effect = TimeoutError()
        connect.side_effect = [first, ConnectionRefusedError()]
        with self.assertRaises(DeliveryUncertain):
            Client(40000).send(self.event)
        first.close.assert_called_once()

    def test_bad_ack_reconnects_with_identical_bytes(self, connect):
        for bad in ([b"accepted\n"], [b"{", b""], [b"x"*MAX_ACK],
                    [acknowledgement(encode(audio(1)), "accepted")], [TimeoutError()]):
            first, second = Mock(), Mock()
            first.recv.side_effect = bad
            second.recv.return_value = acknowledgement(self.frame, "accepted")
            connect.side_effect = [first, second]
            with closing(Client(40000)) as client:
                self.assertEqual(client.send(self.event), "accepted")
                self.assertEqual(client.stats["retries"], 1)
                for sock in (first, second):
                    sock.sendall.assert_called_once_with(self.frame)
                first.close.assert_called_once()

    def test_rejection_after_unknown_write_is_uncertain(self, connect):
        for result in ("duplicate", "retired", "stale", "invalid"):
            first, second = Mock(), Mock()
            first.recv.return_value = b""
            second.recv.return_value = acknowledgement(self.frame, result)
            connect.side_effect = [first, second]
            with closing(Client(40000)) as client, self.assertRaises(DeliveryUncertain):
                client.send(self.event)

    def test_impossible_heartbeat_ack(self, connect):
        connect.return_value.recv.return_value = acknowledgement(self.frame, "heartbeat")
        with self.assertRaises(DeliveryUncertain):
            Client(40000).send(self.event)
        self.assertEqual(connect.call_count, 2)

    def test_definitive_rejection_stops(self, connect):
        connect.return_value.recv.return_value = acknowledgement(self.frame, "retired")
        with closing(Client(40000)) as client:
            self.assertEqual(client.send(self.event), "retired")
            self.assertEqual(client.stats["retries"], 0)
