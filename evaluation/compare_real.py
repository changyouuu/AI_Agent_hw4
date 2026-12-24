"""Reproduce the targeted real-paper checks using the published PDF versions."""
import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from formulas import inspect_page
from baseline_formulas import inspect_page as baseline

CASES = (
    dict(id="R01", paper="GAT", page=3, number="(2)", interval=(560, 575),
         expected="α_{ij}=softmax_{j}(e_{ij})=(exp(e_{ij}))/(∑_{k∈N_{i}}exp(e_{ik}))",
         scope="單行等式，包含分式及巢狀下標", url="https://arxiv.org/pdf/1710.10903"),
    dict(id="R02", paper="GCN", page=2, number="(4)", interval=(415, 425),
         expected="∑_{k=0}^{K}", scope="式內求和與上下限", url="https://arxiv.org/pdf/1609.02907"),
    dict(id="R03", paper="GCN", page=2, number="(5)", interval=(520, 530),
         expected="∑_{k=0}^{K}", scope="式內求和與上下限", url="https://arxiv.org/pdf/1609.02907"),
)

def run(paths, output):
    opened = {paper: path.read_bytes() for paper, path in paths.items()}
    rows = []
    for case in CASES:
        lo, hi = case["interval"]
        row = dict(case)
        for key, tool in (("before", baseline), ("after", inspect_page)):
            matches = [c for c in tool(opened[case["paper"]], case["page"])
                       if lo <= c["box"][1] <= hi]
            row[key] = [c.get("equation", c["text"]) for c in matches]
            row[f"{key}_pass"] = any(
                re.sub(r"\s+", "", c.get("equation", c["text"])) == case["expected"]
                and c["number"] == case["number"] and not c.get("needs_review")
                for c in matches
            )
        rows.append(row)
    result = {
        "scoring": "Exact target structure and equation label; whitespace ignored",
        "targeted_examples": rows,
        "before": sum(r["before_pass"] for r in rows),
        "after": sum(r["after_pass"] for r in rows),
    }
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print("Targeted real-paper cases:",result["before"],"->",result["after"],"/",len(rows))
    for row in rows:
        print(row["id"],row["before"],"->",row["after"])
    assert result["after"] == len(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gat", type=Path, required=True)
    parser.add_argument("--gcn", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("real-results.json"))
    arguments = parser.parse_args()
    run({"GAT": arguments.gat, "GCN": arguments.gcn}, arguments.output)
