"""Read-only presentation data, sampled once after a completed simulation tick."""
from collections import deque
import errno
import os
import stat
from time import monotonic, monotonic_ns, process_time

from babycare.transport.wire import RESULTS


def resources():
    """Current Linux process counts only. Never resolve descriptor targets."""
    result = dict(rss_kib=None, threads=None, fds=None, sockets=None)
    try:
        with open("/proc/self/smaps_rollup", encoding="ascii") as stream:
            result["rss_kib"] = next(int(line.split()[1]) for line in stream if line.startswith("Rss:"))
    except (OSError, StopIteration, ValueError, IndexError):
        pass
    try:
        result["threads"] = len(os.listdir("/proc/self/task"))
        fds = sockets = 0
        for name in os.listdir("/proc/self/fd"):
            try:
                mode = os.fstat(int(name)).st_mode
            except OSError as error:
                if error.errno == errno.EBADF:  # closed during enumeration
                    continue
                raise
            fds += 1
            sockets += stat.S_ISSOCK(mode)
        result.update(fds=fds, sockets=sockets)
    except (OSError, ValueError):
        pass
    return result


def transport(tcp, client):
    with tcp.admission:
        counts = tcp.stats.copy()
    with tcp.guard:
        peers = len(tcp.peers)
    accepted = counts["accepted"] + counts["heartbeat"]
    return dict(accepted=accepted, rejected=sum(counts[k] for k in RESULTS) - accepted,
                duplicates=counts["duplicate"], retries=client.stats["retries"],
                acknowledgements=sum(client.stats[k] for k in RESULTS),
                uncertain=client.stats["uncertain"], peers=peers,
                client_open=client.sock is not None)


class Presentation:
    def __init__(self):
        self.alerts = deque(maxlen=12)
        self.session = str(monotonic_ns())
        self.active = False
        self.previous = None

    def frame(self, engine, state):
        active = state["state"] == "ATTENTION_REQUIRED"
        if active != self.active:
            self.active = active
            self.alerts.append(dict(clock=state["clock"], active=active, reason=state["reason"]))
        observations = {
            key: dict(status=item.status, age_ms=engine.now_ms - item.captured_ms, confidence=item.confidence)
            for key, item in engine.sensors.data.items()
        }
        size = (engine.sensors.payload("vision")["image_size"].copy()
                if state["health"]["vision"] == "ok" else None)
        # Pose v1 has no source dimensions. Only overlay in the synthetic reference frame.
        points = state["points"] if size == [640, 480] else []
        return dict(state, points=points, image_size=size, schema=2, session="offline", ttl_ms=engine.sensors.ttl_ms.copy(),
                    log_failures=engine.log_failures, observations=observations, alerts=[row.copy() for row in self.alerts])

    def live(self, driver, state, tcp, client):
        frame = self.frame(driver.engine, state)
        now, cpu = monotonic(), process_time()
        percent = None
        if self.previous and now > self.previous[0]:
            percent = round(100 * (cpu - self.previous[1]) / (now - self.previous[0]), 2)
        self.previous = now, cpu
        frame["session"] = self.session
        frame["transport"] = transport(tcp, client)
        frame["performance"] = dict(resources(), cpu_percent=percent,
                                    admission_ms=driver.admission_ms, send_ms=driver.send_ms)
        return frame
