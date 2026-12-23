# Decision 0010 · C3-G integrated validation protocol

SIMULATION ONLY. Frozen before the primary trial. Software reliability on one
Linux host. Use unmodified simulation.json (seed 42) and the existing synthetic
epoch. Preserve C3-F and all production thresholds. The only routing change
ignores query strings on existing dashboard GET paths. No command handler.

## Historical procedure

The following describes the original C3-G design. C3-H introduced concurrent HTTP. The [current protocol](../architecture/automation.md) uses exact per-reader tick coverage, completes the slow header at offset 60, interrupts another request at 61 and verifies timer retirement. Use the quality gate for a new trial.

Use a fresh interpreter, production LiveDriver, synchronous local producer,
loopback TCP server, Engine, simulator, Presentation.live and serial LocalHTTP.
Two HTTP reader threads in a separate interpreter each request /state once
per second with one outstanding request. Both run from before tick zero until
after the last interval. Compare SHA-256 of every body against the set of
serialized publications and check independent semantic invariants. Nondecreasing
clocks may repeat or skip. A publication is one completed tick including
worker, decision, observation, transport, resource and bounded history fields.
Exclude bootstrap from the scientific replay. Browser rendering is separate.

Run 1,800 one-second intervals to absolute monotonic deadlines including the
last wait. Normal ticks 0–599 include the generator's nominal missing vision,
pose heartbeat-only period and audio silence. Controlled interval 600–1799
adds these faults in each 120-tick cycle, with offsets relative to cycle start.

| Offset | Injection or expected transition |
|---|---|
| 9 | Drop first audio ACK after admission. Duplicate retry, sender uncertain. |
| 12 | Drop both audio replies. Exhaust retry despite local admission. |
| 30 | Close producer socket before tick, reconnect on next send. |
| 42 | Set audio event confidence to .2 during scripted vision loss. Expect uncertainty. |
| 50–51 | Omit pose send before write, verify disconnection then fresh recovery next tick. |
| 60 | Hold an incomplete HTTP header for 350 ms then disconnect without completing it. |
| 100–108 | Natural audio timeout at 100 and fresh recovery at 108 in every cycle. |

Additional short fixtures cover framing, invalid scores, ordering, duplicates,
time skew and expiry, authorized and unauthorized generation changes, combined
faults, connection loss, frozen clocks and repeated shutdown. Never expose a
fault endpoint. Use new run names. Preserve incomplete evidence on interruption.

## Accounting and acceptance

A valid unique event is one scheduled mock v1 identity with fresh, ordered
metadata, including each healthy heartbeat. Accepted means server admission
as observation/status or heartbeat. Rejections are classified by ACK outcome.
Retries resend the identical frame once. Duplicates are receiver rejections.
Uncertain means no conclusive sender outcome after an attempted write.
An omitted pose is intentional loss. Unexpected loss is any other missing
admission, checked per scheduled input. No exactly-once claim. Count final
decision log rows, attempted timer calls and emitted starts separately.
Compare against an independent direct delivery replay of the same scripted
inputs and link transitions, without retransmission. Require no extra effects.
Worker recovery is first fresh running evidence after interruption. Measure
both simulated seconds and monotonic elapsed time. Only simulated workers.

Measure milliseconds by monotonic deltas. Internal processing is the entire
LiveDriver.accept callback including validation and ingest after TCP decoding,
as in C3-D1. Also time frame decode, decision function, client send through
correlated ACK or uncertain completion, presentation, JSON, HTTP handler
through body write and client request through body receipt. Scopes overlap.
Report n, mean, median, nearest-rank P95/P99 and maximum. No HTTP cutoff.
Stream observations to disk or use fixed bounds. Analyze after shutdown.

Server process includes production producer and measurement code, excludes
HTTP clients and browser. Sample Linux current smaps_rollup RSS, peak self RSS,
process CPU, descriptors, sockets, threads, peers and history sizes before
startup, every minute and on close. Track high water separately. One-core CPU
is 100 × process seconds / elapsed seconds. Compare minute five to end and
also maximum subsequent sampled growth. Shutdown includes reader join,
server stop, peer release and listener closure.

Apply all 16 owner criteria independently. Minimum 1,800 s uninterrupted,
zero unexpected normal losses or duplicate effects, internal P95 <10 ms,
P99 <25 ms, RSS growth ≤5 MiB, mean CPU <5%, shutdown <5 s, two concurrent
readers, bounded structures, expected recovery, consistent snapshots,
zero physical commands, no playback, media, model or external access,
full regression pass and unchanged C3-F results. Label missing evidence
NOT VERIFIED. These checks do not certify real devices or rule out all leaks.
