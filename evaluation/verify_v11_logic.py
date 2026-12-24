"""Focused regression tests for the HW4 audit, without real LLM inference."""
import io,json,sqlite3,sys,tempfile,time,unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError,URLError
from reportlab.pdfgen import canvas
from reportlab.lib.pdfencrypt import StandardEncryption
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from agents import Budget,Controller,History,TaskError,PDFProcessing,CloudModel,analysis_summary
from verify_demo import make_pdf,ModelFixture

def pdf(pages=1,encrypted=False,mixed=False):
    buf=io.BytesIO()
    cv=canvas.Canvas(buf,encrypt=StandardEncryption("test-password") if encrypted else None)
    for p in range(pages):
        if not mixed or p==0: cv.drawString(40,700,"This is a normal page with usable text for the parser.")
        cv.showPage()
    cv.save()
    return buf.getvalue()
def chunk(i,page,section,text,heading=False,method=False):
    return dict(id=i,page=page,top=50,bottom=70,section=section,text=text,heading=heading,method=method,formula=False)
DOC=dict(chunks=[
    chunk(1,1,"1. Introduction","Our paper describes a related method which takes original embeddings and learns new weights using our algorithm."),
    chunk(2,2,"2. Methods","2. Methods",True,True),
    chunk(3,2,"2. Methods","We normalized each measurement using the training set mean. We subtracted it from each measurement in order to avoid test leakage.",method=True),
    chunk(4,2,"2. Methods","We then multiply the normalized vector by a learned matrix to get the output feature representation.",method=True)])
class Double:
    def use(self,b,role,task):
        b.remaining(); assert b.calls<b.limit
        b.calls+=1; b.record(role,task,status="fixture")
class EmptyLocal(Double):
    def __init__(self): self.excerpts=[]
    def ask(self,role,task,instructions,data,budget):
        self.use(budget,role,task)
        assert task=="steps"
        ids={c["id"] for c in data["excerpts"]}; self.excerpts.append(ids)
        # If a fallback incorrectly searches p1, we manufacture an outside What.
        if 1 in ids: return {"steps":[dict(what={"id":1,"text":"使用嵌入學習權重"},why=None,how=None)]}
        return {"steps":[]}
class RepairedWhat(Double):
    def __init__(self): self.contexts=[]
    def ask(self,role,task,instructions,data,budget):
        self.use(budget,role,task)
        if task=="steps":
            return {"steps":[dict(what={"id":99,"text":"使用平均值進行正規化"},why={"id":3,"text":"避免資料洩漏"},how={"id":3,"text":"逐筆減去訓練集平均值"})]}
        if task=="repair_steps":
            return {"claims":{"0.what":{"id":4,"text":"透過矩陣乘法取得輸出特徵"}}}
        if task=="check_support":
            self.contexts.append(data)
            return {"supported":[k for k,v in data.items() if not (k.endswith((".why",".how")) and v.get("step_what")=="透過矩陣乘法取得輸出特徵")]}
        raise AssertionError(task)
class NoLocation(Double):
    def ask(self,role,task,instructions,data,budget):
        self.use(budget,role,task); assert task=="locate"; return {"locations":[]}
