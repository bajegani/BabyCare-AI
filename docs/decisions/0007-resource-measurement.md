# Decision 0007 · Measure resident growth within a run

C3-D1, 2026-12-20. SIMULATION ONLY. Dev investigation for owner review.

## Evidence

C3-D recorded a Linux process peak of 332,600 KiB during a paced run. C3-D1 reproduced exactly that value before the first event, thread or socket of the workload. At the same checkpoint the interpreter's resident size and current image high-water mark were both 26,544 KiB.

A controlled launcher allocated 64 MiB and replaced itself with the fault harness. Its self maximum remained 74,304 KiB across exec. The new interpreter started with 26,672 KiB resident. Its highest sampled running image high-water mark was 28,220 KiB. A separate child-only allocation increased the parent's waited-child maximum while the parent self maximum stayed unchanged. Earlier launch history can therefore dominate the self maximum. C3-D lacks the startup samples needed for definitive attribution.

## Decision

Keep transport and fusion unchanged. Instrument the Linux validation harness. Record current RSS from smaps_rollup, anonymous and private dirty pages, status VmRSS and VmHWM, self and waited-child maxima, kernel threads, file and socket descriptor counts, active peers, process CPU time and optional Python trace statistics. Do not retain descriptor targets. Use dedicated fresh interpreters and sequential trials. Keep the two fixed timing arrays outside tracing.

Stream UTC and monotonic samples before the workload, every 60 ticks and after shutdown. For the 1,800-second paced run, take minute five as the warm-up boundary. Compare the highest subsequent running RSS sample including minute five with that boundary. The C3-D1 limit is 5,120 KiB. Compute one-core CPU percent as 100 times the change in process CPU seconds divided by elapsed seconds. Use nearest-rank admission P95 and P99 with targets below 10 and 25 ms respectively. Measure shutdown separately against five seconds.

## Limits

These counters have different scopes and resolutions. The process self maximum can include earlier program images. A socket descriptor can represent a listener or one end of a connection. A closed descriptor does not measure kernel connection state. A thread count at shutdown can require a follow-up check after join. Samples can miss transient peaks. Python tracing omits earlier allocations and some native memory. Anonymous pages include both Python and native allocations. Never infer a causal allocation site or a general leak guarantee from this evidence.
