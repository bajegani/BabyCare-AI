# BabyCare-AI

**SIMULATION ONLY · Research prototype through Phase C3-C**

BabyCare-AI replays synthetic vision, pose, audio and speech events to study how a monitoring system handles missing, delayed or uncertain observations. It is not a validated medical or childcare device. Do not rely on it for supervision, diagnosis or emergency alerts.

**Project author** — Mohammad Reza Rashidi.

The owner declares that this is a personal research project developed with personal resources. He states that he developed the class mapping, event protocol and transport, fusion and safety logic, dashboard and geometry with AI assistance and, to the best of his knowledge, without unauthorized third-party copying. These are owner declarations. They establish neither exclusive ownership nor commercial freedom to operate. Public licensing is deferred. This documentation grants no redistribution rights.

## Scope and limitations

The private checkpoint candidate includes the simulator, local dashboard and synthetic tests. It excludes historical model records, real datasets, trained weights, checkpoints, private media and real transcripts. It never opens a camera or microphone, loads a model or plays audio. Speech is informational only. A simulated lullaby changes timer state only. There is no physical backend and configuration cannot enable motion.

The dashboard separates sensor health from evidence. A healthy camera observation can leave visibility uncertain. A supported cry or sobbing score still raises attention during vision loss or uncertainty. The [confidence rules](docs/decisions/0004-confidence.md) use experimental, uncalibrated thresholds. These scores cannot estimate real-world probabilities or clinical risk.

## Run from a checkout

Use Linux with an existing Python 3.11 or later and the standard library. The publication audit and its tests also use the Git command-line tool. No package installation, model environment or network download is needed. From the directory containing `pyproject.toml`, keep `configs`, `schemas` and `src` together. The simulator writes local outputs under `runtime/logs` and `runtime/reports`. Keep both directories writable and their generated contents private.

Start with an accelerated check of 1,800 synthetic seconds. It opens no sockets. With the default settings the summary reports 5,700 events. An additional 1,245 heartbeats are handled separately.

```sh
python3 --version
PYTHONPATH=src python3 -BS -m babycare --check
```

### Local dashboard

```bash
PYTHONPATH=src python3 -BS -m babycare
```

Open [the local dashboard](http://127.0.0.1:8765/) on the same machine. Stop with Ctrl+C. Use `--port 8877` for another HTTP port or `--seconds 1800` for a timed simulation. The producer uses a separate ephemeral TCP port on 127.0.0.1. Both servers require local sockets and have no authentication. Do not forward or expose them.

### Offline replay

If sockets are unavailable, generate the self-contained dashboard and open `runtime/reports/simulation.html` directly in a browser. Pause or seek through the two-minute replay. At second 9 two whimper windows trigger a simulated request. At 42 a cry raises an alert during vision loss. At 84 the pose worker is still sending heartbeats while its observation has expired. At 100 audio has timed out. Fresh audio resumes at 108.

```bash
PYTHONPATH=src python3 -BS -m babycare --offline
```

## Verification

Run the full suite from the checkout root. Check the summary for skips if the host denies loopback sockets.

```bash
PYTHONPATH=src python3 -BS -m unittest discover -s tests -v
```

The C3-C baseline and the independent Git-01A Public check each passed all 130 tests with no skips, including 28 worker tests, 1,000 TCP acknowledgements and HTTP snapshot retrieval. Two accelerated replays matched and issued zero physical commands. These results cover synthetic behavior only. Earlier socket restrictions are recorded in the [changelog](CHANGELOG.md). A paced run with live loopback services and second-host verification remain open.

Git-01B3 adds publication checks. Public uses explicitly synthetic records for schema, lineage and device alias tests. Dev also runs two local checks against the preserved research records. Public requires no model registry or local environment inventory.

For an optional 30-minute, socket-free endurance check, run `PYTHONPATH=src python3 -BS tools/validation/soak.py`. It uses wall-clock pacing and writes a local test log.

The [worker supervision decision](docs/decisions/0005-worker-recovery.md) explains the simulated link, contact timeout, observation age and recovery indicators. Only a local simulation driver can authorize a restart cycle. The driver must tag replacement frames with the current worker generation. No operating-system process is managed.

Feed all events for a simulation tick before calling `engine.snapshot(now)`. A snapshot advances the shared processing clock and closes the tick. A caller without snapshots can use `engine.finish_tick()` before shutdown. [Temporal fusion decisions](docs/decisions/0003-temporal-fusion.md) describe how capture time, continuous visibility and late evidence affect the result.

## Publication safety

The owner's privacy rules apply even to private repositories. Run the read-only audit from the checkout root before considering publication. Use Python 3.11+ on Linux with Git available.

```bash
python3 -IBS tools/validation/publication_audit.py
PYTHONPATH=src python3 -BS -m unittest discover -s tests -p test_publication_audit.py -v
```

Append individual checkout-relative filenames to the audit command to check additional proposed files. It always audits tracked working files, visible untracked files, the full index, staged changes and reachable history. It does not enumerate local ignored outputs by default. Exit 0 means no findings, 1 means blocked and 2 means incomplete. Any nonzero result blocks publication. Manual review and explicit owner approval remain mandatory.

**Publication is blocked.** See the [audit scope and decision record](docs/decisions/0002-publication.md) and [permanent privacy policy](AGENTS.md). Local reports and session evidence must stay private.

## Research and repository history

- **Historical research** preceded the simulator. Its measurements and lineage remain local. No training or evaluation is reproduced here.
- **Dev** contains the Phase 03A foundation commit. Phase 03B introduced the simulator. C1 covered privacy controls, C2 reviewed the engineering and C3-A through C3-C addressed timing, confidence and simulated worker recovery. Earlier paths and commit identity in Dev remain subject to separate review.
- **Public** is a separate local candidate for a future private GitHub repository. Git-01A synchronized selected files without Dev history. Git-01B3 excludes the historical records before the first commit. The phase dates and foundation reference in the changelog describe development in Dev.

## Design

[Simulation decisions](docs/decisions/0001-simulation.md) · [Event protocol](docs/protocols/simulation-v1.md) · [Roadmap](PLAN.md) · [Working rules](AGENTS.md)

Configuration is in [simulation.json](configs/simulation.json). Thresholds are experimental. The seeded producer feeds bounded validation, temporal fusion and the robot simulator. The browser shows a synthetic UTC clock. Logs in `runtime/logs/simulation.jsonl` omit media and speech content.

| Location | Intended use |
|---|---|
| configs, schemas | Shared simulation defaults, class mapping and versioned event contracts |
| src/babycare | Synthetic generators feed validated events through transport and temporal fusion to the dashboard, safety policy and simulator. |
| tests | Unit, geometry, contract, integration and safety checks with synthetic fixtures |
| tools, docs | Local validation, design decisions and protocols |
| third_party | [Reuse policy](third_party/README.md) |
| runtime | Empty layout markers for local logs and reports |

Review the local tree with `git status --short --branch --untracked-files=all`. Empty directories use .gitkeep markers. Runtime reports are local and excluded from Git.

The roadmap includes proposed research and adapters beyond this candidate. The earlier discovery, code audit and architecture reports remain private.
