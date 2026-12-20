"""Seeded, synthetic signals on a UTC simulation clock."""
from math import sin
from random import Random
from babycare.core.events import KINDS, utc
from babycare.vision.classes import SCHEMA

START = 1797588000
SESSION = "simulation-001"


def sample(module, tick, payload, status="ok", *, heartbeat=False):
    stamp = utc(START + tick)
    return dict(schema_version="1.0.0", session_id=SESSION,
                event_id=f"{module}-{tick}", sequence=tick+1,
                source=dict(node_id="local", module=module, model_id=f"mock-{module}"),
                event_type="system.heartbeat" if heartbeat else KINDS[module],
                capture_time_utc=stamp, timestamp_utc=stamp, monotonic_ns=tick*10**9,
                status=status, confidence=.95 if status == "ok" else None,
                is_mock=True, missing_fields=[] if status == "ok" else ["payload"],
                payload=payload if status == "ok" else {})


def vision(tick, visible=True, status="ok"):
    box = [320 + 32*sin(tick/7), 240, 218, 112, .35*sin(tick/9)]
    baby = dict(class_id=0, class_name="Baby", obb=box, confidence=.96)
    return sample("vision", tick, dict(class_schema=SCHEMA, image_size=[640, 480],
                                       detections=[baby] if visible else []), status)


def audio(tick, cry=.01, whimper=.02, sobbing=.01, status="ok"):
    return sample("audio", tick, dict(cry=cry, whimper=whimper, sobbing=sobbing), status)


def pose(tick):
    points = [dict(x=320+32*sin(tick/7)+dx, y=240+dy, quality=.91)
              for dx, dy in [(-62, 0), (0, 0), (46, -23), (46, 23)]]
    return sample("pose", tick, dict(person_id=1, keypoints=points))


def speech(tick, text="سلام"):
    return sample("speech", tick, dict(language="fa", duration_ms=800, text=text))


def generate(tick, config):
    rng = Random(config["seed"] + tick)
    phase = tick % 120
    if not 75 <= phase < 90:
        yield pose(tick)
    else:
        # A live pose producer with no new observation contrasts with audio silence.
        yield sample("pose", tick, {}, heartbeat=True)
    yield speech(tick, "move" if phase == 15 else "سلام")
    yield vision(tick, phase < 60 or phase >= 70, "missing" if 39 <= phase < 48 else "ok")
    if tick % config["window_s"] == 0 and not 93 <= phase < 108:
        yield audio(tick, cry=.86 if 42 <= phase < 51 else rng.random()*.08,
                    whimper=.44 if 6 <= phase < 15 else rng.random()*.09,
                    sobbing=.63 if 54 <= phase < 57 else .02)
    elif not 90 < phase < 108:
        yield sample("audio", tick, {}, heartbeat=True)
