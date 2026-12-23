"""SIMULATION ONLY. Run finite local checks, preserve evidence and never publish."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import selectors
import signal
import subprocess
import sys
from time import monotonic
from uuid import uuid4

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.validation import gate_checks as checks, publication_audit as audit
from tools.validation.gate_checks import ROOT, REPORTS, require

from tools.validation.gate_contract import (
    BLOCKED, CORE, FAIL, FULL, LIMITS, PASS, PROFILES, UNKNOWN, decision, plan, publication,
    suite_digest)


class CleanupError(Exception):
    pass


def stop_group(process):
    try:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            pass
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait(timeout=2)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CleanupError from exc


def bounded(args, timeout):
    """Use a private process group. Limit even a child's unterminated output."""
    end = monotonic()+timeout
    env = dict(PATH=os.environ.get("PATH", os.defpath), PYTHONPATH="src:tests", LC_ALL="C.UTF-8")
    process = subprocess.Popen([sys.executable, *args], cwd=ROOT, start_new_session=True,
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, env=env)
    try:
        with process.stdout, selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            data = bytearray()
            while True:
                if monotonic() >= end or not selector.select(end-monotonic()):
                    raise TimeoutError
                block = os.read(process.stdout.fileno(), 8192)
                if not block:
                    break
                data.extend(block)
                require(len(data) <= 256*1024)
            return process.wait(timeout=max(0, end-monotonic())), data.decode()
    finally:
        stop_group(process)


def test_counts(output, minimum):
    total, = re.findall(r"^Ran (\d+) tests? in ", output, re.M)
    cases = re.findall(r"^(test_\w+) \(((\w+\.test_\w+)\.\w+\.\1)\) \.\.\. ok$", output, re.M)
    ids = {case for _, case, _ in cases}
    require(output.rstrip().endswith("\nOK") and int(total) == len(cases) == len(ids)
            and Counter(module for _, _, module in cases) == minimum)
    inventory = sha256("\n".join(sorted(ids)).encode()).hexdigest()
    require(inventory == suite_digest(minimum))
    return inventory


def stage(key, args, profile, name):
    start = monotonic()
    row = dict(stage=key, status=FAIL, code=None, reason="check failed")
    try:
        code, output = bounded(args, LIMITS[key])
        row["code"] = code
        if key == "publication":
            row["audit"] = publication(output, code)
            # Compare the complete transcript with a fresh bounded scan of this checkout.
            confirm, check = bounded(["-BS", "-m", "tools.validation.gate_checks", "audit"], LIMITS[key])
            row["confirmation"] = sha256(output.encode()).hexdigest()
            require(confirm == 0 and check == row["confirmation"]+"\nSIMULATION ONLY verified audit\n")
            if code:
                row.update(status=BLOCKED, reason="Dev audit findings")
                return row
        if key == "tests":
            match = re.search(r"^Ran (\d+) tests? in ", output, re.M)
            row["tests"] = int(match[1]) if match else None
            row["reason"] = "suite failed, skipped or missing tests"
            if not code:
                row["inventory"] = test_counts(output, CORE if profile == "quick" else FULL)
        if code:
            return row
        if key == "safety":
            monitor, output = output.splitlines()
            row["monitoring"] = json.loads(monitor)
        if key in ("inputs", "safety", "documents", "analysis"):
            require(output.strip() == "SIMULATION ONLY verified "+key)
        if key in ("benchmark", "verification"):
            path = REPORTS/("c3f-"+name)
            row["observed"] = checks.digest(path/"results.json")
            if row["observed"] != checks.EXPORTS["results.json"]:
                return row
            checks.science(path)
            if key == "verification":
                require(re.findall(r"^(\w+) verified · any overlap", output, re.M)
                        == ["M1", "M2", "M3", "M4", "M5", "ttl4", "resolve"])
        if key == "analysis":
            path = REPORTS/("c3g-"+name)/"analysis"
            row["analysis_manifest"] = checks.digest(path/"SHA256SUMS")
            rows = json.loads((path/"acceptance.json").read_bytes())
            require([r["id"] for r in rows] == list(range(1, 17))
                    and all(r["status"] == PASS for r in rows))
        row.update(status=PASS, reason=None)
    except KeyboardInterrupt:
        row.update(status=UNKNOWN, reason="interrupted")
    except CleanupError:
        row["reason"] = "cleanup failed"
    except (TimeoutError, subprocess.TimeoutExpired):
        row.update(status=UNKNOWN if key == "publication" else FAIL, reason="timeout")
    except Exception as exc:
        if key == "publication" or isinstance(exc, FileNotFoundError):
            row.update(status=UNKNOWN, reason="incomplete audit or missing evidence")
        elif row["code"] in (None, 0):
            row.update(status=UNKNOWN, reason="invalid or incomplete result")
    finally:
        row["seconds"] = round(monotonic()-start, 6)
    return row


def stamp():
    return datetime.now(timezone.utc).isoformat()


def encoded(obj):
    return json.dumps(obj, sort_keys=True, indent=2, allow_nan=False)+"\n"


