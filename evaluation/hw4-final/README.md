# v1.2.1 實測補充紀錄

## Podman 與持久化

2026-12-25 以 Containerfile 建置 localhost/paperlens-hw4:v1.2.1，應用與 Ollama 各用一個容器。使用本機唯讀模型目錄中的 qwen3:4b（359d7dd4bcda），應用連至容器網路中的模型，主機僅綁定 127.0.0.1:8514。一般安裝使用專案 README 的 8502 即可。

1. 匯入 GraphSAGE 共 19 頁。以 Controller 執行分析，儲存到 /data，再針對第一步追問鄰居資訊的聚合方式。分析花費 310.290 秒、3 次呼叫，採納 8/0/8。追問花費 58.334 秒、2 次呼叫，留下 4 則附來源的陳述。podman-trace.json 保留三次任務的事件摘要。
2. 以 podman restart paperlens-hw4-app 重啟應用容器。前後讀取 /_stcore/health 均為 ok，啟動時間有變。重新載入瀏覽器後，仍可展開第 1 步並查看第 3 頁原文。
3. restart.json 記錄原始 PDF 位元組的 SHA-256 及各資料表摘要。以 SQLite SELECT * FROM 表名 ORDER BY rowid 取得全部列，經 Python json.dumps(rows).encode() 計算 SHA-256。papers、analysis_runs、chats 各 1 列，traces 共 3 列，重啟前後完全一致。僅測試應用容器重啟，沒有刪除資料卷。

## Windows 指定範圍重試

保留首輪，沿用各任務剩餘預算。SimCLR 第 2–3 頁得到 6/6/6，耗時 159.421 秒。Garland 第 5–8 頁仍為 0/0/0，耗時 1.610 秒。兩份 retry.json 保留事件摘要。公開紀錄不含私人 PDF、完整引文或本機目錄。

## 引文稽核與語意限制

citations.json 逐欄記錄首輪 24 筆、重試 18 筆及容器 16 筆。不同執行可能引用相同段落。58 筆引文均是指定片段的子字串，片段頁碼一致。用 PDFium 另讀原頁，將文字做 NFKD 正規化、轉小寫、僅保留英數字元，比對引文首尾各 24 字元。首輪 22/24、重試 18/18、容器 14/16。四筆未匹配均來自 GraphSAGE 第 4 頁片段 35，須回查公式上下標。

AI 輔助複核發現 SimCLR 第 5 步 Why 把需要避免的局部資訊洩漏誤寫成目的。第 6 步沿用同一句，無法解釋預設參數。兩筆皆不宜採信。來源檢查無法替代語意判讀，正式獨立盲評與閱讀順序評分仍保留空白。
