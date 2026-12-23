"""SIMULATION ONLY. C3-G paced integration driver. See decision 0010."""
import argparse
from collections import Counter
from contextlib import ExitStack, closing, contextmanager
import csv
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path
from resource import getrusage, RUSAGE_SELF
import selectors
import socket
import subprocess
import sys
from threading import Barrier, Lock, Thread
from time import monotonic, process_time, sleep
from types import SimpleNamespace
from unittest.mock import patch

from babycare import cli
from babycare.core.config import HOST, ROOT, load
from babycare.dashboard import server
from babycare.dashboard.telemetry import Presentation, resources
from babycare.fusion.engine import Engine
from babycare.simulation.generator import START, generate
from babycare.transport import server as wire
from babycare.transport.client import Client


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def stamp():
    return datetime.now(timezone.utc).isoformat()


def folder(name):
    require(name.isascii() and name.isalnum(), "use alphanumeric run names")
    path = ROOT / "runtime/reports" / ("c3g-"+name)
    require(path.resolve() == path, "unexpected link")
    return path


def fault(tick, normal):
    return tick % 120 if tick >= normal else None


def scheduled(tick, config, normal):
    for event in generate(tick, config):
        if fault(tick, normal) == 42 and event["source"]["module"] == "audio":
            event["confidence"] = .2
        yield event


def digest(obj):
    return sha256(json.dumps(obj).encode()).hexdigest()


def consistent(s):
    return (s["is_mock"] is True and s["physical"] == "BLOCKED"
            and len(s["alerts"]) <= 12 and len(s["timeline"]) <= 12
            and s["visible"] == (s["evidence"]["vision"] == "supported")
            and s["degraded"] == any(v != "ok" for v in s["health"].values())
            and all(s["health"][k] != "ok" or w["state"] == "running"
                    for k, w in s["workers"].items())
            and s["transport"]["accepted"] >= s["count"]
            and s["transport"]["peers"] <= 8
            and (s["alerts"][-1]["active"] if s["alerts"] else False)
            == (s["state"] == "ATTENTION_REQUIRED"))


READERS = 2
DURATION = 1800
NORMAL = 600


def protocol(duration, normal):
    return dict(version=2, ticks=duration, normal=normal, readers=READERS,
                timed_http=duration*READERS, interval_s=1, phase_s=.22)


@contextmanager
def supervised(process, settings):
    try:
        print(json.dumps(settings), file=process.stdin, flush=True)
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            require(selector.select(5) and process.stdout.readline().strip() == "ready", "reader launch")
        yield process
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=3)
        process.stdout.close()
        process.stdin.close()


def readers(path, port):
    ready = Barrier(READERS+1, timeout=5)
    begin_run = Barrier(READERS+1, timeout=5)

    def poll(index):
        previous = ""
        with (path / f"reader{index}.csv").open("x", buffering=1) as f:
            writer = csv.writer(f)
            writer.writerow(["id", "start", "ms", "clock", "digest", "ok"])
            for tick in range(-1, duration):
                if tick == 0:
                    ready.wait()
                    begin_run.wait()
                if tick >= 0:
                    sleep(max(0, origin+tick+phase-monotonic()))
                request_id = f"{index}-{tick}"
                begin = monotonic()
                try:
                    with closing(HTTPConnection(HOST, port, timeout=2.5)) as http:
                        http.request("GET", "/state", headers={"X-Probe": request_id})
                        response = http.getresponse()
                        body = response.read()
                        ms = (monotonic()-begin)*1000
                    state = json.loads(body)
                    ok = response.status == 200 and consistent(state) and state["clock"] >= previous
                    previous = state["clock"]
                    writer.writerow([request_id, begin, ms, previous, sha256(body).hexdigest(), int(ok)])
                except Exception as exc:
                    writer.writerow([request_id, begin, (monotonic()-begin)*1000, "", type(exc).__name__, 0])

    duration, phase = json.loads(sys.stdin.readline())
    threads = [Thread(target=poll, args=(i,)) for i in range(READERS)]
    for thread in threads:
        thread.start()
    ready.wait()
    print("ready", flush=True)
    origin = float(sys.stdin.readline())
    begin_run.wait()
    sys.stdin.readline()
    for thread in threads:
        thread.join()
    print(json.dumps(dict(cpu_s=process_time(), **resources())), flush=True)


class Tap(wire.Loopback):
    drop = 0

    def reply(self, peer, data):
        if self.drop:
            self.drop -= 1
            raise ConnectionResetError
        super().reply(peer, data)


