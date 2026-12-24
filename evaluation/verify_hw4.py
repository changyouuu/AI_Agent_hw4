"""HW4 regression, directed real-equation retest, and saved-summary audit.

The three input PDFs are not redistributed. Use the original versions and
verify SHA-256. The expected strings are only test references; the extractor
itself never sees them. The new D04 check was selected after the extraction
rules were frozen and is not used to tune them.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import platform
import re
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from formulas import inspect_page
from baseline_hw3_formulas import inspect_page as baseline
from compare_fractions import CASES as SYNTHETIC
from compare_holdout import CASES, FRESH_CASES, normalize
from compare_real import CASES as REAL_REGRESSION
from agents import Budget, Controller, History, analysis_summary, accepted_counts
from verify_demo import make_pdf, ModelFixture

HASHES = {
    "SGC": "4931c982755617dbfebec28c5172131eb205603d5f022ac063ee047ef54e62f6",
    "MixHop": "10bfc2ad45e1dc770812a8318fcc677504cf2cfc21b8dcdfc710e7e8fde3638e",
    "DMGCRL": "f2ef5ad330e3c66c5ebb0a050dc66150a56b5021bc34ef1156619a44e310a281",
}
# Transcription of the IEEE publication Eq. 1–3 (DOI 10.1109/TNSM.2026.3726282).
# Plain text L is used for calligraphic L; visual typography is outside the score.
DMG = [
    ("D01","DMGCRL",5,"(1)",650,690,
     "L_{ln}=(1)/(N)∑_{v=0}^{N−1}(max(σ(h^{L}_{v}·h^{P}_{v})−σ(h^{L}_{v}·h^{P}_{u})+α,0))"),
    ("D02","DMGCRL",5,"(2)",705,735,
     "L_{ng}=(1)/(N)∑_{v=0}^{N−1}(max(σ(h^{L}_{v}·h^{G}_{v})−σ(h^{L}_{v}·h^{G}_{u})+α,0))"),
    ("D03","DMGCRL",6,"(3)",285,318,
     "L_{lg}=(1)/(N)∑_{v=0}^{N−1}(max(σ(h^{G}_{v}·h^{P}_{v})−σ(h^{G}_{v}·h^{P}_{u})+α,0))"),
]
D04=("D04","DMGCRL",6,"(4)",0,792,"L=λ_{1}L_{ln}+λ_{2}L_{ng}+λ_{3}L_{lg}")

def evaluate(raw, cases):
    out = []
    pages = {}
    for ident,paper,page,no,lo,hi,gold in cases:
        row=dict(id=ident,paper=paper,page=page,number=no,reference=gold)
        for tag,extract in (("before",baseline),("after",inspect_page)):
            key=(tag,paper,page)
            if key not in pages:
                t=perf_counter()
                data=extract(raw[paper],page)
                pages[key]=(data,round((perf_counter()-t)*1000,2))
            data,ms=pages[key]
            matches=[r for r in data if r["number"]==no and lo<=r["box"][1]<=hi]
            row[tag]=[dict(text=r.get("equation",r["text"]),needs_review=r["needs_review"],
                           kind=r["kind"],reconstruction=r.get("reconstruction")) for r in matches]
            row[tag+"_pass"]=any(normalize(r["text"])==normalize(gold) for r in row[tag])
            row[tag+"_page_ms"]=ms
        # Independently check fallback still reachable and a matched region actually renders.
        matching=[r for r in pages[("after",paper,page)][0]
                  if r["number"]==no and lo<=r["box"][1]<=hi and
                  normalize(r.get("equation",r["text"]))==normalize(gold)]
        if matching:
            preview=inspect_page(raw[paper],page,matching[0].get("equation_box",matching[0]["box"]),render=True)
            row["matched_crop_png"]=preview.startswith(b"\x89PNG")
        else:
            row["matched_crop_png"]=False
        out.append(row)
    return dict(total=len(out),before=sum(c["before_pass"] for c in out),
                after=sum(c["after_pass"] for c in out),cases=out)

def synthetic():
    raw=(ROOT/"evaluation/fraction-cases.pdf").read_bytes()
    rows=[]
    for page,(ident,label,expected,*_) in enumerate(SYNTHETIC,1):
        row=dict(id=ident,label=label,expected=expected)
        for tag,extract in (("before",baseline),("after",inspect_page)):
            found=[r["text"] for r in extract(raw,page) if r["kind"]=="分式候選"]
            row[tag]=found
            row[tag+"_pass"]=[re.sub(r"\s+","",t) for t in found]==([] if expected is None else [expected])
        rows.append(row)
    return dict(total=len(rows),before=sum(r["before_pass"] for r in rows),
                after=sum(r["after_pass"] for r in rows),cases=rows)

def prior_real(raw):
    rows=[]
    for case in REAL_REGRESSION:
        row=dict(case)
        for tag,tool in (("before",baseline),("after",inspect_page)):
            lo,hi=case["interval"]
            matches=[c for c in tool(raw[case["paper"]],case["page"]) if lo<=c["box"][1]<=hi]
            row[tag+"_pass"]=any(re.sub(r"\s+","",c.get("equation",c["text"]))==case["expected"]
                                  and c["number"]==case["number"] and not c.get("needs_review") for c in matches)
        rows.append(row)
    return dict(total=len(rows),before=sum(r["before_pass"] for r in rows),after=sum(r["after_pass"] for r in rows),cases=rows)

def audit_history():
    old=json.loads((ROOT/"evaluation/journal-live-summary.json").read_text(encoding="utf-8"))
    cases=[]
    for case in old["cases"]:
        counted={k:sum(k in row for row in case["evidence_by_step"]) for k in ("what","why","how")}
        cases.append(dict(paper=case["paper"],recorded=case["accepted_counts"],recounted=counted,
                          why_steps=[i for i,row in enumerate(case["evidence_by_step"],1) if "why" in row],
                          match=counted==case["accepted_counts"]))
        assert cases[-1]["match"]
    return cases

def snapshot_consistency():
    rows=[]
    with TemporaryDirectory() as temp:
        h=History(temp)
        records=[]
        for variant,cols in (("snapshot-A",1),("snapshot-B",2)):
            p=h.ingest(make_pdf(cols,variant),variant+".pdf",Budget(30,1))
            doc,_=h.load(p)
            b=Budget(120,12)
            result=Controller(ModelFixture()).analyze(doc,b)
            h.save_result(p,result)
            h.save_trace(p,b)
            records.append((p,result,b.id))
            follow=Budget(120,6)
            answer=Controller(ModelFixture()).answer(doc,result,result["steps"][0],"為什麼使用訓練集平均值？",follow)
            h.save_chat(p,0,variant,answer)
        reopened=History(temp)
        assert len(reopened.papers())==2
        for p,result,task in records:
            doc,saved=reopened.load(p)
            ui_export=analysis_summary(p,saved)
            recount={k:sum(k in row for row in ui_export["evidence_by_step"]) for k in ("what","why","how")}
            trace=dict(reopened.traces(p))[task]
            assert saved==result and saved["analysis_task_id"]==task
            assert ui_export["analysis_task_id"]==task
            assert recount==saved["accepted_counts"]==ui_export["accepted_counts"]==trace[-1]["accepted_counts"]
            assert len(reopened.chats(p))==1
            assert all(c["id"] in {d["id"] for d in doc["chunks"]} for step in saved["steps"] for c in step.values() if c)
            rows.append(dict(paper=p,analysis_task_id=task,counts=recount,sqlite_reload=True,
                             trace_match=True,isolated_chat=True))
        assert reopened.chats(records[0][0])[0][1]!=reopened.chats(records[1][0])[0][1]
        # A missing What is not a published step, even if Why is populated.
        assert accepted_counts([{"what":None,"why":{"id":1},"how":None}])==dict(what=0,why=0,how=0)
    return rows

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("sgc","mixhop","dmgcrl","gat","gcn"):
        parser.add_argument("--"+key,type=Path,required=key not in {"gat","gcn"})
    parser.add_argument("--output",type=Path,default=ROOT/"evaluation/hw4-results.json")
    args=parser.parse_args()
    raw={name:path.read_bytes() for name,path in (("SGC",args.sgc),("MixHop",args.mixhop),
            ("DMGCRL",args.dmgcrl),("GAT",args.gat),("GCN",args.gcn)) if path}
    hashes={name:hashlib.sha256(value).hexdigest() for name,value in raw.items()}
    for name,h in HASHES.items():
        if hashes[name]!=h:
            raise SystemExit(f"{name} PDF SHA-256 mismatch: {hashes[name]}")
    report=dict(baseline_repository_revision="d819b5649ad801aceed69df5c2ac12670db46487",
                model="not run (fixture and deterministic formula extraction)",
                python=platform.python_version(),pdfplumber=__import__("pdfplumber").__version__,
                sources_sha256=hashes,summary_audit=audit_history(),
                snapshot_consistency=snapshot_consistency(),synthetic=synthetic(),
                previous_4_retest=evaluate(raw,CASES),previous_2_retest=evaluate(raw,FRESH_CASES),
                journal_3_retest=evaluate(raw,DMG),post_freeze_new_check=evaluate(raw,[D04]))
    if args.gat and args.gcn:
        report["targeted_gat_gcn_regression"]=prior_real(raw)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    for key in ("synthetic","previous_4_retest","previous_2_retest","journal_3_retest","post_freeze_new_check","targeted_gat_gcn_regression"):
        if key in report:
            r=report[key]; print(f'{key}: {r["before"]}/{r["total"]} -> {r["after"]}/{r["total"]}')
    print("Saved-summary audit and accepted-count snapshot consistency: PASS")
    assert report["synthetic"]["after"]==12
    assert report["previous_4_retest"]["after"]>=report["previous_4_retest"]["before"]
    assert report["previous_2_retest"]["after"]>=report["previous_2_retest"]["before"]
    assert report["journal_3_retest"]["after"]>=report["journal_3_retest"]["before"]

if __name__=="__main__":
    main()
