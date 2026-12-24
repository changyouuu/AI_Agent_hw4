"""Check the annotated journal pages on the same original PDFs used in the report."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agents import Budget, PDFProcessing, method_heading
from formulas import inspect_page


def evaluate(dmgcrl, fecograph):
    raw = {"DMGCRL": dmgcrl.read_bytes(), "FeCoGraph": fecograph.read_bytes()}
    cases = []
    for name, page, title in (
        ("DMGCRL", 6, "IV. THE PROPOSED FRAMEWORK: DMGCRL"),
        ("FeCoGraph", 5, "IV. LABEL-AWARE FEDERATED GRAPH CONTRASTIVE LEARNING"),
    ):
        budget = Budget(120, 1)
        document = PDFProcessing().parse(raw[name], budget)
        found = [c["text"] for c in document["chunks"]
                 if c["page"] == page and c["heading"] and method_heading(c["text"])]
        cases.append(dict(paper=name, page=page, kind="method_heading",
                          expected=title, observed=found, passed=title in found))
        if name == "DMGCRL":
            columns = next(e["columns"] for e in budget.trace if e.get("page") == 5)
            cases.append(dict(paper=name, page=5, kind="column_count",
                              expected=2, observed=columns, passed=columns == 2))
    for page, labels in ((5, ("(1)", "(2)")), (6, ("(3)",))):
        candidates = inspect_page(raw["DMGCRL"], page)
        for label in labels:
            observed = sorted({r["kind"] for r in candidates
                               if r["number"] == label and r["needs_review"]})
            expected = sorted(("編號公式", "編號原圖"))
            cases.append(dict(paper="DMGCRL", page=page, number=label, kind="partial_with_preview",
                              expected=expected, observed=observed,
                              passed=set(expected).issubset(observed)))
    return dict(sources={name: hashlib.sha256(data).hexdigest() for name, data in raw.items()},
                cases=cases)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dmgcrl", type=Path, required=True)
    parser.add_argument("--fecograph", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = evaluate(args.dmgcrl, args.fecograph)
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered)
    sys.exit(0 if all(case["passed"] for case in result["cases"]) else 1)
