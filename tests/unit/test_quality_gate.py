"""Small isolated failures. No changes to the checkout or earlier reports."""
from contextlib import redirect_stdout
from io import StringIO
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.validation import gate_checks as checks, quality_gate as gate


def passing(profile):
    rows = []
    for key in gate.plan(profile, "fixture"):
        row = dict(stage=key, status=gate.PASS, code=0, reason=None, seconds=.1)
        if key == "safety":
            row["monitoring"] = dict(mock_requests=2, forbidden_attempts=0)
        if key == "tests":
            modules = gate.CORE if profile == "quick" else gate.FULL
            row.update(tests=sum(modules.values()), inventory=gate.suite_digest(modules))
        if key in ("benchmark", "verification"):
            row["observed"] = checks.EXPORTS["results.json"]
        if key == "publication":
            row["audit"] = gate.publication(
                "Checked tracked=1 untracked=0 candidate=0 index=1 staged=0 history=1 metadata=1\n"
                "No findings. Manual review required.\n", 0)
            row["confirmation"] = sha256(row["audit"]["transcript"].encode()).hexdigest()
        if key == "analysis":
            row["analysis_manifest"] = "0"*64
        rows.append(row)
    return rows


class Gate(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(TemporaryDirectory(dir=checks.ROOT/"runtime/cache"))
        self.root = Path(self.temp)

    def exercise(self, command, expected):
        # Substitute only the first command. All remaining stages must be unverified.
        commands = gate.plan("quick", "test")
        commands["inputs"] = command
        with patch.object(gate, "plan", return_value=commands), patch.object(gate, "REPORTS", self.root), \
                redirect_stdout(StringIO()):
            self.assertEqual(gate.run("quick"), expected)
        path, = (self.root/"quality-gate").iterdir()
        report = json.loads((path/"summary.json").read_bytes())
        self.assertEqual(report["exit_code"], expected)
        self.assertNotEqual(report["overall"], gate.PASS)
        self.assertIn("tests", report["unverified"])
        self.assertTrue((path/"SHA256SUMS").is_file())
        return json.loads((path/"stages.json").read_bytes())[0]

    def test_failed_unittest(self):
        source = self.root/"case.py"
        source.write_text("import unittest\nclass Case(unittest.TestCase):\n"
                          " def test_bad(self): self.fail('synthetic')\nunittest.main()\n")
        row = self.exercise(["-IBS", str(source)], 1)
        self.assertEqual(row["code"], 1)

    def test_missing_evidence(self):
        with patch.object(gate, "REPORTS", self.root), patch.object(gate, "bounded", return_value=(0, "")):
            row = gate.stage("benchmark", [], "full", "missing")
        self.assertEqual(row["status"], gate.UNKNOWN)
        rows = passing("full")
        rows[4] = row
        self.assertEqual(gate.decision("full", rows), (gate.UNKNOWN, 4))

    def test_corrupted_digest(self):
        path = self.root/"c3f-fixture"
        path.mkdir()
        for filename in checks.EXPORTS:
            (path/filename).write_bytes(b"{}")
        with patch.object(gate, "REPORTS", self.root), patch.object(gate, "bounded", return_value=(0, "")):
            row = gate.stage("benchmark", [], "full", "fixture")
        self.assertEqual(row["status"], gate.FAIL)
        self.assertNotEqual(row["observed"], checks.EXPORTS["results.json"])

    def test_invalid_configuration(self):
        from babycare.core import config
        (self.root/"configs").mkdir()
        for change in (dict(port=-1), dict(physical_enabled=True), dict(physical_enabled=0),
                       dict(backend="physical"), dict(real_playback=True), dict(bind_host="*")):
            (self.root/"configs/simulation.json").write_text(json.dumps(dict(config.load(), **change)))
            with patch.object(config, "ROOT", self.root), self.assertRaises(ValueError):
                config.load()

    def test_simulated_violation(self):
        for state in (dict(physical="enabled", is_mock=True), dict(physical="BLOCKED", is_mock=False)):
            with self.assertRaises(ValueError):
                checks.safe_state(state)
        rows = passing("quick")
        rows[1].update(status=gate.FAIL, code=1, reason="violation")
        self.assertEqual(gate.decision("quick", rows), (gate.FAIL, 1))

    def test_publication_distinct(self):
        output = ("BLOCK untracked synthetic media\nChecked tracked=1 untracked=1 candidate=0 "
                  "index=1 staged=0 history=1 metadata=1\nBLOCKED\n")
        proof = sha256(output.encode()).hexdigest()+"\nSIMULATION ONLY verified audit\n"
        with patch.object(gate, "bounded", side_effect=[(1, output), (0, proof)]):
            rows = passing("full")
            rows[-1] = gate.stage("publication", [], "full", "fixture")
        self.assertEqual(rows[-1]["status"], gate.BLOCKED)
        self.assertEqual(gate.decision("full", rows), (gate.PASS, 3))
        with self.assertRaises(ValueError):
            gate.publication("BLOCKED", 1)
        with patch.object(gate, "bounded", return_value=(2, "INCOMPLETE")):
            rows[-1] = gate.stage("publication", [], "full", "fixture")
        self.assertEqual(gate.decision("full", rows), (gate.UNKNOWN, 4))

    def test_private_fixtures(self):
        for filename, issue in (("x.MOV", "media"), ("x.pt", "weights"), ("x.csv", "dataset")):
            self.assertIn(issue, gate.audit.inspect_file(filename))
        for value in ("api_"+"key = DEMO", "/"+"home/synthetic/example"):
            with self.assertRaises(ValueError):
                gate.save(self.root, {"fixture.txt": value})
        self.assertFalse(list(self.root.iterdir()))

    def test_timeout_and_reap(self):
        pid = self.root/"pid"
        script = f"import os,time;open({str(pid)!r},'w').write(str(os.getpid()));time.sleep(10)"
        with patch.dict(gate.LIMITS, inputs=.4):
            self.assertEqual(self.exercise(["-IBS", "-c", script], 1)["reason"], "timeout")
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pid.read_text()), 0)

    def test_actual_interrupt(self):
        command = "import os,signal,time;os.kill(os.getppid(),signal.SIGINT);time.sleep(10)"
        self.assertEqual(self.exercise(["-IBS", "-c", command], 130)["reason"], "interrupted")

    def test_invalid_profile(self):
        code, _ = gate.bounded(["-IBS", "tools/validation/quality_gate.py", "unknown"], 5)
        self.assertEqual(code, 2)

    def test_malformed_stage_and_missing_checks(self):
        rows = passing("quick")
        self.assertEqual(gate.decision("quick", rows), (gate.PASS, 0))
        for change in (dict(status="maybe"), dict(seconds=float("nan")), dict(code=1), dict(code=False)):
            self.assertEqual(gate.decision("quick", [dict(rows[0], **change), *rows[1:]])[1], 4)
        self.assertEqual(gate.decision("quick", rows[1:])[1], 4)
        with self.assertRaises(ValueError):
            gate.test_counts("Ran 1 test in 1.0s\nOK (skipped=1)", gate.CORE)

    def test_incomplete_report(self):
        files = {"summary.json": "{}", "stages.json": "[]"}
        gate.save(self.root, files)
        (self.root/"stages.json").unlink()
        with self.assertRaises(ValueError):
            gate.verify_package(self.root, files)

    def test_cleanup_failure(self):
        real = gate.stop_group

        def failed(process):
            real(process)
            raise gate.CleanupError

        with patch.object(gate, "stop_group", failed):
            self.assertEqual(self.exercise(["-IBS", "-c", "pass"], 5)["reason"], "cleanup failed")

    def test_paced_required(self):
        stages = gate.plan("endurance", "fixture")
        self.assertEqual(stages["paced"], ["-BS", "tools/validation/integrated.py", "fixture"])
        self.assertGreater(gate.LIMITS["paced"], 1800)
        self.assertEqual(gate.decision("endurance", passing("full"))[1], 4)

    def test_workflow_rejects_privilege(self):
        text = checks.CI.read_text()
        checks.workflow(text)
        for before, after in (("pull_request", "pull_request_target"), ("read", "write"),
                              ("ubuntu-24.04", "self-hosted"), ("false", "true")):
            with self.assertRaises(ValueError):
                checks.workflow(text.replace(before, after))

    def test_incomplete_audit(self):
        rows = passing("full")
        valid = rows[-1]["audit"]
        for change in ({"blocked_rows": 0}, dict(valid, completed=False), dict(valid, coverage={}),
                       dict(valid, blocked_rows=False), dict(valid, categories={"media": 1})):
            rows[-1]["audit"] = change
            self.assertEqual(gate.decision("full", rows)[1], 4)
        text = valid["transcript"]
        for fixture, code in ((text, False), (text, 1), (text, 2), (text.replace("1", "0"), 0),
                              (text.splitlines()[1], 0), ("BLOCK tracked x media\n"+text, 0)):
            with self.assertRaises(ValueError):
                gate.publication(fixture, code)
        with patch.object(gate, "bounded", side_effect=[(0, text), (1, "BLOCKED")]):
            self.assertEqual(gate.stage("publication", [], "full", "case")["status"], gate.UNKNOWN)

    def test_duplicate_and_substituted_results(self):
        line = "test_one (unit.test_x.Example.test_one) ... ok\n"
        for other in (line, line.replace("one", "two"), ""):
            with self.assertRaises(ValueError):
                gate.test_counts(line+other+"Ran 2 tests in 0.1s\nOK", {"unit.test_x": 2})

    def test_malformed_success(self):
        self.exercise(["-IBS", "-c", "print('wrong')"], 4)

    def test_safety_proof(self):
        for event, args in (("open", ("/dev/synthetic",)), ("socket.connect", ()), ("subprocess.Popen", ())):
            self.assertTrue(checks.forbidden(event, args))
        rows = passing("quick")
        for monitor in (None, {}, dict(mock_requests=2, forbidden_attempts=1)):
            rows[1]["monitoring"] = monitor
            self.assertEqual(gate.decision("quick", rows)[1], 4)
