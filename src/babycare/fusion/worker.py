"""One simulated producer. No processes, sockets, timers or wall clocks."""
from dataclasses import dataclass

from babycare.core.events import SCHEMAS


MAX_GENERATION = SCHEMAS["event"]["properties"]["worker_generation"]["maximum"]
MAX_BACKOFF_MS = 8000


@dataclass
class Worker:
    """Only the local supervisor may initiate a bounded restart cycle."""
    timeout_ms: int
    max_attempts: int
    backoff_ms: int
    generation: int = 0
    state: str = "unseen"
    connected: bool | None = None
    contact_ms: int | None = None
    heartbeat_ms: int | None = None
    floor_ms: int = 0
    attempt: int = 0
    deadline_ms: int | None = None

    def restart(self, now_ms):
        if self.attempt or self.generation == MAX_GENERATION:
            raise ValueError("restart in progress or exhausted")
        self._start(now_ms)

    def _start(self, at):
        self.generation += 1
        self.attempt += 1
        self.state = "starting"
        self.connected = self.contact_ms = self.heartbeat_ms = None
        self.floor_ms = at
        self.deadline_ms = at + self.timeout_ms

    def advance(self, now_ms):
        """Return the interruption boundary. Catch up from deadlines, never poll time."""
        interrupted = None
        while self.deadline_ms is not None and now_ms >= self.deadline_ms:
            at = self.deadline_ms
            interrupted = self.floor_ms = at
            if self.state == "backoff":
                self._start(at)
            elif not self.attempt:
                self.state = "timed_out"
                self.deadline_ms = None
            elif self.attempt >= self.max_attempts or self.generation == MAX_GENERATION:
                self.state = "exhausted"
                self.connected = False
                self.deadline_ms = None
            else:
                self.state = "backoff"
                self.connected = False
                delay = min(MAX_BACKOFF_MS, self.backoff_ms * 2 ** (self.attempt - 1))
                self.deadline_ms = at + delay
        return interrupted

    def set_connected(self, connected, now_ms):
        if self.state in ("backoff", "exhausted"):
            raise ValueError("no active generation")
        if self.connected == connected:
            return False
        self.connected = connected
        self.floor_ms = max(self.floor_ms, now_ms)
        self.contact_ms = self.heartbeat_ms = None
        self.state = "recovering" if connected else "disconnected"
        # Toggling a link must never buy more time for a restart attempt.
        if not self.attempt:
            self.deadline_ms = now_ms + self.timeout_ms if connected else None
        return True

    def reject(self, generation):
        if generation < self.generation:
            return "retired"
        if generation > self.generation:
            return "unauthorized"
        if self.state in ("backoff", "exhausted"):
            return "retired"
        if self.connected is False:
            return "disconnected"
        return None

    def contact(self, captured_ms, heartbeat, status):
        self.connected = True
        self.contact_ms = captured_ms
        if heartbeat:
            self.heartbeat_ms = captured_ms
        if status != "ok":
            self.state = "degraded"
            # A later sequence at the same capture instant cannot repair a fault.
            self.floor_ms = captured_ms + 1
        elif not heartbeat:
            self.state = "running"
            self.attempt = 0
        elif self.state != "running":
            self.state = "recovering"
        # During restart only an ok observation can end the startup deadline.
        if not self.attempt:
            self.deadline_ms = captured_ms + self.timeout_ms

    def snapshot(self, now_ms, freshness):
        def age(stamp):
            return None if stamp is None else now_ms - stamp

        alive = None if self.contact_ms is None else now_ms - self.contact_ms < self.timeout_ms
        if self.state in ("timed_out", "backoff", "exhausted"):
            alive = False
        return dict(state=self.state, generation=self.generation, connected=self.connected,
                    alive=alive, contact_age_ms=age(self.contact_ms),
                    heartbeat_age_ms=age(self.heartbeat_ms), freshness=freshness,
                    attempt=self.attempt, max_attempts=self.max_attempts,
                    deadline_in_ms=None if self.deadline_ms is None else self.deadline_ms - now_ms)
