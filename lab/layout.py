"""Paired follow-up on physical layout. Run after lab.run with 10M sales."""

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from importlib.metadata import version
from pathlib import Path

import numpy as np
import psutil
import pyarrow as pa
import pyarrow.parquet as pq

from .dataset import NAMES, digest, sha
from .engines import ENGINES, QUERIES
from .run import ROOT, dump, fingerprint, now

N = 10_000_000
KEYS = ("01_scan", "02_recent")
LAYOUTS = ("ordered", "striped")
THREADS = 4
REPEATS = 5
# Four treatments. Each gets each position once and each ordered adjacency once.
ORDER = ((0, 1, 3, 2), (1, 2, 0, 3), (2, 3, 1, 0), (3, 0, 2, 1))
TREATMENTS = [(e, name) for e in ENGINES for name in LAYOUTS]


def permutation(n, offset, size, stripes=100):
    """In each group take an equal slice of every stripe, preserving short runs."""
    if any(k % stripes for k in (n, offset, size)) or offset + size > n:
        raise ValueError("group boundaries must align with stripe count")
    starts = np.arange(stripes, dtype=np.int64)[:, None] * (n // stripes)
    return (starts + np.arange(offset // stripes, (offset + size) // stripes)).ravel()


def describe(path):
    parquet = pq.ParquetFile(path)
    m = parquet.metadata
    day = parquet.schema_arrow.get_field_index("day_id")
    groups = []
    for j in range(m.num_row_groups):
        rg = m.row_group(j)
        stats = rg.column(day).statistics
        groups.append([rg.num_rows, stats.min, stats.max])
    return {
        "groups": groups,
        "day_candidates": sum(hi >= 358 for _, _, hi in groups),
        "bytes": path.stat().st_size,
        "sha256": sha(path),
    }


def prepare(base, reference, scratch):
    manifest = json.loads((base / "manifest.json").read_text())
    if manifest != reference["datasets"][str(N)]:
        raise ValueError("Use the same 10M inputs as the supplied main run")
    for key in NAMES:
        if sha(base / f"{key}.parquet") != manifest["files"][key]["sha256"]:
            raise ValueError("Source data changed")
    for key in ("customers", "products"):
        shutil.copyfile(base / f"{key}.parquet", scratch / f"{key}.parquet")
    src = base / "sales.parquet"
    dst = scratch / "sales.parquet"
    before = describe(src)
    data = pq.ParquetFile(src).read(use_threads=False).combine_chunks()
    offset = 0
    with pq.ParquetWriter(
        dst, data.schema, compression="zstd", compression_level=3, write_statistics=True
    ) as writer:
        for size, _, _ in before["groups"]:
            indexes = permutation(N, offset, size)
            writer.write_table(data.take(pa.array(indexes)), row_group_size=size)
            offset += size
    other = pq.ParquetFile(dst)
    offset = 0
    for j, (size, _, _) in enumerate(before["groups"]):
        actual = other.read_row_group(j, use_threads=False)
        if not data.take(pa.array(permutation(N, offset, size))).equals(actual):
            raise ValueError("Changed data during rewrite")
        offset += size
    if offset != N:
        raise ValueError("Missing rows")
    after = describe(dst)
    return {"ordered": before, "striped": after}


def worker(engine, folder, cpus, block):
    psutil.Process().cpu_affinity(cpus)
    client = ENGINES[engine](THREADS, folder).client()
    samples = []
    for turn in range(REPEATS + 1):
        for key in KEYS if (block + turn) % 2 == 0 else KEYS[::-1]:
            t = time.perf_counter_ns()
            table = client(QUERIES[key])
            elapsed = (time.perf_counter_ns() - t) / 1e6
            h = digest(zip(*(col.to_pylist() for col in table.columns)))
            samples.append(
                {
                    "query": key,
                    "iteration": turn,
                    "ms": elapsed,
                    "sha256": h,
                    "rows": table.num_rows,
                }
            )
    print(json.dumps(samples))


def run(args):
    ref = json.loads((args.reference / "manifest.json").read_text())
    if ref["source"] != fingerprint() or ref["threads"] != THREADS or not ref.get("end"):
        raise ValueError("A complete matching four-CPU run is required")
    if any(version(pkg) != v for pkg, v in ref["versions"].items()):
        raise ValueError("Use the same library versions as the main run")
    cpus = ref["affinity"]
    if len(cpus) != THREADS or not set(cpus).issubset(psutil.Process().cpu_affinity()):
        raise ValueError("CPU affinity differs from the paired run")
    start = now()
    base = (args.data / str(N)).resolve()
    if psutil.virtual_memory().available < 3 * 2**30:
        raise RuntimeError("Wait for at least 3 GiB of free memory")

    if args.out.exists():
        raise FileExistsError(args.out)
    scratch = Path(tempfile.mkdtemp(prefix="striped-", dir=args.data)).resolve()
    files = prepare(base, ref, scratch)
    print({k: v["day_candidates"] for k, v in files.items()}, flush=True)
    env = dict(
        os.environ,
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
        TOKIO_WORKER_THREADS="4",
        RAYON_NUM_THREADS="4",
        PYTHONUTF8="1",
        PYTHONHASHSEED="0",
    )
    trials = []
    expected = ref["datasets"][str(N)]["expected"]
    folders = {"ordered": base, "striped": scratch}
    for block, order in enumerate(ORDER):
        for position, index in enumerate(order):
            engine, layout = TREATMENTS[index]
            cmd = [
                sys.executable,
                "-m",
                "lab.layout",
                "--worker",
                engine,
                "--folder",
                str(folders[layout]),
                "--cpus",
                *map(str, cpus),
                "--block",
                str(block),
            ]
            samples = json.loads(subprocess.check_output(cmd, cwd=ROOT, env=env, timeout=120))
            for sample in samples:
                if any(sample[k] != v for k, v in expected[sample["query"][:2]].items()):
                    raise ValueError("Wrong query output")
            trials.append(
                {
                    "block": block,
                    "position": position,
                    "engine": engine,
                    "layout": layout,
                    "samples": samples,
                }
            )
            print(block, position, engine, layout, "OK", flush=True)
    for key, folder in folders.items():
        if sha(folder / "sales.parquet") != files[key]["sha256"]:
            raise ValueError("Layout changed")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    dump(
        args.out,
        {
            "start": start,
            "end": now(),
            "affinity": cpus,
            "version": ref["versions"],
            "python": platform.python_version(),
            "source": sha(Path(__file__)),
            "files": files,
            "trials": trials,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reference", type=Path, default=Path("results/reference"))
    p.add_argument("--data", type=Path, default=Path("data"))
    p.add_argument("--out", type=Path, default=Path("runs/layout.json"))
    p.add_argument("--worker", choices=ENGINES, help=argparse.SUPPRESS)
    p.add_argument("--folder", type=Path, help=argparse.SUPPRESS)
    p.add_argument("--cpus", type=int, nargs=4, help=argparse.SUPPRESS)
    p.add_argument("--block", type=int, help=argparse.SUPPRESS)
    a = p.parse_args()
    if a.worker:
        worker(a.worker, a.folder, a.cpus, a.block)
    else:
        run(a)
