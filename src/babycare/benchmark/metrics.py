"""Count first, pool before division. Times in simulated seconds."""
from collections import Counter
from math import ceil
from random import Random
from statistics import mean, median

COUNTS = "tp fp tn fn withheld_pos withheld_neg uncertain events hits duplicates false_starts ticks".split()
PRIMARY = ("full_recall", "false_per_hour", "coverage")


def count(truth, outputs):
    if len(truth) != len(outputs) or set(outputs) - set("+-U?"):
        raise ValueError("invalid decisions")
    counts = Counter(dict.fromkeys(COUNTS, 0))
    delays = []
    for t, (positive, answer) in enumerate(zip(truth, outputs)):
        counts["ticks"] += 1
        if answer in "U?":
            counts["uncertain"] += answer == "U"
            counts["withheld_pos" if positive else "withheld_neg"] += 1
        elif positive:
            counts["tp" if answer == "+" else "fn"] += 1
        else:
            counts["fp" if answer == "+" else "tn"] += 1
        if positive and (not t or not truth[t-1]):
            counts["events"] += 1
            onset, matched = t, False
        if answer == "+" and (not t or outputs[t-1] != "+"):
            if positive and not matched:
                matched = True
                counts["hits"] += 1
                delays.append(t - onset)
            else:
                counts["false_starts"] += 1
                counts["duplicates"] += int(positive)
    return dict(counts, delays=delays)


def pool(rows):
    result = dict.fromkeys(COUNTS, 0)
    result["delays"] = []
    for row in rows:
        for key in COUNTS:
            result[key] += row[key]
        result["delays"].extend(row["delays"])
    return result


def ratio(a, b):
    return a / b if b else None


def quantile(values, q):
    return sorted(values)[ceil(q * len(values))-1] if values else None


def metrics(c):
    d = c["delays"]
    n = c["ticks"]
    lost = c["withheld_pos"] + c["withheld_neg"]
    result = {k: c[k] for k in COUNTS}
    result.update(coverage=ratio(n-lost, n), abstention=ratio(lost, n),
                  uncertainty=ratio(c["uncertain"], n),
                  false_per_hour=ratio(3600*c["false_starts"], n),
                  detection=ratio(c["hits"], c["events"]), missed=c["events"]-c["hits"],
                  latency_n=len(d), latency_mean=mean(d) if d else None,
                  latency_median=median(d) if d else None, latency_p95=quantile(d, .95),
                  latency_max=max(d, default=None))
    tp, tn = c["tp"], c["tn"]
    for mode in ("covered", "full"):
        fp = c["fp"] + (c["withheld_neg"] if mode == "full" else 0)
        fn = c["fn"] + (c["withheld_pos"] if mode == "full" else 0)
        recall, spec = ratio(tp, tp+fn), ratio(tn, tn+fp)
        values = dict(precision=ratio(tp, tp+fp), recall=recall, specificity=spec,
                      f1=ratio(2*tp, 2*tp+fp+fn), fpr=ratio(fp, tn+fp), miss=ratio(fn, tp+fn),
                      balanced=(recall+spec)/2 if None not in (recall, spec) else None)
        result.update({mode+"_"+k: v for k, v in values.items()})
    return result


def summarize(rows):
    sessions = [metrics(c) for c in rows]
    micro = metrics(pool(rows))
    macro = {}
    for key in micro.keys() - set(COUNTS) - {"missed", "latency_n"}:
        values = [s[key] for s in sessions if s[key] is not None]
        macro[key] = dict(n=len(values), value=mean(values) if values else None)
    return dict(micro=micro, macro=macro)


def intervals(blocks):
    rng = Random(314159)
    draws = [rng.choices(blocks, k=len(blocks)) for _ in range(1000)]
    result = {}
    for key in PRIMARY:
        samples = []
        for draw in draws:
            if key == "full_recall":
                num = sum(c["tp"] for c in draw)
                den = sum(c["tp"]+c["fn"]+c["withheld_pos"] for c in draw)
            else:
                den = sum(c["ticks"] for c in draw)
                num = (3600*sum(c["false_starts"] for c in draw) if key == "false_per_hour"
                       else den-sum(c["withheld_neg"]+c["withheld_pos"] for c in draw))
            samples.append(num / den)
        result[key] = [quantile(samples, p) for p in (.025, .975)]
    return result
