"""Reconcile protocol-v2 measurements before computing any acceptance result."""
from collections import Counter
from datetime import datetime
import json
from math import isfinite
import re

from babycare.core.events import utc
from babycare.simulation.generator import START
from tools.validation.integrated import DURATION, NORMAL, READERS, protocol, require


def number(value):
    return type(value) in (float, int) and isfinite(value) and value >= 0


def verify_http(run, rows, readers, handlers, *, historical=False):
    origin = run["origin"]
    require(len(readers) == READERS, "reader count")
    server = {}
    slow = []
    for item in handlers:
        key = item["id"]
        if key == "slow":
            slow.append(int(float(item["start"])-origin))
        else:
            require(key and key not in server, "duplicate handler")
            server[key] = float(item["start"])
    require(slow == list(range(NORMAL+60, len(rows), 120)), "slow handler schedule")
    for index, group in enumerate(readers):
        require(len(group) == len(rows)+1, "reader coverage")
        for tick, item in enumerate(group, -1):
            key = item["id"]
            start, ms = float(item["start"]), float(item["ms"])
            require((key.startswith(f"{index}-") if historical else key == f"{index}-{tick}")
                    and key in server and item["ok"] == "1", "reader identity or status")
            finish = start+ms/1000
            require(number(ms) and start <= server.pop(key) <= finish, "HTTP join")
            if tick < 0:
                require(origin-5 <= start <= finish <= origin, "bootstrap window")
                digest = run["initial"]
            else:
                delta = start-origin-tick
                require(0 <= delta < 1 and finish <= origin+tick+1
                        and (historical or .219 <= delta < .75), "reader window")
                digest = rows[tick]["digest"]
            require(item["digest"] == digest and item["clock"] == utc(START+max(tick, 0)),
                    "wrong snapshot")
    require(not server, "unmatched handlers")


def verify_resources(run, samples, ticks):
    schedule = [("startup", 0), ("ready", 0)] + [
        ("running", n) for n in range(60, ticks+1, 60)] + [("closed", ticks)]
    require([(r["phase"], int(r["tick"])) for r in samples] == schedule, "resource grid")
    previous = 0
    for row in samples:
        phase = row["phase"]
        elapsed, cpu = float(row["elapsed"]), float(row["cpu"])
        require(number(elapsed) and number(cpu), "resource clocks")
        for key in "rss_kib peak_kib threads fds sockets peers ids poses timeline whimpers alerts".split():
            require(int(row[key]) >= int(key in ("rss_kib", "peak_kib", "threads", "fds")), key)
        if phase in ("startup", "closed"):
            saved = run["closed" if phase == "closed" else "baseline"]
            require({k: "" if v is None else str(v) for k, v in saved.items()} == row, phase)
        else:
            require(int(row["reader_rss_kib"]) > 0 and int(row["tick"]) <= elapsed < int(row["tick"])+1,
                    "resource window")
        if phase != "startup":
            require(cpu >= previous, "CPU progression")
            previous = cpu
    require(float(samples[-2]["cpu"]) <= run["cpu"] <= previous
            and float(samples[-2]["elapsed"]) <= run["elapsed"]
            and 0 <= elapsed-run["elapsed"]-run["shutdown"] < 1, "shutdown clocks")


