"""Rebuild every published chart and table and check experiment boundaries."""

import json
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from lab.metrics import read
from lab.report import build

BASE = Path("results")


@pytest.mark.parametrize("name", ["reference", "one-cpu"])
def test_export_rebuild(tmp_path, name):
    folder = BASE / name
    for source in ["manifest.json", "trials.jsonl", "contracts.json"]:
        shutil.copyfile(folder / source, tmp_path / source)
    build(tmp_path)
    for filename in [
        "report.html",
        "latency.svg",
        "summary.csv",
        "startup.csv",
        "memory.csv",
        "batches.csv",
    ]:
        assert (tmp_path / filename).read_text(encoding="utf8") == (folder / filename).read_text(
            encoding="utf8"
        )
    ET.parse(tmp_path / "latency.svg")


def test_same_dataset_and_typed_probes():
    first, trials, contracts = read(BASE / "reference")
    second, extra, probes = read(BASE / "one-cpu")
    assert first["datasets"]["10000000"] == second["datasets"]["10000000"]
    assert first["versions"] == second["versions"]
    assert contracts == probes
    assert len(trials) == 56 and len(extra) == 16
    assert sum(len(t["samples"]) for t in trials + extra) == 2964
    assert all(
        r["status"] == "match"
        for items in contracts.values()
        for r in items
        if not r["id"].endswith("_mixed")
    )


def test_alternating_orders_and_query_pairing():
    for name in ("reference", "one-cpu"):
        trials = [
            json.loads(line) for line in (BASE / name / "trials.jsonl").read_text().splitlines()
        ]
        for i in range(0, len(trials), 2):
            a, b = trials[i : i + 2]
            assert {a["engine"], b["engine"]} == {"duckdb", "datafusion"}
            assert (a["position"], b["position"]) == (0, 1)
            for k in ("mode", "block", "size", "clients"):
                assert a[k] == b[k]
            if a["mode"] == "serial":
                assert [r["query"] for r in a["samples"]] == [r["query"] for r in b["samples"]]
                if a["block"] % 2:
                    assert a["engine"] != trials[i - 2]["engine"]
