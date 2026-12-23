"""Loopback-only tests of bounded readers and explicit simulation teardown."""
from contextlib import closing
from http.client import HTTPConnection
import json
import socket
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from babycare import cli
from babycare.core.config import load
from babycare.dashboard.server import LocalHTTP
from babycare.dashboard.telemetry import resources
from babycare.fusion.engine import Engine
from babycare.simulation.generator import START


def fetch(web):
    with closing(HTTPConnection(*web.server_address, timeout=1)) as http:
        http.request("GET", "/state?command=move")
        res = http.getresponse()
        return res.status, json.loads(res.read())


class Isolation(unittest.TestCase):
    def setUp(self):
        self.frame = {"is_mock": True, "physical": "BLOCKED", "tick": [1]}
        self.web = self.enterContext(cli.serving(LocalHTTP(0, self.frame)))

    def partial(self):
        peer = self.enterContext(socket.create_connection(self.web.server_address, timeout=1))
        peer.sendall(b"GET /state HTTP/1.0\r\n")
        return peer

    def wait_count(self, count):
        until = monotonic()+1
        while monotonic() < until:
            with self.web.guard:
                if len(self.web.peers) == count:
                    return
            sleep(.005)
        self.fail("HTTP peer count")

    def test_isolation_and_detached_publication(self):
        self.partial()
        self.wait_count(1)
        self.frame["tick"][0] = 2
        self.web.snapshot["tick"].clear()
        self.assertEqual(fetch(self.web), (200, dict(self.frame, tick=[1])))
        self.web.snapshot = self.frame
        self.assertEqual(fetch(self.web), (200, self.frame))

    def test_capacity_overload_and_reuse(self):
        peers = [self.partial() for _ in range(self.web.capacity)]
        self.wait_count(self.web.capacity)
        with socket.create_connection(self.web.server_address, timeout=1) as extra:
            try:
                self.assertEqual(extra.recv(1), b"")
            except ConnectionResetError:
                pass  # Both close outcomes refuse the fifth request.
        self.assertEqual(self.web.overloads, 1)
        self.assertEqual(self.web.high_water, self.web.capacity)
        for peer in peers:
            peer.close()
        self.wait_count(0)
        self.assertEqual(fetch(self.web), (200, self.frame))

    def test_header_budget(self):
        peer = self.partial()
        peer.sendall(b"X: " + b"a"*self.web.header_limit)
        try:
            self.assertEqual(peer.recv(1), b"")
        except ConnectionResetError:
            pass
        self.wait_count(0)
        self.assertEqual(fetch(self.web), (200, self.frame))

    def test_absolute_header_deadline(self):
        self.web.request_seconds = .25
        peer = self.partial()
        self.wait_count(1)
        for _ in range(10):
            sleep(.05)
            try:
                peer.sendall(b"x")
            except ConnectionError:
                break
        with self.web.guard:
            self.assertFalse(self.web.peers)
        self.assertEqual(fetch(self.web), (200, self.frame))

    def test_shutdown_interrupts_stalled_read(self):
        self.web.request_seconds = 10
        with socket.create_connection(self.web.server_address, timeout=1) as peer:
            peer.sendall(b"GET /sta")
            self.wait_count(1)
            before = monotonic()
            self.assertTrue(self.doCleanups())
            self.assertLess(monotonic()-before, 2)
        self.assertEqual(self.web.fileno(), -1)
        self.assertFalse(self.web.peers)


class ActiveShutdown(unittest.TestCase):
    def test_interrupt_live_during_mock_timer(self):
        engine = Engine(load())
        initial = resources()
        calls = []

        def interrupt(_):
            if engine.robot.state(START+9) == "SIMULATED_LULLABY":
                self.assertEqual(engine.snapshot(START+9)["physical"], "BLOCKED")
                calls.append("active")
                raise KeyboardInterrupt

        with patch("babycare.cli.sleep", interrupt), patch("builtins.print"), \
                patch("babycare.cli.LocalHTTP", side_effect=lambda _, s: LocalHTTP(0, s)), \
                patch.object(engine.robot, "request", wraps=engine.robot.request) as request:
            with self.assertRaises(KeyboardInterrupt):
                cli.live(engine, 12)
            request.assert_called_once_with(START+9, "simulate_lullaby", True)
        self.assertEqual(calls, ["active"])
        self.assertEqual(engine.robot.state(START+9), "IDLE")
        self.assertEqual(engine.robot.request(START+10, "simulate_lullaby", True), "BLOCKED")
        self.assertTrue(engine.robot.closed)
        for key in ("threads", "fds", "sockets"):
            until = monotonic()+1
            while resources()[key] != initial[key] and monotonic() < until:
                sleep(.005)
            self.assertEqual(resources()[key], initial[key])
