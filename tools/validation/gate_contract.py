"""Shared evidence contract for runner and independent analysis."""
from collections import Counter
from hashlib import sha256
import json
from math import isfinite
import re

from tools.validation import publication_audit as audit


def require(condition):
    if not condition:
        raise ValueError("gate invariant")


EXPORTS = {
    "aggregate.csv": "ea9fb56fcc9f8ed30d65f788615d95d07232d7d8b69310a68398352bc9c21240",
    "comparison.svg": "7b517f8eb3733010ed65d514b809aeb6c06c01e6eb16c0b9c2bfbcb409371309",
    "development.csv": "0ab24cb8c477b41e626a3cba56b9633b0d7ea816cf4a4cb96a229e65e74e4d01",
    "results.json": "edaf5eedc0ad162ecd9092fa624dff267c422b4fa66ba0c16abd3ec5fc2ef5ba",
    "scripts.csv": "c5e6737c3dfbc01ef1ab2822d8da1f0b224283c85d4088341b24ad1989679921",
    "sessions.csv": "de85b850a8badd7d58c960bac57deb1125b89adae659aec1732b6193483adfe1",
    "summary.md": "2ee8345047f5adc10c06e20b1997f8dac75f59e988b88cd8d047328108f2e20b",
}


PASS, FAIL, UNKNOWN, BLOCKED = "PASS", "FAIL", "NOT VERIFIED", "BLOCKED"
PROFILES = ("quick", "full", "endurance")
LIMITS = dict(inputs=10, safety=20, tests=180, documents=15, benchmark=120,
              verification=30, publication=120, paced=1950, analysis=90)
CORE = {"contracts.test_ack": 3, "contracts.test_events": 6, "geometry.test_boxes": 3,
        "unit.test_foundation": 6, "unit.test_confidence": 22, "unit.test_fusion": 4,
        "unit.test_temporal": 25, "unit.test_workers": 28, "unit.test_transport": 9,
        "safety.test_safety": 5, "safety.test_transport_safety": 6}
FULL = dict(CORE, **{"integration.test_reliability": 13, "integration.test_pipeline": 12,
                    "integration.test_dashboard": 11, "integration.test_integrated_validation": 9,
                    "integration.test_shutdown": 6, "unit.test_benchmark": 21,
                    "unit.test_publication_audit": 34, "unit.test_integrated_report": 18,
                    "unit.test_transport_resources": 4, "unit.test_quality_gate": 19,
                    "unit.test_packaging": 4, "integration.test_hybrid": 10, "unit.test_visualization": 5,
                    "integration.test_gallery": 10})


def plan(profile, name):
    require(profile in PROFILES)
    worker = ["-BS", "-m", "tools.validation.gate_checks"]
    tests = list(CORE) if profile == "quick" else ["discover", "-s", "tests"]
    stages = {"inputs": worker+["inputs"], "safety": worker+["safety"],
              "tests": ["-BS", "-m", "unittest", *tests, "-v"]}
    if profile != "quick":
        stages.update(documents=worker+["documents"],
                      benchmark=["-BS", "-m", "babycare.benchmark", name],
                      verification=["-IBS", "tools/validation/verify_c3f.py", name],
                      publication=["-IBS", "tools/validation/publication_audit.py"])
    if profile == "endurance":
        stages.update(paced=["-BS", "tools/validation/integrated.py", name],
                      analysis=worker+["analysis", name])
    return stages


def suite_digest(modules):
    if modules == CORE:
        return "48767d63d3633711bedc2b0de2ac05e09ef08aa9373441a6537a72606c6215ea"
    require(modules == FULL)
    return "9c9e65b37b643f62c8dd6e06b2a80f98d74467a6613195bcf89dcb54f489facd"


