# Local simulation protocol v1.0.0

One UTF-8 JSON object per LF-terminated frame, at most 16,384 bytes including LF. TCP uses one outstanding event per connection. The client waits for a one-line ASCII acknowledgement before sending the next frame. The receiver closes incomplete or oversized streams. Socket timeouts are three seconds. The client retries once after a connection error.

## Ingress

Validate the envelope against `schemas/event_v1.json` and the matching payload schema in `schemas/`. The Python validator also checks model identity, class names, geometry, payload consistency, time and finite values. The supported profile uses the fixed session `simulation-001`, node `local`, each module's `mock-<module>` identifier and mandatory `is_mock=true`. No physical, command or derived event is accepted as input.

| Event | Payload on success |
|---|---|
| vision.detection | Original image dimensions and zero or more unique V2 detections with confidence and oriented rectangle |
| pose.keypoints | Synthetic person ID and image points with per-point quality |
| audio.classification | Independent scores for cry, whimper and sobbing |
| speech.transcript | Language, mock text and duration. Text never reaches the timeline. |
| system.heartbeat | Empty object. Records liveness without extending the last observation. |

Status other than ok uses an empty payload and null confidence. Unknown data never becomes a zero score. An ok event requires numeric confidence. Event confidence, detection confidence, keypoint quality and all audio class scores must be finite numbers in [0, 1]. Booleans and numeric strings are invalid. Zero passes validation and supplies no positive confidence.

## Simulation clocks

All four times share the synthetic UTC epoch. Use nonnegative seconds on the millisecond grid for the Python API and canonical UTC strings ending in Z for the wire and log. The required order is capture ≤ publication ≤ arrival ≤ processing.

| Time | Input | Meaning |
|---|---|---|
| Capture | `capture_time_utc` | Observation instant or audio window reference. Drives spacing and age. |
| Publication | `timestamp_utc` | Producer releases the event. |
| Arrival | `Engine.ingest(event, now, arrival=...)` | Receiver obtains the frame. Recorded as `received_utc`. Defaults to `now` for synchronous callers. |
| Processing | `now` on ingest or snapshot | Engine evaluates evidence. Recorded as `processed_utc` for accepted observations. |

The producer supplies only the first two fields. `monotonic_ns` is a source-local order check. Cross-source comparisons use synthetic UTC. An earlier arrival can describe queued input. Processing must never regress, including after a snapshot. A forward jump closes the old tick and expires evidence before a replacement is admitted. Invalid input raises `ValueError` at engine ingress. A validated duplicate, stale frame or order rejection still advances processing time without refreshing data.

Sequence must increase within each module generation and may skip ticks. Capture, publication and source monotonic time cannot regress. Each module has one observation per capture millisecond. Heartbeats use distinct sequences and IDs. A failure heartbeat at an observation's capture instant revokes support. Recovery from an explicit failure requires a later capture.

## Worker generation and contact

The optional top-level integer `worker_generation` ranges from 0 to 2,147,483,647. Omission selects generation 0. Keep the existing run-level `session_id`. Use the legacy envelope without the optional field for older validators. Generation 0 shares the original session-wide ID namespace. Later generations scope IDs by module and generation. Recent ID checks cover 1,024 accepted frames including contacts. Within-generation ordering survives ID eviction.

Only the local simulator can start a restart cycle. Ingress cannot request a restart or change generation. A new generation accepts reset sequence and source monotonic values, including zero, and requires captures at or after its start. Retry attempts get distinct generations. A reconnect keeps the current generation and ordering. The [supervision contract](../decisions/0005-worker-recovery.md) includes controls and a worked example.

Accepted observations, statuses and heartbeats provide contact. Heartbeats have an empty payload and use the worker timeout independently of the observation TTL. Observations must pass both limits. Age uses capture time, so queue delay consumes the budget. At an exact deadline the lifecycle advances before checking the new frame. Heartbeat-only recovery never supplies evidence. Healthy heartbeats do not increment the observation count. An error heartbeat produces a status record.

| Reply | Meaning |
|---|---|
| accepted | Observation or unavailable status recorded |
| heartbeat | Healthy worker contact only |
| invalid | Framing, validation, session or clock violation |
| stale | Capture age at processing reached or exceeded its limit |
| duplicate | Recent scoped ID, last sequence or repeated observation capture |
| out_of_order | Sequence, capture, publication or source monotonic time regressed |
| retired | Earlier generation or current attempt already retired |
| unauthorized | Unissued future generation |
| disconnected | Simulated link down for this active generation |

