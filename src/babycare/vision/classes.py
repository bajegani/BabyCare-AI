"""Canonical V2 manifest. Historical indices are outside this contract."""
import json
from babycare.core.config import ROOT, unique

SCHEMA = "babycare.vision.classes.v2.0"


def parse_manifest(text):
    manifest = json.loads(text, object_pairs_hook=unique)
    expected = "Baby Head Face Hand Foot Arm Leg Torso".split()
    if manifest != {"schema": SCHEMA, "classes": expected}:
        raise ValueError("incompatible class manifest")
    return tuple(expected)


NAMES = parse_manifest((ROOT / "configs/classes_v2.json").read_text())


def canonical(index, count=8):
    if type(index) is not int or type(count) is not int or count != len(NAMES) or not 0 <= index < count:
        raise ValueError("invalid V2 class mapping")
    return index
