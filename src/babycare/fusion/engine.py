from collections import deque
from copy import deepcopy
from types import MappingProxyType

from babycare.core.config import CONFIDENCE_LIMITS, validate_config
from babycare.core.events import HYBRID, REAL, SYNTHETIC, InvalidEvent, milliseconds, seconds, utc, validate
from babycare.fusion.state import Sensors
from babycare.robotics.simulator import Simulator
from babycare.simulation.generator import SESSION


# One timestamp quantum either side of the nominal capture interval.
JITTER_MS = 1


class Engine:
    def __init__(self, config, log=None, *, required_log=False, hybrid=False):
        if hybrid and log is not None:
            raise ValueError("private replay cannot use event logs")
        self.hybrid = hybrid
        # A caller changing thresholds mid-pair would invalidate continuity.
        self.config = MappingProxyType(validate_config(dict(config)))
        self.sensors = Sensors(self.config)
        self.robot = Simulator(self.config)
        if required_log and not callable(log):
            raise ValueError("mandatory sink missing")
        self.log = log
        self.required_log = required_log
        self.log_failures = 0
        self.timeline = deque(maxlen=12)
        self.window_ms = self.config["window_s"] * 1000
        self.whimpers = deque(maxlen=2)
        self.visible_since = None
        self.vision_floor = 0
        self.attempted_capture = None
        self.request_at = None
        self.pending = None
        self.now_ms = 0
        self.count = 0

    def _advance(self, now_ms):
        if now_ms < self.now_ms:
            raise ValueError("clock reversal")
        if now_ms > self.now_ms:
            self.finish_tick()
        self.now_ms = now_ms
        # A contact timeout ends the old interval even if its observation TTL
        # would have extended further. Skipping idle ticks must not move this cut.
        for module, worker in self.sensors.workers.items():
            boundary = worker.advance(now_ms)
            if boundary is not None:
                self._interrupt(module, boundary, retire=bool(worker.attempt))
        # Expire the OLD evidence before a replacement can hide a gap.
        if self.visible_since is not None:
            expiry = self.sensors.data["vision"].captured_ms + self.sensors.ttl_ms["vision"]
            if now_ms >= expiry:
                self.visible_since = None
                self.vision_floor = expiry
        self._expire_whimpers()

    def _interrupt(self, module, boundary, *, retire=False):
        self.sensors.interrupt(module, retire=retire)
        if module not in ("vision", "audio"):
            return
        if self.pending is not None:
            self._record(self.pending)
            self.pending = None
        self.request_at = None
        if module == "vision":
            self.visible_since = None
            self.vision_floor = max(self.vision_floor, boundary)
            self._expire_whimpers()
        else:
            self.whimpers.clear()

    def _worker(self, module, now):
        if type(module) is not str or module not in self.sensors.workers:
            raise ValueError("unknown worker")
        self._advance(milliseconds(now))
        return self.sensors.workers[module]

    def restart_worker(self, module, now):
        """Local simulator control only. Ingress cannot authorize generation changes."""
        worker = self._worker(module, now)
        worker.restart(self.now_ms)
        self._interrupt(module, self.now_ms, retire=True)
        return worker.generation

    def set_connected(self, module, connected, now):
        """Signal a simulated transport link change without resetting sequence."""
        if type(connected) is not bool:
            raise ValueError("expected boolean link state")
        worker = self._worker(module, now)
        if worker.set_connected(connected, self.now_ms):
            self._interrupt(module, self.now_ms)

    def _expire_whimpers(self):
        while self.whimpers and (self.whimpers[0] < self.vision_floor
                                 or self.now_ms - self.whimpers[0] >= self.sensors.ttl_ms["audio"]):
            self.whimpers.popleft()

    def ingest(self, event, now, *, arrival=None):
        try:
            captured = milliseconds(validate(event, hybrid=self.hybrid))
            published = milliseconds(seconds(event["timestamp_utc"]))
            received = milliseconds(now if arrival is None else arrival)
            processed = milliseconds(now)
            if event["session_id"] != (HYBRID if self.hybrid else SESSION) or not published <= received <= processed:
                raise ValueError("invalid session or time")
            if processed < self.now_ms:
                raise ValueError("clock reversal")
        except (ValueError, RecursionError, OverflowError) as exc:
            raise InvalidEvent("invalid event or time") from exc
        self._advance(processed)
        outcome = self.sensors.update(deepcopy(event), captured, published, processed)
        if outcome != "accepted":
            return outcome
        module = event["source"]["module"]
        health = self.sensors.health(processed)
        evidence = self._evidence(health)
        if self.pending is not None:
            # A later input in this tick supersedes the provisional decision.
            self._record(self.pending)
            self.pending = None
        if module in evidence:
            self._observe(module, captured, evidence[module])
        self.count += 1
        decision = self._decide(evidence)
        record = dict(event_id=event["event_id"], received_utc=utc(received / 1000),
                      processed_utc=utc(now), timestamp_utc=event["timestamp_utc"],
                      capture_time_utc=event["capture_time_utc"], source=module,
                      worker_generation=self.sensors.workers[module].generation,
                      model_id=event["source"]["model_id"], confidence=event["confidence"],
                      vision_evidence=evidence["vision"], audio_evidence=evidence["audio"],
                      status=event["status"], request_emitted=False, **decision)
        if self.hybrid:
            record.update(provenance=event["source"]["provenance"], source_is_mock=event["is_mock"])
        if not self.hybrid and self._confirmable():
            self.pending = record
        else:
            self._record(record)
        return outcome

    def _record(self, record):
        self.timeline.append(record)
        if self.log is not None:
            try:
                self.log(record.copy())
            except Exception:
                # A diagnostic failure cannot undo the decision. Retain no payload.
                self.log_failures = min(self.log_failures+1, 2**31-1)
                if self.required_log:
                    raise RuntimeError("required evidence unavailable") from None

    def _evidence(self, health):
        """Only fresh observations can supply evidence. Health stays independent."""
        result = {}
        for module in ("vision", "audio"):
            if health[module] != "ok":
                result[module] = "stale" if health[module] == "stale" else "unavailable"
                continue
            observation = self.sensors.data[module]
            if observation.confidence < self.config[f"min_{module}_confidence"]:
                result[module] = "uncertain"
            elif module == "audio":
                result[module] = "supported"
            else:
                # One qualifying Baby box suffices. Other classes cannot vote.
                best = max((d["confidence"] for d in observation.payload["detections"]
                            if d["class_id"] == 0), default=None)
                if best is None:
                    result[module] = "no_detection"
                elif best < self.config["min_baby_confidence"]:
                    result[module] = "uncertain"
                else:
                    result[module] = "supported"
        return result

    def _observe(self, module, captured, support):
        if module == "vision":
            # Ordered vision makes one interval sufficient for the entire
            # uninterrupted visible history, regardless of the frame rate.
            if support != "supported":
                self.visible_since = None
                self.vision_floor = max(self.vision_floor, captured + 1)
                self._expire_whimpers()
            elif self.visible_since is None:
                self.visible_since = max(captured, self.vision_floor)
        elif (captured >= self.vision_floor and support == "supported" and not self._alert_score()
              and self.sensors.payload("audio")["whimper"] >= self.config["threshold"]):
            self.whimpers.append(captured)
        else:
            self.whimpers.clear()

    def _alert_score(self):
        audio = self.sensors.payload("audio")
        return max(audio["cry"], audio["sobbing"]) >= self.config["threshold"]

    def _candidate(self):
        return (self.visible_since is not None and len(self.whimpers) > 0
                and self.visible_since <= self.whimpers[-1]
                and self.now_ms - self.whimpers[-1] <= self.window_ms + JITTER_MS)

    def _confirmable(self):
        if len(self.whimpers) != 2 or not self._candidate():
            return False
        first, second = self.whimpers
        # Wait until vision covers the second capture. Otherwise a matching
        # negative frame could still arrive after an audio-first request.
        return (first >= self.visible_since and self.sensors.data["vision"].captured_ms >= second
                and abs(second - first - self.window_ms) <= JITTER_MS
                and self.attempted_capture != second)

    def finish_tick(self):
        """Commit at most one proposal after all inputs for this tick are known."""
        if self.pending is None:
            return
        record, self.pending = self.pending, None
        self.attempted_capture = self.whimpers[-1]
        result = self.robot.request(self.now_ms / 1000, "simulate_lullaby", True)
        if result == "SIMULATED_LULLABY_REQUEST":
            self.request_at = self.now_ms
            evidence = self._evidence(self.sensors.health(self.now_ms))
            record.update(self._decide(evidence), request_emitted=True)
        self._record(record)

    def _decide(self, evidence):
        if evidence["audio"] == "stale":
            state, reason = "DATA_STALE", "Audio window expired"
        elif evidence["audio"] == "unavailable":
            state, reason = "AUDIO_UNAVAILABLE", "No usable audio"
        elif evidence["audio"] == "uncertain":
            state = "EVIDENCE_UNCERTAIN"
            reason = ("Possible cry or sobbing with low audio confidence" if self._alert_score()
                      else "Low audio confidence")
        elif self._alert_score():
            state, reason = "ATTENTION_REQUIRED", "Cry or sobbing at or above threshold"
        elif evidence["vision"] == "stale":
            state, reason = "DATA_STALE", "Vision window expired"
        elif evidence["vision"] == "unavailable":
            state, reason = "SENSOR_DEGRADED", "Vision unavailable"
        elif evidence["vision"] == "uncertain":
            state, reason = "EVIDENCE_UNCERTAIN", "Baby visibility uncertain"
        elif self.request_at == self.now_ms:
            state, reason = "SIMULATED_LULLABY_REQUEST", "Two consecutive whimper windows"
        elif self._candidate():
            state, reason = "WHIMPER_CANDIDATE", "Whimper with recent baby detection"
        else:
            state, reason = "MONITORING", "No alert condition"
        if self.hybrid:
            reason = "Demo · synthetic audio · " + reason
        return dict(state=state, reason=reason, is_mock=True)

    def snapshot(self, now):
        self._advance(milliseconds(now))
        self.finish_tick()
        health = self.sensors.health(self.now_ms)
        evidence = self._evidence(health)
        payload = self.sensors.payload
        result = dict(**self._decide(evidence), clock=utc(now), count=self.count,
                    workers=self.sensors.worker_snapshot(self.now_ms),
                    worker_timeout_s=self.config["worker_timeout_s"],
                    health=health, degraded=any(s != "ok" for s in health.values()),
                    evidence=evidence, visible=evidence["vision"] == "supported",
                    robot=self.robot.state(now), calibration=self.config["calibration"],
                    calibrated=False, confidence_thresholds={k: self.config[k] for k in CONFIDENCE_LIMITS},
                    threshold=self.config["threshold"], window_s=self.config["window_s"],
                    physical="BLOCKED", timeline=[r.copy() for r in self.timeline],
                    audio=payload("audio").copy() if health["audio"] == "ok" else {},
                    detections=deepcopy(payload("vision")["detections"]) if health["vision"] == "ok" else [],
                    points=[] if self.hybrid else deepcopy(self.sensors.points(self.now_ms, health)))
        if self.hybrid:
            observation = self.sensors.data.get("vision")
            result.update(mode="HYBRID DEMO", provenance=dict(vision=REAL, audio=SYNTHETIC,
                          pose=SYNTHETIC, speech=SYNTHETIC),
                          inference=observation.source.copy() if observation else None)
        return result
