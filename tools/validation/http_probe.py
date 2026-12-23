"""SIMULATION ONLY. Measure head-of-line waiting with one controlled partial request."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import csv
from http.client import HTTPConnection
import json
import socket
from threading import Event
from time import monotonic, sleep

from babycare.cli import replay, serving
from babycare.core.config import load
from babycare.dashboard.server import Dashboard, LocalHTTP
from babycare.dashboard.telemetry import Presentation
from babycare.fusion.engine import Engine
from tools.validation.integrated import folder, require


def probe(levels):
    engine = Engine(load())
    display = Presentation()
    for state in replay(engine, 43):
        frame = display.frame(engine, state)
    require(frame["physical"] == "BLOCKED" and frame["is_mock"] is True, "unsafe state")
    started = Event()
    times = {}

    class Probe(Dashboard):
        def do_GET(self):
            if self.headers.get("X-Probe") == "timed":
                times["entry"] = monotonic()
                super().do_GET()
                times["sent"] = monotonic()
                done.set()
            else:
                super().do_GET()

    web = LocalHTTP(0, frame)
    web.RequestHandlerClass = Probe
    done = Event()

    def fetch():
        with closing(HTTPConnection(*web.server_address, timeout=2.5)) as http:
            times["begin"] = monotonic()
            http.request("GET", "/state", headers={"X-Probe": "timed"})
            started.set()
            response = http.getresponse()
            raw = response.read()
            times["body"] = monotonic()
            require(response.status == 200 and json.loads(raw) == frame, "response mismatch")
            times["checked"] = monotonic()

    rows = []
    with serving(web), ThreadPoolExecutor(max_workers=1) as pool:
        for hold in levels:
            require(hold in (0, 100, 350), "unsupported delay")
            times.clear()
            started.clear()
            done.clear()
            if hold:
                with socket.create_connection(web.server_address, timeout=2) as first:
                    first.sendall(b"GET /state HTTP/1.0\r\n")
                    reader = pool.submit(fetch)
                    require(started.wait(1), "reader did not start")
                    sleep(hold/1000)
                    first.sendall(b"\r\n")
                    while first.recv(32768):
                        pass
                    reader.result(timeout=3)
            else:
                pool.submit(fetch).result(timeout=3)
            require(done.wait(1), "handler did not finish")
            rows.append(dict(is_mock=True, hold_ms=hold,
                             to_handler_ms=1000*(times["entry"]-times["begin"]),
                             handler_ms=1000*(times["sent"]-times["entry"]),
                             receipt_ms=1000*(times["body"]-times["begin"]),
                             checked_ms=1000*(times["checked"]-times["begin"])))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    path = folder(parser.parse_args().name)
    path.mkdir()
    rows = probe([0, 100, 350, 350, 100, 0]*5)
    with (path/"queue.csv").open("x") as stream:
        writer = csv.DictWriter(stream, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print("SIMULATION ONLY", len(rows), "verified responses")
