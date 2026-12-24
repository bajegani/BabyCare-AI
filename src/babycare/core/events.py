"""BabyCare Event Protocol v1, simulation and opt-in hybrid replay profiles."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import math
from babycare.core.config import ROOT, unique
from babycare.vision.classes import NAMES
from babycare.vision.geometry import vertices

MAX_FRAME = 16384
KINDS = dict(vision="vision.detection", pose="pose.keypoints",
             audio="audio.classification", speech="speech.transcript")
SCHEMAS = {key: json.loads((ROOT / f"schemas/{key}_v1.json").read_text())
           for key in (*KINDS, "event", "fusion")}
TYPES = {int: "integer", float: "number", str: "string", bool: "boolean",
         list: "array", dict: "object", type(None): "null"}


HYBRID = "hybrid-replay-001"
REAL = "REAL_INFERENCE"
SYNTHETIC = "SYNTHETIC_OBSERVATION"
REPLAY_MODELS = ("replay-best", "replay-last")
# A separate opt-in profile leaves the frozen simulation schema unchanged.
REPLAY = deepcopy(SCHEMAS["event"])
REPLAY["properties"]["is_mock"] = dict(type="boolean")
source_spec = REPLAY["properties"]["source"]
source_spec["properties"].update(provenance=dict(enum=[REAL, SYNTHETIC]),
                                 latency_ms=dict(type=["number", "null"], minimum=0))
source_spec["required"].append("provenance")


class InvalidEvent(ValueError):
    """Definitive rejection before any admission side effects."""


def check(condition):
    if not condition:
        raise ValueError("invalid event")


def validate_shape(value, spec):
    """Evaluate the limited JSON Schema vocabulary used in schemas/."""
    if "enum" in spec:
        check(value in spec["enum"])
        return
    if "const" in spec:
        check(value is spec["const"])
    kind = TYPES.get(type(value))
    allowed = spec["type"]
    if isinstance(allowed, str):
        allowed = [allowed]
    check(kind in allowed or (kind == "integer" and "number" in allowed))
    if kind == "object" and "properties" in spec:
        properties = spec["properties"]
        check(set(spec["required"]) <= value.keys() <= properties.keys())
        for name, part in value.items():
            validate_shape(part, properties[name])
    elif kind == "array":
        check(spec["minItems"] <= len(value) <= spec["maxItems"])
        for part in value:
            validate_shape(part, spec["items"])
    elif kind == "string":
        check(spec["minLength"] <= len(value) <= spec["maxLength"])
        value.encode("utf-8")
    elif kind in ("integer", "number"):
        check(-1e100 <= value <= 1e100 and math.isfinite(value))
        check(spec.get("minimum", -math.inf) <= value <= spec.get("maximum", math.inf))


def milliseconds(value):
    """External clocks use nonnegative UTC seconds on the v1 millisecond grid."""
    if type(value) not in (int, float) or not 0 <= value < 253402300800:
        raise ValueError("invalid simulation clock")
    result = round(value * 1000)
    if result / 1000 != value:
        raise ValueError("expected millisecond precision")
    return result


def utc(seconds):
    whole, fraction = divmod(milliseconds(seconds), 1000)
    base = datetime.fromtimestamp(whole, timezone.utc)
    return base.replace(microsecond=fraction*1000).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def seconds(stamp):
    check(stamp.endswith("Z") and "T" in stamp)
    value = datetime.fromisoformat(stamp).timestamp()
    check(utc(value) == stamp)
    return value


def validate(event, *, hybrid=False):
    validate_shape(event, REPLAY if hybrid else SCHEMAS["event"])
    module = event["source"]["module"]
    heartbeat = event["event_type"] == "system.heartbeat"
    check(heartbeat or event["event_type"] == KINDS[module])
    source = event["source"]
    if hybrid:
        check(event["session_id"] == HYBRID)
    if hybrid and module == "vision":
        check(not heartbeat and event["is_mock"] is False and source["provenance"] == REAL)
        check(source["model_id"] in REPLAY_MODELS and "latency_ms" in source)
        check((source["latency_ms"] is not None) == (event["status"] == "ok"))
    else:
        check(event["is_mock"] is True and source["model_id"] == f"mock-{module}")
        if hybrid:
            check(source["provenance"] == SYNTHETIC and "latency_ms" not in source)
    captured = seconds(event["capture_time_utc"])
    check(captured <= seconds(event["timestamp_utc"]))
    payload = event["payload"]
    if event["status"] != "ok":
        check(event["confidence"] is None and not payload)
    else:
        check(not event["missing_fields"] and event["confidence"] is not None)
        if heartbeat:
            check(not payload)
        else:
            validate_shape(payload, SCHEMAS[module])
            if module == "vision":
                seen = set()
                for det in payload["detections"]:
                    check(det["class_name"] == NAMES[det["class_id"]])
                    w, h = payload["image_size"]
                    check(all(0 <= x <= w and 0 <= y <= h for x, y in vertices(det["obb"])))
                    key = (det["class_id"], *det["obb"])
                    check(key not in seen)
                    seen.add(key)
    return captured


def encode(event, *, hybrid=False):
    validate(event, hybrid=hybrid)
    frame = (json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n").encode()
    check(len(frame) <= MAX_FRAME)
    return frame


def decode(frame, *, hybrid=False):
    check(len(frame) <= MAX_FRAME and frame.endswith(b"\n") and b"\n" not in frame[:-1])
    event = json.loads(frame.decode("utf-8"), object_pairs_hook=unique)
    validate(event, hybrid=hybrid)
    return event
