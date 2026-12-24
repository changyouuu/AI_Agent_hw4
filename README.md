# 論文方法工作台 · PaperLens v1.2.1

這是 PaperLens 的期末程式分支。作業文件隨 LMS 的期末交付 ZIP 提供。以下保留各階段的測試時間點。

2026-12-25 在 Windows 解壓 v1.2.1 後重跑基本公式、流程及 23 項核心測試。Streamlit AppTest 使用 HTTP 固定回覆，13 項檢查通過。重跑紀錄見 `evaluation/windows-v11-ui.json` 及 `evaluation/windows-v12-ui.json`。另以本機 qwen3:4b 實跑 4 篇論文，2 篇有採納步驟、2 篇需指定方法章節或頁碼。結果與 trace 見 `evaluation/windows-live-results.json` 及 `evaluation/windows-live-trace/`。

## v1.2.1 期末複驗

Podman 重新建置後以 qwen3:4b 分析 GraphSAGE，得到 8 個步驟及 4 則追問陳述。重啟應用容器後，原始 PDF、分析、對話及執行紀錄均一致。Windows 指定頁碼重試後，SimCLR 取得 6 個步驟，Garland 仍無可驗證步驟。獨立人工評分未完成。詳見[實測紀錄與引文核對](evaluation/hw4-final/README.md)。下方歷史紀錄的驗收狀態以當時版本為準。

用本機 Ollama 整理英文論文的 What、Why、How，逐項查看英文引文與 PDF 實際頁碼。可以針對方法步驟追問，或從整篇公式索引查看候選算式和 PDF 原圖。

## 從零啟動（Windows）

1. 將 ZIP 解壓到新的資料夾。進入含有 start.ps1、app.py 和 sample.pdf 的專案目錄。
2. 在檔案總管的網址列輸入 powershell 並按 Enter。
3. 執行下方指令。第一次會用 Python 3.12 建立專用環境並安裝依賴。如果尚未安裝 Python 3.12，先執行 py install 3.12。

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1
~~~

4. 開啟 http://127.0.0.1:8501。保留 PowerShell 視窗。要停止時按 Ctrl+C。
5. 在左側按「開啟範例論文」，再切到「公式與原頁」，可以先看上下標和分式。

## 使用 Ollama 分析

開啟本機 Ollama。若尚無本機模型，可另開 PowerShell 執行 ollama pull qwen3:4b。回到網頁按「重新檢查連線」並選擇模型，再上傳 PDF、按「匯入論文」，最後按「分析研究方法」。本機 Ollama 免填 API 金鑰。預設網址是 http://127.0.0.1:11434。

資料預設保存在新專案的 data 目錄，其中有原始 PDF 與 SQLite 資料庫。請保留此目錄以便下次讀取已匯入的論文、對話和 trace。預設支援 30 MB、50 頁以內的文字型 PDF。

## 公式與出處

閱讀期刊可切到「原文閱讀」，依 PDF 實際頁碼查看擷取文字與原頁。文字型雙欄 PDF 會嘗試依欄位排序，表格、圖片和數學符號仍可對照原頁。使用方法分析時，系統也可從如 `IV. THE PROPOSED FRAMEWORK: …` 的羅馬數字章節定位方法。

公式索引中的「編號原圖」可開啟含公式編號的 PDF 裁切圖。公式若跨行或接近頁底，可以切換至整頁。混合型 PDF 可查看其中的掃描頁原圖。整份沒有文字層的 PDF 會在匯入時提示，這版沒有 OCR。

「公式與原頁」會建立整篇 PDF 的公式候選索引。可輸入符號、算式片段或可辨識的公式編號。選取候選後，左側顯示擷取文字，右側顯示原始裁切圖，可勾選「顯示整頁」。也可以直接指定頁碼。上下標、分式和公式號碼採版面規則偵測。遇到複雜跨行公式、特殊字型或未偵測到的算式，請以原頁核對。

