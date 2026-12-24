# BabyCare-AI

**An offline laboratory for multimodal monitoring**

Mohammad Reza Rashidi · Proposed v0.3.0 · Linux / Python 3.11+

A worker can still be connected after its last useful observation has expired. If a simulated cry arrives while vision is missing, what should a dashboard say? BabyCare-AI lets you replay that moment, inspect the evidence and see when the software withholds a decision.

**Research simulation only.** Never use this prototype to supervise a child, make a medical decision or send an emergency alert. The two-minute demonstration uses synthetic inputs. There is no physical backend, live capture or audio playback.

[Architecture](docs/architecture/overview.md) · [Results](docs/research/competition-results.md) · [Release notes](docs/architecture/release-notes.md) · [Validation](docs/architecture/automation.md) · [Apache-2.0](docs/architecture/LICENSE.md) · [Component notices](third_party/README.md)

## Install and run the two-minute tour

Extract the complete source tree into a fresh private, writable directory. From its root, with an existing Python 3.11+ interpreter, run

```sh
umask 077
PYTHONPATH=src python3 -BS -m babycare --showcase
```

Open the printed HTML file in a local browser with JavaScript enabled. The first run writes `runtime/reports/simulation.html`. No installation, account, network, camera, model or private configuration is needed. The replay loops. Press **Pause**, select a view and drag the slider.

| Second | View | What to check |
|---:|---|---|
| 0 | Engineering | Eight colored oriented bounding boxes (OBBs). These are abstract fixtures. |
| 6 → 9 | Caregiver | Consecutive whimper windows move from a candidate to a silent timer. |
| 32 | Both | The Baby score falls to 0.24. A dashed box and uncertainty replace a confident interpretation. |
| 42 | Caregiver | The synthetic cry remains visible while vision is unavailable. |
| 61 | Caregiver | A valid empty image differs from a missing observation. |
| 100 → 110 | Both | Audio expires, then recovers. Compare observation age with worker contact. |

Use `--offline` for the unchanged baseline simulation. For a live **synthetic** view with local transport and performance counters, run `PYTHONPATH=src python3 -BS -m babycare --seconds 60` and visit the loopback address it prints. Keep the port private. See [installation and output locations](docs/architecture/installation.md) for wheel resource boundaries.

## Real Vision Gallery · optional source dashboard

The source gallery contains **16 identifiable annotated stills**. Read the [image-use notice](docs/architecture/image-use.md) first. Use a trusted local machine. The synthetic tour above works without any photographs. The wheel contains no gallery assets.

From the source root, run

```sh
PYTHONPATH=src python3 -BS -m tools.demo.gallery
```

Open the temporary loopback URL printed in your terminal. Select **Real Vision Gallery** beside the two simulation views. Browse with the arrow keys or thumbnails. **Full size** opens a viewer with an **Actual pixels** option. Return to Caregiver or Engineering to resume the simulation. Stop the local server with Ctrl+C. Keep the temporary URL private. Do not forward the port.

The gallery shows real YOLOv5m-OBB V2 inference from **best.pt**. All boxes were drawn previously. The raw confidence list and measured CPU times are rounded to three decimals for display. Repeated boxes can refer to the same subject. These unreviewed pseudo-labels have no independent reference annotations. The stills have no audio, pose, speech or time alignment. They never enter fusion. This is a research demonstration only.

## How evidence reaches the dashboard

```mermaid
flowchart LR
  V[Synthetic vision] --> E[Event validation]
  A[Synthetic audio] --> E
  P[Pose and speech] --> E
  R[Optional trusted report] -->|Hybrid vision only| E
  E -->|Offline replay| H[Health and observation age]
  E -->|Live| T[Loopback TCP and ACK]
  T --> H
  H --> F[Temporal fusion and uncertainty]
  F --> D[Read-only dashboard]
  F --> G[Simulation policy]
  G -->|Simulation only| S[Silent timer]
  S --> D
```

Vision supplies time-limited visibility. Audio supplies cry, sobbing and whimper scores. Pose is a display overlay only when coordinates align. Speech is informational and its text is discarded. The engine tracks freshness, order, confidence and worker generation separately. A qualifying cry can raise a simulated alert despite missing vision. A whimper needs consecutive supporting windows and visible evidence before the policy can request a mock timer.

| Profile | Vision | Other channels | Output |
|---|---|---|---|
| Showcase or baseline | Seeded synthetic events | Synthetic | Local replay or baseline loopback, silent simulator |
| Optional hybrid | Previously computed still-image detections | Synthetic | Bounded loopback replay, timer requests disabled |

The [hybrid reader](docs/decisions/0015-competition.md) uses local JSON reports. The separate real inference adapter requires a compatible implementation, checkpoint, dependencies, reviewed data and permission. None are supplied. Stills have no temporal continuity. The replay clock is artificial.

## Safety and privacy

