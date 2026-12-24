"""Opt-in source dashboard. No file browser, snapshot API, private reader or inference."""
from contextlib import closing
import json
from math import isfinite
import secrets

from babycare.cli import replay
from babycare.core.config import HOST, load
from babycare.dashboard.server import Dashboard, LocalHTTP, page
from babycare.dashboard.telemetry import Presentation
from babycare.fusion.engine import Engine
from babycare.vision.visualization import PALETTE
from tools.demo.plates import PLATES
from tools.demo.view import BUTTON, CONTROLS, PANEL, STYLES
from tools.validation import publication_audit as policy


def image_bytes(name):
    if name not in policy.GALLERY:
        raise ValueError("unapproved plate")
    data = policy.work_bytes(name)
    if policy.gallery_issues(name, data):
        raise ValueError("invalid plate")
    return data


def verify():
    policy.check_gallery_directory()
    if tuple(policy.GALLERY) != tuple(row[0] for row in PLATES) or len(PLATES) != 16:
        raise ValueError("invalid selection")
    for name, cpu, scores in PLATES:
        if not isfinite(cpu) or cpu <= 0 or not scores:
            raise ValueError("invalid measurements")
        for index, value in scores:
            if type(index) is not int or not 0 <= index < len(PALETTE) or not 0 <= value <= 1:
                raise ValueError("invalid score")
        image_bytes(name)


def dashboard():
    # Keep the prerecorded material outside every synthetic frame and engine.
    display = Presentation()
    engine = Engine(load())
    with closing(engine.robot):
        frames = [display.frame(engine, s) for s in replay(engine, 120, showcase=True)]
    source = page(frames)
    values = json.dumps(PLATES, allow_nan=False).replace("<", "\\u003c")
    for anchor, replacement in (
        ("connect-src 'self'", "connect-src 'none'; img-src 'self'"),
        ("BabyCare-AI · Simulation only", "BabyCare-AI · Research dashboard"),
        ("/* Gallery styles */", STYLES),
        ("<!-- Gallery switch -->", BUTTON),
        ("<!-- Gallery view -->", PANEL),
        ("/* Gallery controls */", CONTROLS.replace("/*PLATES*/", values)),
    ):
        if source.count(anchor) != 1:
            raise ValueError("incompatible dashboard")
        source = source.replace(anchor, replacement)
    return source.encode()


class GalleryHandler(Dashboard):
    def do_GET(self):
        target = self.requestline.split()[1]
        host = f"{HOST}:{self.server.server_port}"
        prefix = self.server.prefix
        if (self.headers.get_all("Host") != [host] or not target.startswith(prefix)
                or self.headers.get("Sec-Fetch-Site") not in (None, "none", "same-origin")):
            return self.send_error(404)
        key = target[len(prefix):]
        if not key:
            data, kind = self.server.html, "text/html; charset=utf-8"
        elif key in policy.GALLERY:
            try:
                data, kind = image_bytes(key), "image/jpeg"
            except (OSError, ValueError):
                return self.send_error(404)
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'; base-uri 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.end_headers()
        self.wfile.write(data)


class GalleryHTTP(LocalHTTP):
    # A browser can request six thumbnails concurrently. Keep the simulation
    # server and its four-client admission budget unchanged.
    capacity = request_queue_size = 8


def open_server():
    verify()
    html = dashboard()
    server = GalleryHTTP(0, {})
    server.RequestHandlerClass = GalleryHandler
    server.prefix = "/" + secrets.token_hex(16) + "/"
    server.html = html
    return server


def main():
    try:
        with open_server() as server:
            print(f"Research dashboard  http://{HOST}:{server.server_port}{server.prefix}", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError):
        raise SystemExit("Gallery unavailable. Check the reviewed files and loopback access.") from None


if __name__ == "__main__":
    main()
