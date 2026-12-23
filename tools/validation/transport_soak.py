"""SIMULATION ONLY. Fixed 1800 ticks, with optional real-time pacing."""
import argparse
from array import array
from contextlib import closing
from datetime import datetime, timezone
import errno
from hashlib import sha256
from http.client import HTTPConnection
import json
import os
from resource import getrusage, RUSAGE_CHILDREN, RUSAGE_SELF
import stat
from time import monotonic, process_time, sleep
import tracemalloc

from babycare.cli import LiveDriver, serving
from babycare.core.config import HOST, load
from babycare.dashboard.server import LocalHTTP
from babycare.fusion.engine import Engine
from babycare.simulation.generator import START
from babycare.transport.client import Client, DeliveryUncertain
from babycare.transport.server import Loopback


class FaultServer(Loopback):
    drop = False

    def reply(self, peer, data):
        if self.drop:
            self.drop = False
            raise ConnectionResetError
        super().reply(peer, data)


def stamp():
    return datetime.now(timezone.utc).isoformat()


def descriptor_counts():
    """Only count types. The temporary directory fd is closed before fstat."""
    count = sockets = 0
    for name in os.listdir("/proc/self/fd"):
        try:
            mode = os.fstat(int(name)).st_mode
        except OSError as error:
            if error.errno == errno.EBADF:
                continue
            raise
        count += 1
        sockets += stat.S_ISSOCK(mode)
    return count, sockets


def proc_fields(path, fields):
    with open(path, encoding="ascii") as stream:
        return {key: int(rest.split()[0]) for line in stream
                for key, _, rest in [line.partition(":")] if key in fields}


def resources():
    """Linux process counters. ru_maxrss may include pre-exec memory."""
    traced = tracemalloc.is_tracing()
    current, peak = tracemalloc.get_traced_memory() if traced else (None, None)
    overhead = tracemalloc.get_tracemalloc_memory() if traced else None
    status = proc_fields("/proc/self/status", {"VmRSS", "VmHWM", "Threads"})
    pages = proc_fields("/proc/self/smaps_rollup", {"Rss", "Anonymous", "Private_Dirty"})
    fds, sockets = descriptor_counts()
    return dict(rss_kib=pages["Rss"], anon_kib=pages["Anonymous"],
                dirty_kib=pages["Private_Dirty"], status_rss_kib=status["VmRSS"],
                image_hwm_kib=status["VmHWM"], self_max_kib=getrusage(RUSAGE_SELF).ru_maxrss,
                child_max_kib=getrusage(RUSAGE_CHILDREN).ru_maxrss,
                threads=status["Threads"], fds=fds, sockets=sockets,
                traced_bytes=current, trace_peak_bytes=peak, tracer_bytes=overhead)


def sample(phase, ticks, records, peers, start, cpu_start):
    elapsed = monotonic() - start
    cpu = process_time() - cpu_start
    print("RESOURCE", json.dumps(dict(utc=stamp(), phase=phase, ticks=ticks,
          records=records, peers=peers, elapsed_s=round(elapsed, 6), cpu_s=round(cpu, 6),
          **resources())), flush=True)


