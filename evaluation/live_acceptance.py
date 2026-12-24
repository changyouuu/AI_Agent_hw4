"""Run actual local Ollama on 4–6 distinct PDFs; no fixture fallback.
Records evidence and creates a manual scoring sheet, not automatic accuracy.
"""
import argparse,csv,hashlib,json,sys,time,platform
from pathlib import Path
from urllib.request import urlopen
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from agents import Budget,CloudModel,Controller,History,analysis_summary,TaskError
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("pdfs",type=Path,nargs="+"); p.add_argument("--model",default="qwen3:4b")
    p.add_argument("--endpoint",default="http://127.0.0.1:11434")
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args(); endpoint=a.endpoint.rstrip("/")
    if not 4<=len(a.pdfs)<=6: p.error("Provide 4–6 independently selected PDFs")
    if urlsplit(endpoint).hostname not in {"127.0.0.1","localhost","::1","paperlens-ollama"}: p.error("Local service only")
    with urlopen(endpoint+"/api/tags",timeout=5) as r: tags=json.load(r)
    models=[m for m in tags["models"] if m["name"]==a.model and not m.get("remote_host") and not a.model.endswith(("-cloud",":cloud"))]
    if not models: p.error("Selected local model not present")
    files=[(f,f.read_bytes()) for f in a.pdfs]
    if len({hashlib.sha256(raw).hexdigest() for _,raw in files})!=len(files): p.error("Distinct PDFs required")
    a.output.mkdir(parents=True,exist_ok=False)
    h=History(a.output/"data")
    controller=Controller(CloudModel(model=a.model,key="ollama",endpoint=endpoint,ollama=True))
    outcomes=[]; labels=[]
    for path,raw in files:
        started=time.perf_counter(); imp=Budget(120,12)
        try:
            pid=h.ingest(raw,path.name,imp,persist_trace=True)
            doc,_=h.load(pid); b=Budget(600,12)
            result=controller.analyze(doc,b); h.save_analysis(pid,result,b)
            outcomes.append(dict(file=path.name,paper=pid,summary=analysis_summary(pid,result),issues=result["issues"],calls=b.calls,analysis_seconds=b.trace[-1]["elapsed_s"],total_seconds=round(time.perf_counter()-started,3),manual_review="pending",needs_range=result["needs_range"]))
            for suffix,value in (("-analysis.json",result),("-trace.json",b.trace)):
                (a.output/(pid+suffix)).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf-8")
            for i,step in enumerate(result["steps"],1):
                for field,c in step.items():
                    if c: labels.append([pid,i,field,c["text"],c["page"],c["id"],c["quote"],"","","",""])
        except TaskError as exc:
            outcomes.append(dict(file=path.name,paper=hashlib.sha256(raw).hexdigest(),error=str(exc),manual_review="pending"))
    with (a.output/"manual-claims.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f);w.writerow(["paper_sha256","step","field","statement","pdf_page","fragment","source_quote","page_correct_0_or_1","quote_correct_0_or_1","semantic_support_0_or_1","notes"]);w.writerows(labels)
    report=dict(model=a.model,model_digest=models[0].get("digest"),python=platform.python_version(),system=platform.platform(),cases=outcomes,human_scores=None,status="actual local execution; human labels pending")
    (a.output/"live-results.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print("Local runs recorded:",len(outcomes),"; human labels still required.")
if __name__=="__main__":main()
