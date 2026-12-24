"""One synchronous producer per client."""
from collections import Counter
import socket

from babycare.core.config import HOST
from babycare.core.events import encode
from babycare.transport.wire import MAX_ACK, TIMEOUT, read_frame, verify


class DeliveryUncertain(ConnectionError):
    """At least one write was attempted without definitive admission evidence."""


class Client:
    def __init__(self, port, *, timeout=TIMEOUT, hybrid=False):
        self.hybrid = hybrid
        if type(timeout) not in (int, float) or not 0 < timeout <= TIMEOUT:
            raise ValueError("invalid timeout")
        self.port = port
        self.timeout = timeout
        self.sock = None
        self.stats = Counter()

    def close(self):
        if self.sock:
            self.sock.close()
            self.sock = None

    def send(self, event):
        frame = encode(event, hybrid=self.hybrid)
        contact = event["event_type"] == "system.heartbeat" and event["status"] == "ok"
        success = "heartbeat" if contact else "accepted"
        attempted = False
        for attempt in range(2):
            self.stats["retries"] += attempt
            self.stats["attempts"] += 1
            try:
                if not self.sock:
                    self.sock = socket.create_connection((HOST, self.port), timeout=self.timeout)
                    self.stats["connections"] += 1
                self.sock.settimeout(self.timeout)
                prior_write = attempted
                attempted = True
                self.sock.sendall(frame)
                result = verify(read_frame(self.sock, MAX_ACK, self.timeout), frame)
                if result in ("accepted", "heartbeat") and result != success:
                    raise ConnectionError("inconsistent admission result")
            except OSError as exc:
                self.stats["timeouts" if isinstance(exc, TimeoutError) else "errors"] += 1
                self.close()
                if not attempt:
                    continue
                if not attempted:
                    raise
                self.stats["uncertain"] += 1
                raise DeliveryUncertain("admission unknown") from exc
            self.stats[result] += 1
            if prior_write and result not in ("accepted", "heartbeat"):
                # A duplicate may be an ID/sequence collision with another event.
                self.stats["uncertain"] += 1
                raise DeliveryUncertain(f"admission unknown, retry returned {result}")
            return result
