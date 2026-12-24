"""Alternate format only: English half of user-provided side-by-side translated PDF p7.
The original PDF is unavailable; no claim of exact original-byte regression.
"""
import argparse,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import pdfplumber
from formulas import candidates
from baseline_hw4_v11_formulas import candidates as baseline
from verify_numbered import EXPECTED
from compare_holdout import normalize
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("pdf",type=Path);p.add_argument("--output",type=Path,default=ROOT/"evaluation/v12-gtae-alternate-rerun.json");a=p.parse_args()
    h=hashlib.sha256(a.pdf.read_bytes()).hexdigest()
    assert h == "de0acc436464da9883939897da4f16819098bd54519b155649575e41aaee1fa4", "wrong bilingual PDF edition"
    report=dict(baseline="v1.1",status="alternate_source_only",source_sha256=h,source_format="1224x792 bilingual PDF, English left crop (0,0,612,792); not original PDF bytes",page=7,cases=[])
    with pdfplumber.open(a.pdf) as d:
        page=d.pages[6]; assert page.width==1224 and page.height==792
        crop=page.crop((0,0,612,792)); old=baseline(crop); new=candidates(crop)
        for number,ref in EXPECTED.items():
            r=dict(number=number,reference=ref)
            for label,rows in (("before",old),("after",new)):
                r[label]=[dict(text=c.get("equation",c["text"]),needs_review=c["needs_review"],kind=c["kind"]) for c in rows if c.get("number")==number]
                r[label+"_pass"]=any(normalize(c["text"])==normalize(ref) for c in r[label])
            report["cases"].append(r)
        report["partial_example"]=[dict(text=c["text"],needs_review=c["needs_review"],kind=c["kind"]) for c in new if c.get("number")=="(4)"]
        assert any(c["kind"]=="編號公式" and c["needs_review"] and "□" in c["text"] for c in report["partial_example"])
    for v in ("before","after"): report[v]=sum(r[v+"_pass"] for r in report["cases"])
    report["total"]=len(report["cases"])
    a.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("Alternate GTAE source only:",report["before"],"->",report["after"],"/",report["total"],"; Eq(4) partial warning kept")
    assert report["after"]>=report["before"]
if __name__=="__main__":main()
