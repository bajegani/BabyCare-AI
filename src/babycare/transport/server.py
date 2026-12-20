"""Bounded UTF-8 NDJSON with one acknowledgement per event."""
import socketserver
from babycare.core.config import HOST
from babycare.core.events import MAX_FRAME, decode


def exchange(reader, writer, accept):
    while frame := reader.readline(MAX_FRAME + 1):
        try:
            result = accept(decode(frame))
        except (ValueError, RecursionError, OverflowError):
            result = "invalid"
        writer.write((result + "\n").encode())
        writer.flush()
        if len(frame) > MAX_FRAME or not frame.endswith(b"\n"):
            break


class Handler(socketserver.StreamRequestHandler):
    timeout = 3

    def handle(self):
        try:
            exchange(self.rfile, self.wfile, self.server.accept_event)
        except (TimeoutError, ConnectionError):
            pass


class Loopback(socketserver.TCPServer):
    def __init__(self, accept):
        self.accept_event = accept
        super().__init__((HOST, 0), Handler)
