"""Bounded observation state for one ordered session."""
from collections import deque
from dataclasses import dataclass

from babycare.core.events import KINDS
from babycare.fusion.worker import Worker


@dataclass(frozen=True)
class Observation:
    captured_ms: int
    status: str
    payload: dict
    confidence: float | None
    source: dict


class Sensors:
    def __init__(self, config):
        self.ttl_ms = {m: config["audio_stale_s"] * 1000 for m in KINDS}
        self.ttl_ms["vision"] = config["visibility_s"] * 1000
        self.data = {}
        self.last = {}
        self.ids = deque(maxlen=1024)
        self.workers = {m: Worker(config["worker_timeout_s"] * 1000, config["restart_attempts"],
                                  config["restart_backoff_s"] * 1000) for m in KINDS}
        self.poses = deque(maxlen=16)

    def interrupt(self, module, *, retire=False):
        if retire:
            self.last.pop(module, None)
            self.data.pop(module, None)
        if module == "pose":
            self.poses.clear()

    def update(self, event, captured_ms, published_ms, now_ms):
        module = event["source"]["module"]
        worker = self.workers[module]
        generation = event.get("worker_generation", 0)
        rejection = worker.reject(generation)
        if rejection:
            return rejection
        # Preserve the shared v1 ID space until a module is explicitly restarted.
        identity = event["event_id"] if not generation else (module, generation, event["event_id"])
        seq = event["sequence"]
        mono = event["monotonic_ns"]
        previous, stamp, publication, clock = self.last.get(module, (-1, -1, -1, -1))
        if identity in self.ids or seq == previous:
            return "duplicate"
        if seq < previous or captured_ms < stamp or published_ms < publication or mono < clock:
            return "out_of_order"
        heartbeat = event["event_type"] == "system.heartbeat"
        prior = self.data.get(module)
        if not heartbeat and prior and captured_ms == prior.captured_ms:
            return "duplicate"
        lifetime = worker.timeout_ms if heartbeat else min(worker.timeout_ms, self.ttl_ms[module])
        if captured_ms < worker.floor_ms or now_ms - captured_ms >= lifetime:
            return "stale"

        self.ids.append(identity)
        self.last[module] = seq, captured_ms, published_ms, mono
        worker.contact(captured_ms, heartbeat, event["status"])
        if event["status"] != "ok":
            self.interrupt(module)
        if heartbeat:
            return "heartbeat" if event["status"] == "ok" else "accepted"
        # Speech is informational. Discard its content.
        payload = {} if module == "speech" else event["payload"]
        observation = Observation(captured_ms, event["status"], payload, event["confidence"], event["source"])
        self.data[module] = observation
        if module == "pose" and observation.status == "ok":
            self.poses.append(observation)
        return "accepted"

    def _status(self, module, now_ms):
        current = self.data.get(module)
        if current is None:
            return "missing"
        if now_ms - current.captured_ms >= self.ttl_ms[module]:
            return "stale"
        return current.status

    def health(self, now_ms):
        result = {m: self._status(m, now_ms) for m in KINDS}
        for module, worker in self.workers.items():
            if result[module] == "ok" and worker.state != "running":
                result[module] = "missing"
        return result

    def worker_snapshot(self, now_ms):
        result = {}
        for module, worker in self.workers.items():
            status = self._status(module, now_ms)
            freshness = {"ok": "fresh", "stale": "stale", "missing": "missing"}.get(status, "unavailable")
            result[module] = worker.snapshot(now_ms, freshness)
        return result

    def payload(self, module):
        return self.data[module].payload if module in self.data else {}

    def points(self, now_ms, health):
        """Overlay only a fresh pose captured at or just before the vision frame."""
        if health["pose"] != "ok" or health["vision"] != "ok":
            return []
        anchor = self.data["vision"].captured_ms
        for pose in reversed(self.poses):
            if (0 <= anchor - pose.captured_ms < self.ttl_ms["vision"]
                    and now_ms - pose.captured_ms < self.ttl_ms["pose"]):
                return pose.payload["keypoints"]
        return []
