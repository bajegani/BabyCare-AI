"""Finite checks for the local simulation gate. No production imports at startup."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from tools.validation.gate_contract import EXPORTS, require

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT/"runtime/reports"
CI = ROOT/"docs/architecture/ci-proposal.md"


def digest(path, limit=2_000_000):
    require(path.resolve() == path)
    info = path.stat()
    require(path.is_file() and info.st_nlink == 1 and 0 < info.st_size <= limit)
    return sha256(path.read_bytes()).hexdigest()


# C3-H entry defaults and schemas, plus Decision 0009 final exports.
INPUTS = {
    "configs/classes_v2.json": "cea20ae4ee24ff957340e5677c5405ff1f82f77bde6c66c91ed4f2c0f16ef20f",
    "configs/simulation.json": "cb8df34e41d0d2721d65ef25e5447ba560697525dce7579a2a431c99ec0d1234",
    "schemas/audio_v1.json": "1339fa8aa816b7564bb350a587452c8e71cb6031f785abfd1b0ab72214e5db82",
    "schemas/event_v1.json": "525b7fbb0574466050a2707f641a6f03825185fcbfb515fd623f590262db6c24",
    "schemas/fusion_v1.json": "077ec0b6ce450766209832a4cf9093267f5525dc289ae3082a205f007b9c288b",
    "schemas/pose_v1.json": "24f9b74c9fb1112d8ee76ef66c3f3c26cb1382c64206713a426865ae4ffc52ca",
    "schemas/speech_v1.json": "85758a0acb4bc6229e9b77f8953e94292902b576e71a85412125e7ee2fa30271",
    "schemas/vision_v1.json": "e9d642c2898b2d51e73fd4cdb91d1d384ea2a4ef4e30c91df102f936584f11c0",
}
def hashes(root, pins):
    return {name: digest(root/name) for name in pins}


def inputs():
    require(hashes(ROOT, INPUTS) == INPUTS)
    from babycare.core.config import load
    from babycare.core.events import SCHEMAS, validate, validate_shape
    from babycare.simulation.generator import generate
    config = load()
    for event in generate(0, config):
        validate(event)
    validate_shape(dict(state="MONITORING", reason="synthetic", is_mock=True), SCHEMAS["fusion"])


def safe_state(state):
    require(state["physical"] == "BLOCKED" and state["is_mock"] is True)


def forbidden(event, args):
    return (event in ("socket.connect", "socket.bind", "subprocess.Popen", "os.system")
            or event == "open" and isinstance(args[0], (bytes, str))
            and str(args[0]).removeprefix("b'").startswith("/dev/"))


def safety():
    # Installed only in the short-lived offline safety child.
    counts = dict(mock_requests=0, forbidden_attempts=0)

    def guard(event, args):
        if forbidden(event, args):
            counts["forbidden_attempts"] += 1
            raise ValueError("unexpected offline access")

    sys.addaudithook(guard)
    allowed = set("""argparse babycare collections concurrent contextlib copy csv dataclasses
        datetime errno hashlib http io json logging math os pathlib random socket socketserver
        stat statistics threading time types urllib""".split())
    for path in (ROOT/"src/babycare").rglob("*.py"):
        require(path.resolve() == path)
        permitted = allowed
        if path == ROOT/"src/babycare/vision/replay.py":
            permitted = allowed | {"re"}
        for node in ast.walk(ast.parse(path.read_bytes())):
            if isinstance(node, ast.Import):
                require(all(alias.name.split(".")[0] in permitted for alias in node.names))
            if isinstance(node, ast.ImportFrom) and not node.level:
                require(node.module.split(".")[0] in permitted)
    from babycare.cli import replay
    from babycare.core.config import HOST, load
    from babycare.dashboard.server import Dashboard
    from babycare.fusion.engine import Engine
    require(HOST == "127.0.0.1" and [k for k in dir(Dashboard) if k.startswith("do_")] == ["do_GET"])
    engine = Engine(load())
    request = engine.robot.request

    def observe(now, proposal, mock):
        require(mock is True and proposal == "simulate_lullaby")
        counts["mock_requests"] += 1
        return request(now, proposal, mock)

    engine.robot.request = observe
    states = list(replay(engine, 120))
    for state in states:
        safe_state(state)
    require(states == list(replay(Engine(load()), 120)))
    require(counts == dict(mock_requests=2, forbidden_attempts=0))
    print(json.dumps(counts))


def workflow(text):
    proposal, = re.findall(r"```json\n(.*?)\n```", text, re.S)
    from babycare.core.config import unique
    spec = json.loads(proposal, object_pairs_hook=unique)
    require(set(spec) == {"name", "on", "permissions", "jobs"})
    require(spec["on"] == {key: {} for key in ("push", "pull_request", "workflow_dispatch")})
    require(spec["permissions"] == {"contents": "read"})
    require(set(spec["jobs"]) == {"quick", "full"})
    for name, job in spec["jobs"].items():
        expected = {
            "runs-on": "ubuntu-24.04", "timeout-minutes": 5 if name == "quick" else 10,
            "steps": [
                {"uses": "actions/checkout@REVIEW_REQUIRED",
                 "with": {"persist-credentials": False, "fetch-depth": 0}},
                {"uses": "actions/setup-python@REVIEW_REQUIRED", "with": {"python-version": "3.12"}},
                {"run": "python3 -IBS tools/validation/quality_gate.py " + name}
            ]}
        if name == "full":
            expected["needs"] = "quick"
        require(json.dumps(job, sort_keys=True) == json.dumps(expected, sort_keys=True))


def documents():
    docs = [ROOT/name for name in ("README.md", "PLAN.md", "CHANGELOG.md", "AGENTS.md",
            "docs/architecture/dashboard.md", "docs/architecture/automation.md",
            "docs/research/c3h-evidence.md", "docs/decisions/0011-quality-gate.md",
            "docs/research/c3g-evidence.md", "docs/decisions/0009-synthetic-comparison.md",
            "docs/decisions/0010-integrated-validation.md")]
    for doc in set(docs + list((ROOT/"docs").glob("*/*.md"))):
        digest(doc)
        for link in re.findall(r"\]\(([^ )]+)\)", doc.read_text()):
            target = link.split("#")[0]
            if target and "://" not in target:
                path = (doc.parent/target).resolve()
                require(path.is_relative_to(ROOT) and path.is_file())
    guide = docs[5].read_text()
    for profile in ("quick", "full", "endurance"):
        require("quality_gate.py "+profile in guide)
    require(EXPORTS["results.json"] in docs[6].read_text())
    workflow(CI.read_text())


def science(directory):
    require(hashes(directory, EXPORTS) == EXPORTS)
    require({p.name for p in directory.iterdir()} == set(EXPORTS))


def audit_confirmation():
    """Reconstruct the expected transcript from checkout visits, independent of CLI output."""
    from tools.validation import publication_audit as audit

    class Inventory(audit.Audit):
        def record(self, scope, location, issues):
            self.counts[scope] += 1
            if issues:
                rows.append(" ".join(("BLOCK", scope, location, ", ".join(sorted(issues)))))

    scan = Inventory()
    rows = []
    scan.current(())
    scan.history()
    counts = scan.counts
    require(counts["index"] == counts["tracked"] == len(list(audit.names("ls-files", "-z"))))
    require(counts["untracked"] == len(list(audit.names("ls-files", "--others", "--exclude-standard", "-z"))))
    coverage = "Checked " + " ".join(f"{key}={value}" for key, value in counts.items())
    status = "BLOCKED" if rows else "No findings. Manual review required."
    return sha256(("\n".join([*rows, coverage, status])+"\n").encode()).hexdigest()


def analyze(name, prerequisites):
    """Automatic supplemental checks, distinct from C3-G manual review.json."""
    from tools.validation import integrated_report as report, gate_contract as gate
    rows = json.loads(prerequisites)
    require(gate.decision("full", rows)[0] == gate.PASS)
    passed = {row["stage"] for row in rows if row["status"] == gate.PASS}
    path = report.folder(name)
    science(REPORTS/("c3f-"+name))
    raw = {"latency.csv", "reader0.csv", "reader1.csv", "run.json", "resources.csv", "timeline.csv"}
    require({p.name for p in path.iterdir()} == raw)
    for filename in raw:
        digest(path/filename, 16_000_000)
    result, samples, series = report.analyze(path)
    run = result["run"]
    bounded = (0 < run["http_peak"] <= 4 and run["http_remaining"] == run["http_errors"]
               == run["http_overloads"] == 0 and run["simulator_closed"] is True
               and run["readers"]["threads"] == 1 and run["readers"]["sockets"] == 0)
    # Main, two listeners, eight TCP peers and four HTTP workers. Allow one
    # retiring TCP thread and the producer and one in-flight accept per listener.
    for sample in [*samples, run["peak"]]:
        bounded &= (1 <= int(sample["threads"]) <= 16 and 0 <= int(sample["sockets"]) <= 17
                    and 0 < int(sample["fds"]) <= run["baseline"]["fds"]+21)
    fixtures = (len(result["faults"]) == 15 and len(series["pose_recovery"]) == 10
                and all(group["n"] > 1 for group in result["readers"]))
    monitoring = next(row["monitoring"] for row in rows if row["stage"] == "safety")
    checks = dict(access=monitoring["forbidden_attempts"] == 0,
                  commands=run["counts"]["calls"] == result["expected"]["calls"] and monitoring["mock_requests"] > 0,
                  resources=bounded, fixtures=fixtures and "tests" in passed, suite="tests" in passed,
                  safety={"inputs", "safety", "tests"} <= passed and run["is_mock"] is True and run["physical"] == "BLOCKED",
                  benchmark_run=name)
    result["automated_checks"] = checks
    report.export(path, result, samples, series, checks)
    dest = path/"analysis"
    require(report.manifest(dest) == (dest/"SHA256SUMS").read_text())
    require(len(result["acceptance"]) == 16 and
            all(row["status"] == "PASS" for row in result["acceptance"]))


if __name__ == "__main__":
    action, *args = sys.argv[1:]
    if action == "audit":
        print(audit_confirmation())
    elif action == "analysis":
        analyze(*args)
    else:
        {"inputs": inputs, "safety": safety, "documents": documents}[action]()
    print("SIMULATION ONLY verified", action)