def verify_faults(injections, ticks, normal):
    expected = [n for n in range(normal, ticks) if n % 120 in (30, 60, 61)]
    require([item["tick"] for item in injections] == expected, "injection coverage")
    for item in injections:
        tick = item["tick"]
        if tick % 120 == 30:
            require(item["before"] == 4+4*((tick-normal)//120)
                    and item["after"] == item["before"]+1, "producer reconnect")
        elif tick % 120 == 60:
            require(.35 <= item["completed_s"] < 1, "slow hold")
        else:
            require(item["interrupted"] is True, "interruption")


def verify_trial(run, rows, readers, latency, samples, schedule):
    spec = protocol(DURATION, NORMAL)
    require(json.dumps(run["protocol"], sort_keys=True) == json.dumps(spec, sort_keys=True)
            and run["ticks"] == len(rows) == DURATION and run["normal"] == NORMAL,
            "protocol mismatch")
    for key in ("counts", "client", "server", "peak"):
        require(all(type(v) is int and v >= 0 for v in run[key].values()), key)
    require(all(number(run[k]) for k in ("elapsed", "origin", "cpu", "shutdown"))
            and DURATION <= run["elapsed"] < DURATION+1 and run["shutdown"] > 0, "duration")
    wall = datetime.fromisoformat(run["end"])-datetime.fromisoformat(run["start"])
    require(abs(wall.total_seconds()-run["elapsed"]) < 1, "wall time mismatch")
    require(run["retiring"] == "SIMULATED_LULLABY" and run["robot"] == "IDLE"
            and run["simulator_closed"] is True and run["listeners_closed"] is True
            and type(run["reader_exit"]) is int and run["reader_exit"] == 0, "shutdown evidence")
    require(all(number(run["readers"][k]) for k in ("threads", "sockets", "fds", "rss_kib", "cpu_s"))
            and run["readers"]["rss_kib"] > 0, "reader shutdown")
    verify_resources(run, samples, DURATION)
    verify_faults(run["injections"], DURATION, NORMAL)
    verify_http(run, rows, readers, [r for r in latency if r["kind"] == "http_server"])
    digests = {run["initial"], *(r["digest"] for r in rows)}
    require(len(digests) == DURATION+1 and all(re.fullmatch("[a-f0-9]{64}", d) for d in digests),
            "publication identities")
    previous = 0
    retries = 0
    expected = Counter()
    for tick, row in enumerate(rows):
        offset = tick % 120 if tick >= NORMAL else None
        retries += int(offset in (9, 12))
        target = schedule[tick]
        require(0 <= float(row["start"])-run["origin"]-tick < .75
                and all(str(v) == row[k] for k, v in target.items())
                and all(int(row[k]) == retries for k in ("duplicates", "retries", "uncertain")),
                "tick accounting")
        count = target["accepted"]-previous
        previous = target["accepted"]
        expected["tcp", tick] = count
        expected["internal", tick] = expected["decode", tick] = count+int(offset in (9, 12))
        expected["presentation", tick] = 1
        expected["decision", tick] = 1+target["count"]-(schedule[tick-1]["count"] if tick else 0)
        expected["decision", tick] += int(target["state"] == "SIMULATED_LULLABY_REQUEST")
        expected["json", tick] = READERS+int(offset == 60)
    observed = Counter()
    for item in latency:
        kind, start = item["kind"], float(item["start"])
        require(number(start) and number(float(item["ms"])), "invalid timing")
        if kind == "http_server":
            continue
        if start < run["origin"]:
            observed[kind, -1] += 1
            continue
        tick = int(start-run["origin"])
        require(item["id"] == (str(tick) if kind == "tcp" else ""), "timing identity")
        observed[kind, tick] += 1
    expected["decision", -1] = 1
    expected["json", -1] = READERS
    require(observed == expected and len(latency) == len({(r["kind"], r["start"]) for r in latency}),
            "timing coverage")
    require(run["client"]["attempts"] == previous+retries and run["client"]["connections"] ==
            1+4*((DURATION-NORMAL)//120), "transport totals")
    client, server = run["client"], run["server"]
    require(server == dict(accepted=schedule[-1]["count"], heartbeat=previous-schedule[-1]["count"],
                           duplicate=retries) and client["accepted"] == server["accepted"]-retries
            and client["heartbeat"] == server["heartbeat"] and client["duplicate"] == retries//2
            and client["errors"] == 3*retries//2 and not client.get("timeouts"), "ACK accounting")
    return dict(expected=spec["timed_http"], observed=sum(len(g)-1 for g in readers),
                verified_ticks=len(rows), resource_samples=len(samples), injections=len(run["injections"]))