def execute(path, duration, normal, files):
    def writer(name, fields):
        handle = files.enter_context((path/name).open("x", buffering=1))
        output = csv.writer(handle)
        output.writerow(fields.split())
        return output.writerow

    write_latency = writer("latency.csv", "kind start ms id")
    latency_lock = Lock()

    def latency(row):
        with latency_lock:
            write_latency(row)

    timeline = writer("timeline.csv", "tick start digest state audio pose count accepted retries duplicates uncertain")
    samples = writer("resources.csv", "phase tick elapsed cpu rss_kib peak_kib threads fds sockets peers ids poses timeline whimpers alerts reader_rss_kib")
    counts = Counter()
    traces = {k: sha256() for k in ("decisions", "effects", "snapshots")}

    def record(key, value):
        traces[key].update(json.dumps(value, sort_keys=True).encode()+b"\n")

    def log(row):
        require(row["is_mock"] is True, "non-mock decision")
        counts["decisions"] += 1
        counts["starts"] += row["request_emitted"]
        record("decisions", row)

    def timed(kind, fn):
        def measured(*args, **kwargs):
            before = monotonic()
            try:
                return fn(*args, **kwargs)
            finally:
                latency([kind, before, (monotonic()-before)*1000, ""])
        return measured

    engine = Engine(load(), log, required_log=True)
    original = engine.robot.request

    def observe(now, proposal, is_mock):
        require(is_mock is True and proposal == "simulate_lullaby", "unexpected action")
        counts["calls"] += 1
        result = original(now, proposal, is_mock)
        record("effects", [now, proposal, result])
        return result

    engine.robot.request = observe
    engine._decide = timed("decision", engine._decide)
    driver = cli.LiveDriver(engine)
    display = Presentation()
    present = timed("presentation", display.live)
    maxima = Counter()

    def sample(phase, ticks, peers=0, child=None):
        other = None
        if child:
            with open(f"/proc/{child.pid}/smaps_rollup") as f:
                other = next(int(line.split()[1]) for line in f if line.startswith("Rss:"))
        r = resources()
        row = dict(phase=phase, tick=ticks, elapsed=monotonic()-start, cpu=process_time()-cpu,
                   rss_kib=r["rss_kib"], peak_kib=getrusage(RUSAGE_SELF).ru_maxrss,
                   threads=r["threads"], fds=r["fds"], sockets=r["sockets"], peers=peers,
                   **sizes(), reader_rss_kib=other)
        samples(row.values())
        print(phase, ticks, round(row["elapsed"], 3), row["rss_kib"], flush=True)
        return row

    def sizes():
        return dict(ids=len(engine.sensors.ids), poses=len(engine.sensors.poses),
                    timeline=len(engine.timeline), whimpers=len(engine.whimpers), alerts=len(display.alerts))

    class Producer(Client):
        def send(self, event):
            module = event["source"]["module"]
            group = "normal" if tick < normal else "fault"
            counts[group+"_generated"] += 1
            heartbeat = event["event_type"] == "system.heartbeat"
            counts["contacts" if heartbeat else "observations"] += 1
            offset = fault(tick, normal)
            if module == "pose" and offset == 50:
                counts["omitted"] += 1
                raise ConnectionError("scheduled interruption")
            tcp.drop = {9: 1, 12: 2}.get(offset, 0) if module == "audio" else 0
            before = monotonic()
            try:
                return super().send(event)
            finally:
                latency(["tcp", before, (monotonic()-before)*1000, tick])
                counts[group+"_admitted"] += driver.admitted
                if not driver.admitted:
                    counts["unexpected"] += 1

    class Measured(server.Dashboard):
        def do_GET(self):
            before = monotonic()
            super().do_GET()
            latency(["http_server", before, (monotonic()-before)*1000, self.headers.get("X-Probe")])

    start, cpu = monotonic(), process_time()
    baseline = sample("startup", 0)
    with ExitStack() as stack:
        stack.enter_context(closing(engine.robot))
        stack.enter_context(patch.object(cli, "generate", lambda t, c: scheduled(t, c, normal)))
        stack.enter_context(patch.object(wire, "decode", timed("decode", wire.decode)))
        stack.enter_context(patch.object(server, "json", SimpleNamespace(dumps=timed("json", json.dumps))))
        tcp = stack.enter_context(cli.serving(Tap(timed("internal", driver.accept))))
        client = stack.enter_context(closing(Producer(tcp.server_address[1])))
        initial = display.live(driver, engine.snapshot(START), tcp, client)
        web = server.LocalHTTP(0, initial)
        web.RequestHandlerClass = Measured
        stack.enter_context(cli.serving(web))
        injections = []
        settings = [duration, protocol(duration, normal)["phase_s"]]
        process = subprocess.Popen(
            [sys.executable, "-BS", __file__, path.name[4:], "--reader", str(web.server_port)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        child = stack.enter_context(supervised(process, settings))
        start_utc, start, cpu = stamp(), monotonic(), process_time()
        print(start, file=child.stdin, flush=True)
        sample("ready", 0, child=child)
        for tick in range(duration):
            before = monotonic()
            offset = fault(tick, normal)
            if offset == 30:
                previous = client.stats["connections"]
                require(client.sock is not None, "missing connection")
                client.close()
            state = driver.step(tcp, client, tick)
            if offset == 30:
                injections.append(dict(tick=tick, before=previous, after=client.stats["connections"]))
            frame = present(driver, state, tcp, client)
            require(consistent(frame), "inconsistent or unsafe snapshot")
            web.snapshot = frame
            record("snapshots", state)
            link = frame["transport"]
            timeline([tick, before, digest(frame), frame["state"], frame["workers"]["audio"]["state"],
                      frame["workers"]["pose"]["state"], frame["count"], link["accepted"],
                      link["retries"], link["duplicates"], link["uncertain"]])
            for key, value in dict(**sizes(), **{k: frame["performance"][k] for k in
                                   ("threads", "fds", "sockets")}).items():
                maxima[key] = max(maxima[key], value)
            if offset == 60:
                hold = monotonic()
                with socket.create_connection(web.server_address, timeout=2) as slow:
                    slow.sendall(b"GET /state HTTP/1.0\r\nX-Probe: slow")
                    sleep(.35)
                    slow.sendall(b"\r\n\r\n")
                    with slow.makefile("rb") as response:
                        require(response.readline(128).startswith(b"HTTP/1.0 200 "), "slow response")
                        while response.read(32768):
                            pass
                counts["partial_http"] += 1
                injections.append(dict(tick=tick, completed_s=monotonic()-hold))
            if offset == 61:
                with socket.create_connection(web.server_address, timeout=2) as partial:
                    partial.sendall(b"GET /state HTTP/1.0\r\n")
                    partial.shutdown(socket.SHUT_WR)
                    require(partial.recv(1) == b"", "unexpected partial response")
                injections.append(dict(tick=tick, interrupted=True))
            sleep(max(0, start+tick+1-monotonic()))
            if (tick+1) % 60 == 0 or tick+1 == duration:
                sample("running", tick+1, len(tcp.peers), child)
        end, elapsed_cpu, end_utc = monotonic(), process_time()-cpu, stamp()
        # Outside the decision trace and timed window. Exercise active retirement.
        require(duration != DURATION or original(START+duration, "simulate_lullaby", True)
                == "SIMULATED_LULLABY_REQUEST", "timer setup")
        retiring = engine.robot.state(START+duration)
        result, _ = child.communicate("\n", timeout=4)
        require(child.returncode == 0, "reader shutdown")
    shutdown = monotonic()-end
    closed = sample("closed", duration, len(tcp.peers))
    return dict(is_mock=True, ticks=duration, normal=normal, seed=engine.config["seed"],
                config=sha256((ROOT/"configs/simulation.json").read_bytes()).hexdigest(),
                start=start_utc, end=end_utc, origin=start, elapsed=end-start, cpu=elapsed_cpu,
                shutdown=shutdown, baseline=baseline, closed=closed, peak=dict(maxima),
                readers=json.loads(result), reader_exit=child.returncode,
                listeners_closed=tcp.fileno() == web.fileno() == -1,
                protocol=protocol(duration, normal), injections=injections, retiring=retiring,
                last_robot=state["robot"], robot=engine.robot.state(START+duration-1),
                simulator_closed=engine.robot.closed, http_peak=web.high_water,
                http_overloads=web.overloads, http_errors=web.errors, http_remaining=len(web.peers),
                physical=state["physical"], peer_peak=tcp.high_water,
                initial=digest(initial), counts=dict(counts), client=dict(client.stats),
                server=dict(tcp.stats), traces={k: v.hexdigest() for k, v in traces.items()})



if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--reader", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    target = folder(args.name)
    if args.reader:
        readers(target, args.reader)
    else:
        target.mkdir()
        print("SIMULATION ONLY", stamp(), flush=True)
        with ExitStack() as files:
            data = execute(target, 15 if args.smoke else DURATION, 0 if args.smoke else NORMAL, files)
        data["files"] = {p.name: sha256(p.read_bytes()).hexdigest() for p in target.glob("*.csv")}
        with (target/"run.json").open("x") as stream:
            json.dump(data, stream, indent=2, allow_nan=False)
        print(data["elapsed"], data["counts"], flush=True)
