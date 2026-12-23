"""Reconcile C3-G loopback evidence offline after service shutdown."""
import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from math import ceil, isfinite
from statistics import mean, median

from babycare.core.config import ROOT, load
from babycare.fusion.engine import Engine
from babycare.simulation.generator import START, generate
from tools.validation.integrated import DURATION, NORMAL, folder, require
from tools.validation.trial_integrity import verify_trial
from babycare.core.config import unique

BENCHMARK = "edaf5eedc0ad162ecd9092fa624dff267c422b4fa66ba0c16abd3ec5fc2ef5ba"
CONFIG = "cb8df34e41d0d2721d65ef25e5447ba560697525dce7579a2a431c99ec0d1234"
LIMITS = dict(ids=1024, poses=16, whimpers=2, alerts=12, timeline=12)


def checksum(path):
    require(path.is_file() and not path.is_symlink(), "invalid evidence file")
    return sha256(path.read_bytes()).hexdigest()


def science(name):
    require(type(name) is str and name.isascii() and name.isalnum(), "invalid benchmark run")
    path = ROOT/"runtime/reports"/("c3f-"+name)
    require(path.resolve() == path, "unexpected link")
    from tools.validation.gate_contract import EXPORTS
    return (checksum(path/"results.json") == BENCHMARK
            and set(p.name for p in path.iterdir()) == set(EXPORTS)
            and all(checksum(path/name) == pin for name, pin in EXPORTS.items()))


def read(path, name):
    with (path / (name+".csv")).open() as stream:
        return list(csv.DictReader(stream))


def intervals_ms(starts):
    return [1000*(b-a) for a, b in zip(starts, starts[1:])]


def stats(series):
    values = sorted(series)
    n = len(values)
    require(n and all(isfinite(x) and x >= 0 for x in values), "invalid or empty samples")
    return dict(n=n, mean=mean(values), median=median(values), p95=values[ceil(n*.95)-1],
                p99=values[ceil(n*.99)-1], maximum=values[-1])


def reference(ticks, normal, schedule=None):
    """No TCP, retries, dashboard, driver or instrumented generator."""
    hashes = {k: sha256() for k in ("decisions", "effects", "snapshots")}
    totals = Counter()

    def add(key, obj):
        hashes[key].update(json.dumps(obj, sort_keys=True).encode()+b"\n")

    def record(row):
        totals["decisions"] += 1
        totals["starts"] += row["request_emitted"]
        add("decisions", row)

    engine = Engine(load(), record, required_log=True)
    request = engine.robot.request

    def trace(now, proposal, mock):
        result = request(now, proposal, mock)
        totals["calls"] += 1
        add("effects", [now, proposal, result])
        return result

    engine.robot.request = trace
    for tick in range(ticks):
        now = START+tick
        phase = "normal" if tick < normal else "fault"
        for event in generate(tick, engine.config):
            totals[phase+"_generated"] += 1
            module = event["source"]["module"]
            if phase == "fault":
                if module == "pose" and tick % 120 in (50, 51):
                    connected = tick % 120 == 51
                    engine.set_connected("pose", connected, now)
                    if not connected:
                        totals["omitted"] += 1
                        continue
                if module == "audio" and tick % 120 == 42:
                    event["confidence"] = .2
            result = engine.ingest(event, now)
            require(result in ("accepted", "heartbeat"), "reference admission")
            totals[result] += 1
            totals[phase+"_admitted"] += 1
        state = engine.snapshot(now)
        add("snapshots", state)
        if schedule is not None:
            schedule.append(dict(count=state["count"], accepted=totals["accepted"]+totals["heartbeat"],
                                 state=state["state"], audio=state["workers"]["audio"]["state"],
                                 pose=state["workers"]["pose"]["state"]))
    return dict(totals), {k: v.hexdigest() for k, v in hashes.items()}


def accounting(run, expected):
    counts, client, server = run["counts"], run["client"], run["server"]
    losses = {k: counts[k+"_generated"]-counts[k+"_admitted"] for k in ("normal", "fault")}
    require(losses["fault"] == counts["omitted"] == expected["omitted"], "loss mismatch")
    for field in ("accepted", "heartbeat"):
        require(server[field] == expected[field], "unexpected admissions")
    require(counts["observations"] == server["accepted"]+counts["omitted"]
            and counts["contacts"] == server["heartbeat"], "event totals")
    require(counts["normal_generated"] == expected["normal_generated"]
            and counts["fault_generated"] == expected["fault_generated"], "schedule mismatch")
    return dict(normal_unexpected=losses["normal"], intentional=counts["omitted"],
                unexpected=counts.get("unexpected", 0), attempts=client["attempts"],
                generated=counts["observations"]+counts["contacts"],
                admitted=server["accepted"]+server["heartbeat"],
                rejected=sum(server.values())-server["accepted"]-server["heartbeat"])


