# BabyCare-AI

**Simulation only · Research software · Proposed v0.2.0-simulation**

**Project author** — Mohammad Reza Rashidi (GitHub account `bajegani`)

What should a monitoring interface show when a worker still sends heartbeats but its observations have expired? BabyCare-AI turns this question into a repeatable software experiment. A seeded generator produces vision detections, audio scores, pose points and speech events. A local simulator admits events, tracks their timing and decides what the available evidence supports.

The project studies software behavior under missing, delayed, duplicated and contradictory observations. All inputs are synthetic. There is no model inference, recording, playback or physical actuator. Do not rely on this prototype for supervision, clinical decisions or emergency alerts.

[Architecture](docs/architecture/overview.md) · [Event protocol](docs/protocols/simulation-v1.md) · [Dashboard](docs/architecture/dashboard.md) · [Evaluation](docs/research/simulation-results.md) · [Validation](docs/architecture/automation.md)

## Try a two-minute replay

Use Linux with an existing Python 3.11+ interpreter. Start in the checkout root and keep `configs`, `schemas`, `src` and the writable `runtime` directories together. The simulator uses the standard library. No package install is required. For a disposable wheel installation see [installation and output locations](docs/architecture/installation.md).

```sh
PYTHONPATH=src python3 -BS -m babycare --offline
```

Open the printed relative HTML path in a local browser. The first export uses `runtime/reports/simulation.html`. Further exports get fresh names. Switch between **Caregiver** and **Engineering**, pause playback and seek to these synthetic times.

| Second | What to inspect |
|---:|---|
| 9 | Two supported whimper windows trigger a mock lullaby timer. No sound plays. |
| 42 | A supported audio alert persists through missing vision. |
| 84 | Pose observations have expired while heartbeats continue. |
| 100 → 108 | Audio times out and fresh evidence restores monitoring. |

## Run the loopback dashboard

```sh
PYTHONPATH=src python3 -BS -m babycare --seconds 120
```

Open [the dashboard](http://127.0.0.1:8765/) while the process runs. [GET /state](http://127.0.0.1:8765/state) returns the latest completed tick. Both routes ignore query values. No control endpoint exists. Use a trusted local machine with no port forwarding. An alternate local port can be selected with `--port 9000`.

The caregiver view separates observation support, current alerts and alert history. The engineering view adds oriented boxes, eligible pose overlays, raw confidence, worker generations, decision records and sampled resources. Both hide invalid or disconnected data. A frozen live clock produces a stale warning. Offline process metrics are unavailable.

## Engineering design

- **Transport.** Bounded frames use an acknowledgment tied to the exact event bytes. One retry uses the same bytes on a fresh socket. A lost reply can leave delivery uncertain. Duplicate history is bounded and local to an engine.
- **Worker lifecycle.** Link state, recent contact, observation freshness and confidence are separate. A local supervisor controls restart generations, backoff and exhaustion.
- **Fusion.** A supported cry or sobbing score can raise an alert during vision loss. Two consecutive whimper observations require continuous supported visibility before a timer proposal. Experimental thresholds are uncalibrated.
- **Safety.** Every event must be mock. A separate policy accepts only the mock timer proposal. Speech is informational. Closing a session cancels the timer permanently.
- **Evidence.** The paced validator checks one publication per reader per tick, retries and fault recovery, resource samples, replay traces, active shutdown and seven frozen scientific files.

## Scientific comparison

The [frozen synthetic study](docs/research/simulation-results.md) compares five methods on 6,600 held-out synthetic seconds. M2 has the highest conservative F1 at 75.32%. M5 scores 62.92% under that rule. Its 92.35% covered F1 applies to the 74.71% of ticks on which it decides. Across 320 synthetic target intervals M5 missed 66 onsets and emitted 25 unmatched alert starts. M2 missed 88 and emitted 76. The comparison depends on repeated scripts and a synthetic target. It establishes no real-world accuracy or general superiority.

## Integrated endurance validation

The local quality gate requires a complete Git checkout, Git CLI, Linux procfs, writable runtime directories and loopback permission. Full and Endurance also use an existing Node.js installation for browser-script tests. Run each command separately from the root.

```sh
PYTHONPATH=src python3 -BS -m babycare --check
PYTHONPATH=src python3 -BS -m unittest discover -s tests -v
python3 -IBS tools/validation/quality_gate.py quick
python3 -IBS tools/validation/quality_gate.py full
python3 -IBS tools/validation/quality_gate.py endurance
python3 -IBS tools/validation/publication_audit.py
```

The accelerated check covers 1,800 synthetic seconds without sockets. Endurance runs the complete suite and a continuous 30-minute wall-clock simulation. Full and Endurance regenerate and verify the benchmark. See the [exit codes and evidence files](docs/architecture/automation.md). Exit 3 means engineering checks passed with publication blockers. A clean local result grants no publication authority. Hosted CI remains unverified. The [workflow proposal](docs/architecture/ci-proposal.md) is inactive.

## Privacy and contribution policy

Keep runtime files local. They include rotating diagnostics, synthetic identifiers, export files and performance data. Do not upload private recordings, personal media, datasets, trained weights, credentials, local logs or research records, even to a private repository. Use synthetic fixtures only. Review [the working agreement](AGENTS.md) and [contribution guide](docs/architecture/contribution.md) before contributing. Preserve source, contributor and notice information for every proposed change.

The author previously described selected foundational components as personally developed with AI assistance. That statement covers the earlier class mapping, protocol and transport, fusion and safety, dashboard and geometry work. Later changes require their own provenance review. No project-wide license or redistribution grant has been approved. See [the publication decision](docs/decisions/0002-publication.md).

## Limits and next steps

The current release candidate covers a single local synthetic session. Storage retention, blocking callbacks, heavily loaded hosts and portability beyond the tested Linux setup remain open engineering questions. The [plan](PLAN.md) separates these from future independent scenario design, externally annotated evaluation and possible real-data adapters. No real vision, speech, pose or cry model is integrated. Physical integration would require a separate design, interlocks and independent validation.
