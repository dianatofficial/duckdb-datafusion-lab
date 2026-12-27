import json
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from lab.dataset import canonical, digest, generate
from lab.engines import ENGINES, QUERIES, SQL_DIR
from lab.metrics import export, percentile, verify
from lab.worker import probes


def test_integer_canonicalization():
    assert digest([(Decimal(3), 4)]) == digest([(3, 4)])
    assert digest([(1,), (2,)]) != digest([(2,), (1,)])
    for v in (True, 1.0, Decimal("3.5"), "1"):
        with pytest.raises(ValueError):
            canonical([(v,)])


def test_repeatable_generation(tmp_path):
    assert generate(tmp_path / "a", 5127) == generate(tmp_path / "b", 5127)


def test_invalid_size(tmp_path):
    with pytest.raises(ValueError):
        generate(tmp_path, 999)


def test_nearest_rank():
    assert percentile(list(range(1, 21)), 0.95) == 19


@pytest.mark.parametrize("engine", ENGINES)
def test_parquet_answers(engine, tmp_path):
    manifest = generate(tmp_path, 250023)
    client = ENGINES[engine](2, tmp_path).client()
    assert len(QUERIES) == len(manifest["expected"]) == 11
    for key, sql in QUERIES.items():
        result = client(sql)
        assert (
            digest(zip(*(c.to_pylist() for c in result.columns)))
            == manifest["expected"][key[:2]]["sha256"]
        ), key


@pytest.mark.parametrize("engine", ENGINES)
def test_explicit_contracts(engine):
    records = probes(ENGINES[engine](2).client(), SQL_DIR / "contracts.json")
    assert len({r["id"] for r in records}) == len(records) == 15
    for r in records:
        if not r["id"].endswith("_mixed"):
            assert r["status"] == "match", r


def test_end_to_end_and_corruption(tmp_path):
    out = tmp_path / "results"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "lab.run",
            "--out",
            str(out),
            "--data",
            str(tmp_path / "test data"),
            "--blocks",
            "2",
            "--threads",
            "1",
            "--repeats",
            "1",
            "--sizes",
            "10000",
        ],
        check=True,
    )
    info, trials, contracts, (rows, batches, startup, memory) = export(out)
    assert len(rows) == 11 and len(batches) == 4 and len(startup) == len(memory) == 2
    assert rows[0]["duckdb_n"] == 2
    with pytest.raises(ValueError, match="Missing workers"):
        verify(info, trials[:-1], contracts)
    with pytest.raises(ValueError, match="Duplicate"):
        verify(info, trials + trials[:1], contracts)
    trials[0]["samples"][0]["sha256"] = "tampered"
    with pytest.raises(ValueError, match="Incorrect result"):
        verify(info, trials, contracts)


def test_reference_if_available():
    path = Path("results/reference")
    if not path.exists():
        pytest.skip("no published reference")
    from lab.metrics import read

    info, trials, _ = read(path)
    assert json.loads((path / "manifest.json").read_text()) == info
    assert all(r["correct"] for t in trials for r in t["samples"])
