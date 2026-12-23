from babycare.core.events import milliseconds
from babycare.safety.policy import policy


class Simulator:
    def __init__(self, config):
        self.duration = config["lullaby_s"]
        self.cooldown = config["cooldown_s"]
        self.end = self.ready = 0
        self.closed = False

    def close(self):
        """Cancel the synthetic timer and permanently retire this session."""
        self.closed = True
        self.end = self.ready = 0

    def request(self, now, proposal, is_mock):
        if self.closed or policy(proposal, is_mock) != "SIMULATE":
            return "BLOCKED"
        milliseconds(now)
        if now < self.ready:
            return self.state(now)
        self.end = now + self.duration
        self.ready = self.end + self.cooldown
        return "SIMULATED_LULLABY_REQUEST"

    def state(self, now):
        if self.closed:
            return "IDLE"
        milliseconds(now)
        if now < self.end:
            return "SIMULATED_LULLABY"
        return "COOLDOWN" if now < self.ready else "IDLE"