方法分析使用 PDF Processing、Retrieval、Method Analysis、Evidence Verification 和 Controller。檢索限當篇論文，採關鍵詞與程式內的 TF-IDF，每次最多 8 片段。模型產生的說明須通過引文原文核對與語意檢查。方法分析的預算為 600 秒及 12 次模型呼叫，追問為 120 秒及 6 次呼叫。600 秒是期刊實測後調整的停止上限。

## Podman（Windows / WSL 2）

從包含 `Containerfile` 的資料夾執行。先確認 Podman machine 正在執行。`paperlens-models` 保存 Ollama 模型，`paperlens-data` 保存 PDF、結果、對話與執行紀錄。以下命令適用於尚未建立同名容器的環境。

~~~powershell
podman machine list
podman build -t paperlens .
podman network create paperlens-net
podman volume create paperlens-models
podman volume create paperlens-data
podman run -d --name paperlens-ollama --network paperlens-net -v paperlens-models:/root/.ollama docker.io/ollama/ollama:latest
podman exec paperlens-ollama ollama pull qwen3:4b
podman run -d --name paperlens --network paperlens-net -p 127.0.0.1:8502:8501 -v paperlens-data:/data -e OLLAMA_URL=http://paperlens-ollama:11434 localhost/paperlens:latest
~~~

