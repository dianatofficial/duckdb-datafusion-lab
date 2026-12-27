"""Render the two-page English brief for the checked-in experiment."""

import csv
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.pdfgen.canvas import Canvas

out = Path("output/pdf")
out.mkdir(parents=True, exist_ok=True)
c = Canvas(str(out / "query-lab-brief.pdf"), pagesize=(612, 792), invariant=True)
c.setTitle("SQL Query Lab | DuckDB and Apache DataFusion")
c.setAuthor("Mohammad Javad Dianat")
ink, muted, teal, orange, paper, white = (
    "#142D40",
    "#486074",
    "#006E64",
    "#AA451B",
    "#EFF4F5",
    "#FFFFFF",
)
link = "https://github.com/dianatofficial/duckdb-datafusion-lab"


def text(x, y, s, size=10, color=ink, font="Helvetica", right=False):
    c.setFillColor(HexColor(color))
    c.setFont(font, size)
    width = c.stringWidth(s, font, size)
    if (right and x - width < 25) or (not right and x + width > 587):
        raise ValueError(s)
    (c.drawRightString if right else c.drawString)(x, 792 - y, s)


def box(x, y, w, h, col):
    c.setFillColor(HexColor(col))
    c.rect(x, 792 - y - h, w, h, fill=1, stroke=0)


def bold(x, y, s, size=10, color=ink):
    text(x, y, s, size, color, "Helvetica-Bold")


def framing(no, name):
    box(0, 0, 612, 6, teal)
    bold(36, 34, "SQL QUERY LAB     /     " + name, 10, teal)
    text(576, 34, "27 DEC 2026     /     0" + str(no) + "     OF     02", 9, muted, right=True)
    box(36, 744, 540, 1, "#CEDBDD")
    bold(36, 764, "Mohammad Javad Dianat", 9)
    text(576, 764, "github.com/dianatofficial/duckdb-datafusion-lab", 9, teal, right=True)
    c.linkURL(link, (352, 19, 577, 40), relative=0, thickness=0)


def read(folder, file):
    with (Path("results") / folder / file).open() as stream:
        return list(csv.DictReader(stream))


def num(x):
    return f"{float(x):.2f}"


framing(1, "ENGINEERING BRIEF")
bold(36, 83, "DuckDB vs Apache DataFusion", 30)
text(
    36,
    110,
    "One synthetic sales workload, two Python bindings and a question about SQL intent.",
    12,
    muted,
)
box(36, 135, 540, 76, ink)
for x, n, l in [
    (51, "44", "query / scale pairs"),
    (222, "2,504", "verified results"),
    (400, "15", "semantic probes per engine"),
]:
    bold(x, 173, n, 24, white)
    text(x, 193, l, 10, "#B5DFD7")
bold(36, 249, "01    A successful filter can select the wrong accounts", 16)
text(
    36,
    272,
    "Assume the text IDs 001, 01 and 1 belong to different accounts. Both engines agreed.",
    11,
)
box(36, 289, 540, 77, paper)
for y, left, right in [(312, "WHERE id = 1", "001, 01, 1"), (334, "WHERE id = '1'", "1")]:
    text(52, y, left, 11, ink, "Courier-Bold")
    text(310, y, right, 11, orange if y == 312 else teal, "Courier-Bold")
text(52, 354, "The explicit string comparison preserves the intended key.", 10, muted)
text(
    36, 391, "The engines also disagreed on integer division. DuckDB returned 1.5 for 3 / 2 and", 11
)
text(36, 407, "DataFusion returned 1. Casting the numerator to DOUBLE gave 1.5 on both.", 11)
bold(36, 449, "02    The faster star join changed with scale", 16)
text(
    36,
    470,
    "Q05  /  Three tables, day filter, revenue by region and category. Warm medians in ms.",
    10,
    muted,
)
allrows = read("reference", "summary.csv")
star = [r for r in allrows if r["query"] == "05_star"]
for j, r in enumerate(star):
    y = 496 + 32 * j
    bold(36, y + 5, ["100K", "1M", "5M", "10M"][j], 10)
    for k, (col, engine) in enumerate([(teal, "duckdb"), (orange, "datafusion")]):
        v = float(r[engine + "_median_ms"])
        w = 5.4 * v
        box(93, y - 9 + 12 * k, w, 8, col)
        text(100 + w, y - 1 + 12 * k, num(v), 9, col, "Helvetica-Bold")