def check_readers(run, rows, readers):
    origin, end = run["origin"], run["origin"]+run["elapsed"]
    published = {run["initial"], *(r["digest"] for r in rows)}
    checks = []
    for group in readers:
        times = [float(r["start"]) for r in group]
        checks.append(dict(n=len(group), first=times[0]-origin, last=times[-1]-origin,
                           max_gap=max(b-a for a, b in zip(times, times[1:])),
                           spans=times[0] <= origin and times[-1] >= end-1.1,
                           errors=sum(r["ok"] != "1" or r["digest"] not in published for r in group)))
    return checks


def fault_checks(rows, normal):
    checks = []
    for base in range(0, len(rows), 120):
        cycle = rows[base:base+120]
        tests = {"timeout": cycle[100]["audio"] == "timed_out",
                 "recovery": cycle[108]["audio"] == "running",
                 "vision_gap": cycle[42]["state"] == "ATTENTION_REQUIRED"}
        if base >= normal:
            tests["vision_gap"] = cycle[42]["state"] == "EVIDENCE_UNCERTAIN"
            for offset in (9, 12):
                tests[f"lost_ack_{offset}"] = all(
                    int(cycle[offset][key]) == int(cycle[offset-1][key])+1
                    for key in ("retries", "duplicates", "uncertain"))
            tests.update(disconnect=cycle[50]["pose"] == "disconnected",
                         reconnect=cycle[51]["pose"] == "running")
        checks.append(dict(base=base, checks=tests))
    return checks


def analyze(path):
    run = json.loads((path/"run.json").read_text(), object_pairs_hook=unique)
    files = ("timeline.csv", "reader0.csv", "reader1.csv", "latency.csv", "resources.csv")
    require(run["files"] == {key: checksum(path/key) for key in files}
            and run["seed"] == load()["seed"], "raw manifest")
    require(run["is_mock"] is True and run["ticks"] == 1800 and run["normal"] == 600
            and run["config"] == CONFIG == checksum(ROOT/"configs/simulation.json"), "invalid protocol")
    rows = read(path, "timeline")
    require([int(r["tick"]) for r in rows] == list(range(1800)), "incomplete ticks")
    schedule = []
    expected, hashes = reference(DURATION, NORMAL, schedule)
    readers = [read(path, "reader0"), read(path, "reader1")]
    latency = read(path, "latency")
    integrity = verify_trial(run, rows, readers, latency, read(path, "resources"), schedule)
    events = accounting(run, expected)
    require(int(rows[-1]["count"]) == run["counts"]["decisions"]
            and int(rows[-1]["accepted"]) == events["admitted"], "timeline totals")
    series = defaultdict(list)
    origin = run["origin"]
    server = {}
    for item in latency:
        if float(item["start"]) < origin:
            continue
        series[item["kind"]].append(float(item["ms"]))
        if item["kind"] == "http_server":
            server[item["id"]] = item
    checks = check_readers(run, rows, readers)
    slow = [float(r["start"]) for r in rows[660::120]]
    outliers = []
    for i, reader in enumerate(readers):
        for r in reader:
            t, ms = float(r["start"]), float(r["ms"])
            if t < origin:
                continue
            series["http_client"].append(ms)
            series[f"reader{i}"].append(ms)
            near = any(s <= t < s+0.36 for s in slow)
            series["http_near_hold" if near else "http_other"].append(ms)
            if r["id"] in server:
                match = server[r["id"]]
                outliers.append(dict(reader=i, elapsed=t-origin, ms=ms, scheduled=near,
                                     handler_ms=float(match["ms"]),
                                     to_handler_ms=1000*(float(match["start"])-t)))
    starts = [float(r["start"]) for r in rows]
    series["tick_intervals"] = intervals_ms(starts)
    for name, first, last in (("audio_recovery", 100, 108), ("pose_recovery", 50, 51)):
        series[name] = [(starts[b+last]-starts[b+first])*1000
                        for b in range(0 if first == 100 else 600, 1800, 120)]
    series["shutdown"] = [run["shutdown"]*1000]
    timings = {k: stats(v) for k, v in series.items()}
    for key, n in dict(presentation=1800, internal=events["attempts"], decode=events["attempts"],
                       tcp=events["admitted"]).items():
        require(len(series[key]) == n, "missing latency rows: "+key)
    samples = [r for r in read(path, "resources") if r["phase"] == "running"]
    require([int(r["tick"]) for r in samples] == list(range(60, 1801, 60)), "missing samples")
    rss = [int(r["rss_kib"]) for r in samples]
    usage = dict(cpu_percent=100*run["cpu"]/run["elapsed"], warm_kib=rss[4], final_kib=rss[-1],
                 growth_kib=rss[-1]-rss[4], max_growth_kib=max(rss[4:])-rss[4],
                 combined_peak_kib=max(int(r["reader_rss_kib"])+int(r["rss_kib"]) for r in samples))
    result = dict(run=run, integrity=integrity, timings=timings, usage=usage, accounting=events, readers=checks,
                  matched_http=len(outliers), faults=fault_checks(rows, 600),
                  largest=sorted(outliers, key=lambda x: -x["ms"])[:12],
                  traces_match=hashes == run["traces"], expected=expected)
    return result, samples, series


