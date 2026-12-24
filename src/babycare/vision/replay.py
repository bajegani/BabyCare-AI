"""One private still per logical second. Never use EXIF or inference time as capture."""
import json
from pathlib import Path
import re

from babycare.core.config import ROOT, SOURCE, unique
from babycare.core.events import HYBRID, REAL, REPLAY_MODELS, SYNTHETIC, check, encode
from babycare.simulation.generator import audio, generate, sample
from babycare.vision.classes import NAMES, SCHEMA

LIMIT = 64
MODELS = dict(zip(("best", "last"), REPLAY_MODELS, strict=True))


def read_local(path, maximum):
    check(path.is_absolute() and path.resolve() == path and path.is_file())
    check(path.stat().st_nlink == 1 and path.stat().st_size <= maximum)
    with path.open("rb") as stream:
        raw = stream.read(maximum + 1)
    check(len(raw) <= maximum)
    return json.loads(raw, object_pairs_hook=unique)


def settings():
    check(SOURCE)
    return read_local(ROOT / "configs/local/replay.json", 16384)


def observation(record, tick, model_id):
    check(type(tick) is int and 0 <= tick < LIMIT)
    check(record["provenance"] == REAL and record["model_id"] == model_id)
    status = record["status"]
    check(status in ("ok", "missing", "error"))
    payload = {}
    if status == "ok":
        boxes = [{k: d[k] for k in ("class_id", "class_name", "obb", "confidence")}
                 for d in record["detections"]]
        payload = dict(class_schema=SCHEMA, image_size=record["image_size"], detections=boxes)
    event = sample("vision", tick, payload, status)
    event.update(session_id=HYBRID, is_mock=False)
    event["source"].update(model_id=model_id, provenance=REAL, latency_ms=record["latency_ms"])
    if status == "ok":
        # Event score is the strongest retained detection. A successful empty
        # frame has full delivery confidence and no positive Baby evidence.
        event["confidence"] = max((d["confidence"] for d in boxes), default=1.0)
    encode(event, hybrid=True)
    return event


def load_records(run, key):
    """Private records. Validate the batch identity before reading individual rows."""
    check(re.fullmatch(r"c4-[0-9]{8}T[0-9]{6}Z", run) and key in MODELS)
    config = settings()
    path = Path(config["private"]) / "reports" / run / (key + ".json")
    data = read_local(path, 4_000_000)
    expected = config["model_ids"][key]
    check(isinstance(expected, str) and 0 < len(expected) <= 128 and data["model_id"] == expected)
    digest = config["sha256"][key]
    check(re.fullmatch("[0-9a-f]{64}", digest) and data["sha256"] == digest)
    check(data["class_schema"] == SCHEMA and data["names"] == list(NAMES))
    rows = data["records"]
    check(isinstance(rows, list) and 1 <= len(rows) <= LIMIT)
    for row in rows:
        check(row["model_id"] == expected)
        # Expose only the selected replay slot. Keep research identifiers local.
        row["model_id"] = MODELS[key]
    return rows


def load_replay(run, key):
    return [observation(r, i, MODELS[key]) for i, r in enumerate(load_records(run, key))]


def events(tick, config, vision):
    for event in generate(tick, config):
        module = event["source"]["module"]
        if module == "vision":
            yield vision
            continue
        if module == "audio" and tick in (0, 3):
            event = audio(tick, cry=.86 if tick == 0 else .01, sobbing=.63 if tick == 3 else .01)
        event["session_id"] = HYBRID
        event["source"]["provenance"] = SYNTHETIC
        yield event
