import json
import unittest
from babycare.core.config import load
from babycare.core.events import validate_shape
from babycare.vision.classes import NAMES, SCHEMA, canonical, legacy_status


def synthetic_records():
    """Illustrative lineage only. No measured results or actual training runs."""
    return [
        dict(model_id=name, parent_model=parent, is_mock=True,
             class_schema="babycare.vision.classes.v2.0", verification_status="metadata_only",
             obb_map50_95=None, checkpoint_sha256=None)
        for name, parent in (("mock-left", None), ("mock-right", None), ("mock-child", "mock-right"))
    ]


def validate_synthetic_lineage(records):
    fields = dict(model_id={"type": "string", "minLength": 1, "maxLength": 32},
                  parent_model={"type": ["string", "null"], "minLength": 1, "maxLength": 32},
                  is_mock={"type": "boolean", "const": True}, class_schema={"enum": [SCHEMA]},
                  verification_status={"enum": ["metadata_only"]},
                  obb_map50_95={"type": "null"}, checkpoint_sha256={"type": "null"})
    seen = set()
    for record in records:
        validate_shape(record, dict(type="object", required=list(fields), properties=fields))
        parent = record["parent_model"]
        if record["model_id"] in seen or (parent is not None and parent not in seen):
            raise ValueError("invalid synthetic lineage")
        seen.add(record["model_id"])


class Foundation(unittest.TestCase):
    def test_config(self):
        self.assertEqual(load({"port": 9000})["port"], 9000)
        for setting in ({"seed": True}, {"audio_stale_s": 3}, {"port": 0},
                        {"threshold": float("nan")}, {"cooldown_s": -1}, {"unknown": 1}):
            with self.subTest(setting=setting), self.assertRaises(ValueError):
                load(setting)

    def test_mapping(self):
        self.assertEqual(list(NAMES), "Baby Head Face Hand Foot Arm Leg Torso".split())
        for i in range(8):
            self.assertEqual(canonical(i), i)
            if i < 5:
                self.assertEqual(canonical(i, 5), i)
            else:
                self.assertEqual(legacy_status(i), "unsupported")
                with self.assertRaises(ValueError):
                    canonical(i, 5)
        for i, count in [(0, 7), (8, 8), (True, 5), (-1, 5)]:
            with self.assertRaises(ValueError):
                canonical(i, count)

    def test_synthetic_manifests(self):
        records = json.loads(json.dumps(synthetic_records()))
        validate_synthetic_lineage(records)
        self.assertEqual({m["model_id"]: m["parent_model"] for m in records},
                         {"mock-left": None, "mock-right": None, "mock-child": "mock-right"})
        for record in records:
            self.assertIs(record["is_mock"], True)
            self.assertEqual(record["class_schema"], SCHEMA)
            self.assertEqual(record["verification_status"], "metadata_only")
            self.assertIsNone(record["obb_map50_95"])
            self.assertIsNone(record["checkpoint_sha256"])

    def test_invalid_synthetic_lineage(self):
        for field, value in (("parent_model", "unknown"), ("parent_model", "mock-child"),
                             ("model_id", "mock-right"), ("class_schema", "unknown"),
                             ("verification_status", "measured"), ("is_mock", False),
                             ("obb_map50_95", 0.1), ("checkpoint_sha256", "unexpected")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                records = synthetic_records()
                records[-1][field] = value
                validate_synthetic_lineage(records)
