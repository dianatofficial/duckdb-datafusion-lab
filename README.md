# DuckDB vs Apache DataFusion

## Study 02 · Late events, page indexes and compaction

[**Explore the interactive results**](https://dianatofficial.github.io/duckdb-datafusion-lab/v2.html) · [Methods and reproduction](STUDY_02.md) · [Raw data](results/v2) · [186 configurations](results/v2/summary.csv)

[![Median query time under four arrival patterns](docs/late-events.png)](https://dianatofficial.github.io/duckdb-datafusion-lab/v2.html)

The same 25% of sales arriving 30 days late left 12 candidate row groups for a midyear week and only 3 for the final week. In a separate stress test, DataFusion could prune 2,300 of 2,500 pages even when every group remained a candidate. All timings are local and use synthetic records.

## Study 01 · SQL correctness and layout

[**Open the interactive study**](https://dianatofficial.github.io/duckdb-datafusion-lab/) · [Benchmark dashboard](https://dianatofficial.github.io/duckdb-datafusion-lab/report.html) · [PDF](https://dianatofficial.github.io/duckdb-datafusion-lab/brief.pdf)

**Can two engines agree on the wrong customer?** Yes, when a query compares a text identifier with a number. This lab pairs small SQL examples with measured local Parquet workloads so you can check the rows before comparing speed.

[Two-page brief](output/pdf/query-lab-brief.pdf) · [Method](METHODOLOGY.md) · [Raw samples](results/reference/trials.jsonl) · [All measurements](results/reference/summary.csv) · [Physical plans](results/reference/plans) · [Interactive report ⤓](https://raw.githubusercontent.com/dianatofficial/duckdb-datafusion-lab/main/results/reference/report.html)

Download the standalone HTML and open it locally to switch scales, inspect SQL and compare medians with p95. No server or external assets required.

**For a short walkthrough**, [download the offline demo](https://raw.githubusercontent.com/dianatofficial/duckdb-datafusion-lab/main/results/layout/demo.html) and open the saved HTML. Toggle the literal type, division operands and Parquet layout to replay the recorded outputs. For fresh SQL execution use `python -m lab.demo`.

## In one minute

- **SQL intent.** Both engines matched three identifiers for a numeric comparison where the application wanted one. An explicitly typed comparison fixed the filter and the join. Integer division also produced different metrics.
- **Workload matters.** At 10M rows, DataFusion had lower warm medians on 7 of 11 queries. DuckDB completed the star join in 42.13 ms versus 64.40 ms. At 1M rows the same join went the other way.
- **Resource budget matters.** Four concurrent clients improved throughput for both engines at four logical CPUs, then reduced it slightly at one logical CPU in a follow-up on identical files.

These are single-host Python-to-Arrow measurements. They cannot establish cloud cost, distributed scalability, cold pod latency or performance of a managed product.

![Warm median latency at ten million rows](results/reference/latency.svg)

## Reproduce a semantic difference

~~~sql
WITH t(id) AS (VALUES ('001'), ('01'), ('1'), ('2'))
SELECT id FROM t WHERE id = 1 ORDER BY id;
~~~

The intended rule treats leading zeros as significant. Repeat with `id = '1'`.

| Expression | DuckDB 2.0.1 | DataFusion 56.0.0 |
|---|---|---|
| Text ID compared with 1 | 001, 01, 1 | 001, 01, 1 |
| Text ID compared with '1' | 1 | 1 |
| 3 / 2 | 1.5 | 1 |
| CAST(3 AS DOUBLE) / 2 | 1.5 | 1.5 |

The [15 cases](sql/contracts.json) include a join, malformed numeric text, nulls, decimal arithmetic, timestamp rollover and deterministic tie breaking. DuckDB matched 12 expectations, differed on two and rejected one query. DataFusion matched 11, differed on three and rejected one. All ten explicit or control cases matched on both engines. The probes are hand-picked examples, so these counts do not estimate error rates. [See values, types and errors](results/reference/contracts.json).

**Practical check for generated SQL:** test identity fields with leading zeros, inspect implicit casts in joins and assert both output values and types for derived metrics. Cross-engine agreement can miss a shared mismatch with the application rule.

## Scale changes the star join

[Q05](sql/05_star.sql) filters by day, joins two dimensions and groups sales by region and category. Each value is the median of 20 timed executions.

| Sales | DuckDB ms | DataFusion ms | DataFusion / DuckDB time |
|---:|---:|---:|---:|
| 100K | 13.24 | 6.17 | 0.47 |
| 1M | 37.70 | 13.24 | 0.35 |
| 5M | 27.51 | 34.29 | 1.25 |
| 10M | 42.13 | 64.40 | 1.53 |

The non-monotonic DuckDB result is worth investigating. In the [1M plan](results/reference/plans/1000000_05_star_duckdb.txt) the customer scan sits on the left of the outermost hash join. At [5M](results/reference/plans/5000000_05_star_duckdb.txt) and [10M](results/reference/plans/10000000_05_star_duckdb.txt) it sits on the right. These are fresh EXPLAIN captures on matching files after timing. Isolating the cause would require a controlled plan experiment.

Across all 44 scale/query pairs, DataFusion had the lower median in 36 and DuckDB in 8. The direction held across all four paired block medians for 33 and 6 cases respectively. Five pairs changed direction. Each query gets one vote per scale regardless of its cost. Use the workload mix that represents your application.

## Same files, different CPU budgets

Each batch contains four requests. The one-client case executes them sequentially. Four clients submit them together. Entries below are completed queries per second.

| Logical CPU allocation | DuckDB, 1 client | DuckDB, 4 clients | DataFusion, 1 client | DataFusion, 4 clients |
|---|---:|---:|---:|---:|
| [4 CPUs](results/reference/batches.csv) | 21.02 | 26.06 | 20.53 | 23.42 |
| [1 CPU](results/one-cpu/batches.csv) | 7.30 | 6.98 | 6.55 | 6.30 |

The second run used two blocks instead of four, with the same 10M Parquet hashes and engine versions. Affinity and engine parallelism settings changed together. With four CPUs, DataFusion's median batch latency fell from 194.15 to 161.38 ms, while the observed p95 moved from 206.66 to 213.24 ms. A throughput improvement alone does not guarantee a better tail. There are only 20 batches per setting in the main run.

## Same records, different layout

In a separate paired run, the ten million sales were interleaved across time while preserving all columns and row group sizes. The [recent-sales query](sql/02_recent.sql) kept exactly the same answer. Its warm latency changed more with layout than with the choice of engine. The full scan provides a control.

| Query and engine | Ordered by day, ms | Interleaved, ms | Interleaved / ordered |
|---|---:|---:|---:|
| Recent sales · DuckDB | 7.954 | 21.815 | 2.74× |
| Recent sales · DataFusion | 3.704 | 17.155 | 4.63× |
| Full scan · DuckDB | 13.634 | 13.802 | 1.01× |
| Full scan · DataFusion | 12.837 | 12.051 | 0.94× |

Only 3 of 120 row groups in the ordered file had a maximum day of at least 358. All 120 passed that metadata test after interleaving. This measures opportunities for pruning. Actual bytes read were not instrumented. Both layouts were measured in this follow-up, separate from the original timings. All 192 additional outputs, including warm-ups, matched the same reference. [Raw trials](results/layout/trials.json) · [Summary](results/layout/summary.csv) · [Procedure](METHODOLOGY.md#physical-layout-follow-up)

## What was verified

| Reference run | Configuration |
|---|---|
| Machine | Windows 11, i7-14700K, 31.72 GiB visible RAM, CPU affinity 0/2/4/6 |
| Data | 100K, 1M, 5M and 10M synthetic sales, 200K customers and 4,096 products |
| Versions | Python 3.13.14, PyArrow 27.0.0, DuckDB 2.0.1, DataFusion 56.0.0 |
| Design | Alternating paired workers, matched query shuffles, one primer and five measured iterations per block |
| Latency | SQL submission through materialized Arrow results, including planning |
| Reference | Independent NumPy computation and ordered SHA-256 comparison |
| Coverage | 1,760 primary warm measurements, 2,504 primary outputs including all other phases, 460 additional one-CPU outputs |

All **2,964** analytical outputs matched by value and row order, including warm-ups. Nine of the eleven queries returned different Arrow column types for sums (DuckDB decimal128(38, 0), DataFusion int64). The semantic probes are separate and intentionally allow differences. See [memory](results/reference/memory.csv), [fresh processes](results/reference/startup.csv), [versions and file hashes](results/reference/manifest.json) and the [one-CPU comparison](results/one-cpu/summary.csv).

## Run locally

Use 64-bit Python 3.13. From the repository root, create and activate an isolated environment.

~~~sh
python -m venv .venv
# PowerShell
.\.venv\Scripts\Activate.ps1
# macOS or Linux instead
# source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m lab.demo
python -m pytest -q
~~~

The demo needs no data files. For a short end-to-end run, use an empty output directory.

~~~sh
python -m lab.run --out runs/smoke --sizes 100000 --threads 1 --blocks 2 --repeats 1
python -m lab.report runs/smoke
~~~

For the full protocol, run the following sequentially. The generator writes synthetic files under `data/<rows>`. Use `--data` to choose a different scratch folder. Reusing a data folder regenerates the three Parquet files and their manifest. Existing measurement directories are protected.

~~~sh
python -m lab.run --out runs/main --cpu "your CPU model"
python -m lab.report runs/main
python -m lab.plans runs/main
python -m lab.layout --reference runs/main --out runs/layout/trials.json
python -m lab.showcase --reference runs/main --folder runs/layout
python -m lab.run --out runs/single --sizes 10000000 --blocks 2 --threads 1
python -m lab.report runs/single
~~~

Open `runs/main/report.html`. Rebuild the published report without timing new queries with `python -m lab.report results/reference`. The verifier checks source fingerprints, the expected worker and sample matrix, contract outcomes and every result digest. The tests also regenerate the reports and compare them to the checked-in artifacts. The PDF is a curated summary of this specific run. Rebuild it with ReportLab 5.0.1 and `python scripts/brief.py`.

## Verification

The local tests exercise both SQL engines, rebuild the interactive reports from raw measurements and check the sample matrix for omissions, duplicates and altered result hashes. The [optional GitHub Actions example](docs/github-actions.example.yml) is inactive. No hosted CI results are claimed.

[Measurement details and limitations](METHODOLOGY.md) · [Python adapters](lab/engines.py) · [Data generator](lab/dataset.py) · [Tests](tests)
