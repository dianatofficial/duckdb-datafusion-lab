"""Seeded star schema plus independent integer answers, computed while generating."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

SEED = 20261207
CHUNK = 250_000
BUYERS, PRODUCTS, DAYS, CHANNELS, MERCHANTS = 200_000, 4096, 365, 4, 8192
REGIONS, CATEGORIES = 12, 24
NAMES = ("sales", "customers", "products")


def sha(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def canonical(rows):
    # Performance queries return only exact integral fields. Accept scale-zero
    # Decimal sums but never truncate fractions or coerce textual identifiers.
    def integer(v):
        if isinstance(v, (bool, float)) or int(v) != v:
            raise ValueError("expected integral value")
        return int(v)

    return [[integer(x) for x in row] for row in rows]


def digest(rows):
    return hashlib.sha256(json.dumps(canonical(rows), separators=(",", ":")).encode()).hexdigest()


def generate(folder: Path, n: int):
    if not 1000 <= n <= 100_000_000:
        raise ValueError("row count must be between 1,000 and 100,000,000")
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED)
    region = rng.integers(REGIONS, size=BUYERS, dtype=np.int32)
    category = rng.integers(CATEGORIES, size=PRODUCTS, dtype=np.int32)
    options = {"compression": "zstd", "compression_level": 3, "write_statistics": True}
    for name, data in [
        ("customers", {"customer_id": np.arange(BUYERS, dtype=np.int32), "region": region}),
        ("products", {"product_id": np.arange(PRODUCTS, dtype=np.int32), "category": category}),
    ]:
        pq.write_table(pa.table(data), folder / f"{name}.parquet", **options)

    # All accumulators use integer arithmetic, independent of both query engines.
    def bins(size):
        return np.zeros(size, dtype=np.int64)

    daily = bins(DAYS * CHANNELS)
    count = bins(DAYS * CHANNELS)
    recent_n, recent_sum, known, net = [bins(CHANNELS) for _ in range(4)]
    regional, star = bins(REGIONS), bins(REGIONS * CATEGORIES)
    seen = np.zeros((CHANNELS, BUYERS), dtype=bool)
    frequency, revenue = bins(MERCHANTS), bins(MERCHANTS)
    spend = bins(BUYERS)
    top = []
    writer = None
    try:
        for start in range(0, n, CHUNK):
            size = min(CHUNK, n - start)

            def draw(high, size=size):
                return rng.integers(high, size=size, dtype=np.int32)

            sid = np.arange(start, start + size, dtype=np.int64)
            day = (sid * DAYS // n).astype(np.int32)
            ch, buyer, product = draw(CHANNELS), draw(BUYERS), draw(PRODUCTS)
            vendor = np.where(draw(10) < 4, 0, 1 + draw(MERCHANTS - 1))
            cents = draw(10000) + 100
            missing = draw(5) == 0
            discount = draw(101)
            data = pa.table(
                {
                    "sale_id": sid,
                    "day_id": day,
                    "channel": ch,
                    "customer_id": buyer,
                    "product_id": product,
                    "merchant": vendor,
                    "cents": cents,
                    "discount": pa.array(discount, mask=missing),
                }
            )
            if writer is None:
                writer = pq.ParquetWriter(folder / "sales.parquet", data.schema, **options)
            writer.write_table(data, row_group_size=100_000)
            code = day * CHANNELS + ch
            np.add.at(daily, code, cents)
            np.add.at(count, code, 1)
            mask = (day >= 358) & (cents >= 5000)
            np.add.at(recent_n, ch[mask], 1)
            np.add.at(recent_sum, ch[mask], cents[mask])
            np.add.at(regional, region[buyer], cents)
            mask = day >= 180
            pair = region[buyer] * CATEGORIES + category[product]
            np.add.at(star, pair[mask], cents[mask])
            seen[ch, buyer] = True
            np.add.at(frequency, vendor, 1)
            np.add.at(revenue, vendor, cents)
            np.add.at(known, ch, (~missing).astype(int))
            np.add.at(net, ch, cents - np.where(missing, 0, discount))
            np.add.at(spend, buyer, cents)
            # Keep ties at the cutoff, then break by sale ID.
            cutoff = np.partition(cents, -min(size, 100))[-min(size, 100)]
            top.extend((int(sid[i]), int(cents[i])) for i in np.flatnonzero(cents >= cutoff))
            top = sorted(top, key=lambda x: (-x[1], x[0]))[:100]
    finally:
        if writer is not None:
            writer.close()

    present = np.flatnonzero(count)
    rolling = bins(len(daily))
    for channel in range(CHANNELS):
        keys = [k for k in present if k % CHANNELS == channel]
        for i, k in enumerate(keys):
            rolling[k] = sum(daily[j] for j in keys[max(i - 6, 0) : i + 1])

    ranking = np.argsort(-frequency, kind="stable")
    answers = {
        "01": [(n, daily.sum())],
        "02": [(i, recent_n[i], recent_sum[i]) for i in np.flatnonzero(recent_n)],
        "03": [(*divmod(k, CHANNELS), daily[k]) for k in present],
        "04": [(k, regional[k]) for k in np.flatnonzero(regional)],
        "05": [(*divmod(k, CATEGORIES), star[k]) for k in np.flatnonzero(star)],
        "06": [(*divmod(k, CHANNELS), rolling[k]) for k in present],
        "07": list(enumerate(seen.sum(axis=1))),
        "08": [(k, frequency[k], revenue[k]) for k in ranking[frequency[ranking] > 0][:20]],
        "09": [(i, known[i], net[i]) for i in range(CHANNELS)],
        "10": top,
        "11": [(k, spend[k]) for k in np.argsort(-spend, kind="stable")[:50]],
    }
    manifest = {"rows": n, "seed": SEED, "files": {}, "expected": {}}
    for name in NAMES:
        path = folder / f"{name}.parquet"
        manifest["files"][name] = {
            "bytes": path.stat().st_size,
            "sha256": sha(path),
            "row_groups": pq.ParquetFile(path).num_row_groups,
        }
    for key, rows in answers.items():
        manifest["expected"][key] = {"rows": len(rows), "sha256": digest(rows)}
    return manifest