開啟 [容器版 PaperLens](http://127.0.0.1:8502)。Ollama 只在容器網路提供服務。首次拉取模型需網路連線。可用 `podman exec paperlens-ollama ollama list` 確認模型已下載。停止容器用 `podman stop paperlens paperlens-ollama`，下次先啟動 Podman machine，再執行 `podman start paperlens-ollama paperlens`。

實測同樣使用雙容器網路。Ollama 容器以唯讀掛載使用 Windows 已下載的模型，所以上述從空環境起步的命令改用模型資料卷，方便其他電腦獨立下載。

## Agent 與工具

Controller 根據任務預算及證據檢查結果選擇繼續、重搜或停止。採用狀態式工作流程，讓每一步可重現並確認來源。Method Analysis 用 Ollama 產生說明與選擇來源編號。

| 工具 | 目的 | 輸入 | 輸出 | 錯誤處理 |
| --- | --- | --- | --- | --- |
| PDF Processing | 解析論文 | PDF 位元組、時間預算 | 片段、實際頁碼、章節、提示 | 逾頁數或大小、無可用文字、加密與解析失敗時拒絕 |
| Retrieval | 查詢當篇論文 | 查詢詞、可用片段範圍 | 最多 8 個片段及識別碼 | 無合適來源時保留不足；經 Controller 控制擴大範圍 |
| Evidence Verification | 確認原文可支持說明 | 候選說明、來源 ID、已檢索片段 | 通過的說明、英文原文及頁碼 | 來源不存在或語意未獲支持時略過該欄 |
| SQLite History | 保存及查詢任務資料 | PDF 識別碼、結果、對話、trace | 指定論文的歷史資料 | 以論文識別碼區隔，存取失敗由操作層或系統錯誤訊息呈現 |

## 驗證

### 實際 Podman 流程

以 GraphSAGE 測試。使用者匯入 PDF 並要求分析 → Controller 讀取解析結果、定位方法章節 → Retrieval 取得同篇片段 → Method Analysis 產生候選 What／Why／How → Evidence Verification 核對來源與語意 → Controller 視缺漏重搜或停止 → 輸出附引文和頁碼的方法說明。

使用 `qwen3:4b` 在 Podman 以 CPU 執行。分析在約 244 秒內呼叫 3 次模型，保留 7 筆 What。一次步驟追問約 23 秒、呼叫 2 次，得到 1 筆有來源的說明。重新啟動 PaperLens 容器後仍可讀取結果、對話和 trace。[Podman 實測紀錄](trace/PaperLens-Podman-trace.json)

### 失敗案例與可重現測試

| 情境 | 原因 | 處理與證據 |
| --- | --- | --- |
| 無法抽取文字 | PDF 頁面沒有文字層 | PDF Processing 停止並保留原因。[無文字 trace](trace/failure_no_text.json) |
| 引文找不到 | 測試替身提供了來源中不存在的引文 | 逐字核對未通過，指定範圍重試後停止。[引文錯誤 trace](trace/failure_bad_citation.json) |
| 引文無法支持說明 | 原文字串存在，語意驗證不支持候選說明 | 排除該說明及提示依據不足。[語意不支持 trace](trace/failure_unsupported.json) |

以上失敗情境以合成 PDF 和固定模型回覆進行可控的測試。公式與流程測試依賴 ReportLab。先在 Python 3.12 環境安裝依賴，再執行：

~~~powershell
python -m pip install -r requirements-test.txt
python verify_formulas.py
python verify_demo.py trace-run
~~~

`verify_formulas.py` 驗證上下標、分式及原頁渲染。`verify_demo.py` 使用合成單欄、雙欄各兩份 PDF，驗證來源、失敗流程及 SQLite 持久化。另有 [範例 PDF](sample.pdf) 可試用公式介面。

## 作業三 複雜公式解析

此版沿用作業二的 Agent，強化文字型 PDF 公式工具。新版可處理部分堆疊分式、巢狀上下標、求和上下限及分式前的同行等式。對於 PDF 文字層中的 cid 佔位符，工具先查同一份 PDF 內嵌的 Type 1 字型編碼與字形名稱，再對應 Unicode。找不到可靠對應時保留提示，仍可看原圖。

操作方式：匯入 PDF，切到「公式與原頁」。例如原始 arXiv 版 GAT 可搜尋 (2)，選第 3 頁的分式候選。旁邊會顯示原始 PDF 裁切圖。公式辨識不需要 Ollama、API 金鑰或連線。

### 可重現評估

作業二的公式工具保存在 evaluation/baseline_formulas.py，內容與 GitHub e70427f 的 formulas.py 相同。在專案根目錄執行：

~~~powershell
python -m pip install -r requirements-test.txt
python evaluation/compare_fractions.py
python verify_formulas.py
python verify_demo.py trace-run
~~~

evaluation/fraction-cases.pdf 每頁一案，合計 12 案。評分要求輸出的分式數量與預期一致，並逐字比對算式（忽略空白）。8 案是分式，4 案是不應被辨識為分式的對照。結果在 evaluation/results.json，從 5/12 改善至 12/12。

另外選定真實論文中的 3 個目標結構，比對逐字輸出與公式編號。GAT 只評第 3 頁式 (2) 的單行等式。GCN 只評第 2 頁式 (4)、(5) 中的求和符號及上下限。結果在 evaluation/real-results.json，由 0/3 改善至 3/3。這三案是針對已觀察問題選的定向測試，不代表全篇公式正確率。

從 [GAT](https://arxiv.org/pdf/1710.10903) 與 [GCN](https://arxiv.org/pdf/1609.02907) 下載與紀錄一致的版本後，可以重新跑：

~~~powershell
python evaluation/compare_real.py --gat "GAT.pdf" --gcn "GCN.pdf"
~~~

目前仍需手動核對掃描公式、巢狀分式、大矩陣、跨頁公式，以及缺少可用字形對應的 PDF。trace/ 保留作業二的 Agent 追蹤證據，作業三公式數據均在 evaluation/。

進階版已以 Podman 建置並測試 Streamlit 匯入 GAT、搜尋式 (2)、顯示重建算式及原圖裁切。此測試只使用公式頁。

### 作業一需求對照

方法分析會辨識羅馬數字章節標題，針對有穩定欄距的版面先拆開雙欄。Ollama 以繁體中文撰寫 What／Why／How，輸出的候選說明會先檢查是否含足量中文，並排除明確的實驗評估章節與表格標題。Why 與 How 還會連同該步驟的 What 送去驗證，來源不足時保留欄位缺漏。每項通過的說明附 PDF 引文和實際頁碼。

語言規則可擋住純英文輸出，繁簡與用詞品質仍可人工核對。公式擷取獨立顯示候選與原頁，沒有可靠字形對應時保留警告。公式候選仍可能截斷成熟的數學排版，凡未能從原文核實的符號，不應拿來說明公式。

舊解析快取於重新分析時更新。已有舊版分析的論文會提示「重新擷取並分析」。已保存的原始文件與歷史紀錄照常保存。

從專案根目錄執行 python evaluation/verify_plan_alignment.py，可驗證拒絕純英文說明、結果段落、表格標題與未明示的 Why。evaluation/gtae-live.json 記錄同一份真實論文以本機 Ollama 重新執行的結果。

### 編號公式加強版

「公式與原頁」會利用右側編號，把雙欄 PDF 內同欄的算式、分式與附近符號組合成一個候選區域。針對同一個字元的上標與下標，保留兩組內容。無法可靠轉成文字的數學字形以方框和警告顯示，可直接查看原圖。

在原始 GTAE-IDS PDF 第 7 頁，式 (5) 的 SoftMax、分式、根號與下標可一併擷取，式 (9)、(10)、(11) 的文字也與手工標記相符。式 (4) 找得到編號及原圖，仍只提供部分文字。式 (5) 的文字符合預期，但系統因原 PDF 有大括號形狀等特殊字形而保留複核提示。

以這次改進前的作業三完整版為基準，四個指定算式由 0/4 提升至 4/4，另有式 (4) 的局部擷取檢查。這是單頁定向測試，不代表全篇正確率。請使用同一版原始 PDF 重跑：

~~~powershell
python evaluation/verify_numbered.py "你電腦上的 GTAE-IDS.pdf"
~~~

見 evaluation/gtae-numbered-results.json。此測試的前版程式為 evaluation/baseline_numbered.py，與作業二前後比較使用的 evaluation/baseline_formulas.py 不同。

### 作業三交件與留出抽查

實驗報告與程式專案一同繳交。作業三的主要比較是作業二 GitHub 提交 e70427f 對照本版。另有 GTAE-IDS 第 7 頁四式，使用編號加強前的作業三版本比較。請依資料夾 evaluation 中的兩份基準程式及對應 JSON 解讀，避免混算不同基準的分數。

程式凍結後，另外從 SGC 與 MixHop 標註四個未列入開發比較的等式。不重新調整規則。以完整公式逐字核對，作業二與當時的作業三初次交件版均為 0/4。當時有兩個候選仍有錯：SGC 式 (3) 將分數次方拆錯且沒有發出複核警告，MixHop 式 (1) 則標出未解析的字形。SGC 式 (2) 和 MixHop 式 (2) 沒取得完整候選。報告中的通過率以測試組別分開呈現。

用同版本的 [SGC](https://proceedings.mlr.press/v97/wu19e/wu19e.pdf) 與 [MixHop](https://proceedings.mlr.press/v97/abu-el-haija19a/abu-el-haija19a.pdf) PDF 可重跑。evaluation/holdout-results.json 記錄公式所在頁、預期算式、兩版實際輸出與 PDF 雜湊。

~~~powershell
python evaluation/compare_holdout.py --sgc SGC.pdf --mixhop MixHop.pdf --previous-build
~~~


### 分數次方補強版

這次用編號公式的短橫線找出小尺寸分子、分母，保留相鄰負號，並把它們整組當成上標。MixHop 的上帽字形則從 PDF 內嵌字型的 hatwide 名稱對應。這些規則都在公式工具內執行，無需模型。

先前四個抽查已用來定位錯誤，現在列為修正後重測。與上一個作業三交件版相比，完整等式比對從 0/4 提升為 2/4。歷史結果保留在 evaluation/holdout-results.json，修正後結果在 evaluation/holdout-retest-results.json。程式凍結後，另選 SGC 第 4 頁式 (9) 和 MixHop 第 3 頁式 (3)，兩版都未通過。最新抽查結果在 evaluation/fresh-check-results.json。分段式、部分轉置符號和沒有等號的版面仍需原圖確認。

~~~powershell
python evaluation/compare_holdout.py --sgc SGC.pdf --mixhop MixHop.pdf --fresh --previous-build
~~~

### 期刊版定位與原圖回查

DMGCRL 第 5 頁可依雙欄閱讀，第 6 頁可定位方法章節。FeCoGraph 第 5 頁的跨行章節標題會先按欄位、行距與置中位置合併，再判定是否為方法。匯入過的舊論文可按「重新擷取並分析」更新解析。DMGCRL 式 (1)–(3) 的候選文字仍缺少部分結構，可從公式編號開啟原圖。

~~~powershell
python evaluation/verify_journal.py --dmgcrl "DMGCRL 原始英文版.pdf" --fecograph "FeCoGraph 原始英文版.pdf"
~~~

`evaluation/journal-results.json` 附有受測版本的 SHA-256。六項檢查衡量章節定位、欄數與部分算式的可回查性。完整公式的成績請查看各公式比較測試。原始期刊 PDF 請由測試者自行取得。

## 作業四：期末交付版 v1.0（2026-12-22）

本版由作業三最終提交 `d819b5649ad801aceed69df5c2ac12670db46487` 持續改進。原始歷史評估資料維持不變，新增：

- `formulas.py`：三類通用版面結構重建（位移字形、雙分支條件式、錯位分式/求和/尾式）。結構候選標記需複核，不覆寫原始部分候選或原圖；介面顯示「結構重建」。
- `agents.py`、`app.py`：採納欄位計數由驗證後的 steps 重算；結果、摘要、停止 trace 含任務 ID 或對應 UUID 與計數；提供摘要 JSON 供核對。
- `evaluation/baseline_hw3_formulas.py`：保存 HW3 最終公式工具副本。
- `evaluation/verify_hw4.py` 與 `evaluation/hw4-results.json`：回歸、定向重測、凍結後單案新增抽查、歷史摘要稽核及快照一致性測試。

### 作業三評語勘誤

DMGCRL 作業三文字報告 7/5/7（What/Why/How），與 `evaluation/journal-live-summary.json` 不一致。保存的逐步證據重算為 **7/4/7**，包含 Why 的步驟為 1、2、3、5，來源為 p8/#107、p6/#79、p7/#87、p8/#107。第 4、6、7 步無已採納 Why。缺少原第五個 Why 的完整候選及拒絕紀錄，不能判定原始落差原因。正式文件採用保存資料的 7/4/7；FeCoGraph 8/3/8 不變。

### HW4 實測（HW3 最終程式 → HW4）

| 組別 | 前版 | 本版 | 解讀 |
| --- | ---: | ---: | --- |
| 合成分式及反例 | 12/12 | 12/12 | 回歸 |
| SGC、MixHop 既有 H01–H04 | 2/4 | 3/4 | MixHop 式 (2) 修復；SGC 式 (2) 仍未完整 |
| SGC、MixHop 既有 U01–U02 | 0/2 | 2/2 | SGC 式 (9)、MixHop 式 (3) |
| DMGCRL 式 (1)–(3) | 0/3 | 3/3 | 原部分文字，補分式與求和等結構 |
| 凍結後新抽查 DMGCRL 式 (4) | 1/1 | 1/1 | 單案，不代表一般化 |
| GAT/GCN 既有目標結構 | 3/3 | 3/3 | 原規則回歸 |

確定性測試通過不代表全篇公式準確率；結構重建仍需核對原圖。作業四另使用固定模型回覆驗證單欄、雙欄各兩個案例、三個失敗情境、保存摘要以及兩個 SQLite 快照/trace 一致性。作業四沒有重新執行真實 Ollama、Streamlit 或 Podman；先前實測請參考前文及原始 trace。人工完整品質評分仍待驗收。

### 重現 HW4

安裝 Python 3.12 及依賴，從專案根目錄執行：

~~~powershell
python -m pip install -r requirements-test.txt
python verify_formulas.py
python verify_demo.py evaluation/hw4-trace
python evaluation/verify_plan_alignment.py
python evaluation/verify_hw4.py --sgc SGC.pdf --mixhop MixHop.pdf --dmgcrl DMGCRL.pdf --gat GAT.pdf --gcn GCN.pdf --output evaluation/hw4-rerun.json
~~~

原始外部論文不附在 ZIP。使用相同版本，核對 evaluation/hw4-results.json 保存的 SHA-256。論文來源：[SGC](https://proceedings.mlr.press/v97/wu19e/wu19e.pdf)、[MixHop](https://proceedings.mlr.press/v97/abu-el-haija19a/abu-el-haija19a.pdf)、[DMGCRL](https://doi.org/10.1109/TNSM.2026.3726282)、[GAT](https://arxiv.org/pdf/1710.10903)、[GCN](https://arxiv.org/pdf/1609.02907)。初次執行時可選擇別的輸出檔以保存歷史結果。

## 正式修正版 v1.1（2026-12-23）

### 功能與可靠性修正

- 無效、密碼保護／加密、超長／超大 PDF 轉為可理解的 TaskError；混合型掃描頁有警示。
- 使用者指定範圍時，What／How 連空候選重搜與補欄都不得越界；Why 可以同篇全文找作者明示原因。
- 若修正 What，先驗證新 What；舊 Why／How 無條件失效並以新 What 重新查核，預算不足即留空。
- 耗盡時間或模型呼叫次數即停止，不再顯示無法執行的範圍重試；失敗匯入 trace 獨立。
- 任務結果、解析快取、快照與 trace 同一 SQLite 交易；追問與 trace 亦同一交易，綁定已採納分析任務 ID。舊資料可遷移，缺少 task ID 的舊結果標示歷史、不可宣稱有對應 trace。
- 成功分析後可按「以目前模型重新分析」；先前分析及對話仍可查閱。刪除須勾選確認，移除該篇 PDF、快照、對話、trace；原檔先暫存為 tombstone，啟動時依 SQLite 狀態復原或清理。刪除不等同安全抹除，請自行處理備份；本機資料未加密。
- SGC 式 (2) 重建雙分式、根號、帶上下限的求和與上下標。新增 GIN/APPNP 的成對位移括號、疊加重音、位移上下標；所有新增重建標記需複核，不依論文名稱或標準答案寫死。

### 新版測試（v1.0 → v1.1）

| 組別 | v1.0 | v1.1 |
| --- | ---: | ---: |
| 合成結構／反例 | 12/12 | 12/12 |
| SGC/MixHop H01–04 | 3/4 | 4/4 |
| SGC/MixHop U01–02 | 2/2 | 2/2 |
| GAT/GCN 結構 | 3/3 | 3/3 |
| 首次獨立 GIN Eq(4.1)、APPNP Eq(2),(3) | 0/3 | 首測 0/3；修正重測 3/3 |
| 最後獨立 GraphSAGE Eq(2),(3) | 0/2 | 0/2 |
| GTAE-IDS 原始 PDF p7 | 歷史 HW3 4/4 | 未取得原始 PDF，未重跑 |
| GTAE-IDS 雙語版英文半頁（非原始檔） | 2/4 | 2/4，Eq(4) 仍標警示 |
| DMGCRL Eq(1)–(4) | 歷史 v1.0 3/3 + 1/1 | 未取回相同 SHA-256 原始檔，未重跑 |

- 11 組核心邏輯測試全部通過，含 PDF 限制、範圍、重新驗證、預算、HTTP 429/503、JSON、SQLite 回滾、舊資料遷移、刪除復原。
- Streamlit 1.45.1 AppTest 實際元件互動，透過真實 HTTP client 呼叫本機固定回覆服務；11 個 HTTP 模型請求，9 種介面檢查通過。這不是 qwen3:4b 真實推論、Windows 原生 GUI 人工操作或 Podman 容器重驗。
- GraphSAGE 新案例仍失敗；公式候選/原頁提供人工核對。本版不能保證各類公式、掃描頁與跨頁結構完整。DMGCRL 勘誤仍為 7/4/7，未聲稱新模型結果。
- evaluation/v11-first-independent.json 保留首次獨立抽查失敗；v11-formulas.json 為修正後定向回測及最後凍結抽查；v11-gtae-alternate.json 是替代版證據，非原始 PDF 回歸。

### 重跑最新版本
在專案根目錄、Python 3.12：

~~~powershell
python -m pip install -r requirements-test.txt
python verify_formulas.py
python verify_demo.py evaluation/v11-trace-rerun
python evaluation/verify_plan_alignment.py
python evaluation/verify_v11_logic.py
python evaluation/verify_v11_ui.py
python evaluation/verify_v11_formulas.py --sgc SGC.pdf --mixhop MixHop.pdf --gat GAT.pdf --gcn GCN.pdf --gin GIN.pdf --appnp APPNP.pdf --graphsage GraphSAGE.pdf --output evaluation/v11-rerun.json
~~~

下載 SGC/MixHop 使用正式 PMLR 版本（上方連結）。新增來源 [GIN](https://arxiv.org/pdf/1810.00826)、[APPNP](https://arxiv.org/pdf/1810.05997)、[GraphSAGE](https://arxiv.org/pdf/1706.02216)。SHA-256 記於 v11-formulas.json；前四篇強制匹配。可追加 --dmgcrl 與 --gtae 參數，用原始英文 PDF 重驗；雙語替代版另執行 verify_v11_gtae_alternate.py。

真實模型與人工驗收：請先自行選定 4–6 篇獨立論文，再以本機 qwen3:4b 執行（不得使用 fixture 充當實測）：

~~~powershell
python evaluation/live_acceptance.py --output acceptance-real Paper1.pdf Paper2.pdf Paper3.pdf Paper4.pdf
~~~

分析結果、trace、模型 digest、呼叫時間及人工評分 CSV 保存於新目錄；依 evaluation/HUMAN_ACCEPTANCE.md 完成品質與 Podman 重啟驗收。此環境沒有實際 Ollama 模型服務或 Podman；未填寫人工分數，不冒充已完成。

## 正式修正版 v1.2（2026-12-23）

本次以 v1.1 已交付版本為基準，逐一重現問題，再修復並新增測試。建議解壓至新資料夾；既有 data/ 請先備份，再移到新專案（資料庫會遷移，不需要清除舊分析）。舊分析 analysis_version < 4，重新分析後才啟用新版追問。

| 問題 | 修復與驗收 |
| --- | --- |
| HTTP 外層 JSON 陣列、null、數字、錯誤形態及內容讀取中斷 | 先檢查 response 物件；HTTPException/OSError 受控重試、計入預算，失敗保存停止 trace。AppTest 使用真實本機 HTTP fixture，異常回覆 2 次後保留失敗快照，無未捕獲例外。 |
| 追問沒有把當前步驟交給語意驗證 | check_support 明確包含 selected_step 及 question；動機查核以該步驟為上下文。錯步驟理由測試被拒絕。 |
| 匯入失敗留下孤立 PDF | 檔案以 pending intent + staging + SQLite 交易控制，UI 匯入的成功 trace 同一交易，SQL 故障與中斷復原已測。已知未提交暫存清除；早期未登記 SHA 命名 PDF 移至 recovery/ 保留，使用者自行確認後處理，非安全抹除。 |
| 保存 PDF 損毀／遺失、快取信任錯誤 | 每次讀取核對 SHA-256；重新匯入相同原始檔可恢復損毀/遺失副本，保留歷史；畫面提示經 AppTest 驗證。 |
| 追問與 trace 未直接對應 | chats 增加唯一 task_id，舊資料空值遷移；每筆追問可下載專屬 trace，記錄分析 ID、問題、步驟證據 ID；交易保存不拆分。 |
| 簡體中文仍能通過 | OpenCC s2t 轉換模型陳述，保留原文引文不變，再檢查中文比例及轉換穩定性。並非保證臺灣專業用詞正確。依賴版本 opencc-python-reimplemented 0.1.7。 |
| 最後一頁解析可能超時仍成功 | 頁後/解析回傳前及匯入階段同樣核對剩餘時間；此為可控停止而非硬即時中斷。 |
| GraphSAGE 式(2)(3) 未完整、式號及平面片段警告 | mixed_font_nested_scripts 重建基線小型大寫字母、巢狀上下標與位移括號；式號近文字欄右界時仍可找原圖。具編號或和重建衝突的平面候選必須複核。 |

### 確定性公式測試（v1.1 → v1.2）

| 組別 | v1.1 | v1.2 |
| --- | ---: | ---: |
| 合成案例 | 12/12 | 12/12 |
| SGC/MixHop H01–04 | 4/4 | 4/4 |
| SGC/MixHop U01–02 | 2/2 | 2/2 |
| GAT/GCN 指定結構 | 3/3 | 3/3 |
| GIN/APPNP 定向回測 | 3/3 | 3/3 |
| GraphSAGE 第 5 頁 Eq(2)、第 6 頁 Eq(3) | 0/2 | 2/2 |
| 凍結後新選等式：GAT Eq(3)、APPNP Eq(4) | 0/2 | 0/2 |
| GTAE 雙語版英文半頁（非原版） | 2/4 | 2/4 |

GraphSAGE 兩式是針對 v1.1 失敗的定向重測；新選兩式取自先前已用過的論文，但這兩個公式本次才指定，未再調整規則。原文中 Eq(2) 末尾括號不配對，保留來源，不自行補字。兩式均仍明示人工複核。新選式未完整（GAT 分式、APPNP 多行式），不能宣稱全面辨識。DMGCRL 7/4/7 為歷史保存摘要勘誤；DMGCRL 與原版 GTAE 原始 PDF 未重新取得，未重跑其原始版本。

### 最新驗證與驗收

- 舊版 11 組核心流程 + 新 12 組故障注入測試全部通過。
- 舊版 9 項介面流程 + 新 4 項 Streamlit AppTest 均通過（實際本機 HTTP fixture；不是 Ollama 真實模型推論）。新 4 項包含 API 異常、追問上下文／trace、PDF 損毀恢復及實際 GraphSAGE 式號搜尋。
- verify_formulas、verify_demo、verify_plan_alignment 回歸通過。新證據見 evaluation/v12-*；v1.1 歷史保留。
- 未在真實 Windows Ollama／Podman 重新推論；學生仍需在本機完成真人驗收與硬體效能測試。OpenCC 是字體與慣用字轉換工具，並非語意或區域用詞品質保證。

重跑（Python 3.12；從專案根目錄）：

~~~powershell
python -m pip install -r requirements-test.txt
python evaluation/verify_v12_logic.py
python evaluation/verify_v11_logic.py
python evaluation/verify_v11_ui.py
python evaluation/verify_v12_ui.py --graphsage GraphSAGE.pdf --output evaluation/v12-ui-rerun.json
python evaluation/verify_v12_formulas.py --sgc SGC.pdf --mixhop MixHop.pdf --gat GAT.pdf --gcn GCN.pdf --gin GIN.pdf --appnp APPNP.pdf --graphsage GraphSAGE.pdf --output evaluation/v12-rerun.json
~~~

七篇公式輸入須 SHA-256 與 v12-formulas.json 相同，SGC、MixHop 使用前文 PMLR 版本。原始論文不附於 ZIP。GTAE 雙語替代版可執行 verify_v12_gtae_alternate.py（只接受相同雙語原檔雜湊）。實際模型使用 live_acceptance.py 與 HUMAN_ACCEPTANCE.md，另用新目錄測試。
