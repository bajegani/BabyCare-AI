from contextlib import closing
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from babycare.cli import replay, serving
from babycare.core.config import ROOT, HOST, load
from babycare.core.events import encode, MAX_FRAME
from babycare.core.logger import EventLog
from babycare.dashboard.server import Dashboard, LocalHTTP, page
from babycare.fusion.engine import Engine
from babycare.simulation.generator import audio, speech, START
from babycare.transport.wire import acknowledgement
from babycare.transport.client import Client
from babycare.transport.server import Loopback, exchange


class Pipeline(unittest.TestCase):
    def test_1000_frames(self):
        engine = Engine(load())
        source = BytesIO(b"".join(encode(audio(i)) for i in range(1000)))
        sink = BytesIO()
        exchange(source, sink, lambda e: engine.ingest(e, START+e["sequence"]-1))
        self.assertEqual(sink.getvalue(), b"accepted\n"*1000)
        self.assertEqual(engine.count, 1000)
        self.assertEqual(list(engine.sensors.ids), [f"audio-{i}" for i in range(1000)])

    def test_bad_frame_recovery(self):
        for frame in [b"bad\n", b" "*MAX_FRAME+b"\n", b"{"]:
            sink = BytesIO()
            exchange(BytesIO(frame), sink, lambda event: self.fail())
            self.assertEqual(sink.getvalue(), b"invalid\n")
        sink = BytesIO()
        engine = Engine(load())
        exchange(BytesIO(b"bad\n"+encode(audio(0))*2), sink, lambda e: engine.ingest(e, START))
        self.assertEqual(sink.getvalue(), b"invalid\naccepted\nduplicate\n")

    def test_repeatable(self):
        def run():
            return list(replay(Engine(load()), 120))
        frames = run()
        self.assertEqual(frames, run())
        self.assertEqual(frames[9]["state"], "SIMULATED_LULLABY_REQUEST")
        self.assertEqual(frames[42]["state"], "ATTENTION_REQUIRED")
        self.assertTrue(frames[42]["degraded"])
        self.assertEqual(frames[100]["state"], "DATA_STALE")
        self.assertTrue(all(f["physical"] == "BLOCKED" for f in frames))

    def test_bounded_half_hour_synthetic(self):
        engine = Engine(load())
        for frame in replay(engine, 1800):
            self.assertLessEqual(len(frame["timeline"]), 12)
            self.assertLessEqual(len(engine.sensors.ids), 1024)
        self.assertEqual(engine.count, 5700)
        self.assertEqual(len(engine.sensors.data), 4)

    def test_log_minimization(self):
        folder = Path(self.enterContext(TemporaryDirectory(dir=ROOT/"runtime/cache")))
        (folder/"runtime/logs").mkdir(parents=True)
        with patch("babycare.core.logger.ROOT", folder), closing(EventLog("unit.jsonl")) as log:
            engine = Engine(load(), log)
            engine.ingest(speech(0, "SENSITIVE_TEST_TEXT"), START)
        record = json.loads((folder / "runtime/logs/unit.jsonl").read_text().splitlines()[-1])
        self.assertNotIn("SENSITIVE_TEST_TEXT", str(record))
        self.assertNotIn("payload", record)
        self.assertTrue(record["is_mock"])
        self.assertTrue({"received_utc", "event_id", "source", "reason"} <= record.keys())

    def test_offline_page(self):
        frames = list(replay(Engine(load()), 120))
        html = page(frames)
        self.assertIn("<mark>SIMULATION ONLY</mark>", html)
        self.assertNotIn("/*DATA*/null", html)
        self.assertNotIn("https://", html)
        self.assertIn("SIMULATED_LULLABY_REQUEST", html)
        self.assertNotIn("</script><script>", page(["</script><script>"]))

    def test_http_handlers(self):
        # Exercise BaseHTTPRequestHandler parsing and serialized responses in memory.
        class Stream:
            def __init__(self, path):
                self.input = BytesIO(f"GET {path} HTTP/1.0\r\n\r\n".encode())
                self.output = BytesIO()

            def makefile(self, *args):
                return self.input

            def sendall(self, data):
                self.output.write(data)

        self.snapshot = Engine(load()).snapshot(START)
        for path, expected in [("/", b"SIMULATION ONLY"), ("/state", b'"physical": "BLOCKED"'),
                               ("/../configs/local", b"404 Not Found")]:
            stream = Stream(path)
            Dashboard(stream, (HOST, 0), self)
            self.assertIn(expected, stream.output.getvalue())

    @patch("babycare.transport.client.socket.create_connection")
    def test_reconnect(self, connect):
        connect.side_effect = [ConnectionResetError(), connect.return_value]
        connect.return_value.recv.return_value = acknowledgement(encode(audio(0)), "accepted")
        with closing(Client(40000)) as client:
            self.assertEqual(client.send(audio(0)), "accepted")
        self.assertEqual(connect.call_count, 2)
        for call in connect.call_args_list:
            self.assertEqual(call.args[0], ("127.0.0.1", 40000))


