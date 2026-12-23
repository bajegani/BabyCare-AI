"""Independent export checks using contiguous spans and CSV totals, no engine imports."""
import csv
import json
from math import ceil
from pathlib import Path
import re
from statistics import median
import sys
from collections import Counter


def check(actual, expected):
    if actual != expected:
        raise ValueError((actual, expected))


def verify(folder):
    data = json.loads((folder/"results.json").read_bytes())
    check(data["is_mock"], True)
    check(len(data["records"]), 220)
    with (folder/"aggregate.csv").open() as f:
        rows = {r["method"]: r for r in csv.DictReader(f)}
    check(set(rows), {"M1", "M2", "M3", "M4", "M5", "ttl4", "resolve"})
    paired = {}
    for method, row in rows.items():
        matrix, delays = Counter(), {}
        starts = events = duplicates = overlap = 0
        for j, record in enumerate(data["records"]):
            pred = record["outputs"][method]
            truth = record["truth"]
            check(len(pred), 30)
            check(len(truth), 30)
            matrix.update(zip(truth, pred))
            onsets = {m.start() for m in re.finditer(r"\++", pred)}
            starts += len(onsets)
            spans = re.finditer("1+", "".join(str(int(x)) for x in truth))
            for span in spans:
                events += 1
                lo, hi = span.span()
                overlap += "+" in pred[lo:hi]
                matches = onsets.intersection(range(lo, hi))
                if matches:
                    delays[j, lo] = min(matches)-lo
                    duplicates += len(matches)-1
        paired[method] = delays
        d = sorted(delays.values())
        n, hits = sum(matrix.values()), len(d)
        tp, fp = matrix[True, "+"], matrix[False, "+"]
        tn, fn = matrix[False, "-"], matrix[True, "-"]
        p = sum(v for (y, a), v in matrix.items() if y)
        covered = tp+fp+tn+fn
        counts = dict(tp=tp, fp=fp, tn=tn, fn=fn, withheld_pos=p-tp-fn,
                      withheld_neg=n-p-tn-fp, events=events, hits=hits, missed=events-hits,
                      duplicates=duplicates, false_starts=starts-hits, ticks=n, latency_n=hits,
                      uncertain=matrix[True, "U"]+matrix[False, "U"])
        for key, value in counts.items():
            check(int(row[key]), value)
        values = dict(coverage=covered/n, abstention=(n-covered)/n, uncertainty=counts["uncertain"]/n,
                      detection=hits/events, false_per_hour=(starts-hits)*3600/n,
                      latency_mean=sum(d)/hits if hits else None, latency_median=median(d) if d else None,
                      latency_p95=d[ceil(.95*hits)-1] if hits else None, latency_max=d[-1] if hits else None)
        for prefix, pos, neg in (("full_", p, n-p), ("covered_", tp+fn, tn+fp)):
            errors = pos+neg-tp-tn
            recall = tp/pos if pos else None
            spec = tn/neg if neg else None
            for k, v in dict(f1=2*tp/(2*tp+errors) if tp+errors else None,
                             precision=tp/(tp+neg-tn) if tp+neg-tn else None,
                             recall=recall, specificity=spec, fpr=(neg-tn)/neg if neg else None,
                             miss=(pos-tp)/pos if pos else None,
                             balanced=(recall+spec)/2 if pos and neg else None).items():
                values[prefix+k] = v
        for key, value in values.items():
            check(float(row[key]) if row[key] else None, value)
        check(data["aggregate"][method]["micro"], dict(counts, **values))
        print(method, "verified · any overlap", overlap, "of", events)
    for m in ("M2", "M3", "M4"):
        common = paired[m].keys() & paired["M5"].keys()
        print(m, "shared hits with M5", len(common), "M5 minus comparator seconds",
              sum(paired["M5"][k]-paired[m][k] for k in common)/len(common))


if __name__ == "__main__":
    name, = sys.argv[1:]
    if not name.isascii() or not name.isalnum():
        raise ValueError("invalid run name")
    path = Path(__file__).resolve().parents[2]/"runtime/reports"/("c3f-"+name)
    if path.resolve() != path or any((path/f).is_symlink() for f in ("aggregate.csv", "results.json")):
        raise ValueError("unexpected link")
    print("SIMULATION ONLY")
    verify(path)
