"""Run the frozen comparison and separate development sweeps."""
import argparse
import csv
from hashlib import sha256
import json

from babycare.core.config import ROOT, load, runtime_directory
from .methods import METHODS, evaluate, pair_probe
from .metrics import count, intervals, metrics, pool, summarize
from .scenarios import DEV, FACTORS, HELD, SCRIPTS, session


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def run():
    cfg = load()
    if sha256((ROOT / "configs/simulation.json").read_bytes()).hexdigest() != (
            "cb8df34e41d0d2721d65ef25e5447ba560697525dce7579a2a431c99ec0d1234"):
        raise ValueError("C3-F requires the frozen simulation defaults")
    records = []
    probes = []
    for name in SCRIPTS:
        for seed in HELD:
            truth, stream = session(name, seed)
            targets = [w.target for w in truth]
            digest = sha256(canonical(stream)).hexdigest()
            outputs, trace = evaluate(stream, cfg)
            if digest != sha256(canonical(stream)).hexdigest():
                raise RuntimeError("input mutation")
            records.append(dict(script=name, seed=seed, inputs=digest, truth=targets,
                                outputs=outputs, trace=trace, is_mock=True,
                                counts={k: count(targets, v) for k, v in outputs.items()}))
            if name in ("repeated", "irregular", "interrupted"):
                probes.append(dict(script=name, seed=seed, **pair_probe(stream, cfg)))
    aggregate, scripts = {}, {}
    for method in METHODS:
        rows = [r["counts"][method] for r in records]
        aggregate[method] = summarize(rows)
        blocks = [pool(r["counts"][method] for r in records if r["seed"] == seed) for seed in HELD]
        aggregate[method]["intervals"] = intervals(blocks)
        for name in SCRIPTS:
            subset = [r["counts"][method] for r in records if r["script"] == name]
            scripts.setdefault(name, {})[method] = metrics(pool(subset))
    return dict(version=1, is_mock=True, held=HELD, development=DEV, records=records,
                aggregate=aggregate, scripts=scripts, pairs=probes, sweeps=sweep(cfg))


def sweep(cfg):
    rows = []
    for factor, levels in FACTORS.items():
        for level in levels:
            overrides = {factor: level}
            config = load(overrides) if factor in cfg else cfg
            params = {} if factor in cfg else overrides
            counts = {key: [] for key in METHODS[:5]}
            requests = 0
            for seed in DEV:
                for name in ("probe", "pair"):
                    truth, stream = session(name, seed, **params)
                    outputs, trace = evaluate(stream, config, False)
                    if name == "pair":
                        requests += sum(r["state"] == "SIMULATED_LULLABY_REQUEST" for r in trace)
                    for key, answers in outputs.items():
                        counts[key].append(count([w.target for w in truth], answers))
            for method, group in counts.items():
                rows.append(dict(factor=factor, level=level, method=method,
                                 pair_starts=requests if method == "M5" else None,
                                 **metrics(pool(group))))
    return rows


def table(rows, fields):
    def show(x):
        return "—" if x is None else f"{x:.4f}" if isinstance(x, float) else str(x)
    lines = ["|"+"|".join(fields)+"|", "|"+"---|"*len(fields)]
    lines.extend("|"+"|".join(show(r[f]) for f in fields)+"|" for r in rows)
    return "\n".join(lines)


def summary(data):
    rows = [dict(method=k, **v["micro"]) for k, v in data["aggregate"].items()]
    report = ["# SIMULATION ONLY · C3-F experimental results",
              "Pooled held-out seconds. Full charges withheld decisions as errors. "
              "False starts count actual unmatched onsets. Dashes indicate undefined values."]
    for columns in ("tp fp tn fn withheld_pos withheld_neg uncertain ticks",
                    "full_precision full_recall full_f1 full_specificity full_balanced full_fpr full_miss",
                    "covered_precision covered_recall covered_f1 covered_specificity covered_balanced covered_fpr covered_miss",
                    "coverage abstention uncertainty false_starts duplicates false_per_hour",
                    "events hits missed detection latency_n latency_mean latency_median latency_p95 latency_max"):
        report.append(table(rows, ["method"] + columns.split()))
    report.append("## Held-out script comparison\n\nEach cell gives full F1 / hits / false starts / coverage.")
    by_script = []
    for name, group in data["scripts"].items():
        row = dict(script=name)
        for k, v in group.items():
            f1 = v["full_f1"]
            score = "—" if f1 is None else f"{f1:.3f}"
            row[k] = f"{score} / {v['hits']} / {v['false_starts']} / {v['coverage']:.2f}"
        by_script.append(row)
    report.append(table(by_script, ["script", *METHODS]))
    report.append("## Mock starts on complete paired fixtures")
    report.append(table(data["pairs"][::len(HELD)],
                        ["script", "production", "relax_spacing", "endpoints_only"]))
    report.append("One representative seed per script. See results.json for every seed.")
    report.append("## Development sensitivity only")
    report.append(table(data["sweeps"], "factor level method full_recall full_f1 false_per_hour detection coverage pair_starts".split()))
    return "\n\n".join(report)+"\n"