def criteria(report, review):
    run, usage = report["run"], report["usage"]
    metrics = report["timings"]["internal"]
    counts = run["counts"]
    clean = (run["reader_exit"] == 0 and run["closed"]["peers"] == 0 and run["listeners_closed"]
             and all(run["closed"][k] == run["baseline"][k] for k in ("threads", "fds", "sockets")))
    def checked(key):
        return review.get(key) if type(review.get(key)) is bool else None
    tests = [
        ("Uninterrupted 1800 s", run["elapsed"] >= 1800 and run["ticks"] == 1800),
        ("Normal unique events", report["accounting"]["normal_unexpected"] == 0),
        ("No duplicate effects", report["traces_match"] and all(
            counts[k] == report["expected"][k] for k in ("calls", "starts", "decisions"))),
        ("Internal P95 <10 ms", metrics["p95"] < 10),
        ("Internal P99 <25 ms", metrics["p99"] < 25),
        ("RSS growth at most 5 MiB", usage["max_growth_kib"] <= 5120),
        ("CPU below 5% of one core", usage["cpu_percent"] < 5),
        ("Controlled shutdown <5 s", clean and run["shutdown"] < 5 and run["robot"] == "IDLE"),
        ("Two concurrent HTTP readers", len(report["readers"]) == 2 and
         all(r["spans"] for r in report["readers"])),
        ("Bounded resources", clean and run["peer_peak"] <= 8 and
         all(run["peak"][k] <= n for k, n in LIMITS.items()) and checked("resources")),
        ("Expected recovery", all(all(r["checks"].values()) for r in report["faults"])
         and run["client"]["retries"] == run["client"]["uncertain"] == run["server"]["duplicate"] == 20
         and counts["partial_http"] == 10
         and report["accounting"]["unexpected"] == 0 and checked("fixtures")),
        ("Consistent snapshots", all(r["errors"] == 0 for r in report["readers"])
         and report["matched_http"] == report["timings"]["http_client"]["n"]),
        ("Zero physical commands", run["physical"] == "BLOCKED" and checked("safety") and checked("commands")),
        ("No prohibited access", checked("access")),
        ("Full regression suite", checked("suite")),
        ("Frozen C3-F digest", checked("benchmark"))
    ]
    return [dict(id=i, name=label, status={True: "PASS", False: "FAIL", None: "NOT VERIFIED"}[v])
            for i, (label, v) in enumerate(tests, 1)]


