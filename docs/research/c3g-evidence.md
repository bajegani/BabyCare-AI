# C3-G evidence review · SIMULATION ONLY

[Protocol](../decisions/0010-integrated-validation.md) and
[run commands](../../README.md#integrated-endurance-validation).

Keep the driver output intact. The optional independent review below must
precede analysis because the analyzer refuses to replace an existing analysis.
Choose unique alphanumeric names for all runs. To run the separate HTTP test,
use the following from the checkout root with loopback access.

```sh
PYTHONPATH=src python3 -BS -m tools.validation.http_probe queue1
```

This tests a fixed synthetic alert publication with no preceding request or
a partial header held for 100 or 350 ms. It samples each ten times. The request
is completed and both replies are drained. An interrupted request is also
covered separately by the integration tests. No HTTP threshold is specified.

## Historical manual review and current evidence

For standalone analysis without review the analyzer marks independent checks NOT VERIFIED. To include
them, create a local JSON object named review.json inside the run folder
and append `--reviewed` to the analysis command. Use only these fields.

| Field | Evidence |
|---|---|
| resources | Boolean after inspecting threads, descriptor and peer trends, history bounds, lack of a growing application queue and repeated cleanup |
| fixtures | Boolean after inspecting the additional integration tests, offline and browser results, recovery and slow HTTP experiment |
| safety | Boolean after reviewing simulation locks, blocked outputs, local addresses, imports, file access and mock effects |
| commands | Boolean after reviewing simulation-only command paths and measured mock calls |
| access | Boolean after reviewing monitored offline access checks and their scope |
| suite | Boolean for a complete passing suite with zero skips, failures or errors including the loopback tests |
| benchmark_run | Alphanumeric C3-F run name from an independent fresh reproduction. The current analyzer checks all seven C3-F pins. |

Omit a field if evidence is missing. Use false for a failed check. Boolean
values are manual attestations. Preserve their supporting results separately.
Inspect the raw evidence hashes in analysis/summary.json and check the analysis
manifest after generation. Timing and resource data vary across trials.

The CSV columns start and elapsed use monotonic seconds. All latency columns
ending in ms and the summary distributions use milliseconds. The reader logs
include startup polls. Timings exclude requests starting before the run.
Server timing starts at do_GET after header parsing. The 360 ms window from
each scheduled slow tick groups nearby reader starts for exploration. Thread
scheduling means a nearby request may encounter little or no waiting.
HTTP status, mock flag, safety, worker health, history lengths, counters,
alert transitions and clock ordering are checked per read. A body hash must
match a published frame. Earlier analysis permitted skipped and repeated frames. Protocol 2 requires one timed response per reader for every tick. Use the [quality gate](../architecture/automation.md) for all new acceptance runs. Never add manual files to its evidence directories.