def charts(data):
    colors = ["#555b67", "#1464bb", "#c04618", "#007663", "#803ca4"]
    keys = METHODS[:5]
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 1140">',
             '<rect width="100%" height="100%" fill="#f8fafc"/>',
             '<g font-family="sans-serif" fill="#183046" font-size="15">',
             '<text x="32" y="36" font-size="22">SIMULATION ONLY · Held-out micro results</text>']
    for i, key in enumerate(keys):
        parts.append(f'<text x="{580+i*90}" y="36" fill="{colors[i]}">● {key}</text>')
    for j, field in enumerate(("full_precision", "full_recall", "full_f1", "false_per_hour",
                               "latency_mean", "coverage", "uncertainty", "detection")):
        x, y = 32+260*(j % 4), 78+180*(j//4)
        values = [data["aggregate"][k]["micro"][field] for k in keys]
        scale = max([1]+[v for v in values if v]) if j in (3, 4) else 1
        label = field.replace("_", " ") + (" (s)" if j == 4 else "")
        parts.append(f'<text x="{x}" y="{y}">{label}</text>')
        for i, value in enumerate(values):
            top = y+15+i*25
            width = (value or 0)/scale*140
            tag = "—" if value is None else f"{value:.3f}"
            parts.append(f'<text x="{x}" y="{top+13}" fill="{colors[i]}">{keys[i]}</text>'
                         f'<rect x="{x+28}" y="{top}" width="{width}" height="14" fill="{colors[i]}"/>'
                         f'<text x="{x+178}" y="{top+13}">{tag}</text>')
    parts.append('<text x="32" y="453" font-size="20">Development · Full F1 by perturbation (0–1, equal category spacing)</text>')
    for j, (factor, levels) in enumerate(FACTORS.items()):
        x, y = 40+260*(j % 4), 510+290*(j//4)
        parts.append(f'<text x="{x}" y="{y-20}">{factor}</text>')
        for a in (0, .5, 1):
            top = y+190*(1-a)
            parts.append(f'<path d="M{x} {top}h198" stroke="#ccd5de"/>'
                         f'<text x="{x-28}" y="{top+5}">{a}</text>')
        for i, level in enumerate(levels):
            parts.append(f'<text x="{x+66*i}" text-anchor="middle" y="{y+216}">{level}</text>')
        for i, key in enumerate(keys):
            values = [r["full_f1"] for r in data["sweeps"] if r["factor"] == factor and r["method"] == key]
            points = " ".join(f"{x+66*a},{y+190*(1-v)}" for a, v in enumerate(values))
            parts.append(f'<polyline points="{points}" stroke="{colors[i]}" stroke-width="{6-i}" fill="none"/>')
    parts.append('<text x="32" y="1100">Coincident curves overlap. Dashes indicate undefined values. Latency includes hits only.</text></g></svg>')
    return "\n".join(parts)


def export(data, folder):
    folder.mkdir(exist_ok=False)
    raw = canonical(data)
    (folder / "results.json").write_bytes(raw)
    (folder / "summary.md").write_text(summary(data))
    (folder / "comparison.svg").write_text(charts(data))
    sessions = [dict(script=r["script"], seed=r["seed"], method=k, **metrics(c))
                for r in data["records"] for k, c in r["counts"].items()]
    groups = [dict(script=name, method=k, **v) for name, group in data["scripts"].items()
              for k, v in group.items()]
    overall = [dict(method=k, **v["micro"]) for k, v in data["aggregate"].items()]
    for name, rows in (("sessions", sessions), ("scripts", groups), ("aggregate", overall),
                       ("development", data["sweeps"])):
        with (folder / (name+".csv")).open("x", newline="") as handle:
            writer = csv.DictWriter(handle, ["is_mock", *rows[0]])
            writer.writeheader()
            writer.writerows(dict(is_mock=True, **row) for row in rows)
    return sha256(raw).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id", help="new alphanumeric run name under runtime/reports")
    name = parser.parse_args().run_id
    if not name.isascii() or not name.isalnum():
        parser.error("use letters and digits only")
    base = runtime_directory(ROOT, "reports")
    print("SIMULATION ONLY · results.json SHA-256", export(run(), base / ("c3f-"+name)))
