# Decision 0004 · Confidence and uncertainty in C3-B

**SIMULATION ONLY · 2026-12-19**. This decision adds evidence requirements to [C3-A timing](0003-temporal-fusion.md). The [v1 protocol](../protocols/simulation-v1.md) defines the input and output fields.

## Evidence from C2 F-02

**Verified with synthetic events.** Before the change, a Baby box with confidence 0 confirmed visibility. A strong box also passed with event confidence 0. Audio confidence 0.001 allowed a cry or sobbing score of 1 to trigger an unqualified alert. A zero-confidence whimper completed a pair. A weak visual observation between windows preserved continuity. All five regression methods failed before implementation.

The validator already checked numeric type, finiteness and range. The sensor state discarded event confidence. Fusion checked only class identity for vision and class scores for audio. Validating a value in [0, 1] did not determine how much support the observation supplied.

## Interpretation and configuration

- **Health** records availability, status and age. An ok status says a fresh observation arrived. It cannot establish sensor reliability or classification correctness.
- **Event confidence** is a synthetic producer score for the observation as a whole. **Box confidence** belongs to an individual detection. **Audio class scores** are separate signals. They can simultaneously cross their thresholds. No scores are averaged, multiplied, normalized or converted to probabilities.
- **Experimental and uncalibrated.** The three confidence minimums start at 0.5, the midpoint of the allowed score range. This gives the simulator explicit weak and supported cases while admitting the generator's 0.95 events and 0.96 Baby boxes. Equal defaults imply no equivalence between score scales. The independent settings allow each assumption to change separately. The existing 0.15 class score threshold preserves the previous simulation scenarios. No data-based operating point was estimated.

Use `load(overrides)` before constructing an engine. The engine validates and copies the full configuration into a read-only mapping so thresholds remain fixed between windows. A hand-built full configuration must include the three new keys. Rebuild the engine to change settings.

| Setting | Applies to | Inclusive minimum |
|---|---|---:|
| `min_vision_confidence` | Vision event | 0.5 |
| `min_baby_confidence` | At least one class 0 box | 0.5 |
| `min_audio_confidence` | Audio event | 0.5 |
| `threshold` | Individual cry, sobbing or whimper score | 0.15 |

A supported vision event without a Baby box yields `no_detection`. If only weak Baby boxes exist, visibility is uncertain. A strong detection of another class supplies no Baby evidence. One qualifying Baby box suffices regardless of ordering. None of these rules determines that a baby is absent.

## Decision priority

1. Stale or unavailable audio keeps the existing data warning. An uncertain audio observation produces `EVIDENCE_UNCERTAIN`. Its reason flags a possible cry or sobbing when either score reaches the class threshold. A weak quiet score cannot establish normality.
2. With supported audio, qualifying cry or sobbing produces `ATTENTION_REQUIRED`, even alongside whimper, unavailable vision, weak boxes or an empty frame.
3. Otherwise stale or unavailable vision keeps the existing warning. Uncertain vision produces `EVIDENCE_UNCERTAIN`. An adequately scored frame with no Baby box permits monitoring but never confirms visibility.
4. Supported whimper windows may form a candidate or request under the C3-A timing contract. Uncertain audio clears the pair. Uncertain vision interrupts the visible interval, including during delayed processing. Unsupported input can supersede a provisional request before tick closure. A closed simulated interval retains the existing duration and cooldown.
5. Pose quality and speech confidence are validated. Neither contributes to attention, visibility, whimper evidence or simulation requests. Speech text is discarded.

The dashboard displays availability and evidence separately. A dashed amber Baby box indicates weak support. A timeline row records both evidence labels so the last arriving source does not imply it caused the decision. Existing input schemas and acknowledgement names are unchanged. Consumers must handle the additional decision name and avoid inferring absence from a false visibility flag.

## Limits

**Unknown** quantities include calibration, sensor reliability, error rates, class-specific tradeoffs and real-world or clinical implications. A weak audio event may represent a genuine signal. The warning preserves that uncertainty without confirming it. The thresholds require independent, group-separated validation with human-reviewed labels before any scientific interpretation. Worker liveness, restart and recovery remain reserved for C3-C and require separate approval.
