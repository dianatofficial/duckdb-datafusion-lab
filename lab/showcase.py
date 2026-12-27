"""Verify the layout trials and generate an offline replay of the captured results."""

import argparse
import json
import math
from collections import Counter
from pathlib import Path
from statistics import median

from . import layout
from .dataset import sha
from .metrics import percentile, read, write_csv


def summarize(data, info):
    if (
        info["versions"] != data["version"]
        or info["affinity"] != data["affinity"]
        or data["source"] != sha(Path(layout.__file__))
    ):
        raise ValueError("Engine, CPU or script mismatch")
    ref = info["datasets"][str(layout.N)]
    files = data["files"]
    if files["ordered"]["sha256"] != ref["files"]["sales"]["sha256"]:
        raise ValueError("Wrong input")
    if [g[0] for g in files["ordered"]["groups"]] != [g[0] for g in files["striped"]["groups"]]:
        raise ValueError("Different row group boundaries")
    for file in files.values():
        if (
            sum(g[0] for g in file["groups"]) != layout.N
            or len(file["groups"]) != 120
            or sum(g[2] >= 358 for g in file["groups"]) != file["day_candidates"]
        ):
            raise ValueError("Invalid row group statistics")
    jobs = [
        (i, j, *layout.TREATMENTS[item])
        for i, cycle in enumerate(layout.ORDER)
        for j, item in enumerate(cycle)
    ]
    samples = Counter((q, i) for q in layout.KEYS for i in range(layout.REPEATS + 1))
    results = {}
    for trial, job in zip(data["trials"], jobs, strict=True):
        if tuple(trial[k] for k in ("block", "position", "engine", "layout")) != job:
            raise ValueError("Worker order changed")
        if Counter((r["query"], r["iteration"]) for r in trial["samples"]) != samples:
            raise ValueError("Unexpected sample matrix")
        for r in trial["samples"]:
            target = ref["expected"][r["query"][:2]]
            if any(r[k] != v for k, v in target.items()):
                raise ValueError("Wrong query output")
            if not math.isfinite(r["ms"]) or r["ms"] <= 0:
                raise ValueError("Invalid latency")
            if r["iteration"]:
                key = (r["query"], trial["engine"], trial["layout"])
                results.setdefault(key, []).append(r["ms"])
    return [
        {
            "query": q,
            "engine": e,
            "layout": l,
            "n": len(values),
            "median_ms": median(values),
            "p95_ms": percentile(values, 0.95),
        }
        for (q, e, l), values in sorted(results.items())
    ]


def build(reference, folder):
    info, _, probes = read(reference)
    data = json.loads((folder / "trials.json").read_text())
    rows = summarize(data, info)
    write_csv(folder / "summary.csv", rows)
    view = {
        "versions": data["version"],
        "files": data["files"],
        "timings": rows,
        "cases": {
            engine: {c["id"]: c for c in cases if c["id"].startswith(("id_", "ratio_"))}
            for engine, cases in probes.items()
        },
        "sql": layout.QUERIES["02_recent"],
    }
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf8")
    html = template.replace("__DATA__", json.dumps(view, allow_nan=False).replace("<", r"\u003c"))
    (folder / "demo.html").write_text(html, encoding="utf8", newline="\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reference", type=Path, default=Path("results/reference"))
    p.add_argument("--folder", type=Path, default=Path("results/layout"))
    args = p.parse_args()
    build(args.reference, args.folder)