def plot(report, samples, series):
    from html import escape
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="1180" height="1540" viewBox="0 0 1180 1540">',
             '<rect width="100%" height="100%" fill="#f3f6fa"/>',
             '<g font-family="sans-serif" fill="#163146" font-size="15">']

    def label(x, y, value, size=15):
        parts.append(f'<text x="{x}" y="{y}" font-size="{size}">{escape(str(value))}</text>')

    def line(x1, y1, x2, y2, color="#ccd6df", width=1):
        parts.append(f'<path d="M{x1} {y1}L{x2} {y2}" stroke="{color}" stroke-width="{width}"/>')

    label(44, 49, "SIMULATION ONLY   /   C3-G   /   Integrated endurance", 26)
    label(44, 80, "Running samples at 60 s intervals. Fault injection starts at 600 s. Clocks use monotonic elapsed seconds.")
    times = [float(s["elapsed"]) for s in samples]
    cpu, last, before = [], 0, 0
    for t, s in zip(times, samples):
        value = float(s["cpu"])
        cpu.append(100*(value-last)/(t-before))
        before, last = t, value
    for left, name, values in ((100, "Current RSS · MiB", [int(s["rss_kib"])/1024 for s in samples]),
                               (674, "CPU · % of one logical core", cpu)):
        label(left, 130, name, 19)
        low, high = min(values)-.05, max(values)+.05
        for i in range(5):
            y = 160+i*40
            label(left-64, y+5, f"{high-i*(high-low)/4:.3f}")
            line(left, y, left+440, y)
        for t in (0, 300, 600, 1200, 1800):
            x = left+440*t/1800
            label(x-10, 345, t)
            if t == 600:
                line(x, 160, x, 320, "#b34624", 2)
        points = " ".join(f"{left+440*t/1800},{320-160*(v-low)/(high-low)}" for t, v in zip(times, values))
        parts.append(f'<polyline points="{points}" stroke="#087467" stroke-width="3" fill="none"/>')
    label(44, 405, "Latency distributions · milliseconds · counts per interval", 20)
    bins = [.1, .25, .5, 1, 2, 5, 10, 25, 100, 250, float("inf")]
    for col, key in enumerate(("internal", "tcp", "http_client")):
        x = 44+col*370
        label(x, 443, f"{key}   n = {len(series[key])}", 18)
        previous = -1
        for i, right in enumerate(bins):
            n = sum(previous < v <= right for v in series[key])
            y = 476+24*i
            label(x, y, f"({max(previous,0)}, {right}]".replace("(0,", "[0,") if i < 10 else ">250")
            line(x+108, y-5, x+108+175*n/len(series[key]), y-5, "#20598b", 12)
            label(x+295, y, n)
            previous = right
    label(44, 784, "Scheduled faults and observed worker transitions · seconds", 20)
    for i, (title, offset, first, length) in enumerate((
            ("Audio timeout → fresh", 100, 0, 8), ("Dropped ACKs", 9, 600, 3),
            ("Weak audio", 42, 600, 1), ("Pose disconnect", 50, 600, 1), ("Partial request", 60, 600, .35))):
        y = 818+i*30
        label(44, y, title)
        line(265, y-5, 1115, y-5)
        for t in range(first+offset, 1800, 120):
            x = 265+t*850/1800
            line(x, y-5, x+max(2, length*850/1800), y-5, "#ac4921", 13)
    for t in range(0, 1801, 300):
        label(254+t*850/1800, 968, t)
    label(44, 1018, "Event accounting · linear scale", 20)
    for i, k in enumerate(("generated", "admitted", "rejected", "intentional", "unexpected")):
        n = report["accounting"][k]
        y = 1055+26*i
        label(44, y, k)
        line(190, y-6, 190+n*800/report["accounting"]["generated"], y-6, "#087467", 14)
        label(1020, y, n)
    label(44, 1216, "Acceptance criteria", 20)
    for i, item in enumerate(report["acceptance"]):
        x, y = 44+565*(i//8), 1255+32*(i % 8)
        color = {"PASS": "#087467", "FAIL": "#b4311f", "NOT VERIFIED": "#a77014"}[item["status"]]
        line(x, y-6, x+12, y-6, color, 12)
        label(x+22, y, f"{i+1}. {item['name']}   ·   {item['status']}")
    return "\n".join(parts+["</g></svg>"])


def markdown(report):
    run, usage = report["run"], report["usage"]
    lines = ["# C3-G integrated validation · SIMULATION ONLY", "",
             f"Elapsed {run['elapsed']:.6f} s. Process CPU {usage['cpu_percent']:.4f}% of one core. "
             f"RSS change from minute five {usage['growth_kib']} KiB. "
             f"Maximum sampled growth {usage['max_growth_kib']} KiB.", "",
             "|Scope (ms)|n|Mean|Median|P95|P99|Max|", "|---|---:|---:|---:|---:|---:|---:|"]
    for k, s in report["timings"].items():
        lines.append(f"|{k}|{s['n']}|"+"|".join(f"{s[field]:.6f}" for field in
                     ("mean", "median", "p95", "p99", "maximum"))+"|")
    lines += ["", "|Criterion|Status|", "|---|---|"]
    for item in report["acceptance"]:
        lines.append(f"|{item['id']}. {item['name']}|{item['status']}|")
    return "\n".join(lines)+"\n"


def manifest(path):
    files = sorted(p for p in path.iterdir() if p.name != "SHA256SUMS")
    return "".join(f"{checksum(p)}  {p.name}\n" for p in files)


def export(path, report, samples, series, review):
    dest = path/"analysis"
    dest.mkdir()
    review = dict(review)
    review["benchmark"] = science(review["benchmark_run"]) if "benchmark_run" in review else None
    report["acceptance"] = criteria(report, review)
    report["raw_sha256"] = {p.name: checksum(p) for p in path.iterdir() if p != dest}
    for key in ("acceptance", "faults", "summary"):
        value = report if key == "summary" else report[key]
        (dest/(key+".json")).write_text(json.dumps(value, indent=2, allow_nan=False))
    (dest/"summary.md").write_text(markdown(report))
    (dest/"validation.svg").write_text(plot(report, samples, series))
    (dest/"SHA256SUMS").write_text(manifest(dest))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--reviewed", action="store_true", help="read local review.json for independent checks")
    args = parser.parse_args()
    path = folder(args.name)
    review = json.loads((path/"review.json").read_text()) if args.reviewed else {}
    report, samples, series = analyze(path)
    export(path, report, samples, series, review)
    print(markdown(report))
