"""Real, local-only TCP. Socket denial must be visible to the test runner."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import socket
from threading import Barrier, Event
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from babycare.cli import serving
from babycare.core.config import load
from babycare.core.events import MAX_FRAME, encode
from babycare.fusion.engine import Engine
from babycare.simulation.generator import START, audio, vision
from babycare.transport.client import Client, DeliveryUncertain
from babycare.transport.server import Loopback
from babycare.transport.wire import MAX_ACK, read_frame, verify
from tools.validation.transport_soak import resources


def wait_for(predicate):
    end = monotonic() + 2
    while not predicate():
        if monotonic() >= end:
            raise AssertionError("loopback condition timed out")
        sleep(.005)


class Reliability(unittest.TestCase):
    def setUp(self):
        self.engine = Engine(load())
        self.tcp = Loopback(lambda e: self.engine.ingest(e, START))
        self.enterContext(serving(self.tcp))
        self.client = self.enterContext(closing(Client(self.tcp.server_address[1], timeout=.3)))

    def peer(self):
        return self.enterContext(closing(socket.create_connection(self.tcp.server_address, timeout=1)))

    def test_partial_disconnect_before_accept(self):
        peer = self.peer()
        peer.sendall(encode(audio(0))[:-1])
        peer.shutdown(socket.SHUT_WR)
        self.assertEqual(peer.recv(1), b"")
        self.assertEqual(self.engine.count, 0)
        self.assertEqual(self.client.send(audio(0)), "accepted")

    def test_fragmented_max_and_oversize(self):
        frame = encode(audio(0)).rjust(MAX_FRAME)
        peer = self.peer()
        peer.sendall(frame[:200])
        peer.sendall(frame[200:])
        self.assertEqual(verify(read_frame(peer, MAX_ACK, 1), frame), "accepted")
        peer.sendall(b"x"*MAX_FRAME)
        self.assertEqual(peer.recv(1), b"")
        self.assertEqual(self.engine.count, 1)

    def test_invalid_messages_no_contact(self):
        peer = self.peer()
        missing = audio(0)
        del missing["is_mock"]
        frames = [b"\xff\n", b"[]\n", b"["*1200 + b"\n", b'{"a":1,"a":2}\n']
        for event in [missing] + [dict(audio(0), is_mock=v) for v in (1, "true", None, False)]:
            frames.append(json.dumps(event).encode() + b"\n")
        for frame in frames:
            peer.sendall(frame)
            self.assertEqual(verify(read_frame(peer, MAX_ACK, 1), frame), "invalid")
        self.assertIsNone(self.engine.sensors.workers["audio"].contact_ms)
        self.assertEqual(self.engine.count, 0)
        self.assertEqual(self.client.send(audio(0)), "accepted")

    def test_idle_deadline(self):
        self.tcp.timeout_s = .1
        peer = self.peer()
        peer.sendall(b"{")
        self.assertEqual(peer.recv(1), b"")
        self.assertEqual(self.tcp.stats["timeouts"], 1)
        self.assertFalse(self.engine.sensors.ids)

    def test_delayed_ack_can_never_satisfy_next_send(self):
        release = Event()
        reply = self.tcp.reply

        def delay(peer, data):
            if self.tcp.stats["duplicate"] == 0:
                release.wait(2)
            reply(peer, data)

        with patch.object(self.tcp, "reply", delay):
            try:
                with self.assertRaises(DeliveryUncertain):
                    self.client.send(audio(0))
            finally:
                release.set()
        self.assertEqual(self.client.stats["timeouts"], 1)
        self.assertEqual(self.client.stats["duplicate"], 1)
        self.assertEqual(self.client.send(vision(0)), "accepted")
        self.assertEqual(self.engine.count, 2)

    def test_unresponsive_peers(self):
        release = Event()
        with patch.object(self.tcp, "reply", lambda *_: release.wait(2)):
            try:
                with self.assertRaises(DeliveryUncertain):
                    self.client.send(audio(0))
            finally:
                release.set()
        self.assertEqual(self.client.stats["timeouts"], 2)
        self.assertEqual(self.client.stats["retries"], 1)
        self.assertEqual(self.engine.count, 1)

    def test_malformed_acks_exhaust_budget(self):
        with patch.object(self.tcp, "reply", lambda peer, _: peer.sendall(b"bad\n")):
            with self.assertRaises(DeliveryUncertain):
                self.client.send(audio(0))
        self.assertEqual(self.client.stats["attempts"], 2)
        self.assertEqual(self.tcp.stats["duplicate"], 1)
        self.assertEqual(self.engine.count, 1)

    def test_concurrent_same_event_and_idle_peer(self):
        self.peer().sendall(b"{")
        barrier = Barrier(4)

        def send(_):
            with closing(Client(self.tcp.server_address[1])) as client:
                barrier.wait(timeout=2)
                return client.send(audio(0))

        with ThreadPoolExecutor(4) as pool:
            self.assertCountEqual(pool.map(send, range(4)), ["accepted"] + ["duplicate"]*3)
        self.assertEqual(self.engine.count, 1)
        self.assertEqual(self.client.send(vision(0)), "accepted")

    def test_capacity_and_shutdown(self):
        for _ in range(self.tcp.capacity):
            self.peer().sendall(b"{")
        wait_for(lambda: self.tcp.high_water == self.tcp.capacity)
        self.assertEqual(self.peer().recv(1), b"")
        start = monotonic()
        self.tcp.shutdown()
        self.tcp.server_close()
        self.assertLess(monotonic() - start, 1)
        self.assertFalse(self.tcp.peers)
        self.assertEqual(self.tcp.high_water, self.tcp.capacity)

    def test_server_replacement_keeps_engine_history(self):
        self.assertEqual(self.client.send(audio(0)), "accepted")
        self.client.close()
        self.tcp.shutdown()
        with serving(Loopback(self.tcp.accept_event)) as other:
            with closing(Client(other.server_address[1])) as client:
                self.assertEqual(client.send(audio(0)), "duplicate")
        self.assertEqual(self.engine.count, 1)


class ReconnectCleanup(unittest.TestCase):
    def test_return_to_baseline_across_server_lifetimes(self):
        def counts():
            row = resources()
            return row["threads"], row["fds"], row["sockets"]

        baseline = counts()
        engine = Engine(load())
        for cycle in range(5):
            with serving(Loopback(lambda e: engine.ingest(e, START))) as tcp:
                for index in range(20):
                    with closing(Client(tcp.server_address[1])) as client:
                        result = client.send(audio(0))
                        self.assertEqual(result, "duplicate" if cycle or index else "accepted")
            # Allow for kernel thread accounting to settle after join.
            wait_for(lambda: counts() == baseline)
            self.assertFalse(tcp.peers)
        self.assertEqual(engine.count, 1)


class AdmissionBoundary(unittest.TestCase):
    def test_sink_error_and_retry(self):
        def fail(row):
            raise ValueError("synthetic")

        engine = Engine(load(), fail)
        with serving(Loopback(lambda e: engine.ingest(e, START))) as tcp, \
                closing(Client(tcp.server_address[1])) as client:
            event = audio(0, cry=1)
            self.assertEqual(client.send(event), "accepted")
            self.assertEqual(client.send(event), "duplicate")
            self.assertEqual(engine.count, 1)
            self.assertEqual(engine.log_failures, 1)
            self.assertEqual(engine.snapshot(START)["state"], "ATTENTION_REQUIRED")
            engine.log_failures = 2**31-1
            self.assertEqual(client.send(vision(0)), "accepted")
            self.assertEqual(engine.log_failures, 2**31-1)
        self.assertFalse(tcp.peers)

    def test_partial_transition_is_uncertain(self):
        for required in (False, True):
            def fail(*args):
                raise ValueError("synthetic")
            engine = Engine(load(), fail, required_log=required)
            if not required:
                engine._decide = fail
            with serving(Loopback(lambda e: engine.ingest(e, START))) as tcp, \
                    closing(Client(tcp.server_address[1])) as client:
                with self.assertRaises(DeliveryUncertain):
                    client.send(audio(0))
                self.assertEqual(tcp.stats, {"transition_errors": 1})
                self.assertEqual(client.stats["retries"], 1)
                self.assertEqual(engine.count, 1)
            self.assertFalse(tcp.peers)
