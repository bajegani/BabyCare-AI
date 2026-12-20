import json
from babycare.core.config import ROOT

_manifest = json.loads((ROOT / "configs/classes_v2.json").read_text())
SCHEMA = "babycare.vision.classes.v2.0"
NAMES = tuple(_manifest["classes"])
LEGACY = tuple(_manifest["legacy_v1"])
if (_manifest["schema"] != SCHEMA or LEGACY != tuple(range(5)) or
        NAMES != tuple("Baby Head Face Hand Foot Arm Leg Torso".split())):
    raise ValueError("incompatible class manifest")


def canonical(index, count=8):
    if type(index) is not int or type(count) is not int or count not in (5, 8) or not 0 <= index < count:
        raise ValueError("invalid class mapping")
    return LEGACY[index] if count == 5 else index


def legacy_status(index):
    return "supported" if canonical(index) in LEGACY else "unsupported"
