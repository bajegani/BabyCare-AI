"""Independent examples for the simulation-only C3-F benchmark."""
import csv
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

from babycare.benchmark.__main__ import export, run
from babycare.benchmark.methods import METHODS, evaluate, pair_probe
from babycare.benchmark.metrics import count, metrics, summarize
from babycare.benchmark.scenarios import DEV, HELD, SCRIPTS, session, world
from babycare.core.config import ROOT, load
from babycare.fusion.engine import Engine
from babycare.simulation.generator import START, audio, vision


class Scoring(unittest.TestCase):
    def test_hand_matrix(self):
        m = metrics(count([1, 1, 1, 0, 0, 0, 0], "++-+---"))
        self.assertEqual([m[k] for k in ("tp", "fn", "fp", "tn")], [2, 1, 1, 3])
        for field in ("precision", "recall", "f1"):
            self.assertEqual(m["full_"+field], 2/3)
        self.assertEqual(m["full_balanced"], (2/3+.75)/2)
        self.assertEqual(m["full_miss"], 1/3)
        self.assertEqual(m["full_fpr"], .25)

    def test_empty_denominators(self):
        m = metrics(count([False], "-"))
        for field in ("full_precision", "full_recall", "full_f1", "detection",
                      "latency_p95", "full_balanced"):
            self.assertIsNone(m[field])
        self.assertIsNone(metrics(count([], ""))["coverage"])

    def test_abstention(self):
        m = metrics(count([1, 1, 0, 0], "+U-?"))
        self.assertEqual(m["coverage"], .5)
        self.assertEqual(m["uncertainty"], .25)
        self.assertEqual(m["tn"], 1)
        self.assertEqual(m["covered_f1"], 1)
        self.assertEqual(m["full_f1"], .5)
        self.assertEqual(m["false_per_hour"], 0)

    def test_edges_and_latency(self):
        m = metrics(count([0, 1, 1, 0, 1, 1, 1, 1, 0, 1], "++--?+-+++"))
        self.assertEqual((m["events"], m["hits"], m["missed"]), (3, 1, 2))
        self.assertEqual((m["duplicates"], m["false_starts"]), (1, 2))
        self.assertEqual(m["false_per_hour"], 720)
        self.assertEqual(m["latency_mean"], 1)

    def test_latency_distribution(self):
        m = metrics(count([1, 0, 1, 1, 1], "+---+"))
        self.assertEqual([m["latency_"+k] for k in ("n", "mean", "median", "p95", "max")],
                         [2, 1, 1, 2, 2])

    def test_macro_vs_micro(self):
        r = summarize([count([1, 1], "++"), count([1], "-"), count([0], "-")])
        self.assertEqual(r["macro"]["full_recall"], dict(value=.5, n=2))
        self.assertEqual(r["micro"]["full_recall"], 2/3)

    def test_reject_bad_decisions(self):
        for text in ("", "z"):
            with self.assertRaises(ValueError):
                count([1], text)


