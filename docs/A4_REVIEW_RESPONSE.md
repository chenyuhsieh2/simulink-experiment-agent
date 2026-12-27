# A4 v4.1 繳交前審查回應（候選版，待實機驗收）

2026-12-27｜本文件對應使用者提供的獨立 AI 問題清單，並非老師的正式評分。v4.0 的 40/40 是特定 20 題、每版兩輪的既有實驗；不代表所有語句都通過。本次修補不修改該批原始 log、資料集、metadata、CSV、評分器或稽核器。將 v4.0 精確原始 bytes 保存於 `evaluation/baselines/a4_v40/`，供舊資料重驗與新配對實驗。現階段僅完成 source-only 50/50（含 dummy presence fixtures、腳本式 node 決策、評分器 mutation），不是 Gemma 或真實 LangGraph 的新測試。

## 16 項逐項處置

| # | 查核結果 | 修正／驗收 |
|---|---|---|
| 01 | **成立。** v4.0 對「不要用工具」「別查 Beta.slx」仍授權；清單可外顯排除檔。 | v4.1 明確工具禁令、否定優先、指定檔名從清單回傳、LLM 工具訊息、Observation 與 trace 過濾；拒絕呼叫不印禁名。V41T01/02/07/10/15/16/20、G41-1/3/4/5。使用者原始 prompt 仍會出現在 benchmark 的 Prompt 標頭，LLM 在授權查詢時仍可看見原始輸入；不聲稱整個系統完全不接觸該檔名。|
| 02 | **成立。** 「有哪些」在 v4.0 無領域限制。 | 先確認模型語境；非專案問題零工具、零 LLM。V41T03/14/17。 |
| 03 | **成立。** 車速修改未辨識，可能誤報 COMPLETED。 | 分句，未支援操作、未知子任務及缺名稱子任務保留狀態；部分成功回報 PARTIAL，V41T04/08/09/12/13/18。 |
| 04 | **部分成立。** v4.0 ZIP 明確是增量更新包，原 Git repo 已有依賴及 A3 腳本；作為獨立交付包確實不完整。 | 最終 ZIP 將由完整 repo 來源封存（排除模型、API key、Git metadata），包含 requirements、各 Containerfile、測試工具與歷史證據；新增 Containerfile.clean 可不依賴既有歷史 tag。現階段更新包含關鍵依賴與舊測試，但仍是候選更新，不冒充完整終稿。 |
| 05 | **成立。** 技術 PDF p.6 寫 `-v models:/app/models:ro`，Podman 可視為具名 volume；實測用 `-v "${PWD}/models:/app/models:ro"` 綁主機路徑。 | 最終文件統一改為後者，所有操作命令已使用主機路徑；[Podman 官方 -v](https://docs.podman.io/en/latest/markdown/podman-run.1.html)。 |
| 06 | **成立。** 歷史實作筆記的 HEAD 在後續 commit 不保證是 A3。 | 筆記已改固定完整 commit `5a171373a4aad91da73ade063e16974a0e2d90c8`；稽核歷史 v40 使用凍結源碼。 |
| 07 | **成立（未驗收）。** 使用者尚未 commit/push，教師存取及 log 上傳不能宣稱完成。 | 重跑新版後再核查 Git 暫存區、log 數量、遠端 branch、commit 與教師/助教存取。若私有庫，使用已確認的教師/助教 GitHub 帳號邀請，不要求公開未授權內容。 |
| 08 | **完全同意。** | v4.1 新源碼 hashes、新資料集、新評分器、新 run directory。舊 40/40 保留為 v4.0 歷史。新成績必須由使用者 Podman/Gemma 實機產生。 |
| 09 | **成立。** 原始 A1 有更大範圍；原正式規劃只摘要縮減。 | 下方逐條 FR 對照，整合至新規劃 PDF。教師是否同意縮減範圍須直接詢問，不能由 AI 代為核准。 |
| 10 | **成立。** Unicode word boundary 誤判中英相接；否定模擬誤作正向。 | ASCII filename boundary、先保護引號與分離否定子句，V41T05/06/11。異常命名建議引號，任意語句仍不能保證正確。 |
| 11 | **成立。** 原評分器只看必要／禁止片段。 | 新 evaluator 使用完整非空回答行的多重集合與明文可接受替代語句、狀態、精確證據、零呼叫及選定 trace 排除；M41-1~4 均拒絕插入虛構或重複結論。用新 evaluator 回顧歷史 80 筆，分數 28/40、40/40 均不變，另存補充結果，原始評分不改。 |
| 12 | **成立。** C04 原第二個矛盾回覆未被消耗，原測的是直接 evidence finalization。 | 新 C41-04 將矛盾文字放入與工具呼叫同一個已消耗的 LLM 回應，且檢查 messages 確認候選真的被讀取；待實際編譯圖受控測試。 |
| 13 | **成立。** 原圖漏掉 LLM 無工具 → verify；舊操作章缺明確受控測試。 | 下方完整 flow，新的 README 有三種受控／回歸／預檢命令，新技術 PDF 更新。 |
| 14 | **部分成立。** v40 原 log 與 metadata 可核對 package/源碼，但未涵蓋完整 image digest、當次 LM Studio 版本及量化。T07/P02 文字紀錄有 PowerShell 管線編碼亂碼；原配對 JSON/JSONL 中文正確。 | 新實機實驗保存 host metadata（image inspect ID、Podman 版本、模型 ID、學生手動確認 LM Studio/quantization）、UTF-8 JSON 與容器內 stdout 檔。原亂碼歷史保留，不擅自修寫；缺資料標示 not recorded。 |
| 15 | **合理。** | 最終技術報告測試矩陣分開 A3/v40 與 v40/v41；README 當前操作置頂，歷史內容移到歷史節。待 v41 實測後定稿 PDF。 |
| 16 | **成立，但不表示舊實驗失效。** 舊 schedule 已有每 block 交替優先，但不保證逐題反方向。 | v41 benchmark 固定兩輪，逐題反轉版本優先、兩輪各自亂序；20 題回歸與 20 題新增挑戰各自報告，不合併宣稱獨立盲測。S41-1 通過；使用者須逐筆人工檢閱新答案，AI 輔助不可冒稱人工盲評。 |

## A1→期末需求追蹤（原 A1 規劃第 6 節）

| A1 編號 | 原目標摘要 | 期末查詢 MVP 對應 | 實作／證據與差距 |
|---|---|---|---|
| FR-01 | 自然語言、週報、模型與相依檔 | CLI 自然語言、唯讀 .slx 檔名 | **部分**：原 A4T01–07；不讀週報、初始化腳本或模型內容。 |
| FR-02 | 週報／模型資訊、參數、Scenario、訊號 | 檔案清單及存在性 | **部分**：雙工具；不解析週報與模型內部資訊。 |
| FR-03 | 結構化實驗計畫 | 查詢 required_checks、pending、受限修正 | **部分**：A4T08、C01/02；無 Scenario/初始條件/實驗指標規劃。 |
| FR-04 | 模型/Scenario/參數驗證及許可 | 檔名、目錄、symlink、scope guard | **部分**：A4T09–13/16–18、v41 新測試；不驗證模型內容、Scenario 或參數範圍。 |
| FR-05 | 真實模擬、Scenario 切換與參數設定 | 明確拒絕未支援需求 | **未實作**：A4T14/15、V41T04/08/13 是拒絕處理，不是模擬測試。 |
| FR-06 | 訊號擷取、波形及數值比較 | 無 | **未實作**。不虛構 Yaw Rate 等數值。 |
| FR-07 | 自動實驗報告與匯出 | CLI 查詢結果、測試 evidence | **部分**：80 筆歷史 evidence；無實際模擬結果報告匯出。 |
| FR-08 | 模型/Scenario/參數/逾時及需求異常 | 查詢錯誤、API 例外、budget、澄清 | **部分**：A4T13–18、C05–07；不曾執行真實模擬，故無其專屬錯誤處理。 |

原 G1–G4 分別部分涵蓋需求解析、受限工具規劃、安全與可重現；G3 真實數據比較未完成。原完整研究自動化仍屬長期規劃。教師部署邊界尚未確認，不把 MATLAB Runner 置於主機冒充課程允許的例外。

## 正確流程（實際 graph）

```mermaid
flowchart TD
  START --> PLAN
  PLAN -->|禁止工具或無授權查詢| FINALIZE
  PLAN -->|有授權查詢| LLM
  LLM -->|有 tool calls| TOOL
  LLM -->|無 tool calls 或 API error| VERIFY
  TOOL --> VERIFY
  VERIFY -->|缺證據且未達上限| REPAIR
  REPAIR --> LLM
  VERIFY -->|完成、API error 或 budget 到限| FINALIZE
  FINALIZE --> END
```

## 交付門檻

1. 使用者實機 build、real-module node tests、原 regression、原 controlled、修訂 controlled（C41-04 必須真的消耗矛盾狀態）。
2. 保存 host metadata 與 UTF-8 原始輸出；執行 regression 80 筆＋challenge 80 筆（各 4 次暖機另計）；完成新版離線稽核及完整答案審查。
3. 根據真實結果修訂兩份獨立 PDF，不沿用 v40 40/40 作為 v41 成績。
4. 檢查從乾淨 sources 安裝、設定、建置、執行、測試；完整 repo 封存，檢查 Git 原始 logs、source hashes、遠端 commit 與授權存取。
5. 人工確認最後內容。若無法取得教師對範圍的確認，明示未確認與未完成項，不把缺少模擬說成不扣分。

來源：[第四次作業公告](https://lms3.ntpu.edu.tw/mod/forum/view.php?id=252301)、使用者提交的《AI Agent 課程作業與評分規範(4次作業)》8.1–8.6、A1 正式規劃 PDF 第 6 節、獨立 AI 問題清單、實際 v40 程式及實驗資料、[GitHub access](https://docs.github.com/en/repositories/creating-and-managing-repositories/access-to-repositories)。
