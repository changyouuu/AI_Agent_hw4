"""v1.1 reproducible evaluation: strict regression and newly selected independent equations.
Original PDF bytes are not distributed. Missing optional source is explicitly not tested.
Reference transcriptions were fixed before running the independent cases.
"""
import argparse, hashlib, json, re, sys, platform
from pathlib import Path
from time import perf_counter
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from formulas import inspect_page
from baseline_hw4_v10_formulas import inspect_page as baseline
from verify_hw4 import HASHES, DMG, D04, audit_history, SYNTHETIC
from compare_holdout import CASES, FRESH_CASES, normalize
from compare_real import CASES as REAL
from verify_numbered import EXPECTED as GTAE
HASHES = dict(HASHES,GAT="a7d811a44e1c65bf27da3a01859f23a8edbe33b8f96114b4b5066aedb078f284",GCN="a654f884db04a317b0f2414a83f2ba32a9f8442d29bcf1cb5f73f7af78a98070")
# Fixed by inspecting original PDF page crops, before any extractor output.
# A tilde and hat on A denote separate decorations; preserve both.
DIRECTED_NEW = [
    ("N01","GIN",5,"(4.1)",530,580,"h_{v}^{(k)}=MLP^{(k)}((1+ε^{(k)})·h_{v}^{(k−1)}+∑_{u∈N(v)}h_{u}^{(k−1)})"),
    ("N02","APPNP",3,"(2)",485,535,"π_{ppr}(i_{x})=α(I_{n}−(1−α)Ã̂)^{-1}i_{x}"),
    ("N03","APPNP",3,"(3)",690,738,"Z_{PPNP}=softmax(α(I_{n}−(1−α)Ã̂)^{-1}H),H_{i,:}=f_{θ}(X_{i,:})"),
]
# New paper, selected after the rules were frozen again; no tuning on these cases.
FINAL_HOLDOUT = [
    ("F01","GRAPHSAGE",5,"(2)",505,560,"h_{v}^{k}←σ(W·MEAN({h_{v}^{k−1}}∪{h_{u}^{k−1},∀u∈N(v)})"),
    ("F02","GRAPHSAGE",6,"(3)",100,152,"AGGREGATE_{k}^{pool}=max({σ(W_{pool}h_{u_{i}}^{k}+b),∀u_{i}∈N(v)})"),
]
def norm(text):
    return normalize(text).replace("−","-").replace("ϵ","ε")
def group(raw,cases,*,strict=False):
    rows=[]; cache={}
    for cid,paper,page,no,lo,hi,gold in cases:
        row=dict(id=cid,paper=paper,page=page,number=no,reference=gold)
        for label,extract in (("before",baseline),("after",inspect_page)):
            key=label,paper,page
            if key not in cache:
                t=perf_counter(); found=extract(raw[paper],page)
                cache[key]=(found,round((perf_counter()-t)*1000,2))
            data,ms=cache[key]
            candidates=[r for r in data if r["number"]==no and (lo<=r["box"][1]<=hi or lo<=r.get("anchor_top",-1)<=hi)]
            def match(r):
                return norm(r.get("equation",r["text"]))==norm(gold) and (not strict or not r["needs_review"])
            hits=[r for r in candidates if match(r)]
            row[label]=[dict(text=r.get("equation",r["text"]),needs_review=r["needs_review"],box=r["box"],kind=r["kind"],reconstruction=r.get("reconstruction"),anchor_top=r.get("anchor_top")) for r in candidates]
            row[label+"_pass"]=bool(hits)
            row[label+"_page_ms"]=ms
            if label=="after":
                row["crop_valid"]=bool(hits and inspect_page(raw[paper],page,hits[0].get("equation_box",hits[0]["box"]),render=True).startswith(b"\x89PNG"))
                if hits: assert row["crop_valid"]
        rows.append(row)
    return dict(total=len(rows),before=sum(r["before_pass"] for r in rows),after=sum(r["after_pass"] for r in rows),cases=rows)
