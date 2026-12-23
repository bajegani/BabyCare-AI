# Decision 0011 · C3-H local validation and bounded dashboard

**SIMULATION ONLY · Dev · owner review pending**

Keep the standard-library dashboard and its two GET routes. Equivalent local
probes reproduced waiting behind an incomplete request. Reserve at most four
active HTTP slots before pool submission. This admits two readers, a partial
request and one spare slot. Extra accepted connections close immediately.
Use detached snapshots, absolute header deadlines and explicit teardown.
[Dashboard details](../architecture/dashboard.md) describe costs and limits.
Retire the simulator after closing live services even during interruption.
Do not reset or reuse a retired session. Preserve the final pre-close state
separately from the observed post-close timer.

Use [three local profiles](../architecture/automation.md). The existing
C3-G analysis and thresholds remain authoritative. C3-H supplements them
with measured bounds and successful prerequisites. Keep automated evidence
separate from any human review. Keep raw research outputs local and preserve
incomplete evidence. A failed privacy audit blocks publication even when
engineering passes. An incomplete audit cannot earn a pass. No automatic
submission or release path exists.

The default-deny path policy excludes workflow YAML. Keep the proposed
configuration in reviewed Markdown. Explicit approval, a sanitized checkout,
reviewed action pins and hosted verification are outstanding. Do not change
the allowlist to conceal findings.

## REV-001 · historical question resolved by [decision 0012](0012-corrective-engineering.md)

Owner-provided history, independently unaudited. V1 was an experimental
five-class dataset for preliminary tests. V2 was developed separately with
eight classes and additional images. Images were annotated again from
scratch. The owner states that no V1 annotations were reused or converted
automatically. V2 therefore has separate annotation provenance.

The five-class mapping serves historical compatibility. Its necessity in
the current V2 production pipeline is unestablished. Preserve the mapping
and tests during C3-H. Inspect actual dependencies and runtime references
at final review before recommending retention, isolation, deprecation or
removal. Any change requires separate authorization.
