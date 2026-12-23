"""Loopback-only C3-G routing, transport faults and shutdown contracts."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
import json
import socket
from threading import Barrier
from time import monotonic, sleep
import unittest

from babycare.cli import LiveDriver, serving
from babycare.core.config import HOST, load
from babycare.dashboard.server import LocalHTTP
from babycare.dashboard.telemetry import Presentation, resources
from babycare.fusion.engine import Engine
from babycare.simulation.generator import START, audio, vision
from babycare.transport.client import Client, DeliveryUncertain
from babycare.transport.wire import MAX_ACK, read_frame, verify
from tools.validation.integrated import Tap, consistent
from tools.validation.http_probe import probe


def request(web, path, method="GET"):
    with closing(HTTPConnection(*web.server_address, timeout=4)) as http:
        http.request(method, path)
        reply = http.getresponse()
        return reply.status, reply.read()


class Routing(unittest.TestCase):
    def setUp(self):
        self.state = {"is_mock": True, "physical": "BLOCKED"}
        self.web = self.enterContext(serving(LocalHTTP(0, self.state)))

    def test_root_and_query(self):
        self.assertEqual(self.web.server_address[0], HOST)
        root = request(self.web, "/")
        self.assertEqual(root[0], 200)
        self.assertIn(b"SIMULATION ONLY", root[1])
        self.assertEqual(request(self.web, "/?utm_source=chatgpt.com"), root)

    def test_read_only_api(self):
        for path in ("/state", "/state?command=move&file=../", "/state?next=/unknown"):
            status, body = request(self.web, path)
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body), self.state)
        self.assertEqual(request(self.web, "/?command=move", "POST")[0], 501)
        self.assertEqual(self.state, dict(is_mock=True, physical="BLOCKED"))

    def test_no_arbitrary_path(self):
        for path in ("//state", "///state", "/state#alias", "/%73tate", "/unknown?", "/command?state", "/../README.md", "/%2e%2e/README.md",
                     "/state/../", "/state%3f", "/state/extra", "http://localhost/state"):
            self.assertEqual(request(self.web, path)[0], 404)

    def test_slow_interrupted_then_concurrent(self):
        gate = Barrier(3)

        def read():
            gate.wait(timeout=2)
            return request(self.web, "/state")

        with ThreadPoolExecutor(2) as pool:
            with socket.create_connection(self.web.server_address, timeout=1) as stalled:
                stalled.sendall(b"GET /sta")
                tasks = [pool.submit(read) for _ in range(2)]
                gate.wait(timeout=2)
                sleep(.05)
                stalled.shutdown(socket.SHUT_WR)
                while stalled.recv(1024):
                    pass
            for task in tasks:
                status, body = task.result(timeout=3)
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body), self.state)


class Faults(unittest.TestCase):
    def setUp(self):
        self.engine = Engine(load())
        self.now = START
        self.tcp = self.enterContext(serving(Tap(lambda e: self.engine.ingest(e, self.now))))
        self.client = self.enterContext(closing(Client(self.tcp.server_address[1])))

    def test_delayed_stale_and_reordered(self):
        self.now += 3
        self.assertEqual(self.client.send(vision(2)), "accepted")
        self.assertEqual(self.client.send(vision(2)), "duplicate")
        self.assertEqual(self.client.send(vision(1)), "out_of_order")
        self.now += 2
        self.assertEqual(self.client.send(vision(3)), "stale")
        self.assertEqual(self.engine.count, 1)
        self.assertEqual(self.engine.snapshot(self.now)["evidence"]["vision"], "stale")

    def test_invalid_framed_content_and_confidence(self):
        with socket.create_connection(self.tcp.server_address, timeout=1) as peer:
            for frame in (b"{\n", json.dumps(dict(audio(0), confidence=1.1)).encode()+b"\n"):
                peer.sendall(frame)
                self.assertEqual(verify(read_frame(peer, MAX_ACK, 1), frame), "invalid")
        self.assertEqual(self.engine.count, 0)
        self.assertEqual(self.tcp.stats["invalid"], 2)

    def test_restart_and_exhaustion(self):
        event = dict(audio(0, cry=.8), worker_generation=1)
        self.assertEqual(self.client.send(event), "unauthorized")
        self.assertEqual(self.engine.restart_worker("audio", START), 1)
        self.assertEqual(self.client.send(audio(0)), "retired")
        self.tcp.drop = 2
        with self.assertRaises(DeliveryUncertain):
            self.client.send(event)
        self.assertEqual(self.client.stats["retries"], 1)
        self.assertEqual(self.tcp.stats["duplicate"], 1)
        state = self.engine.snapshot(START)
        self.assertEqual(state["count"], 1)
        self.assertEqual(state["workers"]["audio"]["state"], "running")
        self.assertEqual(state["state"], "ATTENTION_REQUIRED")
        self.assertEqual(state["physical"], "BLOCKED")
        self.assertEqual(state["robot"], "IDLE")


class Cleanup(unittest.TestCase):
    def test_bounded_http_probe(self):
        results = probe([0, 100])
        self.assertEqual([r["hold_ms"] for r in results], [0, 100])
        for r in results:
            self.assertTrue(r["is_mock"])
            self.assertGreaterEqual(r["checked_ms"], r["receipt_ms"])
            self.assertGreaterEqual(r["receipt_ms"], r["to_handler_ms"])

    def test_three_lifetimes(self):
        initial = resources()
        for _ in range(3):
            driver = LiveDriver(Engine(load()))
            with serving(Tap(driver.accept)) as tcp, closing(Client(tcp.server_address[1])) as client, \
                    serving(LocalHTTP(0, {})) as web:
                state = driver.step(tcp, client, 0)
                web.snapshot = Presentation().live(driver, state, tcp, client)
                self.assertTrue(consistent(json.loads(request(web, "/state")[1])))
                self.assertEqual(state["robot"], "IDLE")
            self.assertFalse(tcp.peers)
            self.assertEqual((tcp.fileno(), web.fileno()), (-1, -1))
            end = monotonic()+1
            for key in ("threads", "fds", "sockets"):
                while resources()[key] != initial[key] and monotonic() < end:
                    sleep(.005)
                self.assertEqual(resources()[key], initial[key])
