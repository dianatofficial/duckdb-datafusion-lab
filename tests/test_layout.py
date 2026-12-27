"""Evidence checks for the independent layout follow-up."""

import json
import shutil
from itertools import pairwise
from pathlib import Path

import numpy as np
import pytest

from lab.layout import ORDER, permutation
from lab.showcase import build, summarize

ROOT = Path("results/layout")
REF = Path("results/reference")


def test_balanced_crossover():
    assert all(set(row) == set(range(4)) for row in ORDER)
    assert all(set(col) == set(range(4)) for col in zip(*ORDER, strict=True))
    assert len({edge for row in ORDER for edge in pairwise(row)}) == 12


def test_order_is_a_permutation_even_at_short_boundaries():
    # The same row group lengths as the fact table, using a smaller fixture.
    n = 50000
    actual = []
    offset = 0
    for size in (10000, 10000, 5000) * 2:
        actual.extend(permutation(n, offset, size))
        offset += size
    assert np.array_equal(np.sort(actual), np.arange(n))
    assert actual != list(range(n))
    with pytest.raises(ValueError):
        permutation(n, 0, 567)


def test_layout_rebuild(tmp_path):
    shutil.copyfile(ROOT / "trials.json", tmp_path / "trials.json")
    build(REF, tmp_path)
    for f in ("demo.html", "summary.csv"):
        assert (tmp_path / f).read_text(encoding="utf8") == (ROOT / f).read_text(encoding="utf8")


def test_layout_guards():
    info = json.loads((REF / "manifest.json").read_text())
    data = json.loads((ROOT / "trials.json").read_text())
    assert [data["files"][k]["day_candidates"] for k in ("ordered", "striped")] == [3, 120]
    assert sum(r["n"] for r in summarize(data, info)) == 160
    t = data["trials"][0]
    t["samples"][1]["sha256"] = "invalid"
    with pytest.raises(ValueError, match="Wrong query output"):
        summarize(data, info)
