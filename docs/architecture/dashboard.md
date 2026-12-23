# Dual-view dashboard · C3-E

**SIMULATION ONLY.** This research interface cannot establish infant safety. It has no medical validation, real inputs, playback or physical backend.

## Data flow

The local driver closes a synthetic tick and takes the normal engine snapshot. The same thread then calls `Presentation.frame` before advancing the engine. It reads four current observations, adds age and confidence, and copies the last 12 alert transitions. Live mode adds process and transport samples once per tick. It replaces the published dictionary as a unit. Neither HTTP route calls the engine or starts a worker. GET / serves the template. GET /state serializes the latest frame. Both use no-store.

Offline mode embeds 120 frames in the same template with angle brackets escaped at the script boundary. Rendering uses text nodes. No speech text is retained. Only the selected view renders. The page retains one live snapshot and one polling chain or one offline replay interval. Upstream limits are 64 boxes and 25 keypoints. A disconnected or invalid stream hides observations. The live watchdog also hides them after three seconds without clock progress. A later valid advancing response restores the display. Timer throttling and the 2.5 s fetch timeout affect detection time.

## Interpretation

- Caregiver shows worker availability separately from observation age and evidence. Supported means an experimental confidence gate passed. No detection means no Baby box on an eligible frame. Uncertain means insufficient confidence. Stale means expired. Unavailable includes missing inputs and blocked workers. None implies safety.
- Current alert follows the final ATTENTION_REQUIRED state. History records transitions into and out of that state at tick closure. An ended alert can reflect lost evidence. The latest event and Engineering timeline use accepted decision records, including intermediate states. Successful heartbeat contact alone creates no decision row. Alert history and decision timeline have independent 12-entry limits.
- Engineering shows a 640 × 480 synthetic fixture. Oriented boxes use pixels and counterclockwise radians. Dots are the engine's temporally eligible pose overlay. Worker age describes the latest observation, which can differ from the pose matched to the frame. Raw event scores belong to the last observation and can remain visible when stale. Stale payloads cannot vote.
- The capture difference compares the latest vision and audio records, including historical records during gaps. Temporal decisions come from the engine. Capture, publication, arrival and processing use synthetic UTC. See the [protocol](../protocols/simulation-v1.md) for ordering and window rules.
- Request counts cover emitted mock starts in the visible timeline. The simulator reports idle, simulated lullaby or cooldown. Only the mock lullaby proposal passes policy. Speech contributes status and event metadata only.

## Live measurement scopes

| Field | Scope |
| --- | --- |
| Accepted, rejected, duplicate | Cumulative server admission results. Accepted includes healthy heartbeat replies. Rejected includes duplicate replies. Reads failing before admission are outside both totals. |
| ACKs, retries, uncertain | Cumulative local client counters. ACKs count verified replies including rejections. A duplicate ACK after a lost reply can also count as uncertain. |
| Client and peers | Sampled open socket and server peer count. They do not guarantee next delivery. HTTP connectivity and simulated worker links are independent. |
| Latency | Latest timed engine ingest and latest completed client send through verified ACK, including encoding, connection and retry costs. Milliseconds on the monotonic clock. These are individual samples, not percentiles. |
| Current RSS | Linux smaps_rollup Rss in KiB. No process lifetime peak is displayed. |
| CPU | Process CPU delta divided by monotonic elapsed time × 100, relative to one core. Unknown on the first tick. |
| Threads, file descriptors, sockets | Sampled Linux process counts. Socket descriptors include listeners and both local endpoints. Enumeration may race a close. No descriptor targets are read. |

Unknown samples use null or omitted fields and display as unavailable or not measured. Offline replay has no process or transport measurements. Older engine snapshots lack alert history and observation ages. No historical benchmark is substituted.

See the [launch and test instructions](../../README.md), [dashboard decision](../decisions/0008-dashboard.md) and [resource definitions](../decisions/0007-resource-measurement.md).

## C3-G routing and measurement

REV-008 was reproduced on the literal request target. The handler now uses
the path of an origin-form request and ignores its query. It does not decode
paths or use them as filenames. The root serves one fixed template and /state
serializes one completed publication. Only these GET routes exist.

In the historical C3-G version, HTTP service was serial. An incomplete request can delay other readers.
The socket timeout is per operation. Continuous trickle traffic is outside
this bounded local experiment. REV-002 remains open for the historical
328.6369 ms sample. The [integrated protocol](../decisions/0010-integrated-validation.md)
distinguishes time before handler entry, body generation, response write
and client receipt. A controlled queue delay demonstrates one mechanism,
without establishing the cause of the earlier observation.

## C3-H · REV-016 and REV-017

The C3-G serial description above records historical behavior. LocalHTTP now
reserves four slots across running and submitted requests, limits its pool to
four workers and requests a kernel backlog of four. On saturation the listener
closes excess accepted sockets without waiting for a write. Clients can see
EOF or a reset. One absolute two-second read budget covers the request line
and headers together, up to 16 KiB. Writes inherit the remaining socket timeout.
The server handles one request per connection. Shutdown closes outstanding
connections and joins the pool. Kernel scheduling, storage latency, overload
fairness and hostile peers remain outside the experiment.

The producer publishes a detached copy under a lock. Readers serialize
their own copy after taking a consistent reference. This costs a copy per
write and read. HTTP remains unauthenticated and loopback-only. Query
handling from REV-008 is preserved. REV-002 remains historically unresolved.

Closing a live simulation explicitly cancels the timer and cooldown after
network shutdown. A closed simulator rejects further requests. A final
snapshot can still document an active mock request before closing.

## C3-R presentation schema 2

Only literal GET / and GET /state targets with optional queries are served. Doubled leading slashes, fragments and encoded aliases are rejected. The presentation adds observation status, age, confidence, TTL, source dimensions, diagnostic loss count and session identity. Offline frames use the offline marker and permit seeking. Live frames use the presentation instance's monotonic nanosecond identifier on one host. A larger identifier permits a reset. Reload the page after host clock epoch changes. Within a session a lower synthetic clock or event count is invalid. Equal time never extends liveness. A 250 ms browser watchdog checks three seconds since progress even during fetch. Browser suspension can delay this indication.

Both views check worker and observation consistency, confidence support, final alert agreement with scores and transitions, mandatory timestamps and simulation locks. Invalid or disconnected views hide content. Stale, uncertain and unavailable evidence have separate warnings. Rebuild older offline exports to obtain these checks. Geometry uses the original image size and a centered uniform scale to 640 × 480. Pose v1 has no source dimensions, so the display omits overlays outside the reference size. These checks do not authenticate a local sender or independently reconstruct all temporal history.
