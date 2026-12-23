# Local simulation protocol v1.0.0

## TCP profile and ACK version 1

Use one UTF-8 JSON event per LF-terminated frame, at most 16,384 bytes including LF. Keep one outstanding event per connection. Pipelining is unsupported. Fragmentation is allowed. A complete invalid event receives an invalid reply without admission. Oversize, incomplete, coalesced extra bytes or expired frame reads close the connection without a guaranteed reply. Reads have an absolute three-second default budget including idle time. Connect and write timeouts also default to three seconds. The loopback server supports eight active sockets and serializes engine admission.

Replies are ASCII JSON objects terminated by LF, at most 256 bytes including LF. Exactly three unique keys are required.

| Key | Value |
|---|---|
| `ack` | Integer 1 |
| `sha256` | Lowercase SHA-256 hex of the exact request bytes including LF |
| `result` | One string from the admission table below |

The digest covers session, source, worker generation, ID, sequence, time and content. Use the original bytes without reserialization. Success for a healthy heartbeat is `heartbeat`. Other successes use `accepted`. A success says that the engine admitted the input. Tick closure determines any simulated effect separately. The digest provides correlation only. Legacy text replies remain confined to the in-memory exchange test helper. The TCP endpoints must be upgraded together.

The sender validates before sending, freezes one frame and retries once on a fresh socket after I/O failure or an invalid, unrelated or inconsistent ACK. A correlated rejection on the first attempt is final. Two failed connects before writing raise the connection error. Once a write might have occurred, exhaustion or a rejection after an ambiguous attempt raises `DeliveryUncertain`. A duplicate reply identifies suppression, without proving which payload was previously admitted. A successful retry resolves admission. Never manufacture a fresh sequence or generation to force acceptance.

[Decision 0006](../decisions/0006-transport-reliability.md) describes the one-engine deduplication boundary, shutdown, live driver admission window and residual risks. TCP reconnects do not authorize a generation change or renew contact. The live driver uses local admission evidence to isolate missed observations even when reply delivery fails.

**Verified C3-D example.** The paced 1,800-tick run admitted 5,700 records plus 1,245 healthy contacts. After 15 post-admission reply losses the sender saw 5,685 accepted replies, 1,245 heartbeat replies and 15 duplicate replies on retry. It reported 15 uncertain deliveries. The receiver suppressed all repeats. The resulting 15 simulated starts matched the fault-free replay.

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

## C3-R admission boundary

The wire format stays at v1. Decode and validation failures and a definitive pre-admission session or time rejection produce invalid. Under the admission lock the receiver checks worker state and duplicate history, updates the engine and records the decision or pending tick. Success acknowledges that admission. Tick closure may emit a later mock request. Optional logging failure increments a saturating counter and leaves admission intact. Disk diagnostics hash the event ID. The local timeline still contains synthetic IDs. Use only generated test data.

Unexpected transition exceptions, including a failed mandatory validation sink, retire the receiver without a definitive reply. The live driver aborts on this failure. A client with an attempted write may retry once and report delivery uncertainty. Receiver replacement requires explicit state review. Bounded in-memory history cannot establish durable exactly-once delivery across restart. The timer API validates open clocks on the same UTC millisecond grid. Closing always cancels the timer and permanently blocks requests.

## Current presentation and validation

The event and acknowledgment wire contracts remain at v1. The dashboard presentation schema is separately versioned at 2. See [the presentation contract](../architecture/dashboard.md) and [protocol 2 validation](../architecture/automation.md) for completed publication and per-reader evidence.
