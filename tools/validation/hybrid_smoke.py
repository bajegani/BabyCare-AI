"""Bounded local C4 verification. Emit aggregate counts only."""
from collections import Counter
from contextlib import closing
from http.client import HTTPConnection
import json
import sys
from unittest.mock import patch

from babycare.cli import LiveDriver, serving
from babycare.core.config import HOST, load
from babycare.core.events import REAL, SYNTHETIC, check
from babycare.dashboard.server import LocalHTTP
from babycare.dashboard.telemetry import Presentation
from babycare.fusion.engine import Engine
from babycare.simulation.generator import START
from babycare.transport.client import Client
from babycare.transport.server import Loopback
from babycare.vision.replay import load_replay


def verify(run, key):
    frames = load_replay(run, key)
    engine = Engine(load(), hybrid=True)
    driver = LiveDriver(engine, frames)
    display = Presentation()
    counts = Counter()

    def guard(event, args):
        if event in ("socket.connect", "socket.bind"):
            check(args[1][0] == HOST)
        if event == "open" and str(args[0]).startswith("/dev/"):
            raise ValueError("device access")
        check(event not in ("os.system", "subprocess.Popen"))

    sys.addaudithook(guard)
    with closing(engine.robot), patch.object(engine.robot, "request") as requests, \
            serving(Loopback(driver.accept, hybrid=True)) as tcp, \
            closing(Client(tcp.server_address[1], hybrid=True)) as client, \
            serving(LocalHTTP(0, {})) as web:
        for tick, event in enumerate(frames):
            state = driver.step(tcp, client, tick)
            web.snapshot = display.live(driver, state, tcp, client)
            with closing(HTTPConnection(HOST, web.server_port, timeout=3)) as http:
                http.request("GET", "/state")
                response = http.getresponse()
                check(response.status == 200 and response.getheader("Cache-Control") == "no-store")
                view = json.load(response)
            check(view["mode"] == "HYBRID DEMO" and view["physical"] == "BLOCKED")
            check(view["provenance"] == dict(vision=REAL, audio=SYNTHETIC, speech=SYNTHETIC, pose=SYNTHETIC))
            check(view["robot"] == "IDLE" and view["is_mock"] is True and not view["points"])
            check(view["inference"] == event["source"] and view["health"]["vision"] == "ok")
            check(view["detections"] == event["payload"]["detections"])
            check(view["image_size"] == event["payload"]["image_size"])
            check(view["transport"]["accepted"] == 4*(tick+1) and not view["transport"]["rejected"])
            check(all(w["state"] == "running" for w in view["workers"].values()))
            check(not any(r["request_emitted"] for r in view["timeline"]))
            counts[view["state"]] += 1
        check(engine.snapshot(START+len(frames)+10)["workers"]["vision"]["state"] == "timed_out")
        requests.assert_not_called()
        print(key, len(frames), "HTTP frames", view["transport"]["acknowledgements"],
              "ACKs", engine.count, "decisions", dict(counts))
    check(engine.robot.closed and not tcp.peers and not web.peers)
    print("Terminal shutdown verified. Zero simulator requests.")


if __name__ == "__main__":
    try:
        verify(*sys.argv[1:])
    except Exception as error:
        sys.exit("Hybrid verification failed: " + type(error).__name__)
