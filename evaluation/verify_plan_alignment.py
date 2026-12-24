"""Regression for HW1's Chinese explanations and method-evidence gate."""
import sys
from io import BytesIO
from pathlib import Path
from reportlab.pdfgen import canvas

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agents import Budget, EvidenceVerification, PDFProcessing, method_heading

class VerifierDouble:
    def ask(self, role, action, instructions, candidates, budget):
        assert set(candidates) == {"0.what"}
        assert action == "check_support"
        return {"supported": list(candidates)}

source = dict(id=1,page=3,section="III. METHODOLOGY",
              text="The encoder combines descriptors into a graph representation.",formula=False)
results = dict(id=2,page=13,section="V. ANALYSIS OF RESULTS",
               text="The reported score increased by two points.",formula=False)
caption = dict(id=3,page=3,section="III. METHODOLOGY",
               text="TABLE XI COMPARISON OF METHODS",formula=False)
placeholder = dict(source, id=4, text="The second half of the packet placeholder is filled.")
b = Budget(30,2)
verified = EvidenceVerification(VerifierDouble()).verify({
    "0.what": {"id":1,"text":"編碼器將描述特徵合成圖表示。"},
    "1.what": {"id":1,"text":"The encoder combines descriptors."},
    "2.what": {"id":2,"text":"模型的測試表現有所提升。"},
    "3.what": {"id":3,"text":"表中比較多種模型方法。"},
    "0.why": {"id":1,"text":"作者為了增加效率。"},
    "4.what": {"id":4,"text":"將資料包分為兩半。"},
    "5.what": {"id":1,"text":"計算時序向量 (cid:88)。"},
}, [source, results, caption, placeholder], b)
assert list(verified) == ["0.what"]
assert verified["0.what"]["quote"] == source["text"] and verified["0.what"]["page"] == 3
assert [e["status"] for e in b.trace if "status" in e] == [
    "no_chinese_explanation", "non_method_source", "non_method_source", "no_explicit_reason_marker",
    "input_representation_mismatch", "unresolved_pdf_glyph",
]
assert method_heading("III. METHODOLOGY")
assert method_heading("IV. THE PROPOSED FRAMEWORK: MODEL-X")
assert not method_heading("II. RELATED WORK ON CONTRASTIVE LEARNING")
assert not method_heading("Method: Our approach considers this example")
stream = BytesIO()
pdf = canvas.Canvas(stream)
pdf.setFont("Helvetica", 10)
pdf.drawCentredString(300, 730, "IV. GRAPH CONTRASTIVE")
pdf.drawCentredString(300, 718, "LEARNING")
pdf.drawString(60, 696, "The method draws pairs from the graph.")
pdf.drawCentredString(300, 666, "V. EXPERIMENTS")
pdf.drawString(60, 644, "The experiments compare several datasets.")
pdf.save()
chunks = PDFProcessing().parse(stream.getvalue(), Budget(30, 2))["chunks"]
assert chunks[0]["text"] == "IV. GRAPH CONTRASTIVE LEARNING"
assert chunks[0]["heading"] and chunks[1]["method"] and not chunks[-1]["method"]
print("PASS: Chinese prose, PDF evidence, methodology scope, and explicit Why gates")
