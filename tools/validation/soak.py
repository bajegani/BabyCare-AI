"""Paced, socket-free endurance test of the simulation, fusion and log path."""
from contextlib import closing
from time import monotonic, sleep

from babycare.cli import replay
from babycare.core.config import load
from babycare.core.logger import EventLog
from babycare.fusion.engine import Engine

if __name__ == "__main__":
    with closing(EventLog("test.jsonl")) as log:
        engine = Engine(load(), log, required_log=True)
        start = monotonic()
        for tick, state in enumerate(replay(engine, 1800), 1):
            if (len(engine.sensors.ids) > 1024 or len(state["timeline"]) > 12
                    or state["physical"] != "BLOCKED" or not state["is_mock"]):
                raise RuntimeError("safety or buffer bound violated")
            sleep(max(0, start + tick - monotonic()))
            if tick % 300 == 0:
                print(f"SIMULATION ONLY {monotonic()-start:.2f}s {engine.count} events "
                      f"ids={len(engine.sensors.ids)} timeline={len(state['timeline'])}", flush=True)
        if engine.count != 5700:
            raise RuntimeError("unexpected event count with default configuration")
