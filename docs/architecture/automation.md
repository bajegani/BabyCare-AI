# C3-R local quality gate · SIMULATION ONLY

Run from the repository root on Linux with Python 3.11+, Git, Linux procfs,
writable runtime directories and loopback socket permission. Full and
Endurance require existing Node for the dashboard DOM test. Missing tools
or skipped tests leave verification incomplete. Do not fetch dependencies.

```sh
python3 -IBS tools/validation/quality_gate.py --help
python3 -IBS tools/validation/quality_gate.py quick
python3 -IBS tools/validation/quality_gate.py full
python3 -IBS tools/validation/quality_gate.py endurance
```

| Profile | Mandatory work |
|---|---|
| Quick | Frozen input hashes, config and schema validation, runtime import review, deterministic 120-tick dual replay, geometry, event and ACK contracts, core and simulation safety tests including loopback |
| Full | Quick coverage through complete unittest discovery, integration, transport, dashboard, gate fixtures, local document links and workflow structure, fresh C3-F export, independent verification, read-only publication audit |
| Endurance | Full prerequisites followed by the production C3-G driver with two HTTP readers, 1,800 wall-clock intervals, timed faults, process samples, direct replay and all 16 acceptance checks |

The engineering targets are under a minute for Quick and roughly one to five
minutes for Full. No delay is added to meet estimates. Endurance has no
accelerated fallback. The gate runs sequentially. Publication findings allow
remaining local engineering checks. A failed prerequisite stops dependent
work and leaves explicit NOT VERIFIED rows. Never interpret a partial run
as a passing check.

| Exit | Interpretation |
|---|---|
| 0 | All checks in the requested profile passed. Quick excludes the audit and science. |
| 1 | Mandatory failure, including mandatory non-audit timeouts, failed tests, results digest mismatch or failed thresholds. |
| 2 | Invalid CLI usage. No validation started. |
| 3 | Engineering passed. A completed publication audit found blockers in the current checkout. |
| 4 | Incomplete verification, including missing evidence, skipped tests, malformed stage records or incomplete audit. |
| 5 | Cleanup or evidence creation, integrity or access error. Disregard partial success claims. |
| 130 | Interrupted. Check local partial results. |

Help exits 0 without a run. Every nonzero exit fails the proposed CI job.
Publication always needs a separate manual review and explicit owner approval.
No profile stages files, changes identity, publishes or deploys.

## Operation

Each child has its own Linux process group and a monotonic timeout.
Inputs, safety, tests, documents, benchmark, verification, publication,
paced validation and analysis have budgets of 10, 20, 180, 15, 120, 30,
120, 1,950 and 90 seconds respectively. The parent caps combined child output
at 256 KiB. It signals the group on interruption or timeout, escalates to
kill if necessary and waits for the direct child. Raw output is discarded apart from the redacted audit.
Rerun the affected command locally for diagnostics. A power loss or hard
kill can leave a partial directory. Never reuse its name.

The test stage checks exact per-module successes, parsed totals, an
unqualified OK and the exit code. Keep the module inventory aligned with
reviewed test changes. The safety checks inspect imports and route methods,
validate locked defaults, compare replay states and exercise mock denials.
These are scoped software checks. They do not prove absence of all possible
side effects. No hardware, model, private recording or external service is
part of validation.

## Evidence and diagnosis

The console reports a fresh alphanumeric run ID. In the following commands
replace RUN with that ID. Verify all nine files and review stage reasons.
Run reports use UTC and monotonic seconds through stage completion.
The final file writes and readback follow that timing boundary.

```sh
(cd runtime/reports/quality-gate/RUN && sha256sum -c SHA256SUMS)
cat runtime/reports/quality-gate/RUN/summary.md
cat runtime/reports/quality-gate/RUN/stages.json
PYTHONPATH=src python3 -BS -m unittest discover -s tests -v
python3 -IBS tools/validation/publication_audit.py
python3 -IBS tools/validation/verify_c3f.py RUN
(cd runtime/reports/c3g-RUN/analysis && sha256sum -c SHA256SUMS)
```

Each fixed report file is limited to 64 KiB. The gate scans generated
content and checks the exact file set and hashes after writing. Keep all
outputs local. Detailed benchmark exports and integrated measurements are
separate sibling directories. Quick creates neither. No raw child logs,
device names or absolute machine paths belong in the summary package.
Checksums allow comparison and cannot establish authorship.

See the [scientific and endurance evidence guide](../research/c3h-evidence.md),
[design decision](../decisions/0011-quality-gate.md) and
[inactive workflow](ci-proposal.md). Hosted CI remains NOT VERIFIED.

## C3-R evidence contract

The runner and analysis depend on gate_contract. The test gate requires exact module counts, unique approved fully qualified test IDs and a SHA-256 digest of sorted IDs joined by LF without a final newline. Review additions and removals individually before changing pins. The safety child records mock proposals and watches selected offline Python audit events for socket connects and binds, process launches and device opens. Zero physical commands is a simulation-path inference. This is limited instrumentation.

The audit stage retains the scanner's redacted transcript. A second bounded child reconstructs it from checkout and history visits and checks current Git counts. Each has a 120 second budget. Both use the same inspection rules. The decision reparses format, coverage, categories, completion, confirmation digest and code. Audit timeout, incomplete data and malformed successful markers mean exit 4. A nonzero mandatory test process or benchmark results mismatch means exit 1. Skips and unapproved inventories cannot pass.

Endurance protocol 2 requires 1,800 one-second ticks including 600 normal ticks. Both readers bootstrap before the shared origin and target 220 ms into every tick. Timed requests must begin within 219 to under 750 ms and finish within that second. Each reader needs one matching server identity, UTC clock and publication digest per tick. The two bootstrap reads and completed slow probes are separate. At offsets 30, 60 and 61 of each fault cycle verify a producer reconnect, a completed 350 ms hold and an interrupted request respectively. Check the original lost replies, recovery and replay traces too. Startup, ready, minute and closed samples, all latency populations, file hashes, protocol metadata and active timer cancellation are mandatory. The final timer probe runs outside the timed decision trace. Older raw trials lack these fields and cannot be relabeled. Historical C3-H latency distributions used a different reader schedule.

## Release candidate inventory

Quick keeps the existing 117 cases. Full and Endurance require all 268 publication cases, including four packaging tests, plus ten hybrid and five visualization tests. GIT-08 preserves those 283 cases and adds ten synthetic gallery and policy tests for 293 total. The [gallery decision](../decisions/0017-gallery.md) documents the only image exception. The separate [real wheel procedure](installation.md) verifies the build backend and installation outside the checkout.
