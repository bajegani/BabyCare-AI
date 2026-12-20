from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import TCPServer
import json
from pathlib import Path
from babycare.core.config import HOST


def page(frames=None):
    data = json.dumps(frames, separators=(",", ":")).replace("<", "\\u003c")
    return Path(__file__).with_name("index.html").read_text().replace("/*DATA*/null", data)


class Dashboard(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/":
            body = page()
            kind = "text/html"
        elif self.path == "/state":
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
    def __init__(self, port, snapshot):
        self.snapshot = snapshot
        super().__init__((HOST, port), Dashboard)

    def server_bind(self):
        # HTTPServer normally performs a reverse lookup. Keep the literal address.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(3)
        return connection, address