def publication(output, code):
    lines = output.splitlines()
    require(type(code) is int and code in (0, 1) and len(lines) >= 2)
    require(lines[-1] == ("BLOCKED" if code else "No findings. Manual review required."))
    scopes = "tracked untracked candidate index staged history metadata".split()
    require(re.fullmatch("Checked " + " ".join(key+r"=\d+" for key in scopes), lines[-2]))
    coverage = dict(zip(scopes, map(int, re.findall(r"=(\d+)", lines[-2]))))
    require(coverage["tracked"] == coverage["index"] > 0 and coverage["candidate"] == 0
            and coverage["metadata"] and coverage["history"] and coverage["staged"] <= coverage["index"])
    categories = Counter()
    seen = Counter()
    for line in lines[:-2]:
        tag, scope, location, issues = line.split(" ", 3)
        require(tag == "BLOCK" and scope in scopes and location)
        seen[scope] += 1
        require(seen[scope] <= coverage[scope] and issues.split(", ") == sorted(set(issues.split(", "))))
        for issue in issues.split(", "):
            require(issue in audit.RULES or issue in audit.GROUPS or issue in {
                "commit-identity", "commit-headers", "research-registry", "private-directory",
                "unapproved-path", "unsafe-path", "binary", "oversize", "invalid-json",
                "unexpected-json", "device-identity", "link-or-unsupported-mode", "nonempty-marker",
                "unreadable-link-or-size", "non-commit-ref"})
            categories[issue] += 1
    require(bool(categories) == bool(code))
    return dict(blocked_rows=len(lines)-2, categories=dict(categories), coverage=coverage,
                schema=1, transcript=output, completed=True)


def decision(profile, rows):
    required = list(plan(profile, "check"))
    if (type(rows) is not list or any(type(r) is not dict for r in rows)
            or [r.get("stage") for r in rows] != required):
        return UNKNOWN, 4
    for row in rows:
        status = row.get("status")
        if (status not in (PASS, FAIL, UNKNOWN, BLOCKED) or
                type(row.get("seconds")) not in (int, float) or
                not isfinite(row["seconds"]) or row["seconds"] < 0 or
                "code" not in row or "reason" not in row):
            return UNKNOWN, 4
        if status != PASS and not row["reason"]:
            return UNKNOWN, 4
        if status == PASS:
            if type(row["code"]) is not int or row["code"] != 0 or row["reason"] is not None:
                return UNKNOWN, 4
            if row["stage"] == "safety" and json.dumps(row.get("monitoring"), sort_keys=True) != json.dumps(
                    dict(forbidden_attempts=0, mock_requests=2), sort_keys=True):
                return UNKNOWN, 4
            if row["stage"] == "tests" and (type(row.get("tests")) is not int or
                    row["tests"] != sum((CORE if profile == "quick" else FULL).values()) or
                    row.get("inventory") != suite_digest(CORE if profile == "quick" else FULL)):
                return UNKNOWN, 4
            if row["stage"] in ("benchmark", "verification") and row.get("observed") != EXPORTS["results.json"]:
                return UNKNOWN, 4
            if row["stage"] == "analysis" and not re.fullmatch(
                    "[a-f0-9]{64}", str(row.get("analysis_manifest", ""))):
                return UNKNOWN, 4
        if status == BLOCKED and (row["stage"] != "publication" or row["code"] != 1):
            return UNKNOWN, 4
        if row["stage"] == "publication" and status in (PASS, BLOCKED):
            info = row.get("audit")
            try:
                require(type(info) is dict and type(info.get("transcript")) is str)
                require(row.get("confirmation") == sha256(info["transcript"].encode()).hexdigest())
                parsed = publication(info["transcript"], row["code"])
                require(json.dumps(info, sort_keys=True) == json.dumps(parsed, sort_keys=True))
            except (TypeError, ValueError):
                return UNKNOWN, 4
    if any(r["reason"] == "cleanup failed" for r in rows):
        return FAIL, 5
    if any(r["reason"] == "interrupted" for r in rows):
        return UNKNOWN, 130
    statuses = {r["status"] for r in rows}
    if FAIL in statuses:
        return FAIL, 1
    if UNKNOWN in statuses:
        return UNKNOWN, 4
    return PASS, 3 if BLOCKED in statuses else 0
