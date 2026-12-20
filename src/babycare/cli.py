import argparse
from contextlib import closing, contextmanager
from threading import Thread
from time import monotonic, sleep

from babycare.core.config import ROOT, load
from babycare.core.events import decode, encode
from babycare.core.logger import EventLog
from babycare.dashboard.server import LocalHTTP, page
from babycare.fusion.engine import Engine
from babycare.simulation.generator import START, generate
from babycare.transport.client import Client
from babycare.transport.server import Loopback


@contextmanager
def serving(server):
    with server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            worker.join()


def replay(engine, duration):
    for tick in range(duration):
        for event in generate(tick, engine.config):
            engine.ingest(decode(encode(event)), START + tick)
        yield engine.snapshot(START + tick)


def live(engine, duration):
    now = START

    def accept(event):
        return engine.ingest(event, now)

    with serving(Loopback(accept)) as tcp, closing(Client(tcp.server_address[1])) as client:
        with serving(LocalHTTP(engine.config["port"], engine.snapshot(now))) as web:
            print(f"SIMULATION ONLY   http://127.0.0.1:{web.server_port}/", flush=True)
            start = monotonic()
            tick = 0
            while duration is None or tick < duration:
                now = START + tick
                for event in generate(tick, engine.config):
                    if client.send(event) not in ("accepted", "duplicate", "heartbeat",
                                                  "retired", "disconnected"):
                        raise RuntimeError("event rejected")
                web.snapshot = engine.snapshot(now)
                tick += 1
                sleep(max(0, start + tick - monotonic()))
            print(f"SIMULATION ONLY   {tick} seconds   {engine.count} events")


def main():
    parser = argparse.ArgumentParser(description="BabyCare-AI • SIMULATION ONLY")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true", help="export two minutes of interactive replay")
    mode.add_argument("--check", action="store_true", help="run 1800 synthetic seconds without sockets")
    parser.add_argument("--seconds", type=int, help="stop live server after this many seconds")
    parser.add_argument("--port", type=int)
    args = parser.parse_args()
    if args.seconds is not None and (args.seconds < 1 or args.offline or args.check):
        parser.error("--seconds requires live mode and a positive duration")
    try:
        config = load({} if args.port is None else {"port": args.port})
        with closing(EventLog()) as log:
            engine = Engine(config, log)
            if args.offline:
                output = ROOT / "runtime/reports/simulation.html"
                output.write_text(page(list(replay(engine, 120))), encoding="utf-8")
                print("SIMULATION ONLY", output.as_uri())
            elif args.check:
                for state in replay(engine, 1800):
                    pass
                print("SIMULATION ONLY   1800 synthetic seconds", state["count"], "events")
            else:
                live(engine, args.seconds)
    except KeyboardInterrupt:
        print("Simulation stopped")
    except (OSError, ValueError) as exc:
        parser.error(f"{exc}. For socket restrictions use --offline")
