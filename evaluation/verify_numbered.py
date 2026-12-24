"""Compare published GTAE-IDS equation regions against the previous HW3 build."""
import argparse
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from formulas import inspect_page
from baseline_numbered import inspect_page as before

EXPECTED = {
    "(5)": "w^{k,ℓ}_{ij}=SoftMax_{j}((Q^{k,ℓ}e^{ℓ}_{i,j}·K^{k,ℓ}e^{ℓ}_{i,k})/(√d_{k}))",
    "(9)": "z_{i+1}=W_{i}z_{i}+b_{i}",
    "(10)": "a_{i+1}=g(z_{i+1})",
    "(11)": "x̂=W_{out}z_{final}+b_{out}",
}

def run(path, output):
    raw = path.read_bytes()
    old = before(raw, 7)
    new = inspect_page(raw, 7)
    def candidates(rows, number):
        return [record for record in rows if record.get("number") == number]
    def match(rows, expected):
        return any(re.sub(r"\s+", "", row.get("equation", row["text"])) == expected for row in rows)
    result = []
    for number, expected in EXPECTED.items():
        a, b = candidates(old, number), candidates(new, number)
        result.append(dict(number=number, expected=expected, before=a, after=b,
                           before_pass=match(a, expected), after_pass=match(b, expected)))
    protected = next(row for row in candidates(new, "(4)") if row["kind"] == "編號公式")
    assert protected["needs_review"] and "□" in protected["text"]
    assert protected["box"][1] <= 254 and protected["box"][3] >= 291
    assert all(row["after_pass"] for row in result), result
    out = dict(paper="GTAE-IDS", page=7, exact_structure_checks=result,
               partial_example=protected, scope="Selected cases on one PDF page; not a full-paper score")
    output.write_text(json.dumps(out, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print("PASS: GTAE-IDS p7",sum(r["before_pass"] for r in result),"->",
          sum(r["after_pass"] for r in result),"/",len(result),"; (4) has partial warning")

if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("gtae-numbered-results.json"))
    args=parser.parse_args()
    run(args.pdf,args.output)
