# Decision 0006 · Bounded loopback delivery and safety

C3-D, 2026-12-20. Implemented in Dev for owner review. SIMULATION ONLY.

## Problem

The original TCP server held the only handler until one producer disconnected. A peer could trickle bytes to extend a socket timeout. A line containing an arbitrary word could be mistaken for a reply. Loss between engine admission and transmission of the reply made a retry ambiguous. Shared connection failures could end the entire dashboard loop before independent audio reached fusion.

## Decision

Use stop-and-wait with one synchronous client per producer. [The wire contract](../protocols/simulation-v1.md) specifies ACK version 1. Hashing the exact frame binds all producer fields including generation and payload without echoing speech, identifiers or other payload text. A peer with the frame can generate the digest. There is no sender authentication. Deploy both ends together.

Each attempt can spend up to T connecting, T writing and T assembling a reply. The client permits two attempts, so the socket budget is at most 6T with T at most three seconds. Scheduling and local processing add overhead. Each read resets the socket timeout to the remaining monotonic budget. Partial progress never extends the deadline. The server applies independent read and write deadlines. It closes malformed framing, caps active connections at eight and requests a listen backlog of eight. Kernel queues and memory are platform dependent. Each handler retains at most one bounded frame for admission. There is no application queue for pending retries.

A single admission lock protects validation, engine mutation and counters. No socket I/O holds that lock. Thus an idle producer uses one slot and other active peers can progress. A full pool closes additional connections. No fairness guarantee applies. Shutdown stops new work, interrupts active sockets, polls the accept loop at 50 ms and joins handler threads at close. This assumes finite callbacks and responsive local storage. A blocked callback cannot be forcibly terminated safely. The HTTP dashboard uses its own server and timeout.

## At most one simulated effect

For module m in authorized generation g, let S(m,g) be the highest admitted sequence. Every admission requires sequence strictly above S, then advances S before the lock is released. Reconnecting cannot reset S. A local generation transition retires the old namespace permanently within the engine. A byte-identical retry therefore fails one of the generation or ordering checks even after recent ID eviction. The most recent 1,024 IDs also catch collisions under the documented session rules. A new ID or reused evicted ID with fresh counters and time can describe a new event. Clients must replay identical bytes.

Only an accepted record can update the observation and decision path. Contact alone cannot confirm evidence. Tick closure consumes one pending proposal and records its confirming capture before the simulator call. Subsequent duplicate inputs cannot create a second proposal. They may advance the processing clock, close an earlier tick or expire evidence. One accepted event may produce zero effects. No delivery or durability guarantee survives engine replacement. A duplicate reply alone cannot distinguish a replay from a conflicting ID or sequence. Thus ambiguous delivery remains explicit, even after a duplicate reply.

## Live recovery

The single local generator opens an admission window for each expected synthetic event. It closes that window under the same lock before advancing, preventing delayed inputs from entering a later tick. The driver checks local receiver admission independently of the sender result. If no admission occurred it marks only that worker disconnected and attempts simulated reconnection on its next scheduled event. An accepted event with a lost ACK remains effective. All scheduled modules still get their turns. Generic loopback users must serialize their own snapshots and supervisor calls with admission.

Failure interrupts the affected evidence chain. A healthy heartbeat may restore contact while observations remain missing or stale. Confidence thresholds, capture-time expiry, restart authorization, cooldown and physical denial remain as specified in decisions 0003–0005. Transmission delays consume wall time. The synthetic clock advances by driver ticks, so this exercise cannot establish real-time alert deadlines. A shared outage can still delay or prevent all deliveries.

## Verification and limits

The transport harness compares accepted events including contacts, complete tick snapshots and simulator call outcomes with separate SHA-256 traces. It drops the first confirmation ACK at tick 9 of each 120-tick cycle when faults are enabled. The harness keeps two fixed arrays for timing samples and reports Python allocation and Linux resident memory separately. No production transport code retains these samples. Statistical calibration, hostile-peer resistance, multi-host scheduling, physical safety and clinical effectiveness remain unknown.

**Verified in Dev.** All 168 tests passed with loopback. Three final accelerated runs and a 1,800.000335-second paced run produced identical hashes for each of the three traces. The final paced run recorded 15 uncertain deliveries and 15 suppressed duplicates, 30 mock proposals, 15 starts and zero physical commands. Send p95 was 4.2493 ms and admission p95 was 1.0585 ms. Traced Python allocations peaked at 401,409 bytes. Linux peak RSS reached 332,600 KiB versus 26,276–26,872 KiB accelerated. The cause is unknown. These measurements establish no process memory ceiling.
