from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
import socket
from socketserver import TCPServer
from threading import Lock
from time import monotonic
import json
from pathlib import Path
from urllib.parse import urlsplit
from babycare.core.config import HOST
from babycare.vision.visualization import PALETTE


def page(frames=None):
    data = json.dumps(frames, separators=(",", ":")).replace("<", "\\u003c")
    template = Path(__file__).with_name("index.html").read_text()
    return template.replace("/*PALETTE*/[]", json.dumps(PALETTE)).replace("/*DATA*/null", data)


class Dashboard(BaseHTTPRequestHandler):
    def handle(self):
        if not isinstance(self.connection, socket.socket):
            return super().handle()  # In-memory protocol fixtures.
        # One request per connection. Never let a trickle reset the read budget.
        deadline = self.server.deadline(self.connection)
        data = bytearray()
        while len(data) < self.server.header_limit:
            remaining = deadline - monotonic()
            if remaining <= 0:
                return
            self.connection.settimeout(remaining)
            chunk = self.connection.recv(min(4096, self.server.header_limit - len(data)))
            if not chunk:
                return
            data.extend(chunk)
            if b"\r\n\r\n" in data or b"\n\n" in data:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    return
                self.connection.settimeout(remaining)
                self.rfile.close()
                self.rfile = BytesIO(data)
                return self.handle_one_request()

    def log_message(self, *args):
        pass

    def do_GET(self):
        # Only origin-form routes. Never decode path components or consult query values.
        target = self.requestline.split()[1]  # BaseHTTPRequestHandler normalizes leading slashes.
        if not target.startswith("/") or target.startswith("//") or "#" in target:
            self.send_error(404)
            return
        path = urlsplit(self.path, allow_fragments=False).path
        if path == "/":
            body = page()
            kind = "text/html"
        elif path == "/state":
            body = json.dumps(self.server.snapshot)
            kind = "application/json"
        else:
            self.send_error(404)
            return
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class LocalHTTP(HTTPServer):
    capacity = request_queue_size = 4
    header_limit = 16384
    request_seconds = 2

    def __init__(self, port, snapshot):
        self.guard = Lock()
        self.peers = {}
        self.high_water = self.overloads = self.errors = 0
        self.pool = ThreadPoolExecutor(max_workers=self.capacity, thread_name_prefix="dashboard")
        self.snapshot = snapshot
        super().__init__((HOST, port), Dashboard)

    @property
    def snapshot(self):
        with self.guard:
            frame = self._frame
        return deepcopy(frame)

    @snapshot.setter
    def snapshot(self, value):
        frame = deepcopy(value)
        with self.guard:
            self._frame = frame

    def server_bind(self):
        # HTTPServer normally performs a reverse lookup. Keep the literal address.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address

    def deadline(self, peer):
        with self.guard:
            return self.peers[peer]

    def serve_forever(self, poll_interval=.05):
        super().serve_forever(poll_interval)

    def process_request(self, request, address):
        # Reserve a slot before submission, including any work awaiting dispatch.
        with self.guard:
            if len(self.peers) >= self.capacity:
                self.overloads += 1
                self.shutdown_request(request)
                return
            self.peers[request] = monotonic() + self.request_seconds
            self.high_water = max(self.high_water, len(self.peers))
        try:
            self.pool.submit(self._serve, request, address)
        except Exception:
            with self.guard:
                del self.peers[request]
            raise

    def _serve(self, request, address):
        try:
            self.finish_request(request, address)
        except (ConnectionError, TimeoutError):
            pass
        except Exception:
            with self.guard:
                self.errors += 1
            self.handle_error(request, address)
        finally:
            self.shutdown_request(request)
            with self.guard:
                del self.peers[request]

    def server_close(self):
        super().server_close()
        with self.guard:
            for peer in self.peers:
                try:
                    peer.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
        self.pool.shutdown(wait=True)
