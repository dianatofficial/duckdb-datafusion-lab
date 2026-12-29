"""Optional social chart renderer. Requires Pillow and Segoe UI on Windows."""

import csv
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

root = Path(__file__).resolve().parents[1]
with (root / "results/v2/summary.csv").open() as f:
    rows = {
        (r["file"], r["mode"]): float(r["median_ms"])
        for r in csv.DictReader(f)
        if r["query"] == "middle"
    }
white, mint, orange, grey = "#f9fbf6", "#71f3bb", "#ffad70", "#bad0da"
image = Image.new("RGB", (2400, 1256), "#092432")
d = ImageDraw.Draw(image)


def label(x, y, s, size, c=white, anchor="lm", bold=True):
    font = ImageFont.truetype("segoeuib.ttf" if bold else "segoeui.ttf", 2 * size)
    d.text((x * 2, y * 2), s, font=font, fill=c, anchor=anchor)


label(52, 44, "SQL QUERY LAB    /    STUDY 02", 21, mint)
label(1148, 44, "Mohammad Javad Dianat", 21, grey, "rm", False)
label(50, 112, "How much do late events cost?", 61)
label(
    52,
    174,
    "Seven-day filter in midyear   /   10 million synthetic sales   /   Median latency",
    25,
    grey,
    bold=False,
)
label(52, 242, "Delayed rows", 24)
label(360, 242, "DataFusion · page index on", 23, mint)
label(780, 242, "DuckDB", 23, orange)
values = [
    ("ordered", "Ordered baseline"),
    ("d02_r05", "5% by 2 days"),
    ("d07_r10", "10% by 7 days"),
    ("d30_r25", "25% by 30 days"),
]
for i, (file, name) in enumerate(values):
    y = 302 + 62 * i
    label(52, y, name, 26)
    for x, mode, color in [(360, "df_on", mint), (780, "duckdb", orange)]:
        v = rows[file, mode]
        d.rounded_rectangle((2 * x, 2 * y - 23, 2 * x + 46 * v, 2 * y + 23), radius=7, fill=color)
        label(x + 370, y, f"{v:.2f} ms", 23, white, "rm")
d.line((104, 1094, 2296, 1094), fill="#40616b", width=2)
label(
    52,
    583,
    "20 warm timings per case    /    4 logical CPUs    /    Same rows, different arrival order",
    23,
    grey,
    bold=False,
)
image.resize((1200, 628), Image.Resampling.LANCZOS).save(root / "docs/late-events.png")
