import argparse
from contextlib import closing, contextmanager
from threading import Thread
from time import monotonic, monotonic_ns, sleep

from babycare.core.config import ROOT, load, runtime_directory
from babycare.core.events import SCHEMAS, decode, encode
from babycare.core.logger import EventLog
from babycare.dashboard.telemetry import Presentation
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


def replay(engine, duration, *, showcase=False):
    for tick in range(duration):
        for event in generate(tick, engine.config):
            if showcase:
                from babycare.simulation.showcase import illustrate
                illustrate(event, tick)
            engine.ingest(decode(encode(event)), START + tick)
        yield engine.snapshot(START + tick)


class LiveDriver:
    """Only the currently scheduled event can enter the live engine."""

    def __init__(self, engine, frames=None):
        self.frames = frames
        self.engine = engine
        self.expected = None
        self.lost = set()
        self.admission_ms = self.send_ms = None

    def accept(self, event):
        # Called under the server admission lock, including on retry.
        if event != self.expected:
            return "invalid"
        start = monotonic()
        result = self.engine.ingest(event, self.now)
        self.admission_ms = round((monotonic() - start) * 1000, 4)
        if result in ("accepted", "heartbeat"):
            self.admitted = True
        return result

    def step(self, tcp, client, tick):
        now = START + tick
        if self.engine.hybrid:
            from babycare.vision.replay import events
            scheduled = events(tick, self.engine.config, self.frames[tick])
        else:
            scheduled = generate(tick, self.engine.config)
        for event in scheduled:
            module = event["source"]["module"]
            with tcp.admission:
                if module in self.lost:
                    self.engine.set_connected(module, True, now)
                    self.lost.remove(module)
                self.expected, self.now, self.admitted = event, now, False
            try:
                start = monotonic()
                client.send(event)
                self.send_ms = round((monotonic() - start) * 1000, 4)
            except OSError:
                self.send_ms = None
                # The local receiver can check admission even if the sender cannot.
                print("Local transport failure", module, flush=True)
            finally:
                with tcp.admission:
                    self.expected = None
                    if tcp.stats["transition_errors"]:
                        raise RuntimeError("uncertain transition, session retired")
                    if not self.admitted:
                        self.engine.set_connected(module, False, now)
                        self.lost.add(module)
        with tcp.admission:
            return self.engine.snapshot(now)


def live(engine, duration, frames=None):
    if engine.hybrid:
        if not frames or duration is None or not 1 <= duration <= len(frames) <= 64:
            raise ValueError("bounded replay required")
    label = "HYBRID DEMO · still replay · synthetic audio, pose and speech" if engine.hybrid else "SIMULATION ONLY"
    driver = LiveDriver(engine, frames)
    display = Presentation()
    with closing(engine.robot), serving(Loopback(driver.accept, hybrid=engine.hybrid)) as tcp, \
            closing(Client(tcp.server_address[1], hybrid=engine.hybrid)) as client:
        with serving(LocalHTTP(engine.config["port"], display.live(driver, engine.snapshot(START), tcp, client))) as web:
            print(f"{label}   http://127.0.0.1:{web.server_port}/", flush=True)
            start = monotonic()
            tick = 0
            while duration is None or tick < duration:
                state = driver.step(tcp, client, tick)
                web.snapshot = display.live(driver, state, tcp, client)
                tick += 1
                sleep(max(0, start + tick - monotonic()))
            print(f"{label}   {tick} seconds   {engine.count} events")


def save_replay(frames):
    directory = runtime_directory(ROOT, "reports")
    output = directory/"simulation.html"
    if output.is_symlink():
        raise ValueError("linked replay")
    if output.exists():
        output = directory/f"simulation-{monotonic_ns()}.html"
    with output.open("x", encoding="utf-8") as stream:
        stream.write(page(frames))
    return output.relative_to(directory.parent.parent)


def main():
    parser = argparse.ArgumentParser(description="BabyCare-AI • simulation or bounded hybrid replay")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true", help="export two minutes of interactive replay")
    mode.add_argument("--showcase", action="store_true", help="offline synthetic class and uncertainty tour")
    mode.add_argument("--check", action="store_true", help="run 1800 synthetic seconds without sockets")
    mode.add_argument("--hybrid", metavar="BATCH", help="local still replay with synthetic audio, pose and speech")
    parser.add_argument("--checkpoint", choices=("best", "last"), default="last")
    parser.add_argument("--seconds", type=int, help="stop live server after this many seconds")
    parser.add_argument("--port", type=int)
    args = parser.parse_args()
    if args.seconds is not None and (args.seconds < 1 or args.offline or args.showcase or args.check):
        parser.error("--seconds requires live mode and a positive duration")
    try:
        config = load({} if args.port is None else {"port": args.port})
        for schema in SCHEMAS.values():
            if (not isinstance(schema, dict) or schema.get("type") != "object"
                    or not schema.get("properties") or not schema.get("required")):
                raise ValueError("incomplete schema resource")
        if not args.check:
            template = page()
            if "SIMULATION ONLY" not in template or "const frames=null;" not in template:
                raise ValueError("invalid dashboard resource")
        if args.hybrid is not None:
            from babycare.vision.replay import load_replay
            try:
                frames = load_replay(args.hybrid, args.checkpoint)
            except (OSError, KeyError, ValueError, TypeError, OverflowError, RecursionError):
                parser.error("private batch unavailable or invalid")
            live(Engine(config, hybrid=True), args.seconds or len(frames), frames)
            return
        with closing(EventLog()) as log:
            engine = Engine(config, log)
            if args.offline or args.showcase:
                display = Presentation()
                frames = [display.frame(engine, s) for s in replay(engine, 120, showcase=args.showcase)]
                print("SIMULATION ONLY", save_replay(frames))
            elif args.check:
                for state in replay(engine, 1800):
                    pass
                print("SIMULATION ONLY   1800 synthetic seconds", state["count"], "events")
            else:
                live(engine, args.seconds)
            if engine.log_failures:
                print("SIMULATION ONLY   degraded logging", engine.log_failures)
    except KeyboardInterrupt:
        print("Simulation stopped")
    except (OSError, ValueError) as exc:
        if args.hybrid is not None:
            parser.error("hybrid replay requires a valid batch, duration and available loopback port")
        parser.error(f"{exc}. For socket restrictions use --offline")
