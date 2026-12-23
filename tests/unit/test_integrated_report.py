"""Small deterministic C3-G evidence and measurement fixtures."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree

from babycare.core.config import ROOT, load
from babycare.fusion.engine import Engine
from babycare.simulation.generator import START
from tools.validation.integrated import consistent, folder, scheduled
from tools.validation.integrated_report import (
    accounting, check_readers, criteria, fault_checks, intervals_ms, manifest, plot, reference, science, stats)


class Measurements(unittest.TestCase):
    def test_seconds_to_ms(self):
        self.assertEqual(intervals_ms([200, 201, 202.25]), [1000, 1250])

    def test_latency_rank(self):
        s = stats(range(100, 0, -1))
        self.assertEqual(s, dict(n=100, mean=50.5, median=50.5, p95=95, p99=99, maximum=100))

    def test_missing_and_invalid(self):
        for values in ([], [-1], [float("nan")], [float("inf")]):
            with self.assertRaises(RuntimeError):
                stats(values)

    def test_manifest_detects_edit(self):
        with TemporaryDirectory(dir=ROOT/"runtime/reports") as tmp:
            p = Path(tmp)
            (p/"result").write_text("first")
            first = manifest(p)
            (p/"SHA256SUMS").write_text(first)
            self.assertEqual(manifest(p), first)
            (p/"result").write_text("second")
            self.assertNotEqual(manifest(p), first)

    def test_output_scope(self):
        for name in ("", ".", "../", "/tmp", "a/b"):
            with self.assertRaises(RuntimeError):
                folder(name)

    def test_observation_integrity(self):
        s = Engine(load()).snapshot(START)
        s.update(transport={"accepted": 0, "peers": 0}, alerts=[])
        self.assertTrue(consistent(s))
        for change in (dict(visible=True), dict(physical="enabled"), dict(is_mock=False),
                       dict(alerts=[dict(active=True)]), dict(timeline=[{}]*13)):
            self.assertFalse(consistent(dict(s, **change)))

    def test_reader_integrity(self):
        run = dict(origin=10, elapsed=2, initial="zero")
        group = [dict(start=10, digest="zero", ok="1"), dict(start=11, digest="one", ok="1")]
        checked, = check_readers(run, [dict(digest="one")], [group])
        self.assertEqual(checked["errors"], 0)
        self.assertTrue(checked["spans"])
        changed, = check_readers(run, [dict(digest="two")], [group])
        self.assertEqual(changed["errors"], 1)

    def test_benchmark_regression_gate(self):
        from unittest.mock import patch
        from tools.validation import integrated_report as report
        from tools.validation.gate_contract import EXPORTS
        with TemporaryDirectory(dir=ROOT/"runtime/reports") as tmp, patch.object(report, "ROOT", Path(tmp)):
            folder = Path(tmp)/"runtime/reports/c3f-check"
            folder.mkdir(parents=True)
            for name in EXPORTS:
                (folder/name).touch()
            with patch.object(report, "checksum", side_effect=lambda path: EXPORTS[path.name]):
                self.assertTrue(science("check"))
                (folder/"aggregate.csv").unlink()
                self.assertFalse(science("check"))
            with patch.object(report, "checksum", return_value="changed"):
                self.assertFalse(science("check"))
        with self.assertRaises(RuntimeError):
            science("../check")

    def test_schedule(self):
        def event(t):
            return list(scheduled(t, load(), 600))[-1]
        self.assertEqual(event(522)["confidence"], .95)
        self.assertEqual(event(642)["confidence"], .2)
        self.assertEqual(event(642), event(642))
        self.assertTrue(event(642)["is_mock"])
        self.assertEqual(event(645)["confidence"], .95)

    def test_independent_trace(self):
        counts, hashes = reference(240, 120)
        self.assertEqual(counts["omitted"], 1)
        self.assertEqual(counts["accepted"], 759)
        self.assertEqual(counts["starts"], 2)
        self.assertEqual(reference(240, 120)[1], hashes)
        self.assertNotEqual(reference(240, 240)[1]["decisions"], hashes["decisions"])

    def test_omission_is_not_a_rejection(self):
        c = dict(normal_generated=4, normal_admitted=4, fault_generated=4, fault_admitted=3,
                 omitted=1, observations=6, contacts=2)
        run = dict(counts=c, server=dict(accepted=5, heartbeat=2, duplicate=1), client=dict(attempts=8))
        expected = dict(omitted=1, accepted=5, heartbeat=2, normal_generated=4, fault_generated=4)
        result = accounting(run, expected)
        self.assertEqual(result["normal_unexpected"], 0)
        self.assertEqual(result["rejected"], 1)
        self.assertEqual(result["admitted"], 7)
        c["fault_admitted"] -= 1
        with self.assertRaises(RuntimeError):
            accounting(run, expected)

    def test_timeout_required(self):
        rows = [dict(audio="running", state="ATTENTION_REQUIRED") for _ in range(120)]
        self.assertFalse(fault_checks(rows, 120)[0]["checks"]["timeout"])
        rows[100]["audio"] = "timed_out"
        self.assertTrue(all(fault_checks(rows, 120)[0]["checks"].values()))

    def test_strict_limits_and_units(self):
        r = dict(threads=1, fds=3, sockets=0, peers=0)
        run = dict(elapsed=1800, ticks=1800, counts=dict(calls=0, starts=0, decisions=1, partial_http=10),
                   client=dict(retries=20, uncertain=20), server=dict(duplicate=20),
                   reader_exit=0, listeners_closed=True, closed=r, baseline=r, robot="IDLE",
                   shutdown=5, peer_peak=1, peak=dict(ids=1, poses=1, alerts=1, whimpers=0, timeline=1),
                   physical="BLOCKED")
        report = dict(run=run, usage=dict(max_growth_kib=5*1024, cpu_percent=5),
                      timings=dict(internal=dict(p95=10, p99=25), http_client=dict(n=2)),
                      accounting=dict(normal_unexpected=0, unexpected=0), traces_match=True,
                      expected=run["counts"], readers=[dict(spans=True, errors=0)]*2, matched_http=2,
                      faults=[dict(checks=dict(timeout=True))])
        statuses = [item["status"] for item in criteria(report, {})]
        self.assertEqual(statuses[3:8], ["FAIL", "FAIL", "PASS", "FAIL", "FAIL"])
        self.assertEqual(statuses[-1], "NOT VERIFIED")

    def test_plot_is_standalone(self):
        report = dict(accounting=dict(generated=10, admitted=9, rejected=1, intentional=1,
                                      unexpected=0), acceptance=[dict(name="a < b", status="PASS")])
        samples = [dict(elapsed=60, rss_kib=1024, cpu=.6)]
        svg = plot(report, samples, {k: [0, .1, 1, 10] for k in ("internal", "tcp", "http_client")})
        self.assertIn("SIMULATION ONLY", svg)
        self.assertNotIn("href=", svg)
        self.assertIn("1.050", svg)
        ElementTree.fromstring(svg)

    def test_exact_cadence(self):
        from tools.validation.trial_integrity import verify_http
        from babycare.core.events import utc
        run = dict(origin=10, initial="boot")
        rows = [dict(digest=str(t)) for t in range(1800)]
        groups = [[dict(id=f"{i}-{t}", start=10+t+.22, ms=2, clock=utc(START+max(0, t)),
                        digest=str(t) if t >= 0 else "boot", ok="1")
                   for t in range(-1, 1800)] for i in range(2)]
        handlers = [r for g in groups for r in g]+[dict(id="slow", start=10+t) for t in range(660, 1800, 120)]
        verify_http(run, rows, groups, handlers)
        a, b = groups
        for bad in ([[g[0], g[-1]] for g in groups], [a, b[:-1]], [a], [a, a],
                    [a, b[:100]+b[101:]], [a, b[:10]+b[9:10]+b[11:]],
                    [a, b[:-1]+[dict(b[-1], digest=b[-2]["digest"])]],
                    [a, b[:-1]+[dict(b[-1], start=b[-2]["start"])]]):
            with self.assertRaises(RuntimeError):
                verify_http(run, rows, bad, handlers)
        for bad in (handlers[:-1], handlers+[handlers[0]], handlers[1:]):
            with self.assertRaises(RuntimeError):
                verify_http(run, rows, groups, bad)

    def test_injections_and_shutdown(self):
        from tools.validation.trial_integrity import verify_faults, verify_resources
        events = [dict(tick=30, before=4, after=5), dict(tick=60, completed_s=.35),
                  dict(tick=61, interrupted=True)]
        verify_faults(events, 120, 0)
        for i in range(3):
            with self.assertRaises(RuntimeError):
                verify_faults(events[:i]+events[i+1:], 120, 0)
        for rows in ([], [dict(phase="startup", tick=0), dict(phase="closed", tick=60)]):
            with self.assertRaises(RuntimeError):
                verify_resources({}, rows, 60)

    def test_incomplete_trial_metadata(self):
        from tools.validation.integrated import DURATION, NORMAL, protocol
        from tools.validation.trial_integrity import verify_trial
        spec = protocol(DURATION, NORMAL)
        run = dict(protocol=spec, ticks=DURATION, normal=NORMAL, origin=1, elapsed=DURATION,
                   counts={}, client={}, server={}, peak={}, cpu=1, shutdown=.1,
                   start="2026-01-01T00:00:00Z", end="2026-01-01T00:30:00Z",
                   retiring="SIMULATED_LULLABY", robot="IDLE", simulator_closed=True,
                   listeners_closed=False)
        for change, reason in ((dict(protocol=dict(spec, timed_http=2)), "protocol mismatch"),
                               (dict(ticks=2), "protocol mismatch"), (dict(shutdown=None), "duration"),
                               ({}, "shutdown evidence")):
            with self.assertRaisesRegex(RuntimeError, reason):
                verify_trial(dict(run, **change), [{}]*DURATION, [], [], [], [])

    def test_stalled_reader_cleanup(self):
        from unittest.mock import patch
        import subprocess
        import sys
        from tools.validation.integrated import supervised
        child = subprocess.Popen([sys.executable, "-IBS", "-c", "import time;time.sleep(10)"],
                                 stdout=subprocess.PIPE, stdin=subprocess.PIPE, text=True)
        with patch("selectors.DefaultSelector.select", return_value=[]), self.assertRaises(RuntimeError):
            with supervised(child, [1, .2]):
                self.fail("no readiness marker")
        self.assertIsNotNone(child.poll())
        self.assertTrue(child.stdout.closed and child.stdin.closed)