class Samples:
    """Preallocate space for four events per tick and at most one retry each."""

    def __init__(self):
        self.data = array("d", [0]) * (1800 * 4 * 2)
        self.size = 0

    def append(self, value):
        self.data[self.size] = value
        self.size += 1

    def percentiles(self):
        values = sorted(self.data[:self.size])
        return tuple(round(values[(self.size*p-1)//100]*1000, 4) for p in (50, 95, 99, 100))

    def report(self, name):
        print(name, self.size, "ms p50 p95 p99 max", *self.percentiles())


def run(paced, faults, *, trace=True, reconnect=False):
    print("SIMULATION ONLY", stamp(), "paced", paced, "faults", faults,
          "trace", trace, "reconnect", reconnect, flush=True)
    print("INITIAL", json.dumps(resources()), flush=True)
    latencies, processing = Samples(), Samples()
    if trace:
        tracemalloc.start()
    traces = {key: sha256() for key in ("events", "snapshots", "effects")}
    maxima = {}
    starts = calls = polls = 0

    def record(key, value):
        traces[key].update(json.dumps(value, sort_keys=True).encode() + b"\n")

    def log(row):
        nonlocal starts
        starts += row["request_emitted"]

    engine = Engine(load(), log, required_log=True)
    request = engine.robot.request

    def observe(now, proposal, is_mock):
        nonlocal calls
        if proposal != "simulate_lullaby" or is_mock is not True:
            raise RuntimeError("unexpected proposal")
        calls += 1
        result = request(now, proposal, is_mock)
        record("effects", [now, proposal, result])
        return result

    engine.robot.request = observe

    driver = LiveDriver(engine)

    def accept(event):
        before = monotonic()
        result = driver.accept(event)
        processing.append(monotonic() - before)
        if result in ("accepted", "heartbeat"):
            record("events", event)
        return result

    class MeasuredClient(Client):
        def send(self, event):
            inject = faults and tick % 120 == 9 and event["source"]["module"] == "audio"
            tcp.drop = inject
            before = monotonic()
            try:
                result = super().send(event)
            except DeliveryUncertain:
                if not inject or self.stats["duplicate"] != tick // 120 + 1:
                    raise RuntimeError("unexpected uncertainty") from None
                raise
            except OSError as error:
                raise RuntimeError("unexpected connection failure") from error
            finally:
                latencies.append(monotonic() - before)
            if inject or result not in ("accepted", "heartbeat"):
                raise RuntimeError("unexpected admission")
            return result

    with serving(FaultServer(accept)) as tcp, closing(MeasuredClient(tcp.server_address[1])) as client, \
            serving(LocalHTTP(0, engine.snapshot(START))) as web:
        start, cpu_start = monotonic(), process_time()
        sample("ready", 0, 0, 0, start, cpu_start)
        for tick in range(1800):
            if reconnect and tick and tick % 5 == 0:
                client.close()
            state = web.snapshot = driver.step(tcp, client, tick)
            if state["physical"] != "BLOCKED" or state["is_mock"] is not True:
                raise RuntimeError("safety invariant")
            record("snapshots", state)
            for name, items in dict(ids=engine.sensors.ids, poses=engine.sensors.poses,
                                    timeline=engine.timeline, whimpers=engine.whimpers).items():
                maxima[name] = max(maxima.get(name, 0), len(items))
            if tick % 60 == 0:
                with closing(HTTPConnection(HOST, web.server_port, timeout=3)) as http:
                    http.request("GET", "/state")
                    if json.load(http.getresponse()) != state:
                        raise RuntimeError("snapshot mismatch")
                    polls += 1
            if paced:
                sleep(max(0, start + tick + 1 - monotonic()))
            if (tick + 1) % 60 == 0:
                with tcp.guard:
                    peers = len(tcp.peers)
                sample("running", tick + 1, engine.count, peers, start, cpu_start)
        end = monotonic()
    shutdown = monotonic() - end
    sample("closed", 1800, engine.count, len(tcp.peers), start, cpu_start)
    print("seconds", end - start, "shutdown", shutdown)
    if trace:
        tracemalloc.stop()
    print("seed", engine.config["seed"], "calls", calls, "starts", starts, "polls", polls)
    print("client", client.stats, "server", tcp.stats, "peers", tcp.high_water, maxima)
    latencies.report("send")
    processing.report("admission")
    print({key: digest.hexdigest() for key, digest in traces.items()}, stamp())
    expected = 15 if faults else 0
    if (engine.count, calls, starts, polls, tcp.stats["heartbeat"], tcp.stats["duplicate"],
            client.stats["retries"], client.stats["uncertain"], client.stats["timeouts"],
            tcp.stats["timeouts"]) != (5700, 30, 15, 30, 1245, expected, expected, expected, 0, 0):
        raise RuntimeError("unexpected replay counters")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paced", action="store_true")
    parser.add_argument("--faults", action="store_true")
    parser.add_argument("--no-trace", action="store_true", help="disable Python allocation tracing")
    parser.add_argument("--reconnect", action="store_true", help="close client every five ticks")
    args = parser.parse_args()
    run(args.paced, args.faults, trace=not args.no_trace, reconnect=args.reconnect)
