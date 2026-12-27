"""Capture fresh EXPLAIN plans for selected questions after the timed run."""

import argparse
import json
import re
from pathlib import Path

from .dataset import sha
from .engines import ENGINES, NAMES, QUERIES


def capture(run, data):
    manifest = json.loads((run / "manifest.json").read_text())
    output = run / "plans"
    output.mkdir(exist_ok=True)
    for n in manifest["sizes"]:
        folder = (data / str(n)).resolve()
        for name in NAMES:
            if (
                sha(folder / f"{name}.parquet")
                != manifest["datasets"][str(n)]["files"][name]["sha256"]
            ):
                raise ValueError(f"Regenerate matching data at {folder}")
        for engine, build in ENGINES.items():
            client = build(manifest["threads"], folder).client()
            for key in ("02_recent", "05_star", "10_topk"):
                result = client("EXPLAIN " + QUERIES[key]).to_pylist()
                plan = "\n".join(
                    list(row.values())[1]
                    for row in result
                    if next(iter(row.values())) == "physical_plan"
                )
                for prefix in [folder.as_uri(), str(folder), folder.as_posix()]:
                    plan = plan.replace(prefix, "<data>")
                if not plan or re.search(r"(?i)([a-z]:[/\\]|/users/|/home/|/mnt/|/tmp/)", plan):
                    raise ValueError("Empty plan or unsanitized path")
                (output / f"{n}_{key}_{engine}.txt").write_text(
                    plan.strip() + "\n", encoding="utf8"
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    parser.add_argument("--data", type=Path, default=Path("data"))
    args = parser.parse_args()
    capture(args.run, args.data)
