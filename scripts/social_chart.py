"""Render the social preview from the layout benchmark with Pillow and Segoe UI."""
import csv
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

root = Path(__file__).resolve().parents[1]
src = root / "results/layout"
files = json.loads((src / "trials.json").read_text())["files"]
with (src / "summary.csv").open() as f:
    times = {(r["engine"], r["layout"]): float(r["median_ms"])
             for r in csv.DictReader(f) if r["query"] == "02_recent"}
ink, white, grey, mint, orange = "#092432", "#f9fbf6", "#bad0da", "#71f3bb", "#ffad70"
im = Image.new("RGB", (2400, 1256), ink)
d = ImageDraw.Draw(im)


def label(x, y, text, size, color=white, bold=True, anchor="lm"):
    font = ImageFont.truetype("segoeuib.ttf" if bold else "segoeui.ttf", size*2)
    d.text((2*x, 2*y), text, font=font, fill=color, anchor=anchor)


def rect(x, y, w, h, color, radius=0):
    d.rounded_rectangle((2*x, 2*y, 2*(x+w), 2*(y+h)), radius*2, color)


label(56, 48, "DUCKDB   /   APACHE DATAFUSION", 21, mint)
label(1144, 48, "Mohammad Javad Dianat", 21, grey, False, "rm")
label(52, 112, "Same SQL. Two Parquet layouts.", 61)
label(56, 177, "Last 7 days of sales    /    10 million synthetic rows    /    20 warm runs per case", 25, grey, False)
for i, (layout, title, color) in enumerate([("ordered", "Ordered by day", mint),
                                            ("striped", "Interleaved", orange)]):
    x = 56 + 560*i
    label(x, 249, title, 32, color)
    groups = files[layout]["groups"]
    candidates = [hi >= 358 for _, lo, hi in groups]
    assert sum(candidates) == files[layout]["day_candidates"]
    for j, active in enumerate(candidates):
        rect(x+j%30*17, 287+j//30*19, 13, 15, color if active else "#33505e", 2)
    label(x, 392, f"{sum(candidates)} of {len(groups)} candidate row groups", 25)
    for k, engine in enumerate(["DataFusion", "DuckDB"]):
        y = 456+53*k
        ms = times[engine.lower(), layout]
        label(x, y, engine, 23)
        rect(x+145, y-10, 11*ms, 21, color, 3)
        label(x+510, y, f"{ms:.2f} ms", 24, white, True, "rm")
rect(56, 553, 1088, 1, "#416170")
label(56, 586, "Median time to Arrow table   /   Local, 4 logical CPUs", 20, grey, False)
label(1144, 586, "Candidates based on min/max statistics", 20, grey, False, "rm")
im.resize((1200, 628), Image.Resampling.LANCZOS).save(root / "docs/parquet-layout.png")
