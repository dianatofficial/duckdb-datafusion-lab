"""Package the measured examples for GitHub Pages, with no external dependencies."""

import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
docs = root / "docs"
repo = "https://github.com/dianatofficial/duckdb-datafusion-lab"
page = (root / "results/layout/demo.html").read_text(encoding="utf8")
nav = f"""<div class="links">
<a href="v2.html">Study 02 · Late events &amp; page pruning</a>
<a href="report.html">Full benchmark</a>
<a href="brief.pdf">PDF brief</a>
<a href="{repo}/blob/main/METHODOLOGY.md">Methods</a>
<a href="{repo}/tree/main/results">Raw results</a>
<a href="{repo}">GitHub</a></div>"""
page = page.replace("</header>", "</header>" + nav).replace(
    "let current='id'", "let current='layout'"
)
page = page.replace(
    "<title>SQL lab · What changes the answer?</title>",
    """<title>DuckDB vs DataFusion | SQL Query Lab</title>
<meta name="description" content="Ten million sales, two Parquet layouts. Compare DuckDB and DataFusion with reproducible SQL experiments by Mohammad Javad Dianat.">
<meta property="og:title" content="DuckDB vs DataFusion · Same SQL, different Parquet layout">
<meta property="og:description" content="An interactive study of row group statistics, query latency and SQL correctness on 10 million synthetic records.">
<meta property="og:type" content="website">
<meta property="og:url" content="https://dianatofficial.github.io/duckdb-datafusion-lab/">
<meta property="og:image" content="https://dianatofficial.github.io/duckdb-datafusion-lab/parquet-layout.png">
<meta property="og:image:type" content="image/png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="628">
<meta property="og:image:alt" content="Ordering sales by day reduced candidate Parquet row groups from 120 to 3. Median times fell in DuckDB and DataFusion.">
<meta name="twitter:card" content="summary_large_image">""",
)
page = page.replace(
    "</style>",
    """.links{display:flex;flex-wrap:wrap;gap:8px 20px;margin:14px 0}
a{color:#00695f;font-weight:600;font-size:14px;text-underline-offset:4px}
.comparison{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:12px 0}
.comparison div{background:#e5eeec;padding:12px;border-radius:9px;font-size:14px}
.comparison strong{display:block;margin-bottom:4px}
</style>""",
)
evidence = json.loads((root / "results/layout/trials.json").read_text())
cards = ""
for name, label in [("ordered", "Ordered by day"), ("striped", "Interleaved")]:
    file = evidence["files"][name]
    cards += (
        f"<div><strong>{label}</strong>{file['bytes']:,} bytes<br>"
        f"{file['day_candidates']} / {len(file['groups'])} candidate groups</div>"
    )
page = page.replace("<aside>", f'<div class="comparison" id="files">{cards}</div><aside>')
page = page.replace(
    "$('layout').hidden=!mode;", "$('layout').hidden=!mode; $('files').hidden=!mode;"
)
(docs / "index.html").write_text(page, encoding="utf8", newline="\n")
report = (root / "results/reference/report.html").read_text(encoding="utf8")
(docs / "report.html").write_text(
    report.replace("<main>", '<main><p><a href="./">Back to interactive examples</a></p>'),
    encoding="utf8",
    newline="\n",
)
(docs / "brief.pdf").write_bytes((root / "output/pdf/query-lab-brief.pdf").read_bytes())
(docs / ".nojekyll").touch()
