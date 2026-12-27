"""One engine per subprocess. Keep Python conversion & validation off the clock."""

import argparse
import json
import os
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psutil


def ms(start):
    return (time.perf_counter_ns() - start) / 1e6


def peak_mib():
    import sys

    if sys.platform == "win32":
        return psutil.Process().memory_info().peak_wset / 2**20
    import resource

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (
        2**20 if sys.platform == "darwin" else 1024
    )


def probes(client, path):
    records = []
    for case in json.loads(path.read_text()):
        row = dict(case, status="rejected", actual=None, error=None, dtype=None)
        try:
            table = client(case["sql"])
        except Exception as exc:  # noqa: BLE001 - both bindings can raise generic query errors
            row["error"] = " ".join(str(exc).split())[:320]
        else:
            if table.num_columns != 1:
                raise ValueError("contract requires one column")
            actual = [None if x is None else str(x) for x in table.column(0).to_pylist()]
            row.update(
                actual=actual,
                dtype=str(table.column(0).type),
                status="match" if actual == case["expected"] else "differs",
            )
        records.append(row)
    return records


def run(args):
    if args.cpus:
        psutil.Process().cpu_affinity([int(k) for k in args.cpus.split(",")])
    from .dataset import digest
    from .engines import ENGINES, QUERIES, SQL_DIR

    folder = args.folder
    if args.mode == "contracts":
        return probes(ENGINES[args.engine](args.threads).client(), SQL_DIR / "contracts.json")
    expected = json.loads((folder / "manifest.json").read_text())["expected"]
    start = time.perf_counter_ns()
    engine = ENGINES[args.engine](args.threads, folder)
    clients = [engine.client() for _ in range(args.clients)]
    setup = ms(start)
    records = []

    def execute(client, key):
        t = time.perf_counter_ns()
        table = client(QUERIES[key])
        return key, ms(t), table

    def check(result, phase, turn, **extras):
        key, latency, table = result
        rows = zip(*(c.to_pylist() for c in table.columns))
        h = digest(rows)
        target = expected[key[:2]]
        records.append(
            dict(
                phase=phase,
                query=key,
                iteration=turn,
                ms=latency,
                rows=table.num_rows,
                sha256=h,
                schema=[str(c.type) for c in table.columns],
                correct=h == target["sha256"] and table.num_rows == target["rows"],
                **extras,
            )
        )

    rng = random.Random(771 + args.block)
    if args.mode == "fresh":
        check(execute(clients[0], "02_recent"), "fresh", 0)
    elif args.mode == "serial":
        keys = list(QUERIES)
        for turn in range(args.repeats + 1):
            rng.shuffle(keys)
            for position, key in enumerate(keys):
                check(
                    execute(clients[0], key), "warm" if turn else "primer", turn, position=position
                )
    elif args.mode == "burst":
        # Same fixed mix, four requests per batch in both concurrency settings.
        mix = ["02_recent", "03_group", "05_star", "07_distinct"]
        for key in mix:
            check(execute(clients[0], key), "primer", 0)
        with ThreadPoolExecutor(max_workers=args.clients) as pool:
            for turn in range(1, args.repeats + 1):
                rng.shuffle(mix)
                barrier = threading.Barrier(args.clients + 1, timeout=60)

                def lane(i, barrier=barrier):
                    barrier.wait()
                    return [execute(clients[i], key) for key in mix[i :: args.clients]]

                futures = [pool.submit(lane, k) for k in range(args.clients)]
                t = time.perf_counter_ns()
                barrier.wait()
                results = [result for f in futures for result in f.result()]
                batch_ms = ms(t)
                for result in results:
                    check(result, "burst", turn, batch_ms=batch_ms)
    else:
        raise ValueError(args.mode)
    return {
        "samples": records,
        "setup_ms": setup,
        "peak_mib": peak_mib(),
        "process_threads": psutil.Process().num_threads(),
        "pid": os.getpid(),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("engine", choices=["duckdb", "datafusion"])
    p.add_argument("mode", choices=["serial", "contracts", "fresh", "burst"])
    p.add_argument("--folder", type=Path)
    p.add_argument("--cpus", default="")
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--clients", type=int, default=1)
    p.add_argument("--repeats", type=int, default=5)
    p.add_argument("--block", type=int, default=0)
    print(json.dumps(run(p.parse_args())))
