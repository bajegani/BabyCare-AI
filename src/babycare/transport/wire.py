"""Stop-and-wait loopback framing. The digest identifies bytes, not a sender."""
from hashlib import sha256
import json
from time import monotonic

from babycare.core.config import unique

MAX_ACK = 256
TIMEOUT = 3
RESULTS = frozenset(("accepted", "heartbeat", "invalid", "stale", "duplicate",
                     "out_of_order", "retired", "unauthorized", "disconnected"))


def read_frame(sock, limit, timeout):
    """One absolute deadline includes idle time and every fragment."""
    deadline = monotonic() + timeout
    data = bytearray()
    while len(data) < limit:
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError
        sock.settimeout(remaining)
        chunk = sock.recv(limit - len(data))
        if monotonic() >= deadline:
            raise TimeoutError
        if not chunk:
            raise ConnectionError("incomplete frame")
        data.extend(chunk)
        if b"\n" in chunk:
            if chunk.index(b"\n") != len(chunk) - 1:
                raise ConnectionError("unexpected pipelining")
            return bytes(data)
    raise ConnectionError("frame too long")


def acknowledgement(frame, result):
    if result not in RESULTS:
        raise ValueError("unknown admission result")
    return (json.dumps(dict(ack=1, sha256=sha256(frame).hexdigest(), result=result)) + "\n").encode()


def verify(reply, frame):
    if len(reply) > MAX_ACK or not reply.endswith(b"\n") or reply.count(b"\n") != 1:
        raise ConnectionError("invalid acknowledgement frame")
    try:
        obj = json.loads(reply.decode("ascii"), object_pairs_hook=unique)
        if (type(obj) is dict and obj.keys() == {"ack", "sha256", "result"}
                and type(obj["ack"]) is int and obj["ack"] == 1
                and obj["sha256"] == sha256(frame).hexdigest()
                and type(obj["result"]) is str and obj["result"] in RESULTS):
            return obj["result"]
    except (ValueError, RecursionError):
        pass
    raise ConnectionError("invalid or unrelated acknowledgement")
