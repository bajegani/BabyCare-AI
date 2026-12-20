import socket
from babycare.core.config import HOST
from babycare.core.events import encode


class Client:
    def __init__(self, port):
        self.port = port
        self.sock = None

    def close(self):
        if self.sock:
            self.reader.close()
            self.sock.close()
            self.sock = None

    def send(self, event):
        frame = encode(event)
        for attempt in range(2):
            try:
                if not self.sock:
                    self.sock = socket.create_connection((HOST, self.port), timeout=3)
                    self.reader = self.sock.makefile("rb")
                self.sock.sendall(frame)
                ack = self.reader.readline(64)
                if not ack.endswith(b"\n"):
                    raise ConnectionError("missing acknowledgement")
                return ack.decode().strip()
            except OSError:
                self.close()
                if attempt:
                    raise