class LiveLoopback(unittest.TestCase):
    def start_local(self, server, *args):
        try:
            return server(*args)
        except PermissionError as exc:
            self.skipTest(f"socket denied by sandbox: {exc}")

    def test_tcp_1000(self):
        engine = Engine(load())
        def accept(event):
            return engine.ingest(event, START+event["sequence"]-1)
        with serving(self.start_local(Loopback, accept)) as tcp:
            self.assertEqual(tcp.server_address[0], "127.0.0.1")
            with closing(Client(tcp.server_address[1])) as client:
                for i in range(1000):
                    self.assertEqual(client.send(audio(i)), "accepted")
        self.assertEqual(engine.count, 1000)

    def test_http_loopback(self):
        from http.client import HTTPConnection
        state = Engine(load()).snapshot(START)
        with serving(self.start_local(LocalHTTP, 0, state)) as http:
            self.assertEqual(http.server_address[0], "127.0.0.1")
            with closing(HTTPConnection(HOST, http.server_port, timeout=3)) as client:
                client.request("GET", "/state")
                self.assertEqual(json.load(client.getresponse()), state)


class LocalEvidence(unittest.TestCase):
    def test_rotation_and_recovery(self):
        folder = Path(self.enterContext(TemporaryDirectory(dir=ROOT/"runtime/cache")))
        logs = folder/"runtime/logs"
        logs.mkdir(parents=True)
        with patch("babycare.core.logger.ROOT", folder), closing(EventLog("unit.jsonl")) as log:
            log({"event_id": "warmup"})
            log.maxBytes = 1
            engine = Engine(load(), log)
            with patch.object(log, "doRollover", side_effect=OSError):
                self.assertEqual(engine.ingest(speech(0), START), "accepted")
            self.assertEqual(engine.log_failures, 1)
            for i in range(1, 4):
                event = speech(i)
                engine.ingest(event, START+i)
            self.assertEqual(len(list(logs.iterdir())), 3)
            row = json.loads((logs/"unit.jsonl").read_text())
            self.assertNotEqual(row["event_id"], event["event_id"])
            self.assertEqual(engine.log_failures, 1)

    def test_output_isolation_before_admission(self):
        from babycare import cli
        root = Path(self.enterContext(TemporaryDirectory(dir=ROOT/"runtime/cache"))).resolve()
        (root/"runtime/logs").mkdir(parents=True)
        (root/"runtime/reports").mkdir()
        with patch("babycare.core.logger.ROOT", root), patch.object(cli, "ROOT", root):
            original = root/cli.save_replay([])
            other = root/cli.save_replay([{}])
            self.assertNotEqual(original, other)
            self.assertEqual(original.read_text(), page([]))
            (root/"runtime/logs/unit.jsonl").symlink_to(original)
            with self.assertRaises(ValueError):
                EventLog("unit.jsonl")
            original.unlink()
            original.symlink_to(other)
            with self.assertRaises(ValueError):
                cli.save_replay([])
