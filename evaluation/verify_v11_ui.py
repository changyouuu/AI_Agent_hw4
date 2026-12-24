"""Real Streamlit AppTest + real HTTP serialization against deterministic local Ollama-compatible fixture.
Not a real Ollama inference, GPU/CPU model benchmark or Podman test.
"""
import argparse,json,os,sys,tempfile,threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from streamlit.testing.v1 import AppTest
from agents import Budget,History
from verify_demo import ModelFixture,make_pdf
calls=[]
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def send(self,data):
        value=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(200); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(value))); self.end_headers(); self.wfile.write(value)
    def do_GET(self):
        assert self.path=="/api/tags"
        self.send(dict(models=[dict(name="qwen3:4b"),dict(name="test:cloud"),dict(name="other",remote_host="https://example.invalid")]))
    def do_POST(self):
        assert self.path=="/api/chat"
        payload=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert payload["model"]=="qwen3:4b" and not payload["stream"] and not payload["think"]
        assert payload["options"]["temperature"]==0
        properties=payload["format"]["properties"]
        task=("check_support" if "supported" in properties else "locate" if "locations" in properties else
              "steps" if "steps" in properties else "answer" if "complete" in properties else "repair_steps")
        data=json.loads(payload["messages"][1]["content"])
        calls.append(task)
        reply=ModelFixture().ask("fixture",task,"",data,Budget(20,3))
        self.send(dict(message=dict(content=json.dumps(reply,ensure_ascii=False)),prompt_eval_count=12,eval_count=7))
def button(at,label): return next(b for b in at.button if b.label==label)
def run(at):
    at.run(timeout=60); assert not at.exception,[x.message for x in at.exception]; return at
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,default=ROOT/"evaluation/v11-ui-rerun.json")
    args=parser.parse_args()
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
    try:
        with tempfile.TemporaryDirectory() as temp:
            os.environ["PAPER_DATA_DIR"]=temp
            os.environ["OLLAMA_URL"]=f"http://127.0.0.1:{server.server_port}"
            h=History(temp)
            a=h.ingest(make_pdf(1,"UI-A"),"A.pdf",Budget(30,2))
            b=h.ingest(make_pdf(2,"UI-B"),"B.pdf",Budget(30,2))
            at=run(AppTest.from_file(str(ROOT/"app.py")))
            model=next(x for x in at.selectbox if x.label=="本機模型")
            assert model.options==["qwen3:4b"]
            at.selectbox(key="paper_choice").select(a); run(at)
            button(at,"分析研究方法").click(); run(at)
            assert [m.value for m in at.metric]==["1","1","1"]
            r1=h.load(a)[1]; assert r1["model"]=="qwen3:4b"
            assert dict(h.traces(a))[r1["analysis_task_id"]][-1]["accepted_counts"]==r1["accepted_counts"]
            next(t for t in at.text_input if t.label=="問題").input("為什麼使用訓練集平均值？")
            button(at,"送出").click(); run(at)
            assert h.chat_records(a)[0][0]==r1["analysis_task_id"]
            assert len(at.chat_message)==2
            button(at,"以目前模型重新分析").click(); run(at)
            r2=h.load(a)[1]
            assert r1["analysis_task_id"]!=r2["analysis_task_id"]
            assert len(h.analysis_runs(a))==2 and len(h.chat_records(a))==1
            assert any(e.label=="先前分析快照" for e in at.expander)
            assert any(e.label=="歷史分析的追問（不作為目前步驟證據）" for e in at.expander)
            next(x for x in at.radio if x.label=="檢視").set_value("原文閱讀"); run(at)
            next(x for x in at.radio if x.label=="檢視").set_value("公式與原頁"); run(at)
            assert next(x for x in at.toggle if x.label=="整篇公式索引").value
            next(x for x in at.radio if x.label=="檢視").set_value("方法分析"); run(at)
            at.selectbox(key="paper_choice").select(b); run(at)
            assert not at.metric and not at.chat_message and h.load(b)[1] is None
            assert button(at,"刪除論文及相關資料").disabled
            at.selectbox(key="paper_choice").select(a); run(at)
            assert button(at,"刪除論文及相關資料").disabled
            at.checkbox(key=f"delete-confirm-{a}").check(); run(at)
            assert not button(at,"刪除論文及相關資料").disabled
            button(at,"刪除論文及相關資料").click(); run(at)
            assert not (Path(temp)/(a+".pdf")).exists()
            assert len(h.papers())==1 and h.papers()[0][0]==b
            assert not h.chat_records(a) and not h.traces(a) and not h.analysis_runs(a)
            at=run(AppTest.from_file(str(ROOT/"app.py")))
            assert at.selectbox(key="paper_choice").value==b
            # Actual import action, formula and page preview when Ollama offline.
            os.environ["OLLAMA_URL"]="http://127.0.0.1:1"
            at=run(AppTest.from_file(str(ROOT/"app.py")))
            assert button(at,"分析研究方法").disabled
            button(at,"開啟範例論文").click(); run(at)
            assert len(h.papers())==2
            next(x for x in at.radio if x.label=="檢視").set_value("公式與原頁"); run(at)
            assert not at.error
            next(x for x in at.radio if x.label=="檢視").set_value("原文閱讀"); run(at)
            assert not at.error
        result=dict(status="pass",streamlit=__import__("streamlit").__version__,mode="Streamlit AppTest + local HTTP fixture; not real model/Podman",http_tasks=calls,checks=["local-only model list","analyze/metrics/trace","follow-up","reanalysis and history","original/ formula view","two-paper isolation","confirmation/deletion","restart","offline sample import and original/formula view"])
        args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print("PASS: real Streamlit widgets + HTTP fixture:",len(calls),"requests;",len(result["checks"]),"checks")
    finally:
        server.shutdown();server.server_close()
if __name__=="__main__":main()
