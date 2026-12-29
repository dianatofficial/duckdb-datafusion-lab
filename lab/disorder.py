"""Paired warm queries, independent exact oracle and separate engine profiles."""

import argparse
import csv
import json
import random
import re
import time
from pathlib import Path

import datafusion as df
import duckdb
import numpy as np
import psutil
import pyarrow as pa
import pyarrow.parquet as pq

from .arrival import CPUS, GROUP, SEED, N, inspect_file, write
from .dataset import digest, sha
from .engines import QUERIES
from .run import now

MODES = ("duckdb", "df_on", "df_off")
BLOCKS = 5
REPS = 4
RANGES = {
    "recent": (358, 364, 0, 4095),
    "middle": (179, 185, 0, 4095),
    "product": (0, 364, 1920, 2175),
    "joint": (160, 191, 1920, 2175),
}
SQL = {"recent": QUERIES["02_recent"], "scan": QUERIES["01_scan"]}
for k, (a, b, c, d) in RANGES.items():
    if k == "recent":
        continue
    terms = []
    if (a, b) != (0, 364):
        terms.append(f"day_id BETWEEN {a} AND {b}")
    if (c, d) != (0, 4095):
        terms.append(f"product_id BETWEEN {c} AND {d}")
    SQL[k] = SQL["recent"].replace("day_id >= 358", " AND ".join(terms))


def candidates(groups, key):
    if key == "scan":
        return len(groups)
    a, b, c, d = RANGES[key]
    return sum(lo <= b and hi >= a and p <= d and q >= c for lo, hi, p, q in groups)


def oracle(t):
    day, prod, ch, price = [t[k].to_numpy() for k in ("day_id", "product_id", "channel", "cents")]
    results = {"scan": digest([(len(t), price.sum())])}
    for key, (a, b, c, d) in RANGES.items():
        take = (day >= a) & (day <= b) & (prod >= c) & (prod <= d) & (price >= 5000)
        counts = np.bincount(ch[take], minlength=4)
        total = np.zeros(4, dtype=np.int64)
        np.add.at(total, ch[take], price[take])
        results[key] = digest((i, counts[i], total[i]) for i in range(4) if counts[i])
    return results


def page_counts(metrics):
    # Pruning metrics are pairs, not counters. Never parse rounded values.
    total = matched = 0
    pairs = [str(x) for x in metrics.metrics() if x.name == "page_index_pages_pruned"]
    if not pairs:
        raise ValueError("Missing page metrics")
    for pair in pairs:
        m = re.fullmatch(r"(\d+) total .*? (\d+) matched(?: -> \d+ fully matched)?", pair)
        if not m:
            raise ValueError(pair)
        a, b = map(int, m.groups())
        total += a
        matched += b
    return total, total - matched


class Client:
    def __init__(self, path, mode):
        self.mode = mode
        if mode == "duckdb":
            self.c = duckdb.connect(config={"threads": "4"})
            self.c.read_parquet(str(path)).create_view("sales")
        else:
            setting = "true" if mode == "df_on" else "false"
            config = (
                df.SessionConfig()
                .with_target_partitions(4)
                .set("datafusion.execution.parquet.enable_page_index", setting)
            )
            self.c = df.SessionContext(config)
            self.c.register_parquet("sales", path.resolve().as_uri())

    def run(self, q):
        return self.c.sql(q).to_arrow_table()

    def profile(self, q, expected):
        if self.mode == "duckdb":
            raw = self.c.sql("EXPLAIN (ANALYZE, FORMAT JSON) " + q).fetchall()[0][1]
            return json.loads(raw)["io"]["total_bytes_read"], None, None
        p = self.c.sql(q).execution_plan()
        if p.partition_count != 1:
            raise ValueError("Expected one output partition")
        batches = [b.to_pyarrow() for b in self.c.execute(p, 0)]
        check(pa.Table.from_batches(batches), expected)
        (metrics,) = [m for desc, m in p.collect_metrics() if "DataSourceExec" in desc]
        size = metrics.sum_by_name("bytes_scanned")
        if size is None:
            raise ValueError("No scan counter")
        return size, *page_counts(metrics)


def check(table, expected):
    actual = digest(zip(*(c.to_pylist() for c in table.columns), strict=True))
    if actual != expected:
        raise ValueError("Output failed independent check")
    return actual


def workloads(name):
    keys = ["recent", "middle"]
    if name in ("ordered", "product", "morton", "hilbert"):
        keys += ["product", "joint"]
    if name in ("ordered", "d02_r05", "d07_r10", "d30_r25"):
        keys += ["scan"]
    return keys


def run(folder, out):
    proc = psutil.Process()
    proc.cpu_affinity(CPUS)
    pa.set_cpu_count(4)
    meta = json.loads((folder / "files.json").read_text())
    out.mkdir(parents=True, exist_ok=False)
    src = Path("data/10000000/sales.parquet")
    if sha(src) != meta["source"]:
        raise ValueError("Original changed")
    t = pq.ParquetFile(src).read(use_threads=False).combine_chunks()
    expected = oracle(t)
    # Positive control: every group covers a year but pages remain sorted.
    idx = np.arange(N).reshape(GROUP, -1).T.ravel()
    path = folder / "roundrobin.parquet"
    write(path, t, idx)
    meta["files"]["roundrobin"] = inspect_file(path, t, idx)
    del t, idx
    for name, file in meta["files"].items():
        if sha(folder / (name + ".parquet")) != file["sha256"]:
            raise ValueError(name)
    rng = random.Random(SEED)
    meta.update(
        sql=SQL,
        expected=expected,
        blocks=BLOCKS,
        reps=REPS,
        query_start=now(),
        code={x: sha(Path("lab") / x) for x in ("arrival.py", "disorder.py")},
    )
    with (
        (out / "samples.csv").open("w", newline="", encoding="utf8") as f,
        (out / "profiles.csv").open("w", newline="", encoding="utf8") as g,
    ):
        trials = csv.writer(f, lineterminator="\n")
        diag = csv.writer(g, lineterminator="\n")
        head = ["block", "file", "mode", "query"]
        trials.writerow(head + ["rep", "ms", "process_read_bytes", "result_sha256"])
        diag.writerow(head + ["engine_bytes", "pages_evaluated", "pages_pruned"])
        for block in range(BLOCKS):
            names = list(meta["files"])
            rng.shuffle(names)
            for name in names:
                keys = workloads(name)
                path = folder / (name + ".parquet")
                clients = {m: Client(path, m) for m in MODES}
                order = [(m, k) for m in MODES for k in keys]
                for rep in range(REPS + 1):
                    rng.shuffle(order)
                    for mode, k in order:
                        client = clients[mode]
                        before = proc.io_counters().read_bytes
                        start = time.perf_counter_ns()
                        result = client.run(SQL[k])
                        ms = (time.perf_counter_ns() - start) / 1e6
                        read = proc.io_counters().read_bytes - before
                        h = check(result, expected[k])
                        trials.writerow([block, name, mode, k, rep, ms, read, h])
                for mode, k in order:
                    diag.writerow(
                        [block, name, mode, k, *clients[mode].profile(SQL[k], expected[k])]
                    )
                clients["duckdb"].c.close()
                del clients, client
                f.flush()
                g.flush()
            print("Block", block, "complete", flush=True)
    meta["query_end"] = now()
    (out / "manifest.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--folder", type=Path, default=Path("runs/arrival"))
    p.add_argument("--out", type=Path, default=Path("runs/v2"))
    a = p.parse_args()
    run(a.folder, a.out)
