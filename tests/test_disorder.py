import json
import shutil
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import pytest

from lab.arrival import DELAYS, RATES, arrival_order, compact, grid, inspect_file, write
from lab.dataset import generate, sha
from lab.disorder import MODES, SQL, Client, candidates, check, oracle
from lab.v2_report import build, load, summarize

ROOT = Path("results/v2")


def test_arrivals():
    n = 730
    ranks = np.arange(n)
    assert np.array_equal(arrival_order(n, ranks, 0, 30), ranks)
    order = arrival_order(n, ranks, 10, 1)
    assert order.tolist() == sorted(range(n), key=lambda i: i + 2 * (i < 73))
    assert order[71:75].tolist() == [71, 73, 72, 74]


def test_curves():
    assert grid("morton", 1).tolist() == [[0, 1], [2, 3]]
    assert grid("hilbert", 1).tolist() == [[0, 1], [3, 2]]
    for kind in ("morton", "hilbert"):
        g = grid(kind)
        assert np.array_equal(np.sort(g.ravel()), np.arange(g.size))
    xy = np.array(np.unravel_index(np.argsort(g.ravel()), g.shape))
    assert np.all(np.abs(np.diff(xy)).sum(axis=0) == 1)


def test_boundary_overlap():
    groups = [
        [0, 178, 0, 4095],
        [179, 179, 1920, 1920],
        [185, 191, 2175, 2175],
        [192, 364, 2176, 4095],
    ]
    assert [candidates(groups, k) for k in ("scan", "recent", "middle", "joint", "product")] == [
        4,
        1,
        2,
        3,
        3,
    ]


def test_small_roundtrip_and_all_queries(tmp_path):
    n = 25000
    generate(tmp_path, n)
    t = pq.read_table(tmp_path / "sales.parquet").combine_chunks()
    idx = arrival_order(n, np.random.default_rng(1).permutation(n), 25, 30)
    late, ordered, dest = [tmp_path / (k + ".parquet") for k in ("late", "ordered", "dest")]
    write(late, t, idx)
    inspect_file(late, t, idx)
    write(ordered, t, np.arange(n))
    compact(late, dest)
    assert sha(ordered) == sha(dest)
    answers = oracle(t)
    for mode in MODES:
        client = Client(late, mode)
        for k, q in SQL.items():
            check(client.run(q), answers[k])
            size, total, skip = client.profile(q, answers[k])
            assert size >= 0
            if mode != "duckdb":
                assert 0 <= skip <= total
        if mode == "duckdb":
            client.c.close()


def test_public_matrix():
    m, raw, profiles = load(ROOT)
    assert set(m["files"]) == {"ordered", "morton", "hilbert", "product", "roundrobin"} | {
        f"d{d:02}_r{r:02}" for r in RATES for d in DELAYS
    }
    assert m["sql"] == SQL
    for path, h in m["code"].items():
        assert sha(Path("lab") / path) == h
    assert len(raw) == 186
    assert sum(map(len, raw.values())) == 4650
    assert sum(map(len, profiles.values())) == 930
    assert all(len(f["groups"]) == 100 for f in m["files"].values())
    v1 = json.loads(Path("results/reference/manifest.json").read_text())["datasets"]["10000000"]
    assert m["source"] == v1["files"]["sales"]["sha256"]
    for k, q in [("recent", "02"), ("scan", "01")]:
        assert m["expected"][k] == v1["expected"][q]["sha256"]
    assert len(m["rewrite"]) == 3 and all(len(v) == 3 for v in m["rewrite"].values())


def test_public_counters():
    for r in summarize(ROOT):
        assert r["n"] == 20
        assert r["median_ms"] <= r["p95_ms"]
        if r["mode"] == "df_off":
            assert r["pruned"] == r["pages"] == 0
        if r["mode"] == "df_on" and r["file"] == "roundrobin":
            assert (r["groups"], r["pages"], r["pruned"]) == (100, 2500, 2300)
        if "rewrite_ms" in r:
            if r["delta_ms"] <= 0:
                assert r["break_even"] is None
            else:
                q = r["break_even"]
                assert (q - 1) * r["delta_ms"] < r["rewrite_ms"] <= q * r["delta_ms"]


def test_rebuild_and_reject_corruption(tmp_path):
    for name in ("manifest.json", "samples.csv", "profiles.csv"):
        shutil.copyfile(ROOT / name, tmp_path / name)
    html = tmp_path / "v2.html"
    build(tmp_path, html)
    assert html.read_bytes() == Path("docs/v2.html").read_bytes()
    p = tmp_path / "summary.csv"
    assert p.read_bytes() == (ROOT / p.name).read_bytes()
    f = tmp_path / "samples.csv"
    text = f.read_text()
    f.write_text(text.rsplit(",", 1)[0] + ",bad\n")
    with pytest.raises(ValueError, match="Invalid"):
        load(tmp_path)
    f.write_text(text.rsplit("\n", 2)[0] + "\n")
    with pytest.raises(ValueError, match="Missing"):
        load(tmp_path)