Events require explicit provenance in hybrid mode and a mock flag in both profiles. Configuration cannot enable physical movement. HTTP serves the dashboard and state over unauthenticated loopback. Local users can read that state. Keep private geometry off shared devices. The hybrid path disables event logs and HTML export. Simulation creates local logs and reports under `runtime`. Never commit generated sessions, real media, labels, credentials or model assets. See [the working agreement](AGENTS.md).

## Engineering and research results

| Scope | Recorded result | Interpretation |
|---|---|---|
| GIT-07 source baseline | 283/283 tests passed, zero skips | Includes 4 packaging and 34 publication-audit tests |
| GIT-08 source | 293/293 tests passed, zero skips | Preserves the baseline and adds 10 synthetic gallery and policy cases |
| Synthetic tour | 120 frames, movement blocked throughout | Includes eight generated classes and explicit uncertainty |
| Earlier private simulation release | 16/16 criteria over 1,800.001874 seconds | Historical paced trial, 6,935 unique admissions and zero unexpected loss |
| Earlier private still-image experiment | 16 images per checkpoint, 232 contained boxes total | Execution counts across two checkpoints from one training run |

### Earlier still-image experiment

Two existing checkpoints from a single training run each processed the same 16 private stills. The table summarizes retained boxes only. CPU time covers preprocessing through rotated non-maximum suppression and excludes loading, file decoding, annotation and display.

| Checkpoint | Retained boxes | Boundary exclusions | Mean raw confidence | Mean CPU time |
|---|---:|---:|---:|---:|
| best | 112 | 22 | 0.83389 | 188.194 ms |
| last | 120 | 15 | 0.92030 | 186.178 ms |

The 232 predictions are unreviewed pseudo-labels. A higher score does not demonstrate an improvement in accuracy. The source gallery displays only the approved best.pt stills and their rounded measurements. Private inference files and comparison images are excluded.

### Synthetic comparison

On 6,600 synthetic ticks, audio alone covered 88.64% and achieved 75.32% conservative F1. The configured temporal method covered 74.71% and achieved 62.92%, with 25 false starts versus 76. The outcome changes with the scoring rule. [Study tables and definitions](docs/research/competition-results.md) explain abstention and onset matching.

There are no independent reference annotations for the real-image pseudo-labels. Raw confidence is uncalibrated. Independent OBB mAP, generalization, clinical effectiveness and safety in use are unknown. No ranking of deployed systems follows.

## Reproduce the engineering checks

From the source root, use an existing Git installation, Node.js with modern JavaScript support and local loopback permission. The dashboard script test needs Node. A skipped case is incomplete verification.

```sh
PYTHONPATH=src python3 -BS -m unittest discover -s tests
```

The Git-aware publication gate needs a complete checkout with its history. The supplied source snapshot omits Git metadata. Hosted CI remains unverified. [The protocol](docs/protocols/simulation-v1.md) and [contribution guide](docs/architecture/contribution.md) describe review boundaries.

## Codex-assisted development

Mohammad Reza Rashidi brought the earlier research, class definitions and pretrained experiments. ChatGPT and Codex assisted with development. The simulation makes the timing and privacy questions from that research reproducible without the earlier model assets.

| Stage | Work you can inspect |
|---|---|
| Understand | [Simulation boundaries](docs/decisions/0001-simulation.md) distinguish missing observations from a healthy worker. |
| Plan | [Temporal alignment](docs/decisions/0003-temporal-fusion.md) and [confidence rules](docs/decisions/0004-confidence.md) define when to withhold decisions. |
| Build | The event pipeline, policy, dashboard and [bounded replay](docs/decisions/0015-competition.md) implement those contracts. |
| Test | Synthetic regression cases exercise invalid data, loss, worker recovery, package resources and motion locks. |
| Review | The [corrective register](docs/decisions/0012-corrective-engineering.md) records fixes and remaining limitations. |
| Document | The [scientific study](docs/research/simulation-results.md) explains why abstention and onset matching matter. |
| Ship | The earlier simulation version shipped privately. This proposed version is prepared locally. Public shipping remains pending. |
| Automate | [Local quality checks](docs/architecture/automation.md) verify inputs, inventories and exports. The hosted workflow remains a proposal. |

## Next research questions

1. Can matched ablations isolate the effect of confidence gating on independent scenario families?
2. Can group-disjoint splits and human-reviewed labels support independent polygon evaluation and calibration?
3. How do busy hosts, delayed storage and longer log retention affect operational reliability?

These are proposed studies. There is no authorization here for live sensing or physical integration.

## Author and license

**Copyright 2026 Mohammad Reza Rashidi**

The author licenses eligible original BabyCare-AI software under the [Apache License, Version 2.0](docs/architecture/LICENSE.md). The [license decision](docs/decisions/0016-software-license.md) describes the scope. Third-party rights remain with their holders. The historical YOLOv5-OBB implementation, trained or pretrained weights, datasets, private labels, original photographs, comparison gallery and private reports remain excluded. The 16 approved gallery photographs are supplied separately from the software grant and carry [their own use notice](docs/architecture/image-use.md).