The `stale` reply also covers captures before a recovery boundary. Snapshots expose `worker_timeout_s` and a detached `workers` entry for each module. Fields include state, generation, connected, alive, contact and heartbeat ages in milliseconds, observation freshness, attempt, maximum attempts and milliseconds to the next deadline. Unknown link or contact values and absent timers use null. Each timeline record includes its source generation. The simulated link is independent of the dashboard HTTP connection.

## Confidence and uncertainty

The [C3-B decision](../decisions/0004-confidence.md) uses three independent, experimental and uncalibrated confidence minimums. `min_vision_confidence`, `min_baby_confidence` and `min_audio_confidence` default to 0.5. The existing `threshold` of 0.15 applies to audio class scores. All four settings require finite numbers in (0, 1]. Comparisons include equality.

Snapshots include `evidence.vision`, `evidence.audio`, `confidence_thresholds`, `calibration="experimental"` and `calibrated=false`. Timeline records include `vision_evidence` and `audio_evidence`. Health reports effective availability. An otherwise fresh ok observation is masked as missing when its worker loses support. Only health affects `degraded`.

| Evidence | Meaning |
|---|---|
| `unavailable` | Missing or unusable observation |
| `stale` | Expired observation or explicit stale status |
| `uncertain` | Fresh event below its confidence minimum, or only weak Baby boxes |
| `no_detection` | Sufficient vision event confidence with no Baby box |
| `supported` | Fresh audio meeting its event minimum, or fresh vision meeting both event and Baby box minimums |

`visible=true` requires supported vision. False means visibility has not been confirmed. Neither a weak detection nor an empty frame establishes absence. Fresh raw scores and boxes remain available for inspection. Consumers should check evidence before interpreting them.

## Fusion and output

Freshness requires processing time minus capture time strictly below the TTL. Vision uses `visibility_s` (2 s). Audio, pose and speech use `audio_stale_s` (10 s). Missing sources have no observation. Explicit unavailable statuses replace usable data. A healthy heartbeat never renews an observation.

- Supported audio with cry or sobbing at or above threshold raises attention regardless of other workers. Uncertain audio returns `EVIDENCE_UNCERTAIN` and explicitly flags possible cry or sobbing when the score qualifies. With supported audio below the alert threshold, uncertain vision returns `EVIDENCE_UNCERTAIN`. Speech contributes status only. Pose overlays use the newest retained fresh pose at or before fresh vision, strictly less than one vision TTL behind it. Otherwise points are empty.
- A supported whimper at or above threshold needs supported visibility covering its capture. The candidate lasts at most `window_s` plus 1 ms after capture. Two consecutive qualifying audio observations must both be fresh, spaced by `window_s` ±1 ms inclusive, with continuous supported visibility through the second capture and up to processing. The newest vision capture must have reached the second audio capture. Expiry, uncertainty, loss of detection or worker failure breaks the corresponding evidence. Later data cannot repair an expired interval.
- Submit a tick's inputs before closing it. `finish_tick()`, `snapshot(now)` or advancing to a later processing time closes the current group. The last potentially confirming log row waits for closure. A later input at a closed timestamp starts another group and cannot undo a prior request. Snapshots are detached copies. Repeated reads at the same time are idempotent.
- Each accepted observation yields one minimized record in ingress order. The record carries all four timestamps. `source` identifies that input. `request_emitted=true` on the closing row counts one new simulated request, even if a pose or speech event happened to arrive last. Only vision and audio supply decision evidence. Sum this flag instead of counting state labels. No transcript is retained.

See [Decision 0003](../decisions/0003-temporal-fusion.md) for buffer bounds, examples and the scope of order independence.

The dashboard reads a local snapshot at GET /state. It includes a decision matching `fusion_v1.json`, health per worker, scores, mock geometry, robot state and up to 12 minimized records. Alerts, health, safety and simulator state are internal snapshot fields in this profile. They are never accepted as TCP commands. Logs rotate at 2 MB with two backups and retain decision metadata only.

OBB uses [cx, cy, long_side, short_side, radians] in original image pixels. Positive rotation is counterclockwise, angles are in [-π/2, π/2), and length is at least width. Vertices run clockwise starting at the topmost then leftmost corner. The simulation requires every corner inside the frame.
