# Measurement protocol

## Questions

1. At a fixed local CPU budget, how does time to a complete Arrow table change with workload and row count?
2. Do exact ordered results satisfy an independently computed reference?
3. When the intended business rule is known, what changes if a SQL generator relies on implicit types?
4. What happens to completion time when a fixed set of four requests arrives together?

The units of comparison are the two pinned Python packages in a local process. Each adapter includes the Python binding and its path to an Arrow table. There is no engine-specific SQL rewrite.

## Data and correctness

[Generator](lab/dataset.py) · [SQL](sql) · [Adapters](lab/engines.py)

Each scale restarts the same seeded NumPy generator. The fact table spans 365 ordered day IDs, four sales channels, a 200,000-row customer dimension with 12 regions and a 4,096-row product dimension with 24 categories. Approximately 40% of sales go to merchant zero. Approximately one in five discounts is null. Money is stored as integer cents. Day order makes the recent-sales query favorable to row group skipping. An unsorted lake or a small-file workload may behave differently.

PyArrow writes a single Zstandard-compressed sales file per scale in 250,000-row chunks, with row groups capped at 100,000 rows. Each dimension uses a separate file. The manifest includes file sizes, row-group counts and SHA-256 digests. Files are hashed again at the end of each scale. Generating and hashing the files can prime the OS cache.

Reference values are calculated on the original arrays. NumPy indexed addition computes group totals, dimension lookups implement joins, a Boolean presence matrix counts unique buyers and a seven-observation loop implements the ordered window. Stable tie breakers make the result order deterministic.

Every performance result is converted column by column to ordered integral rows and hashed as compact JSON. Integral decimals and integers compare by value. Fractional values, floats, booleans and text are not accepted as integers. Result types are recorded alongside the hashes, so equal values do not imply identical schemas. Hashing and conversion are outside query timing. A discrepancy stops the run and preserves the failing trial. The independent reference cannot rule out a shared misunderstanding of the intended task.

The [15 probes](sql/contracts.json) are separate from timing. One result column is compared as an ordered list of strings with nulls preserved. The contract is an example application requirement rather than a claim about the SQL standard. A rejected query, an unexpected answer and a matching answer are distinct outcomes. An implicit SQL expression can have legitimate dialect-specific semantics. A typed rewrite is a useful control.

## Design

| Mode | Timed unit | Controls |
|---|---|---|
| Serial | Submission through full Arrow materialization | Fresh worker per block and engine, one primer per query, paired deterministic shuffles |
| Fresh | First Q02 in a new process | Setup, query and whole-process wall time recorded separately |
| Batch | Wall time for Q02, Q03, Q05 and Q07 together | Same request mix with one or four client threads and a shared CPU budget |
| Memory | OS high-water mark over a serial worker | Includes imports, engine, validation and retained allocators |

For each size, pairs of engine processes execute sequentially. The starting engine alternates by block and the initial order flips by scale. The same block seed gives both engines the same serial query order. One full primer pass precedes measured serial iterations. The fresh and batch tests run at the largest scale only. The first-query test leaves the OS file cache untouched. Process timing includes launching Python, importing shared dependencies, validating results and process termination. The three reported medians are computed separately.

Each batch worker primes all four queries once. The wall clock starts just before a barrier releases client threads and stops once all four Arrow tables are available. One client runs the mix sequentially. Four clients run one request each. DuckDB uses separate cursors against one database, DataFusion shares a SessionContext. Client overlap does not guarantee simultaneous engine execution. Per-request time excludes the initial barrier and cannot measure queueing before dispatch.

On systems exposing process affinity, workers are pinned to the same logical CPU IDs. Every second allowed ID is selected when possible. IDs do not guarantee physical core topology. DuckDB threads, DataFusion target partitions, Rayon and Tokio worker settings are set to the same target. Internal thread counts can differ. No equal memory cap is imposed. Workers execute sequentially and the driver checks available memory before each launch. A normal desktop can experience background load, turbo variability and OS scheduling noise.

## Reading the numbers

- Warm median and nearest-rank p95 pool measured iterations for a given engine, scale and query. With 20 observations p95 is the 19th ordered duration. Tail estimates from small samples are descriptive.
- `df_over_duck` divides the DataFusion median by the DuckDB median. Values above one favor DuckDB. Min/max block ratios show whether the direction changes across paired blocks. These are not confidence intervals.
- Batch throughput divides the total completed requests by the sum of timed batch durations. Primer execution, result checks and idle time between batches are excluded.
- Memory is reported in MiB. Windows uses peak working set. The Unix path uses maximum resident set size. Process memory is not an engine allocation counter.
- Query timings include planning, execution and result materialization. They exclude generating data, registering tables and comparing outputs. No claim is made about first-row streaming latency.
- Trial counts include primers for correctness checks only. Do not count each repeated query as an independent machine or deployment.

## External validity

Local storage, fixed-width columns, local Python bindings, fixed data layout, the chosen SQL and desktop CPU limit the conclusions. No cloud billing, object storage, network, catalog, Iceberg snapshots, distributed execution, scaling policy, cache invalidation or tenant isolation was tested. This is a custom workload, not a TPC result.

For a platform evaluation, measure a fixed snapshot under both standby and burst capacity. Collect queue, provisioning, execution and transfer times independently. Validate result IDs before comparing cost per correct request completed within a predeclared latency budget. Include idle capacity, storage requests, retries and platform charges.

## Physical layout follow-up

Run the [layout experiment](lab/layout.py) after a full four-CPU run, with the same inputs, dependencies and CPU affinity. It needs a system supporting process affinity, at least 3 GiB available at launch and space under the data directory for a new file of roughly 136 MB. The second file and matching dimensions remain in a fresh `striped-*` subfolder.

The source is sorted by day. Think of 100 consecutive stripes of 100,000 rows each. The rewrite fills each output group with equal portions of all stripes, advancing the offset within each stripe after every group. This gives every group a broad time range while retaining short ordered runs. Every output group is reread and checked column by column against the corresponding portion of the permutation. Both files use Zstandard level 3 with the same 120 row group sizes. The compressed sizes differ slightly (135,632,523 vs 135,717,907 bytes).

Each of the four engine/layout pairs runs in a separate process per block. Four balanced orders give every pair each position exactly once. Each worker runs Q01 and Q02 once as primers and then five more times under measurement, alternating the query order. The result contains 160 measured outputs and 32 primers, checked against the original independent reference. The panel counts groups whose recorded maximum day could pass the filter. It does not count actual reads, nor does it isolate encoding costs. The main experiment and this follow-up ran at different times. Compare layouts within the paired follow-up only.

The offline demo shows previously measured outputs. Regenerate it from the checked-in evidence with `python -m lab.showcase`. Running the SQL probes directly with `python -m lab.demo` does not require Parquet input.

## Documentation

- [DuckDB comparison operators](https://duckdb.org/docs/stable/sql/expressions/comparison_operators.html)
- [DataFusion type coercion changes](https://datafusion.apache.org/versions/56.0.0/library-user-guide/upgrading/54.0.0.html)
- [DataFusion Python](https://datafusion.apache.org/python/)
- [Arrow Parquet](https://arrow.apache.org/docs/python/parquet.html)
