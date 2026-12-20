from babycare.safety.policy import policy


class Simulator:
    def __init__(self, config):
        self.duration = config["lullaby_s"]
        self.cooldown = config["cooldown_s"]
        self.end = self.ready = 0

    def request(self, now, proposal, is_mock):
        if policy(proposal, is_mock) != "SIMULATE":
            return "BLOCKED"
        if now < self.ready:
            return self.state(now)
        self.end = now + self.duration
        self.ready = self.end + self.cooldown
        return "SIMULATED_LULLABY_REQUEST"

    def state(self, now):
        if now < self.end:
            return "SIMULATED_LULLABY"
        return "COOLDOWN" if now < self.ready else "IDLE"
