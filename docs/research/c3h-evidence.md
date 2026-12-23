# C3-H evidence · SIMULATION ONLY

[Decision 0009](../decisions/0009-synthetic-comparison.md) fixes the synthetic
truth, seeds, split, thresholds, methods and metrics. The frozen canonical
results.json SHA-256 is
`edaf5eedc0ad162ecd9092fa624dff267c422b4fa66ba0c16abd3ec5fc2ef5ba`.
Use a fresh alphanumeric name for each generation.

```sh
PYTHONPATH=src python3 -BS -m babycare.benchmark exampleH1
python3 -IBS tools/validation/verify_c3f.py exampleH1
sha256sum runtime/reports/c3f-exampleH1/results.json
```

Full and Endurance require byte equality across all seven final exports
and independent reconstruction of aggregate metrics from the decision
strings. Investigate differences in format or behavior before proposing
a change to any reference. Keep held-out results out of optimization.

**Experimental.** M2 led conservative F1 at 0.7532. M5 withheld 1,669 of
6,600 ticks. Its covered F1 of 0.9235 is conditional on 74.71% coverage.
M5 matched 254 of 320 onsets and M2 matched 232. Counting any overlap gives
256 and 290 respectively. Maintain REV-009 coverage, REV-010 matching,
REV-011 duration and phase variation, REV-012 seeds and independent scenario
families, REV-013 real-data calibration, REV-014 audio attribution and
REV-015 isolated ablations. These are synthetic software observations.
Generalization, model performance and real-world safety remain Unknown.

## Integrated trial

For new trials follow [protocol 2](../architecture/automation.md). The [C3-G procedure](../decisions/0010-integrated-validation.md) still governs
pacing, faults and thresholds. The actual HTTP server now has bounded
parallelism. Concurrent measurement rows share one lock. C3-H records
HTTP occupancy, overload and errors, and explicit simulator closure.
The independent replay still compares all decision, effect and snapshot
traces. Read the raw run.json, resources.csv and both reader CSVs locally.
Inspect analysis/summary.json, acceptance.json and SHA256SUMS.

C3-H automatically supplements the original acceptance checks using successful
suite, safety and benchmark prerequisites, 15 cycles, ten pose recoveries,
two reader logs, clean teardown and sampled resource bounds. Check for at most
four HTTP slots, no overloads, handler errors or retained HTTP requests,
up to 16 sampled server threads, 17 sockets and 21 descriptors beyond startup.
These conservative counts include both listeners, producer, TCP and HTTP
limits, worker retirement, reader pipes and transient accepts. Sampling may
miss short peaks. Inspect trends separately. No manual review file is created.
See [C3-G manual review](c3g-evidence.md) for standalone historical analysis.

[Local commands and exit codes](../architecture/automation.md) cover
reproduction and failure handling. Do not publish raw evidence.
