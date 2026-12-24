"""Compare actual HW2 and HW3 formula inspection on the same labeled PDF."""
import json
from pathlib import Path
import re
import sys
from time import perf_counter

from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from formulas import inspect_page
from baseline_formulas import inspect_page as baseline

CASES = [
    ("F01", "短分式", "(a+b)/(c)", "a+b", "c", 2, 2, 12, False, False),
    ("F02", "數字分式", "(12)/(7)", "12", "7", 2, 3, 11, False, False),
    ("F03", "分子較遠", "(x+1)/(y)", "x+1", "y", 8, 2, 12, False, False),
    ("F04", "分母較遠", "(p)/(q+2)", "p", "q+2", 2, 10, 12, False, False),
    ("F05", "分子下標", "(x_{i})/(n)", "x", "n", 4, 3, 12, True, False),
    ("F06", "分母上標", "(a)/(b^{2})", "a", "b", 4, 6, 12, False, True),
    ("F07", "細矩形分隔線", "(m+n)/(k)", "m+n", "k", 8, 9, 11, False, False),
    ("F08", "較大字型", "(r+4)/(z)", "r+4", "z", 6, 7, 18, False, False),
    ("N01", "純正文", None, "", "", 0, 0, 12, False, False),
    ("N02", "只有底線", None, "x", "", 2, 2, 12, False, False),
    ("N03", "長表格分隔線", None, "a+b", "c", 4, 3, 12, False, False),
    ("N04", "偏離水平對齊", None, "x", "y", 2, 2, 12, False, False),
]


def make_dataset(path):
    pdf = canvas.Canvas(str(path), invariant=1)
    for name, _, _, numerator, denominator, upper, lower, size, sub, sup in CASES:
        center, bar = 275, 500
        pdf.setFont("Helvetica", 10)
        pdf.drawString(60, 760, name)
        if name == "N01":
            pdf.drawString(60, 700, "A text-only page for a negative control.")
        elif name == "F07":
            pdf.rect(center - 28, bar - .5, 56, 1, fill=1, stroke=0)
        else:
            half_width = 150 if name == "N03" else 28
            pdf.line(center - half_width, bar, center + half_width, bar)
        top_y = bar + upper + .207 * size
        bottom_y = bar - lower - .793 * size
        pdf.setFont("Helvetica", size)
        if numerator:
            pdf.drawCentredString(center - (22 if name == "N04" else 0), top_y, numerator)
        if denominator:
            pdf.drawCentredString(center + (22 if name == "N04" else 0), bottom_y, denominator)
        pdf.setFont("Helvetica", 8)
        if sub:
            pdf.drawString(center + 3, top_y - 3, "i")
        if sup:
            pdf.drawString(center + 3, bottom_y + 5, "2")
        pdf.showPage()
    pdf.save()


def run():
    target = Path(__file__).resolve().parent
    pdf = target / "fraction-cases.pdf"
    make_dataset(pdf)
    raw = pdf.read_bytes()
    entries = []
    for number, (name, label, expected, *_) in enumerate(CASES, 1):
        row = dict(id=name, page=number, case=label, expected=expected)
        for key, tool in (("before", baseline), ("after", inspect_page)):
            started = perf_counter()
            found = [x["text"] for x in tool(raw, number) if x["kind"] == "分式候選"]
            row[key] = found
            canonical = [re.sub(r"\s+", "", x) for x in found]
            row[key + "_pass"] = canonical == ([] if expected is None else [expected])
            row[key + "_ms"] = round((perf_counter() - started) * 1000, 3)
        entries.append(row)
    result = {"scoring": "Exactly one expected fraction, ignoring whitespace; negatives expect none",
              "total": len(entries), "before": sum(r["before_pass"] for r in entries),
              "after": sum(r["after_pass"] for r in entries), "cases": entries}
    (target / "results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    for r in entries:
        print(r["id"], r["expected"], r["before"], r["after"], r["before_pass"], r["after_pass"])
    print("Before:", result["before"], "After:", result["after"], "Total:", result["total"])


if __name__ == "__main__":
    run()
