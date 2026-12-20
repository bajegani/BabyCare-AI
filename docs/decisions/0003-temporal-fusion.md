# Decision 0003 · Phase C3-A temporal fusion

**SIMULATION ONLY · 2026-12-19**. This decision refines the timing rules in [Decision 0001](0001-simulation.md). The [v1 protocol](../protocols/simulation-v1.md) defines the caller contract. All evidence below comes from deterministic synthetic inputs.

[Decision 0004](0004-confidence.md) supersedes the C3-A treatment of confidence as metadata and keeps these timing rules.

## Why the engine changed

**Verified.** In C2's F-01 example, vision and a whimper at second 0 followed by the same pair at second 3 triggered a request across an expiry at second 2. A snapshot during the gap did not prevent it. Delayed audio could also borrow a later detection. Under F-03, putting audio first could lose the candidate, or trigger a request before a negative vision frame arrived. A snapshot could advance beyond a subsequent accepted processing time (Q-06).

**Experimental.** F-04 described an exact-spacing rule that matched the former contract. Both 2,999 and 3,001 ms missed confirmation. We now compare integer capture milliseconds with a tolerance of one wire timestamp unit. At the default 3,000 ms window, 2,998 and 3,002 ms fall outside. This choice covers the reported cases. Real timing variability and error rates remain **Unknown**. Confidence remains metadata. The existing score threshold and class rule are unchanged.

## Evidence and interruptions

The engine has one nondecreasing processing clock. It closes the prior tick before expiring old observations, including on an idle jump. Rejecting a reversal preserves that clock. Worker clock regression or sequence restart requires a separate recovery contract.

One pair of endpoints summarizes the uninterrupted visible interval because observations arrive in source order. The engine checks expiry against the previous capture before applying a replacement. A frame delivered at the expiry boundary starts a new interval. After expiry the earliest possible restart is the expiry instant, even for backdated captures. A hidden or unavailable frame excludes its own capture instant. This makes polling optional for detecting gaps. We assume coverage between samples only within the vision TTL. Actual continuity between observations is unknown.

Two audio capture times suffice. An intervening negative, attention alert or unavailable audio observation clears the pair. A gap outside the allowed spacing cannot confirm. A single candidate expires after one expected interval plus tolerance. A delayed pair can still qualify if both captures are fresh, the latest candidate remains timely and visibility covers both. Vision must reach the second capture before commitment. A slower vision stream can therefore delay or miss confirmation. Fresh cry and sobbing bypass this gate.

## Closing a tick

For the same initial state, distinct IDs, fixed processing time and unchanged order within each module, permuting independent module inputs yields the same final decision and simulator effect. Intermediate records preserve ingestion order. A closing snapshot is a boundary. Grouping, rejection of out-of-order input, clock changes and conflicting retries can affect outcomes.

For example, vision can catch up to a pending second whimper just as a new cry arrives. Holding one potential request until tick close lets the cry cancel it in either order. The engine remembers the second capture even if the simulator declines during cooldown. Repeated reads and retries cannot emit the pair again. Closing a tick uses its own processing time, including when a later tick implicitly closes it. An unfinished final group can lose a pending log record on abrupt exit. Callers must close their last tick.

## Bounded state and safety

| State | Maximum | On exhaustion or gap |
|---|---:|---|
| Latest observation, ordering tuple and heartbeat per module | 4 of each | Replace per source. Healthy contact preserves observation age. |
| Recent session IDs | 1,024 | Evict oldest. Source sequence and capture checks continue. |
| Visible interval and interruption boundary | Constant | Start a new interval on recovery. |
| Whimper capture times | 2 | Keep newest pair and discard expired evidence. |
| Pose history | 16 | Evict oldest. Clear on unavailable status. Omit an overlay if no eligible pose remains. |
| Timeline and pending log row | 12 + 1 | Evict oldest timeline entry. Close or supersede the pending proposal. |

Latest fresh speech status contributes to health. The engine discards speech content. Pose and speech cannot propose actions. The unchanged simulator and policy accept only a mock lullaby proposal. The existing duration and cooldown continue after a simulated request. Interruption invalidates future evidence without cancelling an already active simulation.

C3-A does not establish worker restart semantics, independent connection health, concurrent producer safety, calibrated thresholds, reliability of logs after failures or real-world performance. Further work requires owner approval.
