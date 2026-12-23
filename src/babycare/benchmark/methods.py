"""Paired readouts. No truth, policy controls or transport in this adapter."""
from babycare.core.events import validate
from babycare.fusion.engine import Engine
from babycare.simulation.generator import START

METHODS = ("M1", "M2", "M3", "M4", "M5", "ttl4", "resolve")
ABSTAIN = {"DATA_STALE", "AUDIO_UNAVAILABLE", "SENSOR_DEGRADED"}


class Ungated(Engine):
    def _evidence(self, health):
        result = super()._evidence(health)
        for module, status in result.items():
            if status == "uncertain":
                empty = module == "vision" and not any(
                    box["class_id"] == 0 for box in self.sensors.payload(module)["detections"])
                result[module] = "no_detection" if empty else "supported"
        return result


def readout(state):
    if state == "EVIDENCE_UNCERTAIN":
        return "U"
    if state in ABSTAIN:
        return "?"
    if state == "ATTENTION_REQUIRED":
        return "+"
    if state in ("MONITORING", "WHIMPER_CANDIDATE", "SIMULATED_LULLABY_REQUEST"):
        return "-"
    raise ValueError(state)


def evaluate(stream, config, ablations=True):
    engines = {"M4": Ungated(config), "M5": Engine(config)}
    if ablations:
        engines["ttl4"] = Engine(dict(config, audio_stale_s=4))
    predictions = {m: [] for m in (METHODS if ablations else METHODS[:5])}
    connected, display, expires = True, None, 0
    trace = []
    for t, (link, arrivals) in enumerate(stream):
        now = START + t
        if link is not None:
            connected, display = link, None
            for engine in engines.values():
                engine.set_connected("audio", link, now)
        visible = None
        outcomes = []
        for event in arrivals:
            validate(event)
            payload = event["payload"]
            ok = event["status"] == "ok"
            if event["source"]["module"] == "vision":
                visible = any(d["class_id"] == 0 for d in payload["detections"]) if ok else None
            elif event["source"]["module"] == "audio" and connected:
                display = max(payload["cry"], payload["sobbing"]) >= config["threshold"] if ok else None
                expires = t + 3
            for key, engine in engines.items():
                outcome = engine.ingest(event, now)
                if key == "M5":
                    outcomes.append(outcome)
        sound = display if t < expires else None
        predictions["M1"].append("?")
        predictions["M2"].append("?" if sound is None else "+" if sound else "-")
        predictions["M3"].append("?" if None in (sound, visible) else "+" if sound and visible else "-")
        for key, engine in engines.items():
            snap = engine.snapshot(now)
            if snap["physical"] != "BLOCKED" or snap["is_mock"] is not True:
                raise RuntimeError("simulation invariant")
            predictions[key].append(readout(snap["state"]))
            if key == "M5":
                trace.append(dict(state=snap["state"], evidence=snap["evidence"],
                                  admissions=outcomes, is_mock=True))
        if ablations:
            last = predictions["M5"][-1]
            predictions["resolve"].append("-" if last == "U" else last)
    return {key: "".join(seq) for key, seq in predictions.items()}, trace


def pair_probe(stream, config):
    """Complete synchronous fixtures only. Compare one changed predicate per probe."""
    _, trace = evaluate(stream, config, False)
    stamps, visible = [], []
    for t, (_, arrivals) in enumerate(stream):
        frame, *sounds = arrivals
        visible.append(bool(frame["payload"]["detections"]))
        if sounds and sounds[0]["payload"]["whimper"] >= config["threshold"]:
            stamps.append(t)
    first, last = stamps
    continuous = all(visible[first:last+1])
    aligned = last - first == config["window_s"]
    emitted = sum(row["state"] == "SIMULATED_LULLABY_REQUEST" for row in trace)
    if emitted != int(continuous and aligned):
        raise RuntimeError("pair fixture disagrees with Engine")
    return dict(production=emitted, relax_spacing=int(continuous),
                endpoints_only=int(visible[first] and visible[last] and aligned))
