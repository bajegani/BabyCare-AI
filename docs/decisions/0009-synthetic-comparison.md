# Decision 0009 · C3-F frozen synthetic protocol v1

SIMULATION ONLY. Experimental software comparison. Fixed before comparative scoring.
Does visual corroboration suppress distractors at the expense of sensitivity?
Does retaining evidence bridge gaps or prolong false alarms? Does confidence rejection
trade coverage for precision? Do timing and continuity affect mock confirmation?
Allow ties, reversals and null effects. Accept engineering verification on paired
inputs, tested definitions, unchanged production traces, repeatable exports and
blocked physical effects, independent of ranking.

## Independent world and split

Each reset session lasts 30 s, ticks 0 through 29, no warm-up. Unit for pairing
is a whole seed × script. Latent in-scope cry or sobbing while the simulated
subject is present defines attention, even if invisible. Whimpers, absence,
background sounds and erroneous observations are negative. No clinical labels.
Presence is a world variable, a Baby box is a sensor report, and a mock timer
start is neither. Half-open event intervals are maximal positive runs. The
generator fixes truth before corrupting observations. All methods share one
arrival stream and truth is only used for scoring.

Held-out seeds 101, 211, 307, 401, 503, 601, 701, 809, 907, 1009 cross
22 scripts. Normal, single whimper at 6, repeated at 6/9, interrupted
(frame 7 empty), irregular pair (6/10), and absence (background cry 6–11,
return at 12) have no targets. Remaining scripts have cry at [6,15)
and sobbing at [21,27), except combined which shifts onset to 7 and ends
the first at 14. Scripts are clean, no vision, no audio, weak vision,
weak audio, conflict (empty frames), delay, stale, reordered, duplicate,
skew, disconnect, noise, combined, gap and boundary. Equal script weights
are artificial. Seeds vary measurements, not population or script design.

Exploratory development seeds 11, 23, 37, 47, 59 cross separate probe and
pair scripts (targets [4,13), [20,26) in probe only). One factor at a time
from nominal conditions. Audio delivery delay 0/1/3/10 s, independent packet
loss 0/.2/.5/.8, additive uniform score and confidence noise half-width
0/.1/.25/.5, vision capture lag 0/1/2/3 s, audio link outage from 6
lasting 0/3/6/12 s, class threshold .05/.15/.3/.5, vision event and
audio event minima separately .3/.5/.7/.9. No selection or refitting.

## Decision rules

Vision every second and audio every third second unless perturbed. Close
after arrivals, score once each second. M1 always abstains since the vision
schema lacks a sound label. M2 tests cry OR sobbing >= .15 without confidence.
M3 adds AND current Baby box. Both use the last arriving ok audio for its
three nominal display ticks from receipt, no history of votes, ordering or
capture alignment. A link break clears the display. M3 needs both inputs.
Missing required evidence abstains. M4 uses Engine with only low-confidence
evidence rejection bypassed, including box gating. M5 uses unchanged Engine
and simulation.json. Both use ATTENTION_REQUIRED only. Unavailable, stale,
degraded and uncertain final decisions abstain. Other states are negative.
Only explicit EVIDENCE_UNCERTAIN counts as algorithm uncertainty.

Compare M5 with audio TTL shortened to 4 s and with uncertainty mapped to
negative at readout only. Separately compare whimper starts against pair
checks relaxing spacing alone or intervening visibility alone, retaining
endpoint support on controlled complete streams. No inference about alert
latency from mock starts. M3 to M4 is a bundled comparison.

## Scoring

Record covered TP/FP/TN/FN and withheld positives P? and negatives N?.
Covered metrics exclude withheld ticks. Worst-case full metrics charge P?
as FN and N? as FP (penalty only, never reported as emitted alerts).
Precision TP/(TP+FP), recall TP/(TP+FN), specificity TN/(TN+FP),
F1 2TP/(2TP+FP+FN), balanced accuracy mean recall and specificity,
FPR and miss complements of specificity and recall. Undefined ratios null.
Coverage, abstention and uncertainty divide by all ticks. Pool counts
for micro, average defined session ratios equally for macro with contributor counts.
Primary endpoints are full recall, actual false starts/hour and coverage.

Match each rising edge once inside its target interval, zero extra tolerance.
Abstention breaks a run. An early persistent alarm cannot detect a later event.
Additional starts within a matched interval are duplicates, unmatched and
charged along with out-of-event starts per total simulated hour. Report hits
per target, misses and onset latency in seconds among hits only, arithmetic
mean, median, nearest-rank P95 and max. Resample whole held-out seed blocks
with replacement 1000 times (seed 314159), paired across methods. Percentile
2.5–97.5% bounds describe perturbation variation conditional on fixed scripts.
No independent-tick inference, real-world validation or calibration.
