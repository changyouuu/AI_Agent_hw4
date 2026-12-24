"""Fault injection regression for all v1.2 audit findings; no actual model inference."""
import io,json,hashlib,sys,tempfile,time,sqlite3,unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from http.client import IncompleteRead
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from agents import Budget,CloudModel,Controller,EvidenceVerification,History,PDFProcessing,TaskError,chinese_statement,ANALYSIS_VERSION
from verify_demo import ModelFixture,make_pdf
from verify_v11_logic import DOC,pdf

class WrongStepModel:
    def __init__(self):self.checks=[]
    def ask(self,role,task,instructions,data,budget):
        budget.remaining();budget.calls+=1; budget.record(role,task,status="fixture")
        if task=="answer":
            return {"complete":True,"claims":[{"id":3,"text":"為了避免測試資料洩漏"}],"search_terms":""}
        if task=="check_support":
            self.checks.append(data)
            # This deliberately permissive verifier rejects unrelated
            # evidence only when the controller supplies the selected step.
            return {"supported":[k for k,v in data.items() if "selected_step" not in v or "矩陣乘法" not in v["selected_step"]]}
        raise AssertionError(task)

class Tests(unittest.TestCase):
    def model(self):
        return CloudModel(model="qwen3:4b",key="ollama",endpoint="http://127.0.0.1:1",ollama=True)
    def ask(self,b):
        return self.model().ask("Verifier","check_support","check",{"0.what":{}},b)
    def test_01_invalid_http_envelope(self):
        for value in (b'[]',b'null',b'42',b'{"message":null}'):
            with self.subTest(value=value):
                b=Budget(20,3)
                with patch("agents.urlopen",side_effect=[io.BytesIO(value),io.BytesIO(value)]),self.assertRaisesRegex(TaskError,"JSON"):
                    self.ask(b)
                self.assertEqual(b.calls,2)
                self.assertEqual([e["status"] for e in b.trace],["invalid_json"]*2)
    def test_02_truncated_http_body(self):
        b=Budget(20,3)
        with patch("agents.urlopen",side_effect=[IncompleteRead(b"{}",100),IncompleteRead(b"",50)]),self.assertRaisesRegex(TaskError,"重試一次"):
            self.ask(b)
        self.assertEqual(b.calls,2);self.assertTrue(all(e["status"]=="connection_error" for e in b.trace))
    def test_03_retry_then_valid(self):
        b=Budget(20,3)
        good=io.BytesIO(json.dumps({"message":{"content":json.dumps({"supported":[]})}}).encode())
        with patch("agents.urlopen",side_effect=[io.BytesIO(b'null'),good]):
            self.assertEqual(self.ask(b),{"supported":[]})
        self.assertEqual(b.calls,2)
    def test_04_step_context(self):
        source=DOC["chunks"][3]; what=dict(source,text="透過矩陣乘法取得輸出特徵",quote=source["text"])
        result={"locations":[dict(DOC["chunks"][1],quote="2. Methods")],"analysis_task_id":"selected"}
        step={"what":what,"why":None,"how":None};f=WrongStepModel();b=Budget(30,6)
        result=Controller(f).answer(DOC,result,step,"為什麼這樣做？",b)
        self.assertTrue(f.checks)
        self.assertTrue(all(c["selected_step"]==what["text"] for group in f.checks for c in group.values()))
        self.assertFalse(result["claims"]);self.assertTrue(result["limit"])
        self.assertEqual(b.trace[0]["analysis_task_id"],"selected")
        self.assertEqual(b.trace[-1]["tool"],"stop")
    def test_05_traditional_output(self):
        simplified="使用训练集平均值进行归一化"
        self.assertFalse(chinese_statement(simplified))
        chunk=DOC["chunks"][2];b=Budget(20,4)
        res=EvidenceVerification(ModelFixture()).verify({"0.what":{"id":chunk["id"],"text":simplified}},[chunk],b)
        self.assertTrue(chinese_statement(res["0.what"]["text"]))
        self.assertEqual(res["0.what"]["quote"],chunk["text"])
        self.assertTrue(any(e["tool"]=="normalize_traditional" for e in b.trace))
    def test_06_last_page_deadline(self):
        original=PDFProcessing.blocks
        def slow(page):
            time.sleep(.25);return original(page)
        with patch.object(PDFProcessing,"blocks",staticmethod(slow)),self.assertRaisesRegex(TaskError,"時間上限"):
            PDFProcessing().parse(pdf(1),Budget(.1,12))
    def test_07_failed_import_rollback(self):
        raw=make_pdf(1,"rollback")
        with tempfile.TemporaryDirectory() as tmp:
            h=History(tmp)
            for table in ("papers","traces"):
                with h.connect() as db:db.execute(f"CREATE TRIGGER deny BEFORE INSERT ON {table} BEGIN SELECT RAISE(ABORT,'fault'); END")
                with self.assertRaises(sqlite3.Error):
                    h.ingest(raw,"a.pdf",Budget(30,12),persist_trace=True)
                self.assertEqual(h.papers(),[])
                self.assertEqual(list(Path(tmp).glob("*.pdf")),[])
                self.assertFalse(list(Path(tmp).glob(".import-*")))
                with h.connect() as db:db.execute("DROP TRIGGER deny")
            b=Budget(30,12);p=h.ingest(raw,"a.pdf",b,persist_trace=True)
            self.assertEqual(h.read_pdf(p),raw);self.assertIn(b.id,dict(h.traces(p)))
    def test_08_interrupted_import_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            h=History(tmp);root=Path(tmp);raw=make_pdf(1,"pending");p=hashlib.sha256(raw).hexdigest()
            # Crash before commit: the owned import is removed.
            path=root/(p+".pdf");path.write_bytes(raw)
            marker=root/(".import-"+p+".pending");marker.touch()
            staging=root/(".import-"+p+"-"+"a"*32+".tmp");staging.write_bytes(raw)
            h=History(tmp);self.assertFalse(path.exists() or marker.exists() or staging.exists())
            # Crash after commit: keep the original.
            pid=h.ingest(raw,"a.pdf",Budget(30,12));marker.touch()
            h=History(tmp);self.assertEqual(h.read_pdf(pid),raw);self.assertFalse(marker.exists())
            # Unowned legacy orphan is preserved in recovery; unrelated file is untouched.
            other=make_pdf(1,"legacy");q=hashlib.sha256(other).hexdigest();(root/(q+".pdf")).write_bytes(other)
            (root/"personal.pdf").write_bytes(other)
            h=History(tmp)
            self.assertEqual((root/"recovery"/(q+".pdf")).read_bytes(),other)
            self.assertTrue((root/"personal.pdf").exists())
    def test_09_corrupt_or_missing_pdf_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            h=History(tmp);raw=make_pdf(1,"source");p=h.ingest(raw,"source.pdf",Budget(30,12));d,_=h.load(p)
            b=Budget(30,12);r=Controller(ModelFixture()).analyze(d,b);h.save_analysis(p,r,b)
            path=Path(tmp)/(p+".pdf")
            for corrupt in (True,False):
                if corrupt:path.write_bytes(b"damaged")
                else:path.unlink()
                with self.assertRaises(TaskError):h.read_pdf(p)
                b=Budget(30,12);self.assertEqual(h.ingest(raw,"source.pdf",b,persist_trace=True),p)
                self.assertEqual(h.read_pdf(p),raw);self.assertEqual(h.load(p)[1],r)
                self.assertTrue(any(e["tool"]=="restore_pdf" for e in b.trace))
            self.assertEqual(len(h.papers()),1)
    def test_10_chat_trace_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            h=History(tmp);p=h.ingest(make_pdf(1,"chat"),"a.pdf",Budget(30,12));d,_=h.load(p)
            b=Budget(30,12);c=Controller(ModelFixture());r=c.analyze(d,b);h.save_analysis(p,r,b)
            self.assertEqual(r["analysis_version"],ANALYSIS_VERSION)
            q="為什麼使用訓練集平均值？";ids=[]
            for _ in range(2):
                a=Budget(30,6);ans=c.answer(d,r,r["steps"][0],q,a);h.save_answer(p,b.id,0,q,ans,a);ids.append(a.id)
            rows=h.chat_records_with_trace(p);self.assertEqual([row[-1] for row in rows],ids)
            traces=dict(h.traces(p))
            for id in ids:
                self.assertEqual(traces[id][0]["analysis_task_id"],b.id)
                self.assertEqual(traces[id][0]["question"],q)
            self.assertEqual(len(History(tmp).chat_records_with_trace(p)),2)
    def test_11_v11_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"history.sqlite3"
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("CREATE TABLE chats(paper TEXT,step INTEGER,question TEXT,answer TEXT,analysis_task TEXT)")
                db.execute("INSERT INTO chats VALUES(?,?,?,?,?)",("a"*64,0,"old",json.dumps({"claims":[],"limit":"old"}),"oldtask"))
            h=History(tmp);row=h.chat_records_with_trace("a"*64)[0]
            self.assertEqual(row[0],"oldtask");self.assertIsNone(row[-1])
    def test_12_failed_import_trace_does_not_create_paper(self):
        with tempfile.TemporaryDirectory() as tmp:
            h=History(tmp);b=Budget(30,12)
            with self.assertRaises(TaskError):h.ingest(b"not pdf","invalid.pdf",b,persist_trace=True)
            b.record("Controller","stop",reason="invalid")
            h.save_trace(None,b)
            self.assertEqual(h.papers(),[]);self.assertEqual(h.traces(None)[0][0],b.id)

if __name__=="__main__":unittest.main(verbosity=2)
