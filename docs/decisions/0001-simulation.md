# Decision 0001 · Phase 03B simulation boundaries

Both hosts share one source tree design. This MVP runs one local synthetic session at a time. Phase 03B used Python 3.11.14 on node-a. The simulator requires only Python 3.11 or later and its standard library. The [checkout instructions](../../README.md) disable site initialization and bytecode writes. No specific environment name or model installation is required.

- The producer emits a fixed UTC simulation clock at one tick per second. Fixed seeds and start times make decisions reproducible. Event IDs are scoped to a run. Replaying a run intentionally produces identical IDs.
- Live uses a private ephemeral IPv4 loopback TCP port for the producer and a fixed loopback HTTP address for the browser. The browser has read-only routes. Worker traffic is local and unauthenticated. Do not expose either service through forwarding or proxies.
- Offline mode exports a self-contained two-minute interactive trace. It exercises serialization and validation without opening sockets. It is also usable when the sandbox blocks TCP. In-memory exchange tests and accelerated replay cannot demonstrate OS networking or wall-clock stability.
- Health and detection are separate. A failed pose or speech worker degrades health while vision and audio can continue. Healthy audio can raise an attention alert without vision. The simulated lullaby requires a visible baby and two consecutive whimper windows. The cooldown starts at the end of the simulated interval. No audio or hardware implementation is present.
- The eight-class mapping and geometric contracts cover synthetic inputs. Historical model records remain local to the research environment. Scientific evaluation and data provenance verification remain separate work.
