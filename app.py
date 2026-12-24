import json
import os
import re
import sqlite3
from collections import Counter
from pathlib import Path
from http.client import HTTPException
from urllib.error import URLError
from urllib.request import urlopen

import streamlit as st
from pdfplumber.utils.exceptions import PdfminerException
from pdfminer.pdfexceptions import PDFException

from agents import (
    ANALYSIS_VERSION, Budget, CloudModel, Controller, History, MISSING,
    accepted_counts, analysis_summary,
    PARSE_VERSION, PDFProcessing, TaskError,
)
from formulas import index_formulas, inspect_page, page_count


st.set_page_config(page_title="論文方法工作台", layout="wide")
st.title("論文方法工作台")
st.caption("PaperLens｜繁中方法摘要與公式原頁核對")
try:
    history = History(os.getenv("PAPER_DATA_DIR", "data"))
except (OSError, sqlite3.Error, ValueError) as error:
    st.error(f"無法開啟歷史資料：{error}")
    st.stop()
ANALYSIS_SECONDS = 600
state = st.session_state
ollama = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")


@st.cache_data(ttl=15, max_entries=4, show_spinner=False)
def installed_models(endpoint):
    try:
        with urlopen(f"{endpoint}/api/tags", timeout=2) as response:
            payload = json.load(response)
    except (URLError, OSError, ValueError, HTTPException):
        return None
    if not isinstance(payload, dict) or not isinstance(payload.get("models"), list):
        return None
    return [model["name"] for model in payload.get("models", [])
            if isinstance(model, dict) and isinstance(model.get("name"), str)
            and not model["name"].endswith(("-cloud", ":cloud"))
            and not model.get("remote_host")]


with st.sidebar:
    st.header("Ollama")
    if st.button("重新檢查連線"):
        installed_models.clear()
    models = installed_models(ollama)
    if models is None:
        st.warning("連不到 Ollama。請開啟 Ollama，再重新檢查。")
    elif not models:
        st.info("尚未安裝本機模型。可在 PowerShell 執行下方指令。")
        st.code("ollama pull qwen3:4b", language="powershell")
    model = st.selectbox("本機模型", sorted(models or [], key=lambda name: (name != "qwen3:4b", name)),
                         placeholder="等候本機模型")
    st.caption("PDF 和歷史紀錄保存在這份專案中。")
    if (history.root / "recovery").is_dir() and any((history.root / "recovery").glob("*.pdf")):
        st.warning("發現舊版未登記 PDF，已移至資料夾 recovery 保留，請核對後自行處理。")

controller = (Controller(CloudModel(model=model, key="ollama", endpoint=ollama, ollama=True))
              if model else None)


def evidence(claim):
    st.write(claim["text"])
    st.caption(f'PDF 第 {claim["page"]} 頁 · {claim["section"]} · 距頁頂 {claim["top"]} pt')
    st.text(claim["quote"])


def save_import_trace(paper, budget):
    try:
        history.save_trace(paper, budget)
    except (TaskError, OSError, sqlite3.Error) as error:
        st.error(f"無法保存匯入紀錄：{error}")


def commit_analysis(paper, document, budget, *, allowed=None, hint="", retry=False):
    # Controller always returns a stopped or wait-for-range snapshot, even
    # on model failures. Store it with its trace in one SQLite transaction.
    result = controller.analyze(document, budget, allowed=allowed, hint=hint, retry=retry)
    history.save_analysis(paper, result, budget, parsed=document)
    return result


def clear_paper_ui(paper):
    for key in list(state):
        if paper in str(key) or key == "paper_choice":
            state.pop(key, None)
    cached_formula_page.clear()
    cached_page_text.clear()
    cached_index.clear()


def report_markdown(name, steps):
    lines = [f"# {name}", ""]
    for index, step in enumerate(steps, 1):
        lines.extend((f"## 步驟 {index}", ""))
        for label, claim in step.items():
            lines.extend((f"### {label.title()}", ""))
            if claim:
                lines.extend((claim["text"], "",
                              f'> {claim["quote"]}', "",
                              f'出處：PDF 第 {claim["page"]} 頁 · {claim["section"]}', ""))
            else:
                lines.extend((MISSING, ""))
    return "\n".join(lines)


