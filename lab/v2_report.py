"""Build the public v2 report entirely from the checked-in observations."""

import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import median

import numpy as np

from .disorder import MODES, candidates, workloads


def load(folder):
    meta = json.loads((folder / "manifest.json").read_text())
    raw, profiles = defaultdict(dict), defaultdict(dict)
    for filename, store in [("samples", raw), ("profiles", profiles)]:
        with (folder / (filename + ".csv")).open(encoding="utf8") as f:
            for r in csv.DictReader(f):
                key = r["file"], r["query"], r["mode"]
                block = int(r["block"])
                pos = (block, int(r["rep"])) if store is raw else block
                if pos in store[key]:
                    raise ValueError("Duplicate measurement")
                if store is raw and (
                    r["result_sha256"] != meta["expected"][key[1]]
                    or not 0 < float(r["ms"]) < math.inf
                ):
                    raise ValueError("Invalid measurement")
                store[key][pos] = r
    keys = {(name, k, m) for name in meta["files"] for k in workloads(name) for m in MODES}
    if set(raw) != keys or set(profiles) != keys:
        raise ValueError("Unexpected experiment matrix")
    blocks = set(range(meta["blocks"]))
    for k in keys:
        if set(profiles[k]) != blocks or set(raw[k]) != {
            (i, j) for i in blocks for j in range(meta["reps"] + 1)
        }:
            raise ValueError("Missing block or repetition")
    return meta, raw, profiles


def summarize(folder):
    meta, raw, diag = load(folder)
    rows = {}
    for key in sorted(raw):
        name, k, mode = key
        warm = [r for (_, rep), r in raw[key].items() if rep]
        ms = [float(r["ms"]) for r in warm]

        def counter(field, key=key):
            vals = [int(r[field]) for r in diag[key].values() if r[field] != ""]
            return median(vals) if vals else None

        row = {
            "file": name,
            "query": k,
            "mode": mode,
            "groups": candidates(meta["files"][name]["groups"], k),
            "n": len(ms),
            "median_ms": median(ms),
            "p95_ms": float(np.percentile(ms, 95)),
            "process_bytes": median(int(r["process_read_bytes"]) for r in warm),
            "engine_bytes": counter("engine_bytes"),
            "pages": counter("pages_evaluated"),
            "pruned": counter("pages_pruned"),
        }
        rows[key] = row

    def block_med(key, i):
        return median(float(r["ms"]) for (block, rep), r in raw[key].items() if block == i and rep)

    for key, row in rows.items():
        name, k, mode = key
        base = ("ordered", k, mode)
        delta = row["median_ms"] - rows[base]["median_ms"]
        gaps = [block_med(key, i) - block_med(base, i) for i in range(meta["blocks"])]
        row.update(
            delta_ms=round(delta, 6),
            slower_blocks=sum(g > 0 for g in gaps),
            min_block_delta_ms=round(min(gaps), 6),
            max_block_delta_ms=round(max(gaps), 6),
        )
        if mode == "df_on":
            off = (name, k, "df_off")
            row["index_wins"] = sum(
                block_med(key, i) < block_med(off, i) for i in range(meta["blocks"])
            )
        if name in meta["rewrite"]:
            cost = median(r["total_ms"] for r in meta["rewrite"][name])
            row["rewrite_ms"] = cost
            row["break_even"] = math.ceil(cost / delta) if delta > 0 else None
    return list(rows.values())


def build(folder, html):
    rows = summarize(folder)
    with (folder / "summary.csv").open("w", newline="", encoding="utf8") as f:
        fields = list(dict.fromkeys(k for r in rows for k in r))
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    template = Path(__file__).with_name("v2.html").read_text(encoding="utf8")
    html.write_text(
        template.replace("__DATA__", json.dumps(rows, separators=(",", ":"))),
        encoding="utf8",
        newline="\n",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=Path("results/v2"))
    parser.add_argument("--html", type=Path, default=Path("docs/v2.html"))
    args = parser.parse_args()
    build(args.folder, args.html)
