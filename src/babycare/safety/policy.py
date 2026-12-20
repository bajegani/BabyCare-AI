"""There is deliberately no command or physical controller interface."""


def policy(proposal, is_mock):
    if is_mock is True and proposal == "simulate_lullaby":
        return "SIMULATE"
    return "BLOCKED"