class WorldAndMethods(unittest.TestCase):
    def test_latent(self):
        self.assertFalse(world("absence", 6).target)
        self.assertTrue(world("no_audio", 6).target)
        self.assertFalse(world("repeated", 9).target)
        self.assertEqual(session("clean", 101)[0], session("no_audio", 307)[0])
        self.assertEqual(sum(w.target for w in session("combined", 101)[0]), 13)

    def test_split(self):
        self.assertFalse(set(DEV) & set(HELD))
        self.assertFalse({"probe", "pair"} & set(SCRIPTS))
        self.assertEqual(len(set(SCRIPTS)), 22)

    def test_rng(self):
        def generate(seed):
            return session("probe", seed, noise=.25, loss=.2)
        sample = generate(11)
        self.assertNotEqual(sample, generate(23))
        self.assertEqual(sample, generate(11))
        self.assertEqual(sample[0], session("probe", 11)[0])

    def test_modality(self):
        def answers(visible, score):
            return evaluate([(None, [audio(0, cry=score), vision(0, visible)])], load())[0]
        self.assertEqual(answers(True, 1)["M1"], answers(True, 0)["M1"])
        self.assertEqual(answers(False, 1)["M2"], "+")
        self.assertEqual(answers(False, 1)["M3"], "-")
        self.assertEqual(answers(True, 1)["M3"], "+")
        self.assertEqual(answers(False, 1)["M5"], "+")

    def test_gates(self):
        packet = dict(audio(0, cry=.15), confidence=.499)
        p, _ = evaluate([(None, [packet])], load())
        self.assertEqual([p[k] for k in METHODS], ["?", "+", "?", "+", "U", "U", "-"])
        packet["confidence"] = .5
        self.assertEqual(evaluate([(None, [packet])], load())[0]["M5"], "+")

    def test_expiry(self):
        stream = [(None, [audio(0, cry=1)])]+[(None, [])]*10
        p, _ = evaluate(stream, load())
        self.assertEqual(p["M5"], "+"*10+"?")
        self.assertEqual(p["ttl4"], "+"*4+"?"*7)
        self.assertEqual(p["M2"], "+"*3+"?"*8)

    def test_pair_checks(self):
        for name, expected in (("repeated", (1, 1, 1)), ("irregular", (0, 1, 0)),
                               ("interrupted", (0, 0, 1))):
            self.assertEqual(tuple(pair_probe(session(name, 101)[1], load()).values()), expected)

    def test_delivery_and_direct_engine(self):
        for name in SCRIPTS:
            _, stream = session(name, 101)
            before = json.dumps(stream)
            p, trace = evaluate(stream, load())
            self.assertEqual(before, json.dumps(stream))
            engine = Engine(load())
            for t, (link, events) in enumerate(stream):
                if link is not None:
                    engine.set_connected("audio", link, START+t)
                admissions = [engine.ingest(e, START+t) for e in events]
                snap = engine.snapshot(START+t)
                self.assertEqual(trace[t]["admissions"], admissions)
                self.assertEqual(trace[t]["state"], snap["state"])
                self.assertEqual(p["M5"][t] == "+", snap["state"] == "ATTENTION_REQUIRED")
            self.assertEqual({len(v) for v in p.values()}, {30})

    def test_shared_arrivals(self):
        stream = session("reordered", 101)[1]
        delivered = {}
        original = Engine.ingest

        def spy(engine, event, now):
            delivered.setdefault(engine, []).append((now, id(event)))
            return original(engine, event, now)

        with patch.object(Engine, "ingest", spy):
            evaluate(stream, load())
        expected = [(START+t, id(e)) for t, (_, events) in enumerate(stream) for e in events]
        self.assertEqual(list(delivered.values()), [expected]*3)

    def test_link_recovery(self):
        p, _ = evaluate(session("disconnect", 101)[1], load())
        for method in METHODS[1:]:
            self.assertEqual(p[method][6:15], "??????+++")

    def test_vision_lag(self):
        fresh = session("pair", 11)[1]
        late = session("pair", 11, lag=2)[1]
        for stream in (fresh, late):
            _, trace = evaluate(stream, load())
            # An expired arrival is rejected before it can populate vision.
            if stream is late:
                self.assertIn("stale", trace[12]["admissions"])
                self.assertEqual(trace[12]["state"], "SENSOR_DEGRADED")
            else:
                self.assertEqual(trace[12]["state"], "SIMULATED_LULLABY_REQUEST")

    def test_invalid_mock(self):
        with self.assertRaises(ValueError):
            evaluate([(None, [dict(audio(0), is_mock=False)])], load())

    def test_fault_admission(self):
        for name, fault in (("stale", "stale"), ("duplicate", "duplicate"),
                            ("reordered", "out_of_order"), ("disconnect", "disconnected")):
            _, trace = evaluate(session(name, 101)[1], load())
            self.assertIn(fault, [a for r in trace for a in r["admissions"]])


class Exports(unittest.TestCase):
    @patch("socket.socket", side_effect=AssertionError("socket"))
    @patch("subprocess.Popen", side_effect=AssertionError("process"))
    def test_offline_schema(self, *_):
        data = run()
        with TemporaryDirectory(dir=ROOT/"runtime/reports") as tmp:
            path = Path(tmp)/"test"
            digest = export(data, path)
            raw = (path/"results.json").read_bytes()
            self.assertEqual(sha256(raw).hexdigest(), digest)
            obj = json.loads(raw)
            self.assertIs(obj["is_mock"], True)
            self.assertEqual(len(obj["records"]), 220)
            self.assertEqual(set(obj["aggregate"]), set(METHODS))
            ElementTree.parse(path/"comparison.svg")
            for name, size in (("sessions", 1540), ("development", 160),
                               ("scripts", 154), ("aggregate", 7)):
                with (path/(name+".csv")).open() as f:
                    rows = list(csv.DictReader(f))
                self.assertEqual(len(rows), size)
                self.assertTrue(all(r["is_mock"] == "True" and None not in r for r in rows))
            # Exercise the gate against the freshly generated isolated artifact.
            from tools.validation.gate_checks import science
            science(path)
            (path/"results.json").write_bytes(raw+b" ")
            with self.assertRaises(ValueError):
                science(path)
