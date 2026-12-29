# Study 02 · When do late events change the cost of a scan?

[Interactive results](https://dianatofficial.github.io/duckdb-datafusion-lab/v2.html) · [Source post](https://www.linkedin.com/feed/update/urn:li:activity:7542989919011508226/) · [Summary CSV](results/v2/summary.csv)

**The query window mattered as much as the disorder model.** With 25% of events delayed by 30 days, the middle week retained 12 candidate groups, versus 3 for the last week. The same layout can therefore lead to different estimates of work even for equally long windows. This follow-up tests two suggestions from discussion of Study 01, late arrivals and the distinction between row-group and page pruning. It also compares clustering keys and measures the cost of restoring order.

![Measured latency by arrival pattern](docs/late-events.png)

## 1. Delayed arrivals

Median milliseconds from SQL to a fully materialized Arrow table for days 179–185, including the cents filter. Each cell uses 20 warm executions. Parentheses give the descriptive p95.

| Fraction delayed · lag | Candidate groups / 100 | DataFusion index on | DataFusion index off | DuckDB |
|---|---:|---:|---:|---:|
| Ordered | 2 | 4.03 (5.58) | 3.89 (5.80) | 7.77 (12.15) |
| 5% · 2 days | 3 | 4.26 (5.74) | 4.18 (5.10) | 7.84 (9.27) |
| 10% · 7 days | 5 | 5.20 (6.68) | 5.03 (6.95) | 7.96 (9.82) |
| 25% · 30 days | 12 | 7.56 (9.60) | 8.16 (9.80) | 11.29 (12.57) |

All 20 combinations are in the dashboard. Across these files, day bounds left 3–12 groups in the middle and 2–4 at the end. Late records can extend the upper arrival boundary of a completed midyear window. In the final week there are no subsequent event days in the dataset. The model flushes the late tail before querying.

For the 25% / 30-day case, midyear latency rose by 1.88× in DataFusion with indexing and 1.45× in DuckDB. Both changes had the same direction in all five blocks. In the last week DuckDB measured 8.50 vs 8.66 ms, with only two of five blocks slower. Small differences are noisy. A larger candidate count alone cannot predict latency. Neither the production penalty nor a universal disorder threshold can be inferred from this experiment.

## 2. Page indexes

The **positive control** distributes every hundredth chronological record to each group in turn, then stores each group in time order. All 100 groups span the year. This deliberately separates poor group bounds from informative page bounds. Study 01 used another interleaving pattern.

| Midyear week · DataFusion | Page index off | Page index on |
|---|---:|---:|
| Median latency | 19.52 ms | 8.95 ms |
| Median bytes_scanned | 22,531,737 | 4,065,120 |
| Pages pruned / evaluated | disabled | 2,300 / 2,500 |

The counter fell by 82.0% and latency by 54.2%. The indexed query was faster in five of five blocks here, but only 3 of the 20 late-arrival files showed that consistency for the midyear query. On the ordered file, indexing lowered bytes_scanned slightly while the median rose from 3.89 to 4.03 ms. Page evaluation has a cost. The experiment does not isolate that cost from timing variation.

## 3. Two-dimensional clustering

Median ms with the day and product predicates combined. Stable sort keys are chronological sale ID, product ID, Morton (Z-order) or Hilbert distance. The curves use a 512 × 512 grid with x = floor(day_id × 512 / 365), y = floor(product_id / 8). Ties retain source order.

| Layout | Candidate groups | DataFusion on | DataFusion off | DuckDB |
|---|---:|---:|---:|---:|
| Day | 10 | 9.471 | 9.799 | 11.636 |
| Product | 8 | 6.823 | 7.636 | 9.789 |
| Morton | 8 | 3.083 | 4.898 | 8.274 |
| Hilbert | 4 | 3.082 | 4.168 | 7.535 |

The two indexed curve medians are effectively tied. Conversely, on the midyear day-only filter, chronological order beat both curves in every block in both engines. The product filter with DuckDB took 9.23 ms in product order versus 40.16 ms in day order. The workload mix matters. No curve construction cost is included in these query timings.

## 4. Full-file compaction

We timed reading all columns, combining chunks, stable sorting by chronological sale ID and rewriting a single file with matching settings. All nine outputs were checked against the ordered file by SHA-256. Query measurements on that byte-identical reference represent the post-rewrite state. Costs include writer close and exclude hashing, explicit fsync, scheduling and concurrent ingest.

| Scenario | Median of 3 rewrites | Midyear queries to recover cost, DF on | DuckDB |
|---|---:|---:|---:|
| 5% · 2 days | 2.887 s | 12,324 (4/5) | 39,356 (2/5) |
| 10% · 7 days | 2.792 s | 2,374 (5/5) | 14,218 (2/5) |
| 25% · 30 days | 2.885 s | 816 (5/5) | 819 (5/5) |

The estimate is ceil(median rewrite time / (median before − median ordered)). Parentheses count blocks favoring the ordered file. A non-positive difference leaves the estimate blank. **Do not budget against unstable estimates** such as 2/5. For example, in the last case the DataFusion block savings ranged from 3.23 to 4.00 ms, implying roughly 721–894 identical queries at fixed rewrite cost. This is a wall-clock calculation, not a cloud price model. Rewriting only some partitions could change the result considerably.

## Protocol and evidence

- Windows 11, Intel Core i7-14700K, 31.7 GiB RAM reported. Four logical CPUs (0, 2, 4, 6). Python 3.13.14, DuckDB 2.0.1, DataFusion 56.0.0, PyArrow 27.0.0. No dedicated host or disk-cache flush.
- Same 10,000,000 rows as Study 01, verified against the reference input hash. This study rewrites **all** layouts to 100 groups of 100,000 rows with Zstd level 3, page index and offset index, maximum 4,096 rows per page. Study 01 used 120 groups. Use the new ordered reference for ratios. Compression and encoded size vary with order.
- Simulated event time is 365 × sale_id / N days. A single seeded permutation (48153) selects nested subsets of exactly 1, 5, 10, 25 or 50 percent of rows. Add a fixed 1, 2, 7 or 30 days and sort by arrival time, then sale ID. The original event date stays unchanged. This is a deterministic sensitivity grid, not a sample of production delay distributions. Files are checked by full round trip and permutation.
- All layouts run the middle and latest week filters. Four clustering layouts also run product-only and joint queries. The ordered file and three rewrite cases include a full scan. All filtered queries require cents ≥ 5000, group by channel and return counts and exact sums. See [SQL and raw group bounds](results/v2/manifest.json). Candidate counts use day and product bounds only. They are conservative.
- Five randomized blocks, each with fresh contexts per file and randomized mode/query order per repetition. Each block starts with a warm-up per case (rep 0), then four measured runs. 62 file/query pairs × 3 modes × 20 = 3,720 timed results plus 930 warm-ups. DataFusion toggles datafusion.execution.parquet.enable_page_index on the same bytes. DuckDB uses its default scan behavior with four threads. Registration and oracle checks are outside the timer. All 4,650 outputs matched independent NumPy aggregations. Repeated timings share data and process caches. Block sign counts and ranges are descriptive, not confidence intervals. Linear-interpolated p95 is sensitive to outliers at n = 20.
- [Samples](results/v2/samples.csv) include Windows process read-byte deltas around each call. [Profiles](results/v2/profiles.csv) record 930 separate executions outside the timing loop. DataFusion execution-plan metrics give bytes_scanned and page counts. DuckDB EXPLAIN ANALYZE JSON gives io.total_bytes_read. These counters have different scopes. Compare within engine. Blank page counters mean unavailable. Process counters can include other reads and cached data. **No physical device telemetry was collected.**
- For compute sizing, use the filter window and available page statistics to refine a group-based estimate. Validate with observed scan counters. The study measures single-machine latency, not executor sizing, distributed throughput or cloud object-store requests.

## Reproduce on Windows

Use Python 3.13 with the pinned dependencies. Allow 6 GB free disk and several GB available RAM. Run from the repository root in PowerShell. The reference affinity requires logical CPUs 0, 2, 4, 6. Use fresh output paths for reruns. Generated sales and temporary files stay outside Git.

~~~powershell
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements-dev.txt
# Only if the 10M source file is absent
if (!(Test-Path data/10000000/sales.parquet)) {
    & $py -c "from pathlib import Path; from lab.dataset import generate; generate(Path('data/10000000'), 10000000)"
}
& $py -m lab.arrival --out runs/arrival
$env:TOKIO_WORKER_THREADS="4"
$env:RAYON_NUM_THREADS="4"
$env:OPENBLAS_NUM_THREADS="1"
$env:OMP_NUM_THREADS="1"
& $py -m lab.disorder --folder runs/arrival --out runs/v2
& $py -m lab.v2_report --folder runs/v2 --html runs/v2/report.html
& $py -m pytest -q
~~~

For a report-only rebuild from public evidence, run `python -m lab.v2_report`. The dashboard uses inline data. The optional preview image is generated with `python scripts/v2_chart.py` using Pillow and Segoe UI. Reruns should reproduce the query answers, not the exact timing.