class Tests(unittest.TestCase):
    def test_01_invalid_pdf(self):
        for raw,msg in [(pdf(encrypted=True),"加密 PDF"),(pdf(51),"50 頁"),(b"not pdf","無法解析"),(b"x"*(30*1024*1024+1),"30 MB")]:
            with self.subTest(msg=msg), self.assertRaisesRegex(TaskError,msg): PDFProcessing().parse(raw,Budget(30,12))
    def test_02_mixed_scan(self):
        doc=PDFProcessing().parse(pdf(2,mixed=True),Budget(30,12))
        self.assertEqual(doc["page_count"],2)
        self.assertTrue(any("第 2 頁未擷取到文字" in w for w in doc["warnings"]))
    def test_03_specified_range_empty_retry(self):
        fixture=EmptyLocal(); b=Budget(30,12)
        r=Controller(fixture).analyze(DOC,b,allowed={2,3,4},retry=True)
        self.assertEqual(len(fixture.excerpts),2)
        self.assertTrue(all(v<={2,3,4} for v in fixture.excerpts))
        self.assertFalse(r["steps"] or r["needs_range"])
    def test_04_why_can_cross_range(self):
        doc=PDFProcessing().parse(make_pdf(1,"scope"),Budget(30,12))
        allowed={x["id"] for x in doc["chunks"] if x["page"]==2}
        b=Budget(30,12); result=Controller(ModelFixture()).analyze(doc,b,allowed=allowed,retry=True)
        self.assertEqual([result["steps"][0][k]["page"] for k in ("what","why","how")],[2,1,2])
    def test_05_repaired_what_revalidates(self):
        f=RepairedWhat(); b=Budget(30,12); r=Controller(f).analyze(DOC,b)
        self.assertEqual(r["steps"][0]["what"]["id"],4)
        self.assertIsNone(r["steps"][0]["why"])
        self.assertIsNone(r["steps"][0]["how"])
        self.assertEqual(set(f.contexts[-1]),{"0.why","0.how"})
        self.assertTrue(all(v["step_what"]=="透過矩陣乘法取得輸出特徵" for v in f.contexts[-1].values()))
    def test_06_repaired_what_budget_exhausted(self):
        f=RepairedWhat(); b=Budget(30,4); r=Controller(f).analyze(DOC,b)
        self.assertEqual(r["accepted_counts"],dict(what=1,why=0,how=0))
        self.assertEqual(b.calls,4); self.assertEqual(b.trace[-1]["tool"],"stop")
    def test_07_no_retry_after_budget(self):
        b=Budget(30,1); r=Controller(NoLocation()).analyze({"chunks":DOC["chunks"][:1]},b)
        self.assertFalse(r["needs_range"]); self.assertEqual(r["remaining_calls"],0)
        self.assertEqual(b.trace[-1]["tool"],"stop")
        b=Budget(-1,12); r=Controller(NoLocation()).analyze(DOC,b)
        self.assertFalse(r["needs_range"]); self.assertEqual(b.calls,0)
    def test_08_api_errors_and_invalid_json(self):
        model=CloudModel(model="qwen3:4b",key="local",endpoint="http://127.0.0.1:1",ollama=True)
        def error(code): return HTTPError("http://127.0.0.1:1",code,"fixture",{},None)
        def ask(b): model.ask("Verifier","check_support","check",{"0.what":{}},b)
        for code,limit,expected,regex in [(429,12,1,"速率受限"),(503,12,2,"重試一次"),(503,1,1,"呼叫上限")]:
            b=Budget(30,limit)
            with patch("agents.urlopen",side_effect=error(code)),self.assertRaisesRegex(TaskError,regex): ask(b)
            self.assertEqual(b.calls,expected)
        b=Budget(30,2)
        with patch("agents.urlopen",side_effect=[io.BytesIO(b'{"message":{"content":"invalid"}}'),io.BytesIO(b'{"message":{"content":"invalid"}}')]),self.assertRaisesRegex(TaskError,"JSON"):
            ask(b)
        self.assertEqual(b.calls,2)
    def test_09_atomic_history_reanalysis_delete(self):
        with tempfile.TemporaryDirectory() as temp:
            h=History(temp)
            def add(v):
                p=h.ingest(make_pdf(1,v),v+".pdf",Budget(30,12))
                return p,h.load(p)[0]
            def run(p,d):
                b=Budget(30,12); r=Controller(ModelFixture()).analyze(d,b)
                h.save_analysis(p,r,b); return r,b
            p,d=add("A"); q,e=add("B")
            r1,b1=run(p,d); rq,bq=run(q,e)
            b=Budget(30,6); answer=Controller(ModelFixture()).answer(d,r1,r1["steps"][0],"為什麼使用訓練集平均值？",b)
            h.save_answer(p,b1.id,0,"A question",answer,b)
            self.assertIn(b.id,dict(h.traces(p)))
            r2,b2=run(p,d)
            self.assertEqual(h.chat_records(p)[0][0],b1.id)
            self.assertEqual(len(h.analysis_runs(p)),2); self.assertEqual(h.load(p)[1],r2)
            self.assertEqual(h.load(q)[1],rq)
            with self.assertRaisesRegex(TaskError,"版本已變更"):
                h.save_answer(p,b1.id,0,"stale",answer,Budget(20,6))
            for result,budget in ((r1,b1),(r2,b2)):
                summary=analysis_summary(p,result)
                self.assertEqual(summary["accepted_counts"],dict(h.traces(p))[budget.id][-1]["accepted_counts"])
            # Fail the trace insert in the same transaction as analysis/chats.
            fail=Budget(30,12); new=Controller(ModelFixture()).analyze(d,fail)
            with h.connect() as db:
                db.execute("CREATE TRIGGER deny_trace BEFORE INSERT ON traces BEGIN SELECT RAISE(ABORT,'test trace failure'); END")
            with self.assertRaises(sqlite3.IntegrityError): h.save_analysis(p,new,fail)
            with self.assertRaises(sqlite3.IntegrityError): h.save_answer(p,b2.id,0,"rollback",answer,Budget(30,6))
            self.assertEqual(h.load(p)[1],r2)
            self.assertEqual(len(h.analysis_runs(p)),2); self.assertEqual(len(h.chat_records(p)),1)
            self.assertNotIn(fail.id,dict(h.traces(p)))
            with h.connect() as db:
                db.execute("DROP TRIGGER deny_trace")
                db.execute("CREATE TRIGGER deny_delete BEFORE DELETE ON papers BEGIN SELECT RAISE(ABORT,'test deletion failure'); END")
            with self.assertRaises(sqlite3.IntegrityError): h.delete(p)
            self.assertTrue((Path(temp)/(p+".pdf")).is_file()); self.assertEqual(h.load(p)[1],r2)
            self.assertEqual(len(h.analysis_runs(p)),2)
            with h.connect() as db: db.execute("DROP TRIGGER deny_delete")
            # Simulate pre-commit interruption: DB retains row, PDF is tombstone.
            source=Path(temp)/(p+".pdf"); tomb=Path(temp)/(".delete-"+p+".pdf")
            source.replace(tomb); h=History(temp); self.assertTrue(source.is_file()); self.assertFalse(tomb.exists())
            h.delete(p); self.assertFalse(source.exists()); self.assertFalse(h.traces(p) or h.chat_records(p) or h.analysis_runs(p))
            with self.assertRaises(TaskError): h.load(p)
            self.assertEqual(h.load(q)[1],rq)
            # Simulate post-commit interruption: tombstone without DB row is purged.
            tomb.write_bytes(b"fixture"); h=History(temp); self.assertFalse(tomb.exists())
            self.assertEqual(h.papers(),[(q,"B.pdf")])
    def test_10_legacy_migration(self):
        with tempfile.TemporaryDirectory() as temp:
            p="a"*64; raw=json.dumps(dict(steps=[],locations=[],needs_range=False))
            with closing(sqlite3.connect(Path(temp)/"history.sqlite3")) as db, db:
                db.execute("CREATE TABLE papers(id TEXT PRIMARY KEY,name TEXT,parsed TEXT,result TEXT)")
                db.execute("CREATE TABLE chats(paper TEXT,step INTEGER,question TEXT,answer TEXT)")
                db.execute("INSERT INTO papers VALUES(?,?,?,?)",(p,"old.pdf","{}",raw))
                db.execute("INSERT INTO chats VALUES(?,?,?,?)",(p,0,"old q",'{"claims":[],"limit":"old"}'))
            h=History(temp)
            self.assertEqual(h.analysis_runs(p)[0][0],"legacy-"+p)
            self.assertIsNone(h.chat_records(p)[0][0])
            self.assertEqual(h.load(p)[1],json.loads(raw))
    def test_11_failure_snapshot_is_committed(self):
        with tempfile.TemporaryDirectory() as temp:
            h=History(temp); p=h.ingest(make_pdf(1,"C"),"C.pdf",Budget(30,12)); d,_=h.load(p)
            b=Budget(-1,12); r=Controller(ModelFixture()).analyze(d,b)
            h.save_analysis(p,r,b)
            self.assertEqual(h.load(p)[1],r); self.assertEqual(dict(h.traces(p))[b.id][-1]["tool"],"stop")
if __name__=="__main__": unittest.main(verbosity=2)
