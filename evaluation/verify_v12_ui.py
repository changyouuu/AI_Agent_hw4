"""Actual Streamlit AppTest using controlled local HTTP service and local disk.
No real Ollama inference. Optional public GraphSAGE source exercises formula search.
"""
import argparse,hashlib,json,os,sys,tempfile,threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from streamlit.testing.v1 import AppTest
from agents import Budget,History
from verify_demo import ModelFixture,make_pdf
from verify_v12_formulas import SOURCE_HASHES
checks=[];events=[]
class Handler(BaseHTTPRequestHandler):
    mode="bad"
    def log_message(self,*_):pass
    def send(self,data):
        val=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(200);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(val)));self.end_headers();self.wfile.write(val)
    def do_GET(self):self.send({"models":[{"name":"qwen3:4b"}]})
    def do_POST(self):
        payload=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.mode=="bad":
            events.append("invalid_envelope")
            self.send([]);return
        prop=payload["format"]["properties"]
        task=("check_support" if "supported" in prop else "locate" if "locations" in prop else "steps" if "steps" in prop else "answer" if "complete" in prop else "repair_steps")
        data=json.loads(payload["messages"][1]["content"])
        if task=="check_support":
            for c in data.values():
                if "question" in c:assert c.get("selected_step");events.append("selected_step_checked")
        events.append(task)
        self.send({"message":{"content":json.dumps(ModelFixture().ask("fixture",task,"",data,Budget(30,4)),ensure_ascii=False)}})
def run(at):
    at.run(timeout=60);assert not at.exception,[e.message for e in at.exception];return at
def button(at,label):return next(x for x in at.button if x.label==label)
def main():
    p=argparse.ArgumentParser();p.add_argument("--graphsage",type=Path);p.add_argument("--output",type=Path,default=ROOT/"evaluation/v12-ui-rerun.json");a=p.parse_args()
    s=ThreadingHTTPServer(("127.0.0.1",0),Handler);threading.Thread(target=s.serve_forever,daemon=True).start()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["PAPER_DATA_DIR"]=tmp;os.environ["OLLAMA_URL"]=f"http://127.0.0.1:{s.server_port}"
            h=History(tmp);paper=h.ingest(make_pdf(1,"UI-fault"),"fault.pdf",Budget(30,12),persist_trace=True)
            at=run(AppTest.from_file(str(ROOT/"app.py")))
            button(at,"分析研究方法").click();run(at)
            r=h.load(paper)[1];assert r["steps"]==[] and r["issues"]
            trace=dict(h.traces(paper))[r["analysis_task_id"]]
            assert trace[-1]["tool"]=="stop" and sum(e.get("status")=="invalid_json" for e in trace)==2
            assert events.count("invalid_envelope")==2
            checks.append("invalid HTTP envelope: no UI crash, failure trace committed")
            Handler.mode="good";button(at,"重新擷取並分析").click();run(at)
            assert [m.value for m in at.metric]==["1","1","1"]
            q=next(x for x in at.text_input if x.label=="問題");q.input("為什麼使用訓練集平均值？")
            button(at,"送出").click();run(at)
            chat=h.chat_records_with_trace(paper)[0];assert chat[-1] in dict(h.traces(paper))
            assert "selected_step_checked" in events
            assert any("追問任務" in x.value for x in at.caption)
            checks.append("real HTTP verification payload contains selected step; chat trace linked")
            button(at,"開啟範例論文").click();run(at)
            raw=(ROOT/"sample.pdf").read_bytes();pid=hashlib.sha256(raw).hexdigest();assert h.read_pdf(pid)==raw
            (Path(tmp)/(pid+".pdf")).write_bytes(b"corruption");run(at)
            assert any("雜湊" in e.value for e in at.error)
            button(at,"開啟範例論文").click();run(at)
            assert h.read_pdf(pid)==raw and not at.error
            assert any(any(e.get("tool")=="restore_pdf" for e in tr) for _,tr in h.traces(pid))
            checks.append("sample PDF corruption detected and re-import restores verified bytes")
            if a.graphsage:
                original=a.graphsage.read_bytes();assert hashlib.sha256(original).hexdigest()==SOURCE_HASHES["GRAPHSAGE"]
                g=h.ingest(original,"GraphSAGE.pdf",Budget(30,12),persist_trace=True)
                run(at);at.selectbox(key="paper_choice").select(g);run(at)
                next(x for x in at.radio if x.label=="檢視").set_value("公式與原頁");run(at)
                next(x for x in at.text_input if x.label=="搜尋公式或公式編號").input("(2)");run(at)
                combo=next(x for x in at.selectbox if x.label=="公式候選")
                indices=[i for i,label in enumerate(combo.options) if "第 5 頁" in label and "結構重建" in label]
                assert indices,combo.options
                combo.select(indices[0]);run(at)
                assert not at.error and any("結構重建候選" in x.value for x in at.caption)
                checks.append("GraphSAGE Eq(2) search exposes reconstruction and original crop")
        a.output.write_text(json.dumps(dict(status="pass",mode="Streamlit AppTest + actual local HTTP fixture; not real LLM",checks=checks,http_events=events),ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print("PASS",len(checks),"v1.2 UI checks",checks)
    finally:s.shutdown();s.server_close()
if __name__=="__main__":main()
