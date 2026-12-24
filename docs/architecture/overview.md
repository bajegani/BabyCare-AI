# Architecture of a synthetic session

A single producer schedules deterministic events. Live mode submits each event to the loopback receiver. Offline replay passes the same serialized events directly to the engine. A completed tick is the unit of publication.

```mermaid
flowchart TD
  A[Synthetic vision and oriented boxes] --> B[Validate and encode event]
  P[Synthetic pose points] --> B
  Q[Synthetic audio windows] --> B
  S[Synthetic speech for display] --> B
  B --> C[Loopback TCP with correlated ACK and one retry]
  C --> D[Decode, validate and serialize admission]
  B -->|Offline replay| D
  D --> E[Worker generation, contact and observation state]
  E --> F[Temporal alignment and confidence gates]
  F --> G[Decision and pending tick closure]
  G --> H{Independent simulation policy}
  H -->|Only mock timer allowed| I[Virtual robot timer]
  H -->|Other requests| J[Blocked]
  I --> K[Completed snapshot]
  G --> K
  K --> L[Detached presentation]
  L --> M[Caregiver view]
  L --> N[Engineering view]
```

Vision supplies time-bounded visibility. Audio supplies cry, sobbing and whimper evidence. Pose supports overlays. Speech provides information only. The live driver admits only its scheduled event. Unexpected state-transition failures retire the receiver. An optional diagnostic failure increments a bounded counter. Mandatory evidence failure prevents validation. A reconnect cannot authorize a worker generation. Speech content never enters policy. No physical backend exists. The timer exposes idle, simulated playback state and cooldown without actual playback. See the [wire and temporal contract](../protocols/simulation-v1.md).

## Input conventions

V2 class IDs 0 through 7 mean Baby, Head, Face, Hand, Foot, Arm, Leg and Torso, in that order. Oriented boxes use source pixels and counterclockwise radians. Pose v1 has no independent frame dimensions. The dashboard omits pose overlays outside the reference size. Historical five-class lookup requires an explicit import of `babycare.vision.legacy_v1`. The current runtime loads the V2 manifest alone.

The owner reports that V2 annotations were independently recreated from scratch and were never converted from V1. No dataset audit was performed. The [hybrid reader](../decisions/0015-competition.md) accepts separately prepared reports only. Model execution remains outside this checkout.

## Evaluation and automation

```text
seed and script -> synthetic world -> hidden truth ----------------> scorer
                       |                                             ^
                       +-> corrupted observations -> M1 through M5 --+
scorer -> seven deterministic outputs -> verifier and frozen hashes

local gate -> input and safety checks -> tests -> science and privacy checks
endurance  -> timed loopback session -> raw evidence -> replay and 16 criteria
```

The reference replay shares the decision engine with the live session. It tests agreement across execution paths. The benchmark separately compares decision rules. Neither supplies independent real observations. The publication scanner checks files, Git index and reachable history. Release authority remains with the owner.
