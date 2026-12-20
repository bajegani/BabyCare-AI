"""Only simulation is configurable. Project resources belong to the checkout."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HOST = "127.0.0.1"
LOCKED = dict(mode="simulation", backend="simulator", physical_enabled=False,
              autonomous_motion=False, real_playback=False, external_connections=False,
              bind_host=HOST, calibration="experimental")
LIMITS = dict(port=(1024, 65535), seed=(0, 2**32-1), window_s=(1, 60),
              visibility_s=(1, 60), audio_stale_s=(2, 600),
              worker_timeout_s=(1, 600), restart_attempts=(1, 8), restart_backoff_s=(1, 8),
              lullaby_s=(1, 600), cooldown_s=(1, 3600))
CONFIDENCE_LIMITS = ("min_vision_confidence", "min_baby_confidence", "min_audio_confidence")


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


def load(overrides=None):
    data = json.loads((ROOT / "configs/simulation.json").read_text(), object_pairs_hook=unique)
    if overrides is not None:
        data.update(overrides)
    return validate_config(data)


def validate_config(data):
    if set(data) != LOCKED.keys() | LIMITS.keys() | {"threshold", *CONFIDENCE_LIMITS}:
        raise ValueError("unknown or missing configuration")
    for key, value in LOCKED.items():
        if type(data[key]) is not type(value) or data[key] != value:
            raise ValueError(f"locked setting {key}")
    for key, (low, high) in LIMITS.items():
        if type(data[key]) is not int or not low <= data[key] <= high:
            raise ValueError(key)
    for key in ("threshold", *CONFIDENCE_LIMITS):
        if type(data[key]) not in (int, float) or not 0 < data[key] <= 1:
            raise ValueError(key)
    if data["audio_stale_s"] <= data["window_s"]:
        raise ValueError("audio expiry must exceed the window")
    return data
