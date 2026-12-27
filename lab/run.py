"""Drive paired, non-overlapping engine trials from the project root."""

import argparse
import importlib.metadata
import json
import os
import platform
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import psutil

from .dataset import generate, sha

ROOT = Path(__file__).resolve().parents[1]
ENGINES = ("duckdb", "datafusion")


def dump(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf8")


def now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def fingerprint():
    files = [
        *ROOT.glob("sql/*.*"),
        *(ROOT / "lab" / f"{x}.py" for x in ["dataset", "engines", "run", "worker"]),
    ]
    return {p.relative_to(ROOT).as_posix(): sha(p) for p in sorted(files)}


def run(args):
    from .engines import QUERIES

    out = args.out.resolve()
    data = args.data.resolve()
    if out.exists() and any(out.iterdir()):
        raise ValueError("Choose an empty --out directory to preserve existing measurements")
    out.mkdir(exist_ok=True, parents=True)
    available = getattr(psutil.Process(), "cpu_affinity", list)()
    cpus = available[::2][: args.threads]
    if len(cpus) < args.threads:
        cpus = available[: args.threads]
    if available and len(cpus) != args.threads:
        raise ValueError("too few CPUs")
    packages = {
        x: importlib.metadata.version(x)
        for x in ["numpy", "pyarrow", "datafusion", "duckdb", "psutil", "cloudpickle"]
    }
    info = {
        "start": now(),
        "os": platform.system(),
        "release": platform.release(),
        "python": platform.python_version(),
        "versions": packages,
        "ram_gib": round(psutil.virtual_memory().total / 2**30, 2),
        "cpu": args.cpu,
        "logical": psutil.cpu_count(),
        "affinity": cpus,
        "threads": args.threads,
        "blocks": args.blocks,
        "repeats": args.repeats,
        "sizes": args.sizes,
        "queries": list(QUERIES),
        "source": fingerprint(),
        "datasets": {},
    }
    dump(out / "manifest.json", info)
    env = dict(
        os.environ,
        TOKIO_WORKER_THREADS=str(args.threads),
        RAYON_NUM_THREADS=str(args.threads),
        OMP_NUM_THREADS="1",
        OPENBLAS_NUM_THREADS="1",
        PYTHONHASHSEED="0",
        PYTHONUTF8="1",
    )

    def trial(engine, mode, block=0, size=0, clients=1, position=0):
        cmd = [
            sys.executable,
            "-m",
            "lab.worker",
            engine,
            mode,
            "--cpus",
            ",".join(map(str, cpus)),
            "--threads",
            str(args.threads),
            "--repeats",
            str(args.repeats),
            "--block",
            str(block),
            "--clients",
            str(clients),
        ]
        if size:
            cmd += ["--folder", str(data / str(size))]
        if psutil.virtual_memory().available < 2 * 2**30:
            raise RuntimeError(
                "Less than 2 GiB available, stopping before launching another worker"
            )
        stamp = now()
        t = time.perf_counter()
        proc = subprocess.run(cmd, cwd=ROOT, check=False, capture_output=True, env=env, timeout=600)
        elapsed = 1e3 * (time.perf_counter() - t)
        if proc.returncode:
            raise RuntimeError(
                f"{cmd}: {proc.returncode}\n" + proc.stderr.decode("utf8", "replace")[-2000:]
            )
        result = json.loads(proc.stdout)
        if mode == "contracts":
            return result
        result.pop("pid", None)
        result.update(
            engine=engine,
            mode=mode,
            size=size,
            clients=clients,
            block=block,
            position=position,
            started=stamp,
            process_ms=elapsed,
        )
        with (out / "trials.jsonl").open("a", encoding="utf8") as f:
            f.write(json.dumps(result, separators=(",", ":"), allow_nan=False) + "\n")
        bad = [s["query"] for s in result["samples"] if not s["correct"]]
        print(
            stamp, size, engine, mode, clients, block, f"{elapsed:.0f}ms", "bad:", bad, flush=True
        )
        if bad:
            raise ValueError("Performance answer mismatch. Raw evidence saved.")
        return result

    dump(out / "contracts.json", {e: trial(e, "contracts") for e in ENGINES})
    for i, size in enumerate(args.sizes):
        print("Preparing", size, flush=True)
        folder = data / str(size)
        manifest = generate(folder, size)
        info["datasets"][str(size)] = manifest
        dump(folder / "manifest.json", manifest)
        dump(out / "manifest.json", info)
        for block in range(args.blocks):
            order = ENGINES if (i + block) % 2 == 0 else ENGINES[::-1]
            for position, engine in enumerate(order):
                trial(engine, "serial", block, size, position=position)
        if size == max(args.sizes):
            for block in range(args.blocks):
                order = ENGINES if block % 2 == 0 else ENGINES[::-1]
                for mode, clients in [("fresh", 1), ("burst", 1), ("burst", 4)]:
                    for position, engine in enumerate(order):
                        trial(engine, mode, block, size, clients, position)
        for name, file in manifest["files"].items():
            if sha(folder / f"{name}.parquet") != file["sha256"]:
                raise RuntimeError("Parquet changed mid-run")
    if info["source"] != fingerprint():
        raise RuntimeError("Benchmark code changed mid-run")
    info["end"] = now()
    dump(out / "manifest.json", info)
    print("Complete", out, flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--data", type=Path, default=Path("data"))
    p.add_argument("--cpu", default="unspecified", help="public model label only")
    p.add_argument("--sizes", nargs="+", default=[100000, 1000000, 5000000, 10000000], type=int)
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--blocks", type=int, default=4)
    p.add_argument("--repeats", type=int, default=5)
    args = p.parse_args()
    if (
        min(args.threads, args.repeats, args.blocks) < 1
        or args.blocks % 2
        or len(set(args.sizes)) != len(args.sizes)
    ):
        p.error("use positive settings, distinct sizes and an even number of blocks")
    run(args)


if __name__ == "__main__":
    main()
