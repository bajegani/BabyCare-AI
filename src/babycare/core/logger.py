from hashlib import sha256
import json
from logging import LogRecord, INFO
from logging.handlers import RotatingFileHandler
from babycare.core.config import ROOT, runtime_directory


class EventLog(RotatingFileHandler):
    def __init__(self, name="simulation.jsonl"):
        if name not in ("simulation.jsonl", "test.jsonl", "unit.jsonl"):
            raise ValueError("invalid log name")
        target = runtime_directory(ROOT, "logs") / name
        for path in (target, target.with_suffix(".jsonl.1"), target.with_suffix(".jsonl.2")):
            if path.resolve() != path or (path.exists() and
                    (not path.is_file() or path.stat().st_nlink != 1)):
                raise ValueError("unsafe log target")
        super().__init__(target, maxBytes=2_000_000,
                         backupCount=2, encoding="utf-8")

    def handleError(self, record):
        # Do not let logging print the failed record or hide a rotation failure.
        raise OSError("diagnostic write failed") from None

    def __call__(self, record):
        record = dict(record, event_id=sha256(record["event_id"].encode()).hexdigest())
        self.handle(LogRecord("simulation", INFO, "", 0, json.dumps(record), (), None))