def synthetic():
    raw=(ROOT/"evaluation/fraction-cases.pdf").read_bytes()
    rows=[]
    for page,(ident,label,expected,*_) in enumerate(SYNTHETIC,1):
        row=dict(id=ident,label=label,expected=expected)
        for version,extract in (("before",baseline),("after",inspect_page)):
            got=[re.sub(r"\s+","",r["text"]) for r in extract(raw,page) if r["kind"]=="分式候選"]
            row[version]=got
            row[version+"_pass"]=got==([] if expected is None else [expected])
        rows.append(row)
    return dict(total=len(rows),before=sum(r["before_pass"] for r in rows),after=sum(r["after_pass"] for r in rows),cases=rows)
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ("sgc","mixhop","gat","gcn","gin","appnp","graphsage","dmgcrl","gtae"):
        ap.add_argument("--"+name,type=Path,required=name not in ("dmgcrl","gtae"))
    ap.add_argument("--output",type=Path,default=ROOT/"evaluation/v11-formulas-rerun.json")
    args=ap.parse_args()
    raw={name.upper() if name!="mixhop" else "MixHop":getattr(args,name).read_bytes() for name in ("sgc","mixhop","gat","gcn","gin","appnp","graphsage","dmgcrl","gtae") if getattr(args,name)}
    hashes={name:hashlib.sha256(data).hexdigest() for name,data in raw.items()}
    for name,hash in hashes.items():
        if name in HASHES: assert hash==HASHES[name],f"{name}: wrong PDF edition"
        assert raw[name].startswith(b"%PDF"),f"{name} is not a PDF"
    report=dict(version="1.1",baseline="HW4 v1.0 formulas.py",python=platform.python_version(),pdfplumber=__import__("pdfplumber").__version__,sources_sha256=hashes,scoring="Exact target structure, ignore whitespace/trailing punctuation, NFC, transpose glyph, Unicode mathematical minus and epsilon variant. Formula number and page/region must match. New tests are independent; targeted tests are not full-paper accuracy.",summary_audit=audit_history(),synthetic=synthetic(),previous_4=group(raw,CASES),previous_2=group(raw,FRESH_CASES),gat_gcn=group(raw,[(r["id"],r["paper"],r["page"],r["number"],*r["interval"],r["expected"]) for r in REAL],strict=True),directed_new_retest=group(raw,DIRECTED_NEW),final_holdout=group(raw,FINAL_HOLDOUT))
    report["dmgcrl"]=group(raw,DMG+[D04]) if "DMGCRL" in raw else dict(status="not_retested",reason="Exact PDF bytes unavailable",previous_v10="3/3 + 1/1")
    if "GTAE" in raw:
        report["gtae"]=group(raw,[(f"GT{i}","GTAE",7,n,0,1000,ref) for i,(n,ref) in enumerate(GTAE.items(),1)])
        partial=next(r for r in inspect_page(raw["GTAE"],7) if r["kind"]=="編號公式" and r["number"]=="(4)")
        assert partial["needs_review"] and "□" in partial["text"]
    else: report["gtae"]=dict(status="not_retested",reason="Original PDF unavailable",previous_hw3="4/4; Eq(4) partial")
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    for k,v in report.items():
        if isinstance(v,dict) and "total" in v:
            print(k,f'{v["before"]}/{v["total"]} -> {v["after"]}/{v["total"]}')
        elif isinstance(v,dict) and v.get("status"): print(k,v)
    assert report["directed_new_retest"]["after"]==3
    assert report["synthetic"]["after"]==12 and report["previous_4"]["after"]==4 and report["previous_2"]["after"]==2 and report["gat_gcn"]["after"]==3
    if "DMGCRL" in raw: assert report["dmgcrl"]["after"]==4
    if "GTAE" in raw: assert report["gtae"]["after"]==4
    h01=report["previous_4"]["cases"][0]
    assert h01["after_pass"] and any(r["needs_review"] and r["reconstruction"] for r in h01["after"])
if __name__=="__main__": main()
