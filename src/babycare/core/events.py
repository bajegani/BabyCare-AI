"""BabyCare Event Protocol v1, local synthetic ingress profile."""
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


def validate(event):
    validate_shape(event, SCHEMAS["event"])
    module = event["source"]["module"]
    heartbeat = event["event_type"] == "system.heartbeat"
    check(heartbeat or event["event_type"] == KINDS[module])
    check(event["source"]["model_id"] == f"mock-{module}")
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


def encode(event):
    validate(event)
    frame = (json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n").encode()
    check(len(frame) <= MAX_FRAME)
    return frame


def decode(frame):
    check(len(frame) <= MAX_FRAME and frame.endswith(b"\n") and b"\n" not in frame[:-1])
    event = json.loads(frame.decode("utf-8"), object_pairs_hook=unique)
    validate(event)
    return event
