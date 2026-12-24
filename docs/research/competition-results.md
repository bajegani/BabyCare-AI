# What the measurements establish

## Synthetic comparison · C3-F

Twenty-two scripts × ten held-out seeds × thirty seconds give 220 paired sessions, 6,600 ticks and 320 target events. The target is simulated presence with cry or sobbing. Truth is fixed before perturbations. Separate development seeds support exploration. All numbers below come from the frozen [synthetic comparison](simulation-results.md) and its C3-F report.

| Method | Coverage | Abstained | Conservative F1 | Covered F1 | Onsets / 320 | Missed | False starts | False starts/h |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| M1 · Vision only | 0% | 100% | 0% | Undefined | 0 | 320 | 0 | 0 |
| M2 · Audio | 88.64% | 11.36% | 75.32% | 88.48% | 232 | 88 | 76 | 41.45 |
| M3 · Audio + visible Baby | 83.94% | 16.06% | 65.76% | 84.24% | 197 | 123 | 66 | 36.00 |
| M4 · Temporal, confidence rejection bypassed | 85.61% | 14.39% | 72.62% | 88.72% | 241 | 79 | 57 | 31.09 |
| M5 · Configured temporal | 74.71% | 25.29% | 62.92% | 92.35% | 254 | 66 | 25 | 13.64 |

Covered F1 omits abstentions. Conservative scoring penalizes a withheld positive as a miss and a withheld negative as a false positive. Those penalties generate no actual alerts. M1 lacks a sound label and abstains throughout. M5 withheld 1,669 ticks. M2 has higher conservative F1 than M5, while M5 emits fewer false starts.

One rising edge inside an interval earns a hit. Unmatched and additional starts count against the method. With an any-overlap rule M2 hits 290 events and M5 hits 256. Changing the definition reverses the relative order. Scripts reuse scenario families and the methods differ in several ways. See [the frozen design](../decisions/0009-synthetic-comparison.md). These observations support no claim of general superiority.

## Earlier private execution · C4 and C4.1

The successful batch `c4-20261224T071306Z` used the same 16 still files for each checkpoint. Statistical independence and training overlap are unknown. Both came from the same node-a YOLOv5m-OBB V2 run `20261214_201335` with parent `yolov5m.pt`. Schema `babycare.vision.classes.v2.0`. Split provenance and independent OBB mAP are unknown. The first attempt failed to decode all 32 inputs with the local OpenCV binding. The worker subsequently used Pillow. Preprocessing equivalence is unverified.

| Checkpoint | Retained | Outside | Frames with Baby ≥ 0.5 | Mean raw score | CPU ms min / median / mean / max |
|---|---:|---:|---:|---:|---|
| best | 112 | 22 | 6 | 0.83389 | 184.319 / 186.273 / 188.194 / 214.671 |
| last | 120 | 15 | 8 | 0.92030 | 183.604 / 186.522 / 186.178 / 188.673 |

Scores average retained boxes, with a threshold above 0.25 and rotated NMS at 0.45 IoU. Times cover preprocessing through NMS on CPU FP32 with four Torch threads, including the first pass. Loading, decoding, inverse mapping, drawing, file output and HTTP are excluded. There was one ordered pass per checkpoint. Timing differences have no established statistical significance.

| Class | best count | best raw mean | last count | last raw mean |
|---|---:|---:|---:|---:|
| Baby | 7 | .75871 | 8 | .93864 |
| Head | 14 | .76172 | 16 | .88216 |
| Face | 15 | .69414 | 16 | .84776 |
| Hand | 15 | .86559 | 15 | .95297 |
| Foot | 16 | .87458 | 16 | .91845 |
| Arm | 22 | .89897 | 24 | .95533 |
| Leg | 12 | .86836 | 14 | .95200 |
| Torso | 11 | .89395 | 11 | .90929 |

C4.1 reused all 232 retained boxes in 32 private annotations. It reported zero caption intersections. Boundary exclusions can remove Baby boxes. A missing box cannot establish absence. The provisional private demonstration selection was `last.pt` for its retained coverage and comparable latency. Neither raw confidence nor count measures accuracy. There are no independent human references for these pseudo-labels. Historical horizontal-box results cannot validate oriented boxes. No calibration, superiority, generalization, clinical or safety claim follows.

## Earlier paced simulation · Git-06 record

Trial `h331d989f6e774646b3fa953b24ecf33d` met 16/16 criteria over 1,800.001874 seconds with 3,600 timed HTTP observations, 6,935 unique admissions, zero unexpected losses and zero duplicate effects. Internal admission P95/P99 was 0.635481/0.879048 ms. CPU averaged 1.461055% of one logical core. Sampled resident memory grew by up to 364 KiB after warm-up. Shutdown took 0.064749 seconds. Zero physical commands was inferred from the monitored simulation path. This trial was not repeated for the candidate.

## Regression scope

| Milestone | Outcome | Scope |
|---|---|---|
| C3-R | 264 passed | Dev |
| Private simulation release | 268 passed | Adds four packaging cases |
| C4 | 273/274 on first full pass | Literal badge regression fixed, 33 focused tests passed. No second full run then. |
| C4.1 | 279 passed | Dev, including detector-specific synthetic fixtures |
| Local RC and GIT-07 | 283 passed in each suite | 268 publication tests plus 10 hybrid and 5 visualization cases adapted for this source boundary |

These inventories differ. The RC validates the report reader and abstract tour instead of loading the private worker. No hosted CI or private inference ran during preparation.