bold(36, 633, "DuckDB 2.0.1", 10, teal)
bold(137, 633, "DataFusion 56.0.0", 10, orange)
text(
    36,
    655,
    "The customer join inputs switch sides in DuckDB's saved plans. The timing alone does",
    10.5,
)
text(
    36,
    670,
    "not establish why. Test plan shape and cardinality estimates at multiple scales.",
    10.5,
)
box(36, 690, 540, 40, "#DFF1EB")
bold(48, 706, "Question for a platform team", 10, teal)
text(
    48,
    721,
    "Can a query guard flag implicit key casts before execution and show the caller why?",
    10,
)
c.showPage()

framing(2, "MEASUREMENTS")
bold(36, 80, "Ten million sales, four logical CPUs", 25)
text(
    36,
    104,
    "Local Zstandard Parquet   /   Intel Core i7-14700K   /   Windows 11   /   Python 3.13.14",
    10,
    muted,
)
text(
    36,
    122,
    "Submission to complete Arrow table. Each of four blocks included five timed runs per query.",
    10,
    muted,
)
box(36, 142, 540, 40, ink)
bold(48, 167, "WORKLOAD", 9, white)
for x, name in [(303, "DUCKDB"), (481, "DATAFUSION")]:
    bold(x - 28, 157, name, 9, white)
    text(x - 5, 174, "Median ms", 9, white, right=True)
    text(x + 70, 174, "P95 ms", 9, white, right=True)
labels = [
    "Scan and sum",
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
for j, r in enumerate(allrows[-11:]):
    y = 199 + 21 * j
    if j % 2 == 0:
        box(36, y - 14, 540, 21, paper)
    text(48, y, f"{j + 1:02}     " + labels[j], 10)
    for x, col, e in [(303, teal, "duckdb"), (481, orange, "datafusion")]:
        text(x - 5, y, num(r[e + "_median_ms"]), 10, col, "Helvetica-Bold", True)
        text(x + 70, y, num(r[e + "_p95_ms"]), 10, muted, right=True)
text(
    36,
    442,
    "P95 is the 19th ordered value of 20. Distinct count changed direction between blocks.",
    10,
    muted,
)
bold(36, 476, "Does client concurrency help?", 16)
text(
    36,
    494,
    "Four queries per batch. Throughput in queries per second, from one client to four clients.",
    10,
    muted,
)
for i, (folder, title) in enumerate(
    [("reference", "4 logical CPUs"), ("one-cpu", "1 logical CPU")]
):
    rows = read(folder, "batches.csv")
    x = 36 + i * 276
    box(x, 508, 264, 83, paper)
    bold(x + 12, 528, title, 11)
    for y, col, e in [(552, teal, "duckdb"), (573, orange, "datafusion")]:
        bold(x + 12, y, {"duckdb": "DuckDB", "datafusion": "DataFusion"}[e], 10, col)
        text(
            x + 247,
            y,
            "  to  ".join(num(r["qps"]) for r in rows if r["engine"] == e),
            11,
            ink,
            "Helvetica-Bold",
            True,
        )
text(
    36,
    610,
    "The one-CPU follow-up used two paired blocks on identical files. The four-CPU run used four.",
    10,
)
text(
    36,
    625,
    "Client concurrency helped throughput only in the larger CPU allocation in this experiment.",
    10,
)
bold(36, 660, "Scope and next test", 15)
text(
    36,
    681,
    "The 2,504 primary and 460 follow-up outputs include primers. Values matched a NumPy",
    10,
)
text(
    36,
    696,
    "reference. Nine queries returned different Arrow types. No cloud infrastructure was tested.",
    10,
)
text(
    36,
    716,
    "For a pilot, separate queue, provisioning, execution and transfer time. Price only after",
    10,
)
text(
    36,
    730,
    "checking which requests returned the intended rows within the agreed latency budget.",
    10,
)
c.showPage()
c.save()
