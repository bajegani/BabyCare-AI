# Decision 0008 · Two views of one simulation tick

C3-E · 2026-12-22 · SIMULATION ONLY · Dev review pending

Caregivers need readable gaps and alert changes. Researchers need evidence, timestamps and measured transport behavior. Both views must agree on the decision even when the browser misses a refresh.

## Decision

Keep engine snapshots, policy, worker recovery and wire contracts unchanged. Add a bounded presentation projection after tick closure in the driver's thread. Derive alert transitions from final tick states. Use accepted records for the detailed timeline. Measure ingest and client send with a monotonic clock outside the scientific state. Keep machine-dependent samples out of deterministic replay.

Use a single embedded local template for HTTP and file replay. Native buttons, explicit status text, keyboard focus styles and a textual geometry summary supplement the canvas. Use a single outstanding read and hide failed or frozen data. Keep synthetic speech content discarded.

## Consequences

The projection depends on the engine's observation metadata and must run before the next tick. Sampling costs CPU and can miss transient peaks. The short history cannot reconstruct a complete experiment. Self-contained replay trades a larger HTML file for operation without a server. The loopback server is serial and unauthenticated. Never expose it. The optional Node test runs the embedded script with DOM doubles. The application requires no JavaScript runtime outside the browser.

[Architecture and measurement scopes](../architecture/dashboard.md) describe the limits. No change authorizes a later phase or publication.
