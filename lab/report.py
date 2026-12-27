"""Build a standalone interactive briefing and a static GitHub chart."""

import argparse
import json
from html import escape
from pathlib import Path
from string import Template

from .engines import QUERIES
from .metrics import export

NAMES = [
    "Scan & sum",
    "Recent sales",
    "Daily rollup",
    "Customer join",
    "Star join",
    "Rolling window",
    "Distinct buyers",
    "Skewed merchants",
    "Nullable discounts",
    "Top 100 sales",
    "Top 50 buyers",
]
LABELS = dict(zip(QUERIES, NAMES, strict=True))


def chart(rows, metric):
    def val(r, e):
        return r[f"{e}_{metric}_ms"]

    ceiling = max(val(r, e) for r in rows for e in ["duckdb", "datafusion"])
    buf = [
        (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 600" role="img" '
            'aria-label="Query latency in milliseconds. Shorter bars are faster.">'
        ),
        '<rect width="960" height="600" rx="14" fill="#ffffff"/>',
        '<g font-family="Segoe UI,Arial,sans-serif" font-size="15" fill="#192e43">',
    ]

    def label(x, y, s, extra=""):
        buf.append(f'<text x="{x}" y="{y}" {extra}>{escape(s)}</text>')

    label(
        24,
        35,
        f"{rows[0]['rows']:,} sales   /   {metric} latency (ms)",
        'font-weight="700" font-size="20"',
    )
    label(685, 35, "● DuckDB", 'fill="#00756b" font-weight="bold"')
    label(800, 35, "● DataFusion", 'fill="#a24318" font-weight="bold"')
    for i, r in enumerate(rows):
        y = 70 + 46 * i
        label(26, y + 8, f"{i + 1:02}   {LABELS[r['query']]}")
        for j, (e, color) in enumerate([("duckdb", "#00756b"), ("datafusion", "#c45724")]):
            v = val(r, e)
            length = v / ceiling * 640
            pos = y - 10 + j * 17
            buf.append(
                f'<rect x="210" y="{pos}" width="{length:.3f}" height="12" rx="2" fill="{color}"/>'
            )
            label(f"{218 + length:.2f}", pos + 11, f"{v:.2f}", 'font-size="13"')
    label(
        24,
        580,
        f"Local Parquet   /   {rows[0]['duckdb_n']} warm samples per engine and query   /   Lower is faster",
        'fill="#526579" font-size="14"',
    )
    return "".join(buf) + "</g></svg>"


def build(path):
    info, trials, contracts, (rows, batches, startup, memory) = export(path)

    def table(headers, data):
        def cells(values, tag):
            return "<tr>" + "".join(f"<{tag}>{v}</{tag}>" for v in values) + "</tr>"

        return (
            '<div class="wrap"><table><thead>'
            + cells(headers, "th")
            + "</thead><tbody>"
            + "".join(cells(values, "td") for values in data)
            + "</tbody></table></div>"
        )

    buttons, charts = [], []
    largest = max(info["sizes"])
    for n in sorted(info["sizes"]):
        group = [r for r in rows if r["rows"] == n]
        buttons.append(
            f'<option value="{n}" {"selected" if n == largest else ""}>{n:,} rows</option>'
        )
        for metric in ["median", "p95"]:
            svg = chart(group, metric)
            if n == largest and metric == "median":
                (path / "latency.svg").write_text(svg, encoding="utf8")
            charts.append(
                f'<div id="s{n}{metric}" class="plot" {"" if n == largest and metric == "median" else "hidden"}>{svg}</div>'
            )

    def value(v):
        return escape(json.dumps(v, ensure_ascii=False))

    def cell(r):
        if r["status"] == "rejected":
            return '<strong class="rejected">Rejected</strong>'
        return f'<strong class="{r["status"]}">{value(r["actual"])}</strong>'

    cases = []
    for d, f in zip(contracts["duckdb"], contracts["datafusion"]):
        detail = f"<details><summary>{escape(d['id'])}</summary><p>{escape(d['intent'])}</p><code>{escape(d['sql'])}</code>"
        for e, r in [("DuckDB", d), ("DataFusion", f)]:
            detail += f"<p>{e} · {escape(r['error'] or r['dtype'])}</p>"
        cases.append([detail + "</details>", value(d["expected"]), cell(d), cell(f)])
    context = {
        "duck": info["versions"]["duckdb"],
        "fusion": info["versions"]["datafusion"],
        "date": info["start"][:10],
        "cpu": escape(info["cpu"]),
        "os": escape(info["os"]),
        "threads": info["threads"],
        "samples": sum(len(t["samples"]) for t in trials),
        "blocks": info["blocks"],
        "repeats": info["repeats"],
        "largest": f"{largest:,}",
        "options": "".join(buttons),
        "charts": "".join(charts),
        "contracts": table(
            ["SQL case · expand for details", "Intent", "DuckDB", "DataFusion"], cases
        ),
        "concurrency": table(
            ["Engine", "Clients", "Batches", "Median ms", "P95 ms", "Queries/s"],
            [
                [
                    r["engine"],
                    r["clients"],
                    r["batches"],
                    f"{r['median_batch_ms']:.2f}",
                    f"{r['p95_batch_ms']:.2f}",
                    f"{r['qps']:.2f}",
                ]
                for r in batches
            ],
        ),
        "startup": table(
            ["Engine", "Processes", "Setup ms", "First query ms", "Whole process ms"],
            [
                [
                    r["engine"],
                    r["workers"],
                    f"{r['setup_ms']:.2f}",
                    f"{r['first_query_ms']:.2f}",
                    f"{r['process_ms']:.2f}",
                ]
                for r in startup
            ],
        ),
        "memory": table(
            ["Rows", "Engine", "Median peak MiB", "Max peak MiB"],
            [
                [
                    f"{r['rows']:,}",
                    r["engine"],
                    f"{r['median_worker_peak_mib']:.1f}",
                    f"{r['max_peak_mib']:.1f}",
                ]
                for r in memory
            ],
        ),
        "statements": "".join(
            f"<details><summary>{key}</summary><pre>{escape(q)}</pre></details>"
            for key, q in QUERIES.items()
        ),
    }
    html = Template(Path(__file__).with_name("report.html").read_text(encoding="utf8")).substitute(
        context
    )
    (path / "report.html").write_text(html, encoding="utf8")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("path", type=Path)
    build(p.parse_args().path)
