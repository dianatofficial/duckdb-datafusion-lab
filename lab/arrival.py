"""Generate indexed files and time full-file compaction after all records arrive."""

import argparse
import json
import platform
import time
from importlib.metadata import version
from pathlib import Path

import numpy as np
import psutil
import pyarrow as pa
import pyarrow.parquet as pq

from .dataset import sha
from .run import now

N = 10_000_000
CPUS = [0, 2, 4, 6]
SEED = 48153
GROUP = 100_000
PAGE = 4096
RATES = (1, 5, 10, 25, 50)
DELAYS = (1, 2, 7, 30)
WRITER = {
    "compression": "zstd",
    "compression_level": 3,
    "write_statistics": True,
    "write_page_index": True,
    "max_rows_per_page": PAGE,
    "write_batch_size": 1024,
}


def arrival_order(n, ranks, rate, delay):
    # Uniform time within each day, exact delays in days, tie by sale_id.
    ticks = np.arange(n, dtype=np.int64) * 365
    ticks[ranks < n * rate // 100] += delay * n
    return np.argsort(ticks, kind="stable")


def space_keys(x, y, bits=9):
    """Hilbert distances on a square grid, vectorized over cells."""
    x, y = np.asarray(x, dtype=np.int64).copy(), np.asarray(y, dtype=np.int64).copy()
    h = np.zeros_like(x)
    for b in reversed(range(bits)):
        s = 1 << b

        rx, ry = (x & s) != 0, (y & s) != 0
        h += s * s * ((3 * rx) ^ ry)
        flip = rx & ~ry
        x[flip] = s - 1 - x[flip]
        y[flip] = s - 1 - y[flip]
        x, y = np.where(ry, x, y), np.where(ry, y, x)
    return h


def grid(kind, bits=9):
    x, y = np.indices((1 << bits, 1 << bits))
    if kind == "hilbert":
        return space_keys(x, y, bits)
    if kind != "morton":
        raise ValueError(kind)
    z = np.zeros_like(x)
    for b in range(bits):
        z |= ((x >> b) & 1) << (2 * b + 1) | ((y >> b) & 1) << (2 * b)
    return z


def write(path, data, idx):
    with pq.ParquetWriter(path, data.schema, **WRITER) as writer:
        for i in range(0, len(idx), GROUP):
            writer.write_table(data.take(idx[i : i + GROUP]), row_group_size=GROUP)


def inspect_file(path, source, idx):
    f = pq.ParquetFile(path)
    groups = []
    offset = 0
    for j in range(f.num_row_groups):
        g = f.metadata.row_group(j)
        cols = [g.column(source.schema.get_field_index(k)) for k in ("day_id", "product_id")]
        if not all(c.has_column_index and c.has_offset_index for c in cols):
            raise ValueError("Missing page indexes")
        stop = offset + g.num_rows
        if not f.read_row_group(j, use_threads=False).equals(source.take(idx[offset:stop])):
            raise ValueError("Round trip failed")
        groups.append([v for c in cols for v in (c.statistics.min, c.statistics.max)])
        offset = stop
    if offset != len(source) or not np.array_equal(np.sort(idx), np.arange(offset)):
        raise ValueError("Row conservation failed")
    return {"bytes": path.stat().st_size, "sha256": sha(path), "groups": groups}


def compact(path, dest):
    start = time.perf_counter_ns()
    t = pq.ParquetFile(path).read(use_threads=False).combine_chunks()
    read = time.perf_counter_ns()
    # Dense identifiers are chronological in this fixture. Use an ordinary sort.
    idx = np.argsort(t["sale_id"].to_numpy(), kind="stable")
    sort = time.perf_counter_ns()
    write(dest, t, idx)
    end = time.perf_counter_ns()
    return {
        "read_ms": (read - start) / 1e6,
        "sort_ms": (sort - read) / 1e6,
        "write_ms": (end - sort) / 1e6,
        "total_ms": (end - start) / 1e6,
    }


def prepare(out):
    psutil.Process().cpu_affinity(CPUS)
    pa.set_cpu_count(4)
    out.mkdir(parents=True, exist_ok=False)
    src = Path("data/10000000/sales.parquet")
    ref = json.loads(Path("results/reference/manifest.json").read_text())
    source_hash = sha(src)
    if source_hash != ref["datasets"][str(N)]["files"]["sales"]["sha256"]:
        raise ValueError("Input differs from v1")
    meta = {
        "start": now(),
        "source": source_hash,
        "rows": N,
        "cpus": CPUS,
        "seed": SEED,
        "group": GROUP,
        "page": PAGE,
        "writer": WRITER,
        "system": platform.system(),
        "release": platform.release(),
        "python": platform.python_version(),
        "cpu": platform.processor(),
        "ram_gib": round(psutil.virtual_memory().total / 2**30, 1),
        "versions": {k: version(k) for k in ("numpy", "pyarrow", "datafusion", "duckdb", "psutil")},
        "files": {},
    }
    data = pq.ParquetFile(src).read(use_threads=False).combine_chunks()
    ranks = np.random.default_rng(SEED).permutation(N)

    def save(name, idx, **extra):
        path = out / (name + ".parquet")
        write(path, data, idx)
        meta["files"][name] = {**inspect_file(path, data, idx), **extra}
        print(name, path.stat().st_size, flush=True)

    save("ordered", np.arange(N), rate=0, delay=0)
    for d in DELAYS:
        for r in RATES:
            save(f"d{d:02}_r{r:02}", arrival_order(N, ranks, r, d), rate=r, delay=d)
    day = data["day_id"].to_numpy()
    product = data["product_id"].to_numpy()
    for kind in ("morton", "hilbert"):
        keys = grid(kind)[day * 512 // 365, product // 8]
        save(kind, np.argsort(keys, kind="stable"))
    save("product", np.argsort(product, kind="stable"))
    del ranks, keys, day, product
    data = None
    meta["rewrite"] = {}
    dest = out / "compacted.parquet"
    for name in ("d02_r05", "d07_r10", "d30_r25"):
        runs = []
        for _ in range(3):
            runs.append(compact(out / (name + ".parquet"), dest))
            if sha(dest) != meta["files"]["ordered"]["sha256"]:
                raise ValueError("Compaction did not reproduce baseline")
        meta["rewrite"][name] = runs
        print(name, runs, flush=True)
    meta["end"] = now()
    (out / "files.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("runs/arrival"))
    prepare(parser.parse_args().out)
