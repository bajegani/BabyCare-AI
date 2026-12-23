# Synthetic comparison and engineering evidence

## Frozen C3-F study

A target is simulated presence coinciding with cry or sobbing. Truth is fixed before observation corruption. The benchmark pairs methods on the same arrival stream. Five development seeds support exploration. Ten separate held-out seeds cross 22 scripts of 30 seconds each. Whimper confirmation is a separate timer experiment. See [decision 0009](../decisions/0009-synthetic-comparison.md) for all seeds, perturbations and definitions.

| Method | Rule | Conservative F1 | Covered F1 | Coverage | Onset hits / 320 | Misses | False starts |
|---|---|---:|---:|---:|---:|---:|---:|
| M1 | Vision only, no sound label | 0.00% | Undefined | 0.00% | 0 | 320 | 0 |
| M2 | Audio threshold | 75.32% | 88.48% | 88.64% | 232 | 88 | 76 |
| M3 | Audio with a current Baby box | 65.76% | 84.24% | 83.94% | 197 | 123 | 66 |
| M4 | Temporal engine with confidence rejection bypassed | 72.62% | 88.72% | 85.61% | 241 | 79 | 57 |
| M5 | Configured temporal engine | 62.92% | 92.35% | 74.71% | 254 | 66 | 25 |

Coverage is the fraction of ticks with a decision. Covered F1 omits abstentions. Conservative F1 counts a withheld positive as a false negative and a withheld negative as a false positive for scoring. These penalties do not create emitted alerts. M5 withheld 1,669 ticks. M2 leads conservative F1. M5's higher conditional F1 cannot establish overall superiority.

One rising edge inside a target interval matches that event. Extra and out-of-interval starts count against the method. An early persistent alert can overlap a target and still miss its onset. Under any-overlap matching, M2 and M5 hit 290 and 256 events respectively, reversing their onset ranking. Repeated script families, aligned phases, shared generator assumptions, and bundled differences between methods constrain interpretation. The synthetic scores cannot establish source attribution, calibration, clinical value or real-world performance. Future studies need independent script families, matched ablations, independent annotations and external validation.

## Reproduce locally

Choose a fresh alphanumeric name for each run. Keep generated files private.

```sh
PYTHONPATH=src python3 -BS -m babycare.benchmark study01
python3 -IBS tools/validation/verify_c3f.py study01
sha256sum runtime/reports/c3f-study01/results.json
```

The canonical results.json SHA-256 is `edaf5eedc0ad162ecd9092fa624dff267c422b4fa66ba0c16abd3ec5fc2ef5ba`. Full and Endurance also pin aggregate.csv, comparison.svg, development.csv, scripts.csv, sessions.csv and summary.md. The independent verifier reconstructs aggregate measures from exported records. Reproducibility does not establish independent ground truth.

## Historical Dev measurements · C3-R

These measurements belong to the development checkout before release preparation. They are historical reference points only.

| Scope | Recorded result |
|---|---:|
| Regression tests | 264 passed |
| Engineering criteria | 16 of 16 |
| Adversarial evidence mutations rejected | 31 of 31 |
| Paced interval | 1,800.002360 s |
| Timed responses across two HTTP readers | 3,600 |
| Unique admissions including heartbeats | 6,935 |
| Unexpected loss and duplicate effects | 0 and 0 |
| Internal admission P95 and P99 | 0.595695 and 0.730691 ms |
| Server CPU relative to one logical core | 1.507097% |
| Maximum sampled RSS growth after minute five | 392 KiB |
| Shutdown | 0.064146 s |

Zero physical commands was derived from the simulation configuration, monitored software path and mock request checks. No independent hardware measurement took place. Internal admission times exclude client transport and browser rendering. Results depend on one machine and a scripted load.

## Prior Git-03 source trial

The pre-packaging source candidate passed 16 of 16 criteria in 1,800.002016 paced seconds. Two readers returned all 3,600 timed responses. The server admitted 6,935 unique events with zero unexpected losses or duplicate decision effects. Internal P95 and P99 were 0.716486 and 1.393416 ms. CPU averaged 1.610499% of one logical core. Sampled post-warm-up RSS growth peaked at 332 KiB and shutdown took 0.030843 s. These results characterize the local source driver. Wheel checks cover startup, replay, resources, scientific exports and a short loopback run.