@st.cache_data(max_entries=32, show_spinner=False)
def cached_formula_page(raw, page, region=None, *, render=False):
    return inspect_page(raw, page, region, render=render)


@st.cache_data(max_entries=8, show_spinner="掃描每一頁的公式候選…")
def cached_index(raw):
    return index_formulas(raw)


@st.cache_data(max_entries=32, show_spinner=False)
def cached_page_text(raw, number):
    return PDFProcessing().read_page(raw, number)


def reading_view(paper, document):
    number = st.number_input("PDF 頁碼", 1, document["page_count"], 1, key=f"reading-page-{paper}")
    try:
        raw = history.read_pdf(paper)
        blocks, columns = cached_page_text(raw, number)
        text_column, source_column = st.columns(2)
        text_column.caption(f"原文 · {columns} 欄 · 依閱讀順序")
        if blocks:
            text_column.text_area("擷取原文", "\n\n".join(block[2] for block in blocks),
                                  height=600, key=f"reading-text-{paper}-{number}")
        else:
            text_column.info("這一頁沒有可擷取的文字。請查看右側 PDF 原頁。")
        source_column.image(cached_formula_page(raw, number, render=True), caption=f"PDF 第 {number} 頁")
    except (TaskError, OSError, ValueError, RuntimeError, PdfminerException, PDFException) as error:
        st.error(f"無法開啟 PDF 頁面：{error}")


def formula_view(paper, document):
    with st.container():
        path = history.root / f"{paper}.pdf"
        try:
            raw = history.read_pdf(paper)
            count = document.get("page_count") or page_count(raw)
            if st.toggle("整篇公式索引", value=True, key=f"formula-index-{paper}"):
                indexed = cached_index(raw)
                search = st.text_input("搜尋公式或公式編號", key=f"formula-search-{paper}").strip().casefold()
                matches = [(number, region) for number, regions in indexed.items() for region in regions
                           if search in f'{region["number"]} {region.get("equation", region["text"])}'.casefold()]
                if search:
                    matches.sort(key=lambda item: (item[0], not bool(item[1].get("reconstruction")),
                                                   item[1]["box"][1]))
                choice = st.selectbox(
                    "公式候選", range(len(matches)), index=None, placeholder="選擇公式，或改看指定頁碼",
                    format_func=lambda i: f'第 {matches[i][0]} 頁 · {matches[i][1]["number"]} '
                    f'{("結構重建" if matches[i][1].get("reconstruction") else matches[i][1]["kind"])} · {matches[i][1]["text"][:90]}',
                    key=f"formula-match-{paper}-{search}",
                )
                if choice is None:
                    number, region = None, None
                else:
                    number, region = matches[choice]
                if not matches:
                    st.info("找不到相符候選。你可以用下方 PDF 頁碼查看原圖。")
            else:
                number, region = None, None
            if number is None:
                number = st.number_input("PDF 頁碼", min_value=1, max_value=count, step=1,
                                         key=f"formula-page-{paper}")
                regions = cached_formula_page(raw, number)
            else:
                regions = []
            if region is None and regions:
                selected = st.selectbox(
                    "檢視範圍", range(len(regions) + 1),
                    format_func=lambda i: "整頁原圖" if i == 0 else
                    f'{regions[i - 1]["number"]} {regions[i - 1]["text"][:90]}'.strip(),
                    key=f"formula-region-{paper}-{number}",
                )
                region = regions[selected - 1] if selected else None
            if region:
                extracted, original = st.columns(2)
                extracted.caption(f'{region["kind"]} {region["number"]} · 請以原圖核對結構')
                if region.get("reconstruction"):
                    extracted.caption("結構重建候選：須與原圖人工核對。")
                if region["kind"] == "編號原圖":
                    extracted.info("這個公式可從原圖核對。若公式跨行，可勾選顯示整頁。")
                elif region.get("needs_review"):
                    extracted.warning("擷取文字可能缺少字形或二維結構。請以右側原圖核對。")
                if region["kind"] != "編號原圖":
                    extracted.code(region.get("equation", region["text"]), language=None)
                full = extracted.checkbox("顯示整頁", key=f"formula-full-{paper}")
                preview = cached_formula_page(raw, number, None if full else
                                              region.get("equation_box", region["box"]), render=True)
                original.image(preview, caption=f"PDF 第 {number} 頁")
            else:
                st.image(cached_formula_page(raw, number, render=True), caption=f"PDF 第 {number} 頁")
        except (TaskError, OSError, ValueError, RuntimeError, PdfminerException, PDFException) as error:
            st.error(f"無法顯示公式或原頁：{error}")


