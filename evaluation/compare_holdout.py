"""Frozen post-development checks on four previously unscored equations."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import unicodedata

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from formulas import inspect_page
from baseline_formulas import inspect_page as baseline
from baseline_fraction_power import inspect_page as previous

CASES = [
    ("H01","SGC",3,"(2)",190,220,"h̄_{i}^{(k)}←(1)/(d_{i}+1)h_{i}^{(k-1)}+∑_{j=1}^{n}(a_{ij})/(√((d_{i}+1)(d_{j}+1)))h_{j}^{(k-1)}"),
    ("H02","SGC",3,"(3)",252,278,"S=D̃^{-1/2}ÃD̃^{-1/2}"),
    ("H03","MixHop",2,"(1)",224,254,"H^{(i+1)}=σ(ÂH^{(i)}W^{(i)})"),
    ("H04","MixHop",2,"(2)",315,359,"H^{(i)}={X,if i=0;σ(ÂH^{(i-1)}W^{(i-1)}),if i∈[1..l]}"),
]
URLS = {"SGC":"https://proceedings.mlr.press/v97/wu19e/wu19e.pdf",
        "MixHop":"https://proceedings.mlr.press/v97/abu-el-haija19a/abu-el-haija19a.pdf"}
FRESH_CASES = [
    ("U01","SGC",4,"(9)",403,436,"g∗x=U((U^{T}g)⊙(U^{T}x))=UĜU^{T}x"),
    ("U02","MixHop",3,"(3)",285,320,"f(σ(ÂX)−σ(Â^{2}X))"),
]


def normalize(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFC",text)).rstrip(",.;").replace("⊤","T")


def run(paths, output, *, fresh=False, previous_build=False):
    raw = {key:path.read_bytes() for key,path in paths.items()}
    cases=[]
    for key,paper,page,label,top,bottom,gold in FRESH_CASES if fresh else CASES:
        item=dict(id=key,paper=paper,page=page,number=label,reference=gold)
        for version,extraction in (("before", previous if previous_build else baseline),
                                   ("after",inspect_page)):
            matches=[r for r in extraction(raw[paper],page)
                     if r["number"]==label and top<=r["box"][1]<=bottom]
            texts=[r.get("equation",r["text"]) for r in matches]
            item[version]=[{"text":text,"needs_review":bool(r.get("needs_review"))}
                           for text,r in zip(texts,matches)]
            item[version+"_pass"]=any(normalize(txt)==normalize(gold) for txt in texts)
        cases.append(item)
    b=sum(r["before_pass"] for r in cases)
    a=sum(r["after_pass"] for r in cases)
    output.write_text(json.dumps(dict(total=len(cases),before=b,after=a,cases=cases,
        comparison_baseline="previous HW3 submission" if previous_build else "HW2",
        sample_status="frozen post-fix check" if fresh else "original held-out set, later used to guide this fix",
        sources={key:dict(url=URLS[key],sha256=hashlib.sha256(value).hexdigest())
                 for key,value in raw.items()},
        metric="Full equation after whitespace, trailing punctuation and transpose glyph normalization"),
        ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("Held-out cases:", b, "->", a, "/",len(cases))
    for row in cases:
        print(row["id"], row["before"], row["after"])


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sgc",type=Path,required=True)
    parser.add_argument("--mixhop",type=Path,required=True)
    parser.add_argument("--fresh",action="store_true")
    parser.add_argument("--previous-build",action="store_true")
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    default = ("fresh-check-results.json" if args.fresh else "holdout-retest-results.json")
    run({"SGC":args.sgc,"MixHop":args.mixhop},args.output or Path(__file__).with_name(default),
        fresh=args.fresh, previous_build=args.previous_build)
