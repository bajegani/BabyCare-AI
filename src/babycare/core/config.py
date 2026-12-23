"""Only simulation is configurable. Resource lookup never searches the working directory."""
import json
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
# A regular wheel carries the JSON directories inside babycare itself.
SOURCE = (PACKAGE.parent.name == "src" and (PACKAGE.parent.parent / "pyproject.toml").is_file()
          and not (PACKAGE / "configs").exists() and not (PACKAGE / "schemas").exists())
ROOT = PACKAGE.parent.parent if SOURCE else PACKAGE
HOST = "127.0.0.1"
LOCKED = dict(mode="simulation", backend="simulator", physical_enabled=False,
              autonomous_motion=False, real_playback=False, external_connections=False,
              bind_host=HOST, calibration="experimental")
LIMITS = dict(port=(1024, 65535), seed=(0, 2**32-1), window_s=(1, 60),
              visibility_s=(1, 60), audio_stale_s=(2, 600),
              worker_timeout_s=(1, 600), restart_attempts=(1, 8), restart_backoff_s=(1, 8),
              lullaby_s=(1, 600), cooldown_s=(1, 3600))
CONFIDENCE_LIMITS = ("min_vision_confidence", "min_baby_confidence", "min_audio_confidence")


def runtime_directory(root, kind):
    """Use a trusted working directory for wheel runs, never site-packages."""
    if kind not in ("logs", "reports"):
        raise ValueError("invalid output category")
    base = root if SOURCE else Path.cwd()
    if not SOURCE and base.is_relative_to(PACKAGE):
        raise ValueError("use a working directory outside the package")
    runtime = base / "runtime"
    target = runtime / kind
    if runtime.resolve() != runtime or target.resolve() != target:
        raise ValueError("linked output directory")
    runtime.mkdir(mode=0o700, exist_ok=True)
    target.mkdir(mode=0o700, exist_ok=True)
    return target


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
