# Decision 0005 · Simulated worker supervision and recovery

**SIMULATION ONLY · Phase C3-C · 2026-12-19**. This decision extends [temporal fusion](0003-temporal-fusion.md), [confidence management](0004-confidence.md) and the [v1 protocol](../protocols/simulation-v1.md). Each engine owns four worker records. Supervision uses the engine's nondecreasing synthetic processing clock. It has no process manager, timer thread or physical command interface.

## Findings and scope

**Verified.** C2 F-05 and Q-07 identified an ambiguity. A worker sending heartbeats with expired observations looked like a silent worker. Contact alone also looked like a source never seen. A vision heartbeat inherited the detection TTL. A newer error heartbeat at the same capture instant as a detection was classified as a duplicate, leaving visibility supported.

Q-03 identified no authorized reset path. Rejecting a sequence or source monotonic regression within one generation remains correct. The new local control authorizes a separate generation. C2's concurrent producers, transport scheduling, broader acknowledgement handling and dashboard connection monitoring remain separate concerns. Worker-level link signals are simulated. The single shared TCP connection cannot identify a physical link for each module.

## Four independent questions

| Question | Snapshot field | Interpretation |
|---|---|---|
| Is the simulated link up? | `workers[module].connected` | Unknown until a frame or local signal. Accepted traffic shows a link. Silence alone does not close it. |
| Is the worker responding? | `alive`, `contact_age_ms`, `heartbeat_age_ms` in the worker row | Contact includes observations and fault reports. Explicit heartbeat age is separate. Unknown before contact or after link loss. Timeout or retirement reports false. |
| Is its last observation current? | `workers[module].freshness` | Fresh, stale, missing or unavailable by observation status and age. A disconnected worker can have a still-fresh cached observation. |
| Does fusion have usable support? | `health`, `evidence` | Only running workers can contribute fresh ok observations. The C3-B score checks still apply. A live worker can be uncertain. |

A heartbeat never creates, replaces or extends an observation. A failure heartbeat revokes usability even if data age remains fresh. Fresh cached data from an interrupted worker is masked as missing. Stale data remains stale. Dashboard labels show these distinctions. A worker in `running` can still have stale data while sending heartbeats.

## States and transitions

| State | Entry | Exit |
|---|---|---|
| `unseen` | Engine created, no contact or timer | First accepted frame, link control or authorized restart |
| `running` | Fresh valid ok observation, including a low-confidence one | Fault, disconnect, contact timeout or restart. Healthy heartbeats maintain contact. |
| `degraded` | Accepted non-ok observation or heartbeat | Healthy contact alone gives recovering. A fresh ok observation gives running. |
| `recovering` | Link up without an observation, or healthy heartbeat after loss or startup | Fresh ok observation, fault, disconnect or deadline |
| `timed_out` | No contact by the normal deadline | New eligible traffic in the same generation, link control or explicit restart |
| `disconnected` | Explicit local link-down signal | Reconnect or restart. An open startup attempt keeps its deadline. |
| `starting` | Local authorization or scheduled retry creates a generation | Fresh ok observation, contact, fault, disconnect or startup deadline |
| `backoff` | Startup deadline missed with attempts remaining | At the retry deadline a new generation starts |
| `exhausted` | Final startup deadline missed or generation space exhausted on retry | Terminal for that module in this engine. Other modules continue. |

An authorized restart may begin in any normal state. Requests during a cycle or after exhaustion raise `ValueError`. Link toggles cannot extend a startup attempt. Ordinary silence never authorizes a restart. An unseen worker stays explicitly unknown until contact or a local control starts its clock.

## Experimental settings and deadlines

| Setting | Default | Accepted values | Rationale |
|---|---:|---|---|
| `worker_timeout_s` | 10 | Integer 1–600 | Preserves the default 10 s audio lifetime while allowing the 2 s vision TTL to expire independently. Also bounds startup. |
| `restart_attempts` | 3 | Integer 1–8 | Includes the first attempt. Two retries illustrate transient and persistent failures. |
| `restart_backoff_s` | 1 | Integer 1–8 | One producer tick initially. Delay doubles after each failure up to 8 s. |

Use the configuration loader for defaults. Direct full configurations need all three settings. Contact expires at capture plus timeout. Regular observations must be younger than both the worker timeout and their own TTL. Heartbeats use the worker timeout alone. A successful observation also serves as implicit contact, so old producers can keep sending ordinary frames. A short worker timeout may reject otherwise current observations or require intervening heartbeats.

A restart needs a valid ok observation before its hard deadline. Heartbeats and unavailable reports cannot postpone it. After failed attempt number k the wait is `min(8, restart_backoff_s * 2**(k-1))` seconds. With defaults, starts occur at offsets 0, 11 and 23 s. Failure at 33 s is terminal. A clock jump processes elapsed boundaries using their scheduled times. At most eight attempts and seven intervening waits can elapse. A successful observation clears the attempt counter. Another restart cycle requires another local authorization.

## Simulation driver example

Use a single serialized driver. Apply controls before the corresponding new frames and close each processing group after its inputs. This snippet is local, socket-free and synthetic.

```python
from babycare.core.config import load
from babycare.fusion.engine import Engine
from babycare.simulation.generator import START, audio, sample

engine = Engine(load())
engine.ingest(audio(0), START)
engine.set_connected("audio", False, START + 1)
engine.set_connected("audio", True, START + 2)
generation = engine.restart_worker("audio", START + 3)
contact = sample("audio", 3, {}, heartbeat=True)
engine.ingest(dict(contact, worker_generation=generation,
                   sequence=0, monotonic_ns=0), START + 3)
assert engine.snapshot(START + 3)["state"] == "AUDIO_UNAVAILABLE"
engine.ingest(dict(audio(4, cry=1), worker_generation=generation,
                   sequence=1, monotonic_ns=1_000_000_000), START + 4)
assert engine.snapshot(START + 4)["state"] == "ATTENTION_REQUIRED"
```

A retry issues a different generation. A simulation driver uses the generation assigned to that producer instance. Never relabel queued messages with a newer generation. Reconnect alone preserves counters. The first valid observation must be captured at or after the recovery boundary and strictly after an explicit failure in the same generation. Millisecond ties at a link boundary cannot identify the order of captures within that millisecond. Use a generation change when retiring a producer.

## Isolation, bounds and limits

A generation change retires only that module's observation, ordering tuple and contact history. A pose interruption clears the alignment buffer. Lost vision ends visibility coverage. Audio loss clears the whimper pair. Either required source can cancel an uncommitted proposal. Healthy audio still raises attention during vision loss. Pose and speech cannot cancel or authorize a proposal. A closed simulated interval keeps its existing duration and cooldown.

Generation checks precede sequence and ID checks. Older attempts are always rejected even after ID eviction. No generation history, retry queue or message replay queue is needed. There are four worker records with one deadline each, four latest observations and ordering tuples, 1,024 recent IDs, 16 poses, two whimper times, one pending row and 12 timeline rows. Generations cannot wrap. After a successful maximum generation, another restart is refused.

**Unknown** behavior includes real producer timing, actual link reliability, concurrent worker scheduling and recovery across an engine process restart. The fixed run namespace and per-engine counters give no durable replay protection or authentication. The dashboard displays the latest published simulation snapshot. A stopped simulation advances no timers. No result here establishes real-world safety.
