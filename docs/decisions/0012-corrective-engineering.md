# 0012 · C3-R corrective engineering

Owner scope covers Dev simulation through integrated regression. Stop for owner review before Git-03. No activation of hosted jobs or redistribution.

## Runtime boundaries

The only live class dependency is the exact V2 manifest. Previously import of the canonical table also required a five-index compatibility key. The checkout now rejects old combined manifests. Use the supplied V2-only file. Keep the order Baby, Head, Face, Hand, Foot, Arm, Leg, Torso. Historical code may import `babycare.vision.legacy_v1.canonical(index, 5)` or `legacy_v1.legacy_status(index)` explicitly. The normal vision.classes.canonical accepts only V2. The historical module imports V2 in one direction. No label conversion, OBB convention or class semantics changed. The owner describes V1 as preliminary and V2 as independently reannotated. No dataset audit was performed.

Diagnostic sinks are optional at admission. A bounded failure counter survives a failed write. Validation sinks use required mode and fail the run. Lost responses still permit uncertainty. See the [transport contract](../protocols/simulation-v1.md) and [dashboard contract](../architecture/dashboard.md).

## Corrective register and evidence requirements

| Findings | Change or remaining decision | Direct check |
|---|---|---|
| F01, F15 | Require full v2 schedule and per-cycle evidence before scoring | Reader and fault mutations, raw hashes, direct replay |
| F02, F10 | Separate rejection, transition failure and diagnostic failure | Real loopback, retry, rotation, required sink |
| F03, F21 | Version frames, check agreement and progress, scale geometry | DOM replay, reversal, lost connection, aspect ratio |
| F04, F06 | Owner review required for inventory, privacy, provenance and license | Audit every later candidate independently |
| F05, F22, F23 | Shared contract separates runner and analysis. Require complete audit and distinguish malformed successful output | Negative stage fixtures and process codes |
| F07, F08 | Freeze experimental limitations | Seven pinned exports. Independent study still required |
| F09, F12 | Separate sampled access and mock requests, validate timer API | Sentinel, cancellation and terminal state tests |
| F11 | Exact approved test identities and scenario names | Duplicate and substitution fixtures |
| F13, F14, F16 | Exclusive replay outputs, log minimization, bounded reader startup, reset handling | Links, failed startup, overloaded peer. General blocked callbacks and portability remain open |
| F17, F18, F19 | Isolate V1, format integer milliseconds and check original GET target | Manifest, extreme clocks, query and alias fixtures |
| F20 | Source checkout only | Installation remains unverified |

Scientific methods and thresholds remain frozen. No inference about clinical use, physical integration, relative real-world accuracy or M5 superiority follows from a successful regression.
