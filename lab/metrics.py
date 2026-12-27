"""Verify sample completeness before exporting comparable results."""

import csv
import functools
import json
import math
import operator
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from .run import ENGINES, fingerprint


def percentile(values, p):
    """Nearest-rank empirical quantile."""
    return sorted(values)[math.ceil(len(values) * p) - 1]


def write_csv(path, rows):
    with path.open("w", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def read(path: Path):
    info = json.loads((path / "manifest.json").read_text())
    if not info.get("end"):
        raise ValueError("Incomplete measurement")
    if info["source"] != fingerprint():
        raise ValueError("Benchmark sources differ from the run. Check out the matching revision.")
    trials = [json.loads(line) for line in (path / "trials.jsonl").read_text().splitlines()]
    contracts = json.loads((path / "contracts.json").read_text())
    verify(info, trials, contracts)
    return info, trials, contracts


def verify(info, trials, contracts):
    blocks, repeats = info["blocks"], info["repeats"]
    largest = max(info["sizes"])
    jobs = {
        (size, e, b, "serial", 1) for size in info["sizes"] for e in ENGINES for b in range(blocks)
    }
    jobs |= {
        (largest, e, b, mode, c)
        for e in ENGINES
        for b in range(blocks)
        for mode, c in [("fresh", 1), ("burst", 1), ("burst", 4)]
    }
    if set(contracts) != set(ENGINES):
        raise ValueError("Missing engine")
    cases = json.loads((Path(__file__).resolve().parents[1] / "sql/contracts.json").read_text())
    for engine in ENGINES:
        if len(contracts[engine]) != len(cases):
            raise ValueError("Missing probe")
        for c, record in zip(cases, contracts[engine]):
            status = (
                "rejected"
                if record["error"] is not None
                else ("match" if record["actual"] == c["expected"] else "differs")
            )
            if any(record[k] != v for k, v in c.items()) or status != record["status"]:
                raise ValueError("Contract inconsistent")
    for t in trials:
        key = tuple(t[k] for k in ("size", "engine", "block", "mode", "clients"))
        if key not in jobs:
            raise ValueError(f"Duplicate or unexpected worker: {key}")
        jobs.remove(key)
        if t["mode"] == "fresh":
            expected = [("fresh", "02_recent", 0)]
        else:
            mode = "warm" if t["mode"] == "serial" else "burst"
            queries = (
                info["queries"]
                if mode == "warm"
                else ["02_recent", "03_group", "05_star", "07_distinct"]
            )
            expected = [
                (mode if i else "primer", q, i) for q in queries for i in range(repeats + 1)
            ]
        observed = Counter((r["phase"], r["query"], r["iteration"]) for r in t["samples"])
        if observed != Counter(expected):
            raise ValueError(f"Missing or repeated measurements: {key}")
        for r in t["samples"]:
            target = info["datasets"][str(t["size"])]["expected"][r["query"][:2]]
            if not r["correct"] or any(r[k] != v for k, v in target.items()):
                raise ValueError(f"Incorrect result: {key}")
            if not math.isfinite(r["ms"]) or r["ms"] <= 0:
                raise ValueError("Invalid timing")
    if jobs:
        raise ValueError(f"Missing workers: {jobs}")


def summarize(info, trials):
    timings = defaultdict(list)
    peaks = defaultdict(list)
    batches = defaultdict(dict)
    fresh = defaultdict(list)
    for t in trials:
        size, e, b = t["size"], t["engine"], t["block"]
        if t["mode"] == "serial":
            peaks[size, e].append(t["peak_mib"])
        elif t["mode"] == "fresh":
            fresh[e].append((t["process_ms"], t["setup_ms"], t["samples"][0]["ms"]))
        for r in t["samples"]:
            if r["phase"] == "warm":
                timings[size, r["query"], e, b].append(r["ms"])
            elif r["phase"] == "burst":
                batches[e, t["clients"]][b, r["iteration"]] = r["batch_ms"]
    results = []
    for n in sorted(info["sizes"]):
        for q in info["queries"]:
            row = {"rows": n, "query": q}
            blocks = {}
            for e in ENGINES:
                chunks = [timings[n, q, e, b] for b in range(info["blocks"])]
                blocks[e] = list(map(median, chunks))
                samples = functools.reduce(operator.iadd, chunks, [])
                row[e + "_median_ms"] = median(samples)
                row[e + "_p95_ms"] = percentile(samples, 0.95)
                row[e + "_n"] = len(samples)
            ratios = [f / d for d, f in zip(blocks["duckdb"], blocks["datafusion"])]
            row.update(
                df_over_duck=row["datafusion_median_ms"] / row["duckdb_median_ms"],
                min_block_ratio=min(ratios),
                max_block_ratio=max(ratios),
            )
            results.append(row)
    concurrency = []
    for (e, c), values in sorted(batches.items()):
        v = list(values.values())
        concurrency.append(
            {
                "engine": e,
                "clients": c,
                "batches": len(v),
                "requests": len(v) * 4,
                "median_batch_ms": median(v),
                "p95_batch_ms": percentile(v, 0.95),
                "qps": 4000 * len(v) / sum(v),
            }
        )
    startup = [
        {
            "engine": e,
            "workers": len(v),
            "process_ms": median(a),
            "setup_ms": median(b),
            "first_query_ms": median(c),
        }
        for e, v in fresh.items()
        for a, b, c in [zip(*v)]
    ]
    memory = [
        {"rows": n, "engine": e, "median_worker_peak_mib": median(v), "max_peak_mib": max(v)}
        for (n, e), v in sorted(peaks.items())
    ]
    return results, concurrency, startup, memory


def export(path):
    info, trials, contracts = read(path)
    data = summarize(info, trials)
    for name, rows in zip(["summary", "batches", "startup", "memory"], data):
        write_csv(path / f"{name}.csv", rows)
    return info, trials, contracts, data
