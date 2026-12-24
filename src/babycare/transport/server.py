"""Bounded UTF-8 NDJSON with one acknowledgement per event."""
from collections import Counter
import socket
import socketserver
from threading import Lock
from babycare.transport.wire import TIMEOUT, acknowledgement, read_frame
from babycare.core.config import HOST
from babycare.core.events import InvalidEvent, MAX_FRAME, decode


def admit(frame, accept, *, hybrid=False):
    try:
        event = decode(frame, hybrid=hybrid)
    except (ValueError, RecursionError, OverflowError):
        return "invalid"
    try:
        return accept(event)
    except InvalidEvent:
        return "invalid"


def exchange(reader, writer, accept):
    """Legacy in-memory stream harness only. TCP always uses structured replies."""
    while frame := reader.readline(MAX_FRAME + 1):
        result = admit(frame, accept)
        writer.write((result + "\n").encode())
        writer.flush()
        if len(frame) > MAX_FRAME or not frame.endswith(b"\n"):
            break


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        server = self.server
        try:
            while not server.stopping:
                frame = read_frame(self.request, MAX_FRAME, server.timeout_s)
                with server.admission:
                    if server.stopping:
                        return
                    if server.stats["transition_errors"]:
                        return
                    try:
                        result = admit(frame, server.accept_event, hybrid=server.hybrid)
                    except Exception:
                        # Commit is uncertain. Retire this receiver and send no ACK.
                        server.stats["transition_errors"] += 1
                        return
                    server.stats[result] += 1
                self.request.settimeout(server.timeout_s)
                server.reply(self.request, acknowledgement(frame, result))
        except TimeoutError:
            with server.admission:
                server.stats["timeouts"] += 1
        except OSError:
            pass


class Loopback(socketserver.ThreadingMixIn, socketserver.TCPServer):
    """Bound peer concurrency and serialize admission across all connections."""
    capacity = request_queue_size = 8

    def __init__(self, accept, *, timeout=TIMEOUT, hybrid=False):
        self.hybrid = hybrid
        if type(timeout) not in (int, float) or not 0 < timeout <= TIMEOUT:
            raise ValueError("invalid timeout")
        self.timeout_s = timeout
        self.accept_event = accept
        self.admission = Lock()
        self.stats = Counter()
        self.peers = set()
        self.guard = Lock()
        self.stopping = False
        self.high_water = 0
        super().__init__((HOST, 0), Handler)

    def reply(self, peer, data):
        peer.sendall(data)

    def serve_forever(self, poll_interval=0.05):
        super().serve_forever(poll_interval)

    def process_request(self, request, address):
        with self.guard:
            if self.stopping or len(self.peers) >= self.capacity:
                self.shutdown_request(request)
                return
            self.peers.add(request)
            self.high_water = max(self.high_water, len(self.peers))
        try:
            super().process_request(request, address)
        except Exception:
            with self.guard:
                self.peers.remove(request)
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            with self.guard:
                self.peers.remove(request)

    def shutdown(self):
        with self.guard:
            self.stopping = True
            for peer in self.peers:
                try:
                    peer.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
        super().shutdown()
