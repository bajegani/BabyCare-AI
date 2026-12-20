import json
from logging import LogRecord, INFO
from logging.handlers import RotatingFileHandler
from babycare.core.config import ROOT


class EventLog(RotatingFileHandler):
    def __init__(self, name="simulation.jsonl"):
        if name not in ("simulation.jsonl", "test.jsonl", "unit.jsonl"):
            raise ValueError("invalid log name")
        super().__init__(ROOT / "runtime/logs" / name, maxBytes=2_000_000,
                         backupCount=2, encoding="utf-8")

    def __call__(self, record):
        self.handle(LogRecord("simulation", INFO, "", 0, json.dumps(record), (), None))