def evidence(profile, name, rows, started, start):
    engineering, code = decision(profile, rows)
    stages = {r["stage"]: r for r in rows}
    publication_row = stages.get("publication", {"status": UNKNOWN})
    tests = stages.get("tests", {})
    verified = stages.get("verification", {})
    safety = PASS if all(stages.get(k, {}).get("status") == PASS
                         for k in ("inputs", "safety", "tests")) else UNKNOWN
    if stages.get("safety", {}).get("status") == FAIL:
        safety = FAIL
    environment = dict(python=list(sys.version_info[:3]), platform=sys.platform,
                       timezone="UTC", is_mock=True, configuration={})
    for key in checks.INPUTS:
        try:
            environment["configuration"][key] = checks.digest(ROOT/key)
        except (ValueError, OSError):
            environment["configuration"][key] = None
    if engineering == PASS and environment["configuration"] != checks.INPUTS:
        engineering, code = FAIL, 1
    summary = dict(profile=profile, run=name, is_mock=True, started=started, finished=stamp(),
                   seconds=round(monotonic()-start, 6), engineering=engineering, exit_code=code,
                   overall=BLOCKED if code == 3 else engineering, publication=publication_row["status"],
                   safety=safety, science=verified.get("status", UNKNOWN), tests=tests.get("tests"),
                   publication_authorized=False, hosted_ci=UNKNOWN,
                   unverified=[key for key, row in stages.items() if row["status"] == UNKNOWN])
    lines = ["# SIMULATION ONLY · "+name, "", f"{profile} · {summary['seconds']} s · exit {code}",
             f"Engineering {engineering} · Publication {summary['publication']} · No upload authorized",
             "", "|Stage|Status|Seconds|Reason|", "|---|---|---:|---|"]
    for row in rows:
        lines.append(f"|{row['stage']}|{row['status']}|{row['seconds']}|{row['reason'] or ''}|")
    science = dict(status=summary["science"], expected=checks.EXPORTS["results.json"],
                   observed=stages.get("benchmark", {}).get("observed"),
                   verified_exports=checks.EXPORTS if summary["science"] == PASS else None)
    files = {"summary.json": encoded(summary), "summary.md": "\n".join(lines)+"\n",
             "stages.json": encoded(rows), "environment.json": encoded(environment),
             "test-results.txt": f"SIMULATION ONLY · {tests.get('status')} · tests {summary['tests']}\n",
             "scientific-verification.json": encoded(science),
             "publication-status.json": encoded(dict(publication_row, authorized=False)),
             "safety-results.json": encoded(dict(status=safety, is_mock=True,
                 scope="local simulation", monitoring=stages.get("safety", {}).get("monitoring"),
                 access_scope="offline replay audit hooks for connect, bind, process launch and device opens",
                 command_basis="derived from simulation-only code path and mock request checks",
                 physical_commands=0 if safety == PASS else None))}
    return files, code


def manifest(files):
    return "".join(f"{sha256(files[k].encode()).hexdigest()}  {k}\n" for k in sorted(files))


def verify_package(path, files):
    expected = dict(files, SHA256SUMS=manifest(files))
    require({p.name for p in path.iterdir()} == set(expected))
    for key, body in expected.items():
        require(checks.digest(path/key, 65536) == sha256(body.encode()).hexdigest())


def save(path, files):
    for body in files.values():
        require(len(body.encode()) <= 65536 and not audit.content_issues("", body.encode()))
    for key, body in dict(files, SHA256SUMS=manifest(files)).items():
        with (path/key).open("x", encoding="utf-8") as stream:
            stream.write(body)
    verify_package(path, files)


def run(profile):
    started, start = stamp(), monotonic()
    name = "h"+uuid4().hex
    path = REPORTS/"quality-gate"/name
    require(path.resolve() == path)
    path.mkdir(mode=0o700, parents=True)
    print("SIMULATION ONLY", profile, path.relative_to(ROOT), flush=True)
    rows = []
    stopped = False
    for key, args in plan(profile, name).items():
        if stopped:
            row = dict(stage=key, status=UNKNOWN, code=None, seconds=0, reason="prerequisite incomplete")
        else:
            if key == "analysis":
                args = [*args, json.dumps(rows[:-1], allow_nan=False)]
            row = stage(key, args, profile, name)
            stopped = row["status"] not in (PASS, BLOCKED)
        rows.append(row)
        print(key, row["status"], row["seconds"], "s", row["reason"] or "", flush=True)
    files, code = evidence(profile, name, rows, started, start)
    save(path, files)
    result = json.loads(files["summary.json"])
    print("Engineering", result["engineering"], "publication", result["publication"],
          "tests", result["tests"], "elapsed", result["seconds"], "s · exit", code)
    return code


def interrupt(*_):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        "Exit 0 requested checks passed, 1 failed, 2 usage, 3 publication blocked only, "
        "4 incomplete verification, 5 cleanup or evidence error, 130 interrupted."))
    parser.add_argument("profile", choices=PROFILES, help=(
        "quick checks simulation contracts, full adds all tests, science and audit, "
        "endurance adds a continuous 1800-second loopback trial"))
    profile = parser.parse_args().profile
    signal.signal(signal.SIGTERM, interrupt)
    try:
        return run(profile)
    except KeyboardInterrupt:
        return 130
    except Exception:
        print("FAIL · unable to produce verified evidence", file=sys.stderr)
        return 5


if __name__ == "__main__":
    sys.exit(main())
