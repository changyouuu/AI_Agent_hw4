"""v1.1 → v1.2; freeze v1.2 before checking new equations. Fixed SHA-256 sources."""
import argparse,json,hashlib,sys,platform
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import verify_v11_formulas as old
from baseline_hw4_v11_formulas import inspect_page as before
from formulas import inspect_page
old.baseline=before
SOURCE_HASHES={
 "SGC":"4931c982755617dbfebec28c5172131eb205603d5f022ac063ee047ef54e62f6",
 "MixHop":"10bfc2ad45e1dc770812a8318fcc677504cf2cfc21b8dcdfc710e7e8fde3638e",
 "GAT":"a7d811a44e1c65bf27da3a01859f23a8edbe33b8f96114b4b5066aedb078f284",
 "GCN":"a654f884db04a317b0f2414a83f2ba32a9f8442d29bcf1cb5f73f7af78a98070",
 "GIN":"a6ebf80c2790b8bac1fa378902993eae26020cc6d0d95e3964eea42b0c66a974",
 "APPNP":"317cf7bff134966af889c6eca6aff606a03d5857363f0b8221892a26151f1ecd",
 "GRAPHSAGE":"e1f354eb12011cde24af1eb500d72463fc971b09d26b55688c7f918a86e31ce8",
}
# New equations, same previously used papers; source crops inspected before running.
# Transcription keeps vector arrow glyphs and all three aligned lines in Eq(4).
FROZEN_NEW=[
 ("V12-U01","GAT",3,"(3)",615,700,"α_{ij}=exp(LeakyReLU(a⃗^{T}[Wh⃗_{i}∥Wh⃗_{j}]))/∑_{k∈N_{i}}exp(LeakyReLU(a⃗^{T}[Wh⃗_{i}∥Wh⃗_{k}]))"),
 ("V12-U02","APPNP",4,"(4)",422,505,"Z^{(0)}=H=f_{θ}(X),Z^{(k+1)}=(1−α)Ã̂Z^{(k)}+αH,Z^{(K)}=softmax((1−α)Ã̂Z^{(K−1)}+αH)"),
]
def main():
 p=argparse.ArgumentParser(description=__doc__)
 for name in SOURCE_HASHES:p.add_argument("--"+name.lower(),type=Path,required=True)
 p.add_argument("--output",type=Path,default=ROOT/"evaluation/v12-formulas-rerun.json")
 a=p.parse_args()
 raw={name:getattr(a,name.lower()).read_bytes() for name in SOURCE_HASHES}
 hashes={k:hashlib.sha256(v).hexdigest() for k,v in raw.items()}
 for name,hash_ in hashes.items():
  if hash_!=SOURCE_HASHES[name]:p.error(f"{name}: wrong PDF edition")
 report=dict(version="1.2",baseline="HW4 v1.1 formulas.py",python=platform.python_version(),pdfplumber=__import__("pdfplumber").__version__,source_hashes=hashes,scoring="fixed page/number/region and exact normalized reference; selected new equations are from previously used papers; not full paper accuracy",summary_audit=old.audit_history(),synthetic=old.synthetic(),previous_4=old.group(raw,old.CASES),previous_2=old.group(raw,old.FRESH_CASES),gat_gcn=old.group(raw,[(r["id"],r["paper"],r["page"],r["number"],*r["interval"],r["expected"]) for r in old.REAL],strict=True),gin_appnp=old.group(raw,old.DIRECTED_NEW),graphsage_directed=old.group(raw,old.FINAL_HOLDOUT),new_frozen_equations=old.group(raw,FROZEN_NEW))
 for row in report["graphsage_directed"]["cases"]:
  assert row["after_pass"] and row["crop_valid"]
  regions=[r for r in inspect_page(raw["GRAPHSAGE"],row["page"]) if r["number"]==row["number"]]
  assert any(r["kind"]=="編號原圖" for r in regions)
  assert all(r["needs_review"] for r in regions)
 report["graphsage_numbered_fallback_and_warning"]=True
 report["dmgcrl_gtae_original"]={"status":"not_retested","reason":"exact source files unavailable; historical scores not claimed as v1.2"}
 for k,v in report.items():
  if isinstance(v,dict) and "total" in v:
   print(k,f'{v["before"]}/{v["total"]} -> {v["after"]}/{v["total"]}')
   if k!="new_frozen_equations": assert v["after"]>=v["before"]
 assert report["graphsage_directed"]["after"]==2
 a.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
if __name__=="__main__":main()