with st.sidebar:
    upload = st.file_uploader("新增英文論文 PDF", type="pdf", help="最多 30 MB、50 頁")
    add_pdf = st.button("匯入論文", disabled=upload is None, type="primary")
    sample = st.button("開啟範例論文")
if add_pdf or sample:
    budget = Budget(300, 12)
    paper = None
    try:
        with st.spinner("解析 PDF 中…"):
            if sample:
                sample_path = Path(__file__).with_name("sample.pdf")
                paper = history.ingest(sample_path.read_bytes(), "範例論文.pdf", budget, persist_trace=True)
            else:
                paper = history.ingest(upload.getvalue(), upload.name, budget, persist_trace=True)
            state["paper_choice"] = paper
    except (TaskError, OSError, sqlite3.Error) as error:
        budget.record("Controller", "stop", reason=str(error))
        st.error(str(error))
        save_import_trace(None, budget)

papers = dict(history.papers())
deleted_paper = state.pop("clear_deleted_paper", None)
if deleted_paper:
    # This executes before the selectbox is instantiated.
    clear_paper_ui(deleted_paper)
if papers:
    if state.get("paper_choice") not in papers:
        state.pop("paper_choice", None)
    paper = st.sidebar.selectbox("已匯入的論文", list(papers), format_func=papers.get,
                                 key="paper_choice")
    with st.sidebar.expander("論文資料管理"):
        st.caption("刪除會一併移除這篇論文的 PDF、分析、追問與 trace。")
        confirmed = st.checkbox("確認刪除這篇論文", key=f"delete-confirm-{paper}")
        if st.button("刪除論文及相關資料", disabled=not confirmed, key=f"delete-{paper}"):
            try:
                history.delete(paper)
                # Clear per-paper UI state and formula caches; clear choice
                # on the next run, before constructing that widget.
                cached_formula_page.clear()
                cached_page_text.clear()
                cached_index.clear()
                state["clear_deleted_paper"] = paper
                state["deleted_paper_notice"] = "已刪除論文與相關歷史資料。"
                st.rerun()
            except (TaskError, OSError, sqlite3.Error) as error:
                st.error(f"刪除發生錯誤：{error}")
    try:
        document, result = history.load(paper)
        history.read_pdf(paper)
    except (TaskError, OSError, sqlite3.Error, ValueError) as error:
        st.error(f"讀取論文失敗：{error}")
        st.stop()
    error_key = f"analysis-error-{paper}"
    st.subheader(papers[paper])
    if state.get("deleted_paper_notice"):
        st.success(state.pop("deleted_paper_notice"))
    view = st.radio("檢視", ["方法分析", "原文閱讀", "公式與原頁"],
                    horizontal=True, label_visibility="collapsed", key=f"view-{paper}")
    if view == "原文閱讀":
        reading_view(paper, document)
        st.stop()
    if view == "公式與原頁":
        formula_view(paper, document)
        st.stop()
    legacy = result is not None and result.get("analysis_version") != ANALYSIS_VERSION
    stale_parse = document.get("parse_version") != PARSE_VERSION
    failed = bool(result and not result["steps"] and not result["needs_range"])
    if legacy or stale_parse:
        st.info("既有結果可能使用舊版解析或驗證。重新分析後才可使用新版追問；歷史結果保留供核對。")
    if result and result.get("model"):
        st.caption(f'上一份分析模型：{result["model"]}')
    if result and result.get("steps") and not legacy:
        label = "以目前模型重新分析"
        st.caption("重新分析會新增任務快照；舊結果與追問保留在歷史區。")
    elif failed or legacy or stale_parse:
        label = "重新擷取並分析"
    else:
        label = "分析研究方法"
    if controller is None:
        st.info("連上 Ollama 並選擇模型後，即可分析；仍可先查看原文與公式。")
    if st.button(label, type="primary", disabled=controller is None, key=f"analyze-{paper}"):
        budget = Budget(ANALYSIS_SECONDS, 12)
        try:
            with st.spinner("Ollama 正在整理與查核原文…"):
                # Parsing changes are committed together with the analysis.
                parsed = history.refresh_parse(paper, budget, persist=False) if (failed or stale_parse) else document
                result = commit_analysis(paper, parsed, budget)
                document = parsed
                state.pop(error_key, None)
                st.rerun()
        except (TaskError, OSError, sqlite3.Error) as error:
            state[error_key] = str(error)
            # If parsing or commit itself failed, no result should be
            # partially updated. Record a separate diagnostic when possible.
            budget.record("Controller", "stop", reason=str(error), status="not_committed")
            try:
                history.save_trace(paper, budget)
            except (TaskError, OSError, sqlite3.Error):
                pass
    if state.get(error_key):
        st.error(f"上次分析失敗：{state[error_key]}")
    warnings = document["warnings"]
    if warnings:
        formula_pages = Counter()
        other_warnings = []
        for warning in warnings:
            match = re.match(r"PDF 第 (\d+) 頁.*公式可能解析不完整", warning)
            if match:
                formula_pages[int(match.group(1))] += 1
            else:
                other_warnings.append(warning)
        with st.expander(f"PDF 解析提醒（{len(warnings)} 則）"):
            if formula_pages:
                pages = "、".join(str(page) for page in sorted(formula_pages))
                st.info(f"第 {pages} 頁有公式可能擷取不完整。可切換至「公式與原頁」核對。")
            for warning in dict.fromkeys(other_warnings):
                st.write(warning)
    if result and result["needs_range"] and not legacy and not stale_parse:
        available = result.get("remaining_calls", 0) > 0 and result.get("remaining_seconds", 0) > 0
        max_page = document.get("page_count", max(c["page"] for c in document["chunks"]))
        if available:
            with st.form(f"range-{paper}"):
                interval = (st.slider("PDF 頁碼範圍", 1, max_page, (1, max_page))
                            if max_page > 1 else (1, 1))
                section = st.selectbox("章節", ["", *dict.fromkeys(c["section"] for c in document["chunks"])],
                                       format_func=lambda value: value or "所有章節")
                submitted = st.form_submit_button("在指定範圍重試一次", disabled=controller is None)
            if submitted:
                budget = Budget(result["remaining_seconds"], result["remaining_calls"],
                                parent_task_id=result.get("analysis_task_id"))
                allowed = {c["id"] for c in document["chunks"]
                           if interval[0] <= c["page"] <= interval[1]
                           and (not section or c["section"] == section)}
                try:
                    with st.spinner("重新定位方法…"):
                        result = commit_analysis(paper, document, budget, allowed=allowed, hint=section, retry=True)
                        state.pop(error_key, None)
                        st.rerun()
                except (TaskError, OSError, sqlite3.Error) as error:
                    state[error_key] = str(error)
                    st.error(f"重試無法保存：{error}")
        else:
            st.warning("先前任務已用完時間或模型呼叫預算，請開始新的分析任務。")
    if result:
        for issue in result["issues"]:
            st.info(issue)
        if result["locations"]:
            with st.expander("方法位置與原文", expanded=not result["steps"]):
                for location in result["locations"]:
                    evidence(location)
        for index, step in enumerate(result["steps"], 1):
            with st.expander(f'{index}. {step["what"]["text"]}', expanded=index == 1):
                for field in ("what", "why", "how"):
                    claim = step.get(field)
                    st.markdown(f"**{field.title()}**")
                    if claim:
                        evidence(claim)
                    else:
                        st.write(MISSING)
        summary = analysis_summary(paper, result)
        cols = st.columns(3)
        for col, label in zip(cols, ("what", "why", "how")):
            col.metric(label.title(), summary["accepted_counts"][label])
        st.caption("統計僅包含通過系統驗證並保留的欄位，不代表人工正確率。")
        st.download_button("下載分析統計 JSON", json.dumps(summary, ensure_ascii=False, indent=2),
                           f'analysis-{summary["analysis_task_id"] or paper[:12]}.json', "application/json")
        if result["steps"]:
            st.download_button("下載方法筆記", report_markdown(papers[paper], result["steps"]),
                               "method-notes.md", "text/markdown")
        task = result.get("analysis_task_id")
        if result["steps"] and not legacy and not stale_parse:
            st.subheader("針對步驟追問")
            with st.form(f"question-{paper}-{task}", clear_on_submit=True):
                step_index = st.selectbox(
                    "步驟", range(len(result["steps"])),
                    format_func=lambda i: f'{i + 1}. {result["steps"][i]["what"]["text"]}',
                )
                question = st.text_input("問題", max_chars=500)
                ask = st.form_submit_button("送出", disabled=controller is None)
            if ask and question.strip():
                budget = Budget(120, 6)
                try:
                    with st.spinner("搜尋並驗證論文原文…"):
                        answer = controller.answer(document, result, result["steps"][step_index],
                                                   question.strip(), budget)
                    history.save_answer(paper, task, step_index, question.strip(), answer, budget)
                except (TaskError, OSError, sqlite3.Error) as error:
                    st.error(f"追問失敗或未保存：{error}")
        records = history.chat_records_with_trace(paper)
        traces_for_chat = dict(history.traces(paper))
        def show_chat(step_index, question, answer, trace_id):
            with st.chat_message("user"):
                st.text(f"步驟 {step_index + 1} · {question}")
            with st.chat_message("assistant"):
                for claim in answer["claims"]:
                    evidence(claim)
                if answer["limit"]:
                    st.info(answer["limit"])
                if trace_id and trace_id in traces_for_chat:
                    st.caption(f"追問任務：{trace_id}")
                    st.download_button("下載此追問 trace", json.dumps(traces_for_chat[trace_id], ensure_ascii=False, indent=2),
                                       f"{trace_id}.json", "application/json", key=f"chat-trace-{trace_id}")
                elif not trace_id:
                    st.caption("舊版追問未建立獨立 trace 關聯。")
        for origin, step_index, question, answer, trace_id in records:
            if origin == task and task:
                show_chat(step_index, question, answer, trace_id)
        old_records = [row for row in records if not task or row[0] != task]
        if old_records:
            with st.expander("歷史分析的追問（不作為目前步驟證據）"):
                for origin, step_index, question, answer, trace_id in old_records:
                    st.caption(f'分析任務：{origin or "舊版，無任務 ID"}')
                    show_chat(step_index, question, answer, trace_id)
        previous = [(run, saved) for run, saved in history.analysis_runs(paper) if run != task]
        if previous:
            with st.expander("先前分析快照"):
                entries = dict(previous)
                prior = st.selectbox("歷史任務", list(entries), key=f"prior-{paper}")
                saved = entries[prior]
                st.json(analysis_summary(paper, saved), expanded=False)
                st.download_button("下載歷史分析 JSON", json.dumps(saved, ensure_ascii=False, indent=2),
                                   f"analysis-{prior}.json", "application/json")
    saved_traces = dict(history.traces(paper))
    if saved_traces:
        with st.expander("這篇論文的歷史執行紀錄"):
            task = st.selectbox("任務", list(saved_traces), key=f"trace-{paper}")
            events = saved_traces[task]
            st.json(events, expanded=False)
            st.download_button("下載歷史 trace", json.dumps(events, ensure_ascii=False, indent=2),
                               f"{task}.json", "application/json")

else:
    if state.get("deleted_paper_notice"):
        st.success(state.pop("deleted_paper_notice"))
    st.info("從左側匯入一篇 PDF，或開啟範例試用公式瀏覽。")

# Failed imports have no paper ID and must not be displayed as another
# paper's analysis. They remain accessible independently across restarts.
failed_imports = dict(history.traces(None))
if failed_imports:
    with st.expander("歷史匯入失敗紀錄（未建立論文）"):
        task = st.selectbox("失敗任務", list(failed_imports), key="failed-imports")
        events = failed_imports[task]
        st.json(events, expanded=False)
        st.download_button("下載匯入失敗 trace", json.dumps(events, ensure_ascii=False, indent=2),
                           f"{task}.json", "application/json")
