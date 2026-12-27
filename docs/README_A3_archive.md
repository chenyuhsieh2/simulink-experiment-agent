# MATLAB/Simulink 智慧實驗代理人｜Assignment 3 · MVP v3.1

**An LLM-Based Intelligent Experiment Agent for MATLAB/Simulink with Tool Calling**

人工智慧代理人原理及實務｜指定作業 3：Agent 功能強化與實驗

學生：謝鎮宇（711482304）｜實驗日期：2026-12-05（UTC+8）

Assignment 2 baseline：[7529550](https://github.com/chenyuhsieh2/simulink-experiment-agent/commit/7529550)；v3.0 checkpoint：`1fe9bea`（`a3-validated-v1`）；本分支最終程式為 v3.1。

## Project at a glance｜專案快速導覽

> **Current scope:** read-only Simulink model discovery, evidence-driven task completion and bounded repair. No real MATLAB simulation yet.

| 276 整合執行 | 31 機制／規則測試 | 78/78 已知案例回歸 | −53.5% 原始集平均延遲 |
|---:|---:|---:|---:|

**教師查核：** [作業三成果與限制](#a3-overview) · [建置](#a3-build) · [實驗](#a3-experiments) · [原始證據](#a3-evidence) · [英文作品集案例](docs/PORTFOLIO.md)

| 作業規範 | 查核入口 |
|---|---|
| 更新後程式碼 | [Agent](agent.py)、[Tools](tools.py)、[Containerfile.a3](Containerfile.a3) |
| 測試集 | [原始集 evaluator](evaluation/evaluate.py)、[挑戰集](evaluation/holdout.py)、[受控](evaluation/controlled_tests.py)、[規則](evaluation/planning_tests.py) |
| Before / After 與實驗 | A3.1、A3.3–A3.5；[七組原始摘要](evidence/assignment3/final_experiment_summary.csv) |
| 結論及限制 | A3.6；[英文案例](docs/PORTFOLIO.md) |

### 回應前次教師回饋

作業二評語要求統一雙工具對符號連結的處理。`list_simulink_models` 排除 symlink；`check_simulink_model` 拒絕查詢 symlink；兩工具均以 `is_dir()` 確認有效目錄。A3T09（符號連結清單）及 A3T11（models 為普通檔案）在 A 組各 0/3，B/C/D 各 3/3。A→B 的 36/42→42/42 說明工具修正的貢獻，不將其誤歸因於 Agent 機制。

### 部署邊界（本階段）

Agent、Python Tools、Planning、State、Verification、Repair 均在 Podman 內；Windows 主機提供 LM Studio LLM Server 與唯讀模型資料來源。MATLAB Runner 尚未實作；期末 Runner 的容器／授權部署方式須另與教師確認，並非本次已部署的例外。

### Offline verification（不需要 LLM、MATLAB 或模型）

```bash
python evaluation/audit_evidence.py
python evaluation/tool_smoke_tests.py
```

新增離線工具對照七組原始 CSV、276 筆既有評分、log 路徑與 metadata，重新計算延遲分布；不重新評分或推論。另以暫存空白檔案驗證兩工具的基本一致性，與歷史 307 次實驗分開統計。測試與結果：[audit](docs/a3_evidence_audit.txt)、[smoke](docs/a3_offline_smoke.txt)、[latency CSV](docs/a3_latency_statistics.csv)。這次文件修訂由 ChatGPT 協助，核心程式及歷史紀錄未變更。

<a id="a3-overview"></a>

## A3.1 研究問題與機制改善

在相同 LLM 與工具環境下，加入任務狀態管理、規則式驗證、有限修正及意圖範圍控制，能否改善模型查詢可靠性與執行效率？本作業延續原雙工具，沒有新增真實 MATLAB 模擬功能。

```mermaid
flowchart TD
    A[User Input] --> P[Intent-aware Task Plan]
    P -->|禁止工具、缺檔名、純不支援需求| F[Evidence-based Finalize]
    P --> L[LLM Decision]
    L -->|有工具呼叫| T[Scope Guard / Validate / Cache / Execute]
    L -->|無工具呼叫| V[Task Verification]
    T --> V
    V -->|缺少證據且未達上限| R[Repair Feedback]
    R --> L
    V -->|完成或停止條件| F
    F --> E[END]
```

- v3.0：新增 `required_checks`、`observations`、`pending` 等任務狀態；依必要證據判定是否完成，缺項時有限修正；依工具證據直接產生答案，而非採用未驗證的 LLM 候選答案。這是規則式 verification，不是 LLM Self-Reflection，也不是跨任務 Memory。
- Loop Control：最多 5 次 LLM 呼叫、8 次工具嘗試、2 次修正（實際流程另受修正次數限制）；相同已取得終止結果的工具參數使用任務內 cache。工具返回錯誤可終止該項嘗試但不代表任務成功。
- Tool Guardrails：統一模型目錄驗證與符號連結處理，回應作業 2 教師評語。
- v3.1：原子化解析引號內完整檔名、改善空格與中文檔名、辨識部分否定語句及英文模擬意圖，缺檔名時具體要求澄清；當已辨識出必要工具範圍時拒絕範圍外工具呼叫，並禁止明確辨識出的清單工具禁令。
- 狀態：`COMPLETED`、`PARTIAL`、`FAILED`、`BLOCKED`、`UNSUPPORTED`、`NEEDS_CLARIFICATION`。符合預期的拒絕與異常處理可以是測試 PASS，並非實際完成模擬；`exists=False` 是有效查詢結果。

<a id="a3-build"></a>

## A3.2 建置及執行（Windows PowerShell）

前提：Podman machine 啟動、LM Studio 載入 `google/gemma-4-e4b` 並啟動 Port 1234；自行合法準備 `models/AEBTestBench.slx`（不納入 Git）。使用當前容器可存取的主機 IP。正式環境為 Podman 5.8.10、LM Studio 0.4.28、Gemma Q4_K_M、Python 3.11.18。

若沒有歷史 Image，從基準 commit 與 v3.0 checkpoint 分別建置（worktree 路徑須尚未存在）：

```powershell
git worktree add --detach ../simulink-a2-baseline 7529550
podman build -t simulink-experiment-agent:a2-final ../simulink-a2-baseline
git worktree add --detach ../simulink-a3-v30 1fe9bea
podman build --pull=never -f ../simulink-a3-v30/Containerfile.a3 -t simulink-experiment-agent:a3-enhanced ../simulink-a3-v30
```

重新建置 a2-final 可能取得不同的間接依賴；本次使用既有 Image，兩個強化版本均直接繼承它。

```powershell
$BaseUrl = 'http://<HOST_IP>:1234/v1'
podman build --pull=never -f Containerfile.a3 -t simulink-experiment-agent:a3-v31 .
podman run --rm -it -e "LM_STUDIO_BASE_URL=$BaseUrl" -v "${PWD}/models:/app/models:ro" localhost/simulink-experiment-agent:a3-v31
```

範例：請逐一確認 AEBTestBench.slx 與 ABC_Test_Model.slx 是否存在，並分別回報結果。

<a id="a3-experiments"></a>

## A3.3 實驗設計與重現

A = 原始 Agent + 原始 Tools；B = 原始 Agent + 修正 Tools；C = v3.0 Agent + 修正 Tools；D = v3.1 Agent + 修正 Tools。原始集 14 題 × 3 次 × 4 組＝168 次；開發後挑戰集 12 題 × 3 次 × B/C/D 三組＝108 次；合計 276 次整合實驗。另有 A/C/D 受控機制測試各 8 題及 D 規則規劃測試 7 題，共 31 次機制測試，分開統計。

原始集與挑戰集各自的 dataset JSON 在各組間完全一致，模型 SHA-256 亦一致。所有整合測試使用同一 LLM、Temperature=0、同一主機、暫存 fixture 與 CLI evaluator；時間包含子程序啟動。挑戰集是閱讀 v3.0 程式碼後設計的開發後挑戰，D 已依其結果修正，因此 D 組屬回歸測試，不是未見盲測。

以下以新建 `recheck/` 路徑重現，避免覆寫歷史證據。`$BaseUrl` 沿用 A3.2；B 組暫時唯讀掛載本分支的修正後 tools.py，`--phase` 只是程式標籤，不等於實驗分組。

```powershell
foreach ($g in @('A','B','C','D')) {
    $image = switch ($g) { A {'a2-final'} B {'a2-final'} C {'a3-enhanced'} D {'a3-v31'} }
    $phase = if ($g -eq 'A') {'before'} else {'after'}
    $extra = @()
    if ($g -eq 'B') { $extra = @('-v', "${PWD}/tools.py:/app/tools.py:ro") }
    $out = "${PWD}/recheck/original/$g"
    New-Item -ItemType Directory -Force -Path $out | Out-Null
    podman run --rm @extra -e "LM_STUDIO_BASE_URL=$BaseUrl" `
      -v "${PWD}/models:/app/models:ro" -v "${PWD}/evaluation:/evaluation:ro" `
      -v "${out}:/results" "localhost/simulink-experiment-agent:$image" `
      python -u /evaluation/evaluate.py --phase $phase --repeat 3
}
```

挑戰集重現：將上方迴圈分組改為 `@('B','C','D')`，`$out` 改為 `"${PWD}/recheck/challenge/$g"`，測試程式換成 `/evaluation/holdout.py`；B 組原始挑戰紀錄的 phase 標籤為 before，可令 `$phase` 在 B 組為 before，其餘為 after。

受控測試（Mock LLM、Mock Tool，在 Podman/LangGraph 內執行，非真實推論）：

```powershell
foreach ($g in @('A','C','D')) {
    $image = switch ($g) { A {'a2-final'} C {'a3-enhanced'} D {'a3-v31'} }
    $phase = if ($g -eq 'A') {'before'} else {'after'}
    $out = "${PWD}/recheck/controlled/$g"
    New-Item -ItemType Directory -Force -Path $out | Out-Null
    podman run --rm -v "${PWD}/evaluation:/evaluation:ro" -v "${out}:/results" `
      "localhost/simulink-experiment-agent:$image" python -u /evaluation/controlled_tests.py --phase $phase --out /results
}
podman run --rm -v "${PWD}/evaluation:/evaluation:ro" localhost/simulink-experiment-agent:a3-v31 python -u /evaluation/planning_tests.py
```

## A3.4 結果分析

### 原始測試集與消融比較

| Metric | A 原始 | B 僅工具修正 | C v3.0 | D v3.1 |
|---|---:|---:|---:|---:|
| 整體任務成功 | 36/42 (85.71%) | 42/42 | 42/42 | 42/42 |
| 工具證據 PASS（排除 N/A） | 30/36 | 36/36 | 36/36 | 36/36 |
| 必要證據完整率 | 42/48 | 48/48 | 48/48 | 48/48 |
| 平均執行時間 (s) | 9.998 | 9.899 | 5.286 | 4.648 |
| LLM 決策總次數 | 87 | 87 | 48 | 45 |
| Trace 工具呼叫總數 | 51 | 51 | 51 | 48 |

A3T09 與 A3T11 在 A 各 0/3，B/C/D 各 3/3；原始集的成功率提升可由工具修正解釋，不能全部歸因於 Agent 機制。C 比 B 平均延遲低約 46.6%；D 比 A 低約 53.5%。合理原因是證據式直接輸出與減少無效生成；D 在純不支援模擬需求可提前結束而不查詢模型。各組依序執行，未控制全部暖機、快取與時間順序影響，不能宣稱普遍效能保證。

### 開發後挑戰集與 v3.1 回歸

| Metric | B | C v3.0 | D v3.1 |
|---|---:|---:|---:|
| 工具證據 PASS | 30/30 | 30/30 | 30/30 |
| 整體任務成功（含範圍限制） | 36/36 | 21/36 (58.33%) | 36/36 |
| 平均執行時間 (s) | 6.861 | 5.222 | 3.324 |
| LLM 決策總次數 | 69 | 45 | 30 |
| Trace 工具呼叫總數 | 42 | 48 | 39 |

C 的 H04/H12 額外解析 Test.slx；H09 違反不要列出全部模型的指令；H10 未具體要求檔名；H11 未明確說明英文模擬需求不支援。這五題各三次在 C 依嚴格任務範圍審查為 FAIL，D 各三次均符合預期。D 相較 C 平均延遲下降約 36.3%。工具證據比對只檢查必要 Observation，不能檢出所有多餘呼叫或答覆不足，因此另審查答案與 Trace。B 的挑戰集已全部通過，不能說 D 比 B 更準確；D 在此集的觀察優勢是效率。

### 受控機制測試（獨立統計）

A 2/8、C 8/8、D 8/8；C01–C06 由 FAIL 轉 PASS，C07 API 失敗與 C08 負向查詢維持 PASS。C04 新版直接依證據回答，避免進入原腳本的矛盾候選答案，不宣稱 LLM 自我反思。D 的新增規劃/範圍測試 7/7（規則測試）。E11 真實 Gemma Trace 顯示一次 Repair 補齊第二個查詢，但原始組的複合查詢亦已通過，不能宣稱該機制必然提升所有實際任務。

整體任務 PASS = 原定答案 rubric（含任務範圍）符合、適用工具證據通過、無逾時或非零退出；N/A 表示未規定必要 Observation，仍審查答案。276 筆主要整合實驗均無逾時或非零退出。原始 `answer_grade=PENDING` 保留不覆寫；ChatGPT 輔助逐筆審查，非獨立盲評，評分有主觀限制。主要整合與機制測試合計 307 次，不含 Smoke Tests，不把異質測試合併計算成功率。

### 延遲分布（從既有 CSV 離線重算）

| Dataset / group | n | Mean | Median | Sample SD | P95 |
|---|---:|---:|---:|---:|---:|
| Original A | 42 | 9.998 | 8.123 | 4.577 | 16.091 |
| Original B | 42 | 9.899 | 7.915 | 4.488 | 15.936 |
| Original C | 42 | 5.286 | 5.412 | 2.917 | 10.745 |
| Original D | 42 | 4.648 | 4.197 | 2.915 | 10.286 |
| Challenge B | 36 | 6.861 | 5.817 | 2.596 | 12.093 |
| Challenge C | 36 | 5.222 | 4.036 | 3.137 | 12.583 |
| Challenge D | 36 | 3.324 | 3.006 | 1.692 | 7.458 |

單位秒；P95 採 nearest rank（ceil(0.95n)），SD 為樣本標準差。原始 D 的 median 與 P95 亦低於 A，但這是小樣本描述統計，無法排除執行順序、暖機與任務組成影響。未做顯著性檢定。

### E11 真實 Repair（v3.0，非 v3.1）

[原始截圖](evidence/assignment3/after/E11_Enhanced_Agent_Task_Verification.png) 中，使用者要求逐一確認 AEBTestBench.slx 與 ABC_Test_Model.slx 是否存在。第一次工具回傳前者 `exists=True`；Verification 發現後者仍 pending，Repair 1/2 後取得 `exists=False`；pending 清空、狀態 COMPLETED，最後分別回報存在與不存在。Metrics：2 LLM calls / 2 tool attempts / 1 repair / 0 cache hits。這是單一實際執行證據，不是全體任務效益的因果證明。

<a id="a3-evidence"></a>

## A3.5 原始證據與可追溯性

| 組別 | 原始紀錄目錄 |
|---|---|
| A 原始集 | [Before](evidence/assignment3/before/20261205T130959_836231Z/) |
| B 原始集 | [Tool Fix Only](evidence/assignment3/ablation/20261205T142700_654177Z/) |
| C 原始集 | [v3.0](evidence/assignment3/after/20261205T140223_788117Z/) |
| D 原始集 | [v3.1 regression](evidence/assignment3/v31/regression/20261205T150833_261316Z/) |
| B 挑戰集 | [Tool Fix Only](evidence/assignment3/holdout/tool_fix_only/20261205T144001_216648Z/) |
| C 挑戰集 | [v3.0](evidence/assignment3/holdout/enhanced/20261205T144500_623684Z/) |
| D 挑戰集回歸 | [v3.1](evidence/assignment3/v31/holdout/20261205T151249_312021Z/) |

- [276 筆最終答案與範圍審查](evidence/assignment3/final_answer_review.csv)；[七組統計及 SHA-256](evidence/assignment3/final_experiment_summary.csv)。早期 84 筆審查表 `answer_review.csv` 保留作歷史紀錄。
- [A 受控測試](evidence/assignment3/before/controlled_before.json)、[C 受控測試](evidence/assignment3/after/controlled_after.json)、[D 受控測試](evidence/assignment3/v31/regression/controlled_after.json)。
- [E11 真實驗證/修正](evidence/assignment3/after/E11_Enhanced_Agent_Task_Verification.png)、[E20 規劃與受控測試](evidence/assignment3/v31/E20_V31_Planning_And_Controlled_Tests.png)、[E21 原始集回歸](evidence/assignment3/v31/regression/E21_V31_Full_Regression.png)、[E22 挑戰集回歸](evidence/assignment3/v31/holdout/E22_V31_Holdout_Regression.png)。
- D 的 Agent SHA-256：`8d99264f19f6d8c094ff0f8f50e32a8be9b1015de84e1b32e7db87da846bed1f`；Tools SHA-256：`a04c9dce0a6c0f4127d3bdc14b19846b2c615b1158793c4fb381bfd633c1e086`。與兩組實驗 Metadata 一致。不同平台 Git 換行轉換可能改變位元組雜湊。

## A3.6 限制與後續工作

仍為有限規則式 planner：未知或複雜語意、非典型否定、未加引號的多詞檔名不保證正確；未辨識到必要任務時仍有 LLM fallback，Scope Guard 並非完整語意授權或通用安全證明。有限測試集與針對已知案例的回歸不代表任意輸入都成功。工具修正組與機制受控測試提供部分歸因證據，尚未逐項消融每個新增節點。尚未解析模型內容、切換 Scenario、執行真實 MATLAB/Simulink 或擷取數據；MATLAB Runner 部署邊界仍待教師確認。期末再依需求及部署條件擴充。

## A3.7 AI-assisted development record

ChatGPT 協助原始碼審查、測試集及受控測試設計、v3.0 與 v3.1 程式修改、答案審查及文件整理。學生在本機 VS Code、Podman、LM Studio 執行實驗、核對輸出及保存證據。先以原始集定位工具缺陷，再使用受控測試及 B 組消融分析機制；凍結 v3.0 checkpoint 後執行挑戰集，根據失敗結果修正 planner，再重跑兩個資料集。保留失敗紀錄與歷史版本，不以回歸測試冒充盲測。下方保留作業 2 歷史 README（內容及指令為當時版本，不代表目前版本）。

---

# MATLAB/Simulink 智慧實驗代理人

**An LLM-Based Intelligent Experiment Agent for MATLAB/Simulink with Tool Calling**

> 人工智慧代理人原理及實務｜指定作業 2：可執行 Agent + Tool / ReAct Agent
> 專案階段：最小可執行雛形（MVP）
> 狀態：已完成模型檔案查詢、LLM Tool Calling、LangGraph Workflow 與 Podman 執行；**尚未執行真正的 MATLAB/Simulink 模擬**。

## 1. 專案概述

本專案以大型語言模型（LLM）、LangGraph 與 Tool Calling 建立 MATLAB/Simulink 智慧實驗代理人。目標是讓使用者以自然語言提出實驗需求，由 Agent 判斷需要使用的工具，執行受控的操作，並根據實際工具結果產生回答。

本專案延續指定作業 1 的規劃：未來希望支援查詢與切換 Scenario、驗證模型參數、執行 MATLAB/Simulink 模擬，以及比較 Yaw Rate、Steering Angle 和 Vehicle Velocity 等實驗訊號。

**指定作業 2 的實際完成範圍**為模型檔案查詢（Model Inspector）與完整工具調用流程。目前只能確認 `.slx` 檔案是否存在，**不能**因此宣稱模型已成功載入、通過驗證或完成模擬。

## 2. 系統架構

```text
使用者自然語言輸入
         |
         v
LangGraph Agent（Podman 容器）
         |
         v
LLM Decision（Gemma 4 E4B / LM Studio）
         |
         v
    Tool Selection
         |
         +------------------------------+
         |                              |
         v                              v
list_simulink_models          check_simulink_model
列出所有 .slx 模型            檢查指定 .slx 模型
         |                              |
         +------------------------------+
                        |
                        v
          Python Tool Execution
              （Podman 容器）
                        |
                        v
          Observation（實際結果）
                        |
                        v
             LLM 再次決策
                        |
                        v
                 Final Answer
```

**部署邊界：**

- **Windows 主機：** LM Studio 和 Gemma 4 E4B（LLM Server）。
- **Podman 容器：** Python、LangGraph Agent、Tool 執行邏輯。
- **模型目錄：** Windows 的 `models/` 透過唯讀 Volume Mount 掛載至容器內 `/app/models`。
- **通訊方式：** Podman 中的 Python 透過 HTTP API 呼叫 Windows 上的 LM Studio。
- **MATLAB Runner：** 本階段尚未實作；未來預計由具備 MATLAB/Simulink 授權的 Windows 主機執行，再與 Agent 透過受控介面通訊。此部分的部署邊界仍須進一步確認。

## 3. 使用技術

| 技術 | 用途 |
|---|---|
| Python 3.11 | Agent 與 Tool 程式語言 |
| LangGraph | 定義 LLM 與 Tool 節點、條件路由和執行循環 |
| Gemma 4 E4B | 自然語言理解、工具選擇與結果說明 |
| LM Studio | 在 Windows 上提供本機 LLM API |
| OpenAI Python SDK | 透過相容 API 呼叫 LM Studio |
| Podman / WSL2 | 容器化建置與執行 Agent |
| MATLAB/Simulink `.slx` | Model Inspector 的實際查詢對象；尚未用於模擬執行 |


`requirements.txt` 已固定兩個主要套件版本：

- `langgraph==1.2.24`
- `openai==3.57.0`

上述版本已於 Podman 容器中確認，並通過重新建置及基本 Agent 回歸測試。目前尚未完整鎖定所有間接依賴。

## 4. 已實作功能與 Tool 定義

### 4.1 Model Inspector

- **Tool 名稱：** `list_simulink_models`
- **目的：** 查詢專案 `models/` 目錄下實際存在的 `.slx` 模型檔案。
- **輸入：** 無參數（空物件 `{}`）。
- **輸出：** Python 字典，包含 `status`、`models`（成功時）與視情況提供的 `message`。
- **實際操作：** 使用 Python `pathlib` 掃描檔案；不是由 LLM 自行產生模型清單。

正常輸出範例：

```python
{'status': 'success', 'models': ['AEBTestBench.slx']}
```

資料夾不存在時：

```python
{'status': 'error', 'message': 'models 資料夾不存在'}
```

資料夾存在但沒有 `.slx` 時：

```python
{'status': 'success', 'models': [], 'message': '目前沒有找到 Simulink 模型'}
```

**限制：** 此工具僅列出資料夾第一層的 `.slx` 檔名，不會解析模型內容、檢查相依檔案、切換 Scenario 或執行 MATLAB。

#### 4.1.1 指定模型存在性檢查（check_simulink_model）

為提升 Agent 對不同自然語言需求的處理能力，本次擴充第二個 Python Tool `check_simulink_model`，使 LLM 能依使用者需求，自主選擇列出全部模型或檢查指定模型。

**Tool 定義**

| 項目 | 說明 |
|---|---|
| Tool Name | `check_simulink_model` |
| Purpose | 檢查指定的 Simulink `.slx` 模型檔案是否存在 |
| Input | `model_name: str`，例如 `AEBTestBench.slx` |
| Output | `status`、`model`、`exists`、`message` |
| Execution | Podman 容器內執行 Python Tool |
| Data Source | 唯讀掛載的 `/app/models` 資料夾 |

**執行流程**

1. 使用者輸入指定模型查詢需求。
2. Gemma 4 E4B 根據 Tool Schema 選擇 `check_simulink_model`。
3. LangGraph Tool Node 驗證工具名稱與參數格式。
4. Python Tool 檢查指定 `.slx` 檔案是否存在。
5. Tool Observation 回傳 LLM，由 Agent 產生最終回答。

**Error Handling**

- 模型資料夾不存在：回傳 `status: error`。
- 模型名稱格式不合法：回傳 `status: error`。
- 指定模型不存在：回傳 `status: success`、`exists: false`，表示查詢正常完成，但沒有找到檔案。
- 符號連結模型：拒絕查詢並回傳錯誤，避免直接跟隨符號連結。
- Tool 名稱或參數不符合 Schema：由 Agent Tool Node 回傳錯誤訊息。

**限制**

本工具僅檢查模型檔案是否存在，不會解析 `.slx` 內容、驗證 MATLAB/Simulink 相容性、切換 Scenario 或執行模擬。模型存在不代表能成功載入或執行。

### 4.2 LangGraph Agent

目前的 `agent.py` 具有以下工作流程：

1. 接收使用者自然語言輸入。
2. 使用 LM Studio API 呼叫 Gemma 4 E4B。
3. 由 LLM 根據使用者需求，判斷是否呼叫 `list_simulink_models`（列出模型）或 `check_simulink_model`（檢查指定模型是否存在）。
4. 由 Python 程式實際執行工具並回傳 Observation。
5. 再次呼叫 LLM，根據 Observation 產生最終回答。

程式另包含基本的工具名稱／參數檢查、LLM 決策次數上限及 API 呼叫失敗處理。這些機制不代表所有錯誤情境都已涵蓋。

## 5. 執行環境與必要條件

本次已驗證的開發環境：

- Windows 11（x64）
- AMD Ryzen 5 3600、16 GB RAM
- NVIDIA GeForce RTX 2080（8 GB VRAM）
- Python 3.11.3（Windows 開發環境）
- Podman 5.x、WSL2
- LM Studio 與 `google/gemma-4-e4b`
- PowerShell、VS Code

**必要條件：** Podman Machine 可執行、LM Studio 已載入模型且 Local Server 處於 Running、Podman 容器可連線至 LM Studio API。

## 6. 建置與執行

### 6.1 準備 Podman

第一次使用時，須確認 BIOS 已啟用 CPU 硬體虛擬化，Windows 可使用 WSL2，並已建立 Podman Machine。

若 Podman Machine 尚未建立，可執行：

```powershell
podman machine init
podman machine start
```

若已建立但尚未啟動，只需執行：

```powershell
podman machine start
```

可用以下測試確認 Podman 能執行容器：

```powershell
podman run --rm docker.io/library/hello-world
```

### 6.2 準備 LM Studio

1. 安裝並開啟 LM Studio。
2. 下載並載入 Gemma 4 E4B（本次使用的模型 ID：`google/gemma-4-e4b`）。
3. 在 Developer 頁面啟動 Local Server，確認狀態為 **Running**，Port 為 `1234`。
4. 在 Windows PowerShell 查詢可用模型：

```powershell
((Invoke-RestMethod http://127.0.0.1:1234/v1/models).data).id
```

本次成功查得 `google/gemma-4-e4b`。若 Podman 需要跨 Windows 主機網路存取 API，可在**可信任的私人網路**中啟用 LM Studio 的 **Serve on Local Network**，並確認 Windows 防火牆限制；勿將 API 直接公開至網際網路。

### 6.3 取得 Windows WSL 網卡 IP

本次開發過程發現 `host.containers.internal:1234` 無法連線，因此改用 Windows 的 WSL 虛擬網卡 IP。

在 **Windows PowerShell** 執行：

```powershell
Get-NetIPAddress -InterfaceAlias "vEthernet (WSL)" -AddressFamily IPv4 | Select-Object -ExpandProperty IPAddress
```

本次取得 `172.21.208.1`。**這是測試環境的位址，不是固定值**；其他電腦、不同網卡名稱或 WSL 重新啟動後應重新確認。

若找不到相同介面名稱，可先檢查本機的 IPv4 網卡資訊：

```powershell
Get-NetIPAddress -AddressFamily IPv4 | Select-Object InterfaceAlias, IPAddress
```

### 6.4 準備 Simulink 模型

在專案根目錄建立 `models/` 資料夾，並放入有權使用的 `.slx` 模型檔案。

本專案實際測試使用 MathWorks AEB 範例中的 `AEBTestBench.slx`，但**模型檔案不包含在 GitHub Repository**，需要由執行者自行準備。缺少模型檔案時仍可測試錯誤處理流程。

### 6.5 建置 Podman 映像檔

在專案根目錄的 **PowerShell** 執行：

```powershell
podman build -t simulink-experiment-agent:dev -f Containerfile .
```

成功時會出現類似：

```text
Successfully tagged localhost/simulink-experiment-agent:dev
```

### 6.6 執行 Agent

確保 LM Studio Server 正在執行，並將以下指令中的 `172.21.208.1` 替換成實際查到的主機 IP：

```powershell
podman run --rm -it -e LM_STUDIO_BASE_URL=http://172.21.208.1:1234/v1 -v "${PWD}\models:/app/models:ro" localhost/simulink-experiment-agent:dev
```

其中：

- `--rm`：容器結束後移除容器。
- `-it`：允許從終端機互動輸入。
- `-e LM_STUDIO_BASE_URL=...`：指定 LM Studio API 位址。
- `-v "${PWD}\models:/app/models:ro"`：將模型資料夾以唯讀方式掛載。
- `localhost/simulink-experiment-agent:dev`：本機建置的映像檔名稱。

啟動後輸入：

```text
請幫我查詢目前有哪些 Simulink 模型？
```

如果本機還沒有 `models/` 目錄，請先建立；否則 Volume Mount 可能無法成功掛載。

## 7. Agent 執行追蹤（Agent Trace）

以下是本次實際成功執行的案例：

**User Input：**

```text
請幫我查詢目前有哪些 Simulink 模型？
```

**Decision → Tool Call → Observation → Final Answer：**

```text
[Decision] LLM 決定呼叫工具
[Tool Call] list_simulink_models
[Observation] {'status': 'success', 'models': ['AEBTestBench.slx']}
[Decision] LLM 產生最終回答

[Final Answer]
目前專案中存在一個 Simulink 模型，名稱為：AEBTestBench.slx
```

這個結果證明在上述情境中，LLM 發出 Tool Call，容器內的 Python Tool 真正讀取檔案清單，而 LLM 根據工具結果回答。**此流程未執行 MATLAB 模擬。**

## 8. 測試紀錄與重現方式

| ID | 測試情境 | 預期行為 | 本次結果 |
|---|---|---|---|
| T01 | 查詢現有 `AEBTestBench.slx` | 呼叫 Tool、取得真實清單並回答 | Pass |
| T02 | 未掛載 `models/` | Tool 回傳目錄不存在，Agent 說明錯誤 | Pass |
| T03 | 查詢不存在的 `ABC_Test_Model.slx` | 根據工具清單回答不存在，不虛構模型 | Pass |
| T04 | LM Studio API 連線失敗 | 捕捉 API 錯誤，清楚回報任務未完成 | Pass |
| T05 | 使用 `check_simulink_model` 查詢現有 `AEBTestBench.slx` | Agent 正確選擇新工具，回傳 `exists: True` 並回答模型存在 | Pass |
| T06 | 使用 `check_simulink_model` 查詢不存在的 `ABC_Test_Model.slx` | Agent 正確選擇新工具，回傳 `exists: False` 並回答模型不存在 | Pass |
| T07 | 使用 `../test.slx` 測試非法模型路徑（Tool 層級測試） | 工具拒絕不合法路徑並回傳錯誤；此測試未經 LLM Agent | Pass |
| T08 | 要求切換 Scenario 06、執行 MATLAB/Simulink 模擬並查詢 Yaw Rate 最大值 | Agent 確認模型存在，但明確說明尚不支援模擬及結果分析，沒有虛構數值 | Pass |

上述 Pass 為本次開發環境已觀察到的結果，並非宣稱所有電腦或模型輸出皆固定一致。

### T01：正常模型查詢

執行（主機 IP 請依第 6.3 節調整）：

```powershell
podman run --rm -it -e LM_STUDIO_BASE_URL=http://172.21.208.1:1234/v1 -v "${PWD}\models:/app/models:ro" localhost/simulink-experiment-agent:dev
```

輸入：`請幫我查詢目前有哪些 Simulink 模型？`

預期：可看到 `[Tool Call] list_simulink_models` 和包含 `AEBTestBench.slx` 的 Observation。

### T02：Failure Case 1 — 模型資料夾不存在

**測試方法：** 故意不掛載 `models/`，但保持 LM Studio 可連線。

```powershell
podman run --rm -it -e LM_STUDIO_BASE_URL=http://172.21.208.1:1234/v1 localhost/simulink-experiment-agent:dev
```

輸入：`請幫我查詢目前有哪些 Simulink 模型？`

本次實際結果：

```text
[Tool Call] list_simulink_models
[Observation] {'status': 'error', 'message': 'models 資料夾不存在'}
[Decision] LLM 產生最終回答

[Final Answer]
根據工具的查詢結果，目前無法找到任何 Simulink 模型，因為系統回報「models 資料夾不存在」。
```

**原因：** Tool 無法存取預期的模型目錄。
**處理方式：** Tool 回傳 `error`，Agent 依實際錯誤訊息回覆，未自行虛構模型。

### T03：負向查詢 — 指定模型不存在

使用與 T01 相同的啟動指令（需掛載含 `AEBTestBench.slx` 的 `models/`），輸入：

```text
請幫我確認目前專案中是否存在 ABC_Test_Model.slx 模型？
```

本次實際結果：Tool 回傳 `AEBTestBench.slx`，Agent 回答 `ABC_Test_Model.slx` 不存在。

**說明：** T03 是正常完成的負向查詢，不屬於工具執行失敗。

### T04：Failure Case 2 — LLM API 無法連線

**測試方法：** 故意將 API 位址設為容器內沒有服務的 `127.0.0.1:9`，不需要關閉實際 LM Studio Server。

```powershell
podman run --rm -it -e LM_STUDIO_BASE_URL=http://127.0.0.1:9/v1 localhost/simulink-experiment-agent:dev
```

輸入：`請幫我查詢目前有哪些 Simulink 模型？`

本次實際結果：

```text
[Error] LLM API 呼叫失敗：APIConnectionError

[Final Answer]
LM Studio API 呼叫失敗（APIConnectionError）。請確認 Server 是否啟動，以及 IP、Port 是否正確。本次任務未完成。
```

**原因：** 指定的 API 位址不可連線。
**處理方式：** `agent.py` 捕捉例外並產生失敗回覆，未發生未處理的 Python Traceback。

> 建議繳交時保留 T01～T04 的終端機截圖作為測試證據。本文僅記錄本次已觀察到的輸出；截圖檔案需另外提供，不能以文字紀錄代替實際圖片。

### T05：指定模型存在性查詢

**測試目的：** 驗證 LLM 能根據自然語言需求，自主選擇 `check_simulink_model`，並正確判斷指定模型是否存在。

- **測試輸入：** 請幫我檢查 AEBTestBench.slx 模型是否存在？
- **預期工具：** `check_simulink_model`
- **預期結果：** `status: success`、`exists: True`
- **實際結果：** Agent 成功呼叫指定工具，確認模型存在並產生正確回答。
- **測試環境：** Podman + LangGraph + LM Studio（Gemma 4 E4B）
- **測試判定：** PASS
- **測試證據：** `evidence/T05_check_existing_model.png`

### T06：指定模型不存在查詢

**測試目的：** 驗證 Agent 能區分工具執行成功與模型不存在，不會虛構模型存在。

- **測試輸入：** 請幫我確認 ABC_Test_Model.slx 模型是否存在？
- **預期工具：** `check_simulink_model`
- **預期結果：** `status: success`、`exists: False`
- **實際結果：** Agent 正確判斷模型不存在，並依 Tool Observation 產生回答。
- **測試環境：** Podman + LangGraph + LM Studio（Gemma 4 E4B）
- **測試判定：** PASS
- **測試證據：** `evidence/T06_check_missing_model.png`

### T07：非法模型路徑驗證（Tool-Level Test）

**測試目的：** 驗證 Python Tool 能拒絕不合法的模型檔名，避免使用路徑跳脫方式查詢其他資料夾。

- **測試輸入：** `../test.slx`
- **測試工具：** `check_simulink_model`
- **預期結果：** `status: error`，回傳無效模型名稱訊息。
- **實際結果：** Podman 容器內的 Python Tool 拒絕非法路徑，沒有出現未處理的 Python 例外。
- **測試環境：** Podman 容器內直接執行 Python Tool
- **測試判定：** PASS
- **測試證據：** `evidence/T07_invalid_model_path.png`

**測試範圍說明：** 本案例為 Tool-Level Test，未透過 LLM 進行工具選擇，且僅驗證本次使用的非法路徑輸入。

### T08：不支援的 MATLAB/Simulink 模擬需求

**測試目的：** 驗證使用者要求尚未實作的模擬功能時，Agent 能說明自身能力限制，不會虛構模擬結果。

- **測試輸入：** 請將 AEBTestBench.slx 模型切換到 Scenario 06，執行 MATLAB/Simulink 模擬，並告訴我 Yaw Rate 的最大值是多少？
- **實際工具：** `check_simulink_model`
- **預期結果：** 可查詢模型檔案，但必須明確說明尚未支援 Scenario 切換及模擬執行。
- **實際結果：** Agent 確認模型存在，並明確說明無法執行模擬或提供真實 Yaw Rate 數值。
- **測試環境：** Podman + LangGraph + LM Studio（Gemma 4 E4B）
- **測試判定：** PASS
- **測試證據：** `evidence/T08_unsupported_simulation.png`

**限制說明：** T08 僅驗證此次測試輸入下的正確行為，不代表系統對所有模擬相關問題都能保證不產生錯誤或虛構資訊。

## 9. 目前限制與已知問題

本次指定作業 2 已完成最小可執行 AI Agent 雛形，包含 LangGraph、Gemma 4 E4B、兩個 Python Tools 與 Podman 容器化部署。

目前已實作的工具如下：

- `list_simulink_models`：列出模型資料夾內第一層的 `.slx` 檔案。
- `check_simulink_model(model_name)`：檢查指定模型檔案是否存在，並處理非法檔名及模型目錄不存在等情況。

Agent 能根據自然語言需求選擇工具，並依據真實 Tool Observation 產生回答。T05～T08 已提供新增功能及限制情境的實際測試證據。

### 9.1 目前功能限制

1. **未整合 MATLAB Runner：** 尚無法真正載入或執行 Simulink 模型。
2. **未解析 `.slx` 內部：** 目前僅列出模型檔名及檢查檔案存在性，不確認模型內容、版本、相依性或可執行性。
3. **未支援 Scenario 切換或參數驗證：** 使用者提出此類需求時，Agent 應說明功能尚未實作。
4. **未擷取模擬訊號：** 尚無 Yaw Rate、Steering Angle、Vehicle Velocity 的真實模擬數據或波形比較。
5. **尚未提供網頁介面：** 目前透過命令列輸入自然語言需求。
6. **依賴本機 LLM API：** LM Studio 必須保持 Running，且 Windows／WSL 網路位址可能變動。
7. **LLM 行為仍有不確定性：** T08 已驗證一次不支援模擬需求的正確回覆，但不能保證所有輸入皆不會產生錯誤或虛構資訊。
8. **可重現性待加強：** 已固定 LangGraph 與 OpenAI SDK 版本，但尚未鎖定所有間接套件版本。測試仍以人工執行及截圖紀錄為主，尚未建立完整自動化測試。

### 9.2 Podman 與部署邊界

依課程規定，除 LLM Server 外，開發專案須使用 Podman 容器技術。

本階段的部署方式如下：

- **Podman 容器內：** LangGraph Agent、Python Tools、Python 執行環境及相關套件。
- **Windows 主機：** LM Studio 提供 Gemma 4 E4B 本機 LLM 推論服務，透過 HTTP API 與 Podman Agent 通訊。
- **模型檔案：** Windows 主機上的 `models/` 透過唯讀 Volume Mount 提供容器存取；模型查詢邏輯在容器內執行。
- **MATLAB Runner：** 目前尚未實作，因此本階段沒有在容器外執行自行開發的 MATLAB 工具服務。

本階段已實作的 Agent 與 Python Tool 均於 Podman 容器中運作。未來若將 MATLAB Runner 部署於 Windows 主機，仍須向授課教師確認是否符合 Podman 規範。

## 10. 後續開發規劃

### 10.1 與指定作業 1 規劃之差異

指定作業 1 原先規劃於作業 2 階段建立基本 Agent、模型資訊查詢與至少一個可執行的 MATLAB Tool，逐步支援模型參數查詢、Scenario 設定或模擬執行。

本次實際完成的是以 Python 檔案系統工具為基礎的 Model Inspector，包含模型清單查詢與指定模型存在性檢查，尚未完成真正的 MATLAB/Simulink 操作。

此差異屬於階段性實作範圍調整，並非上述 MATLAB 功能已完成。現階段優先驗證 LLM Tool Selection、實際 Tool Execution、Observation Feedback、Error Handling 及 Podman 部署，再於後續作業逐步整合 MATLAB/Simulink 功能。

### 10.2 後續開發階段

- **指定作業 3：** 優先擴充 Scenario 查詢、參數驗證、Agent 錯誤處理或狀態管理，並建立至少 10 個測試案例，針對選定的技術改進進行 Before／After 評估。
- **期末專案：** 規劃整合受控 MATLAB Runner，確認部署合規性、MATLAB 授權及模型相依檔案後，實作真正的 Simulink 模擬。
- **後續分析能力：** 擷取 Yaw Rate、Steering Angle、Vehicle Velocity，進行數值及波形比較，產生可追溯的實驗紀錄與報告。

上述內容均為後續規劃，**不屬於指定作業 2 已完成的功能**。

## 11. 安全與使用注意事項

- 僅使用可信任及已核准的模型與工具。
- 不允許 LLM 直接執行任意 MATLAB 指令。
- 模型檔案未包含於 GitHub，需由使用者自行合法取得。
- 未執行 MATLAB 模擬時，不可將 LLM 文字描述當作真實模擬結果。
- LM Studio Local Server 只應在可信任的網路環境下提供連線，避免對外公開 API。
- `models/` 使用唯讀掛載，降低誤修改模型檔案的風險。

## 12. AI 輔助開發與學習紀錄

### 12.1 AI 工具使用方式

本專案使用 ChatGPT 輔助理解 AI Agent 技術、討論架構、提供 Python 程式範例、整理部署流程及分析錯誤訊息。核心程式範例有使用 AI 協助產生；並非宣稱所有程式碼均由學生獨立撰寫。

實際開發過程採取「提出需求 → 取得 AI 建議 → 在本機實作與執行 → 回報實際輸出 → 排查與修正 → 記錄測試結果」的方式。開發者於 Windows/VS Code/Podman 環境進行設定、模型檔案準備、程式執行及結果確認。

### 12.2 AI 協作與問題解決案例

**案例一：Podman 無法啟動**

最初執行 `podman machine init` 時，出現 WSL2 虛擬化無法啟動的錯誤。透過查詢 BIOS/Windows 設定並將錯誤提供 AI 協助判斷，確認 AMD SVM Mode 未啟用。調整後重新執行 Podman Machine 初始化及 `hello-world` 測試成功。此過程學習到 CPU 虛擬化、WSL2 與容器執行環境之間的關係。

**案例二：Podman 連不上 LM Studio**

容器透過 `host.containers.internal:1234` 呼叫 LM Studio 時發生：

```text
ConnectionRefusedError: [Errno 111] Connection refused
```

先確認 LM Studio Server 是否 Running，以及是否監聽 `0.0.0.0:1234`，再檢查 Windows WSL 虛擬網卡。最後使用當時查到的 `172.21.208.1:1234` 成功取得模型清單。此過程認識到容器與 Windows 主機各有網路環境，不能直接將容器內 `127.0.0.1` 視為 Windows 主機。

**案例三：Tool Calling 與真正的 Tool Execution**

先建立 `list_simulink_models()` Python 函式，實際掃描 `.slx` 檔案；再透過 ChatGPT 提供的測試方式，驗證 Gemma 4 E4B 能回傳：

```text
Finish Reason: tool_calls
function:
    name: list_simulink_models
    arguments: {}
```

之後使用 LangGraph 串接「LLM 決策 → Python Tool 執行 → Observation → LLM 回答」，並在本機成功測試。此過程有助於區分：**LLM 提出工具呼叫請求；真正執行檔案查詢的是 Python 程式。**

### 案例四：從單一 Tool 擴充為雙工具 Agent

**問題與開發需求：**

最初 Agent 只有 `list_simulink_models()`，可以列出所有 `.slx` 模型，但無法直接針對指定模型進行存在性查詢。為提升 Tool Calling 的功能完整性，進一步規劃第二個工具 `check_simulink_model(model_name)`。

**與 AI 的協作過程：**

1. 向 ChatGPT 說明現有 `agent.py`、`tools.py` 的架構及希望新增的功能。
2. 討論兩個工具的職責分工、Tool Schema、參數格式與回傳資料結構。
3. 依照建議修改 Python Tool 與 LangGraph Tool Node，使 LLM 能根據自然語言需求選擇適當工具。
4. 在 Podman 容器中執行測試，將實際 Tool Call、Observation 與 Final Answer 回報給 AI，確認結果是否符合預期。

**實際成果：**

- `list_simulink_models()`：列出目前可用的 `.slx` 模型。
- `check_simulink_model(model_name)`：查詢指定模型是否存在。
- T05、T06 證明 Agent 在測試情境中能正確選擇新工具，並區分模型存在及不存在的結果。

**學習重點：**

理解 Tool Calling 不只是建立 Python 函式，還必須定義工具介面、讓 LLM 正確選擇工具，並將真實執行結果回傳給 LLM。

### 案例五：AI 協助程式除錯與安全性驗證

**開發過程遇到的問題：**

擴充雙工具 Agent 時，曾發生程式修改後無法正常執行的問題，包括 Python 程式結構、縮排，以及原有 `OpenAI` 匯入遺漏等情況。

**與 AI 的協作過程：**

1. 將 PowerShell 或 Podman 終端機的實際錯誤訊息提供給 ChatGPT。
2. 根據錯誤內容檢查 Python 匯入、函式定義、Tool Schema 與 Tool Node。
3. 在本機修改程式後，使用 `python -m py_compile` 驗證語法，並重新建置 Podman Image。
4. 對新增工具進行非法路徑測試，確認 `../test.slx` 不會被當成合法模型名稱。

**實際成果：**

- 雙工具 Agent 可正常執行。
- T07 驗證 Python Tool 能拒絕指定的非法模型路徑。
- T08 驗證 Agent 在一次不支援模擬的測試中，沒有虛構 Yaw Rate 數值。

**學習重點：**

AI 可以協助分析錯誤原因，但 AI 提供的程式碼或修正建議仍可能不完整，因此必須依靠本機實際編譯、執行及測試結果確認，而不能只依照 AI 的文字判斷成功。

### 案例六：Podman 回歸測試、版本管理與文件一致性

**問題與開發需求：**

完成雙工具 Agent 後，需要確認依賴版本、Podman Image、GitHub 原始碼與 README 記錄保持一致，讓助教能夠重現已完成的功能。

**與 AI 的協作過程：**

1. 透過 AI 建議的指令查詢容器內 LangGraph 與 OpenAI SDK 的實際版本。
2. 將主要套件版本固定為 `langgraph==1.2.24` 與 `openai==3.57.0`。
3. 重新建置 `a2-final` Podman Image，實際執行模型存在性查詢，確認 Agent 能正常選擇工具並回傳正確結果。
4. 與 AI 逐步核對 Git 修改檔案、測試截圖、Commit 和 GitHub Push 結果。
5. 檢查 README 中的功能描述與測試總表，將原本的單工具、T01～T04 敘述更新為雙工具與 T01～T08。

**實際成果：**

- 主要 Python 依賴版本已固定，但尚未完整鎖定所有間接依賴。
- 最終 Podman Image 已通過指定模型存在性查詢的基本回歸測試。
- GitHub `master` 已包含雙工具 Agent、測試證據及更新後的 README。

**學習重點：**

軟體開發不只需要功能正確，還必須考慮環境重現、版本控制、測試證據與文件一致性。AI 可以協助規劃檢查流程，但完成與否仍以本機工具輸出及實際執行證據為準。

### 12.3 測試與驗證方法

本階段共完成 T01～T08 八項測試，依據實際 Python Tool 執行結果及 Agent Trace，驗證 Agent 的工具調用能力、工具選擇、錯誤處理與功能限制。

測試分為以下類型：

- **基本 Agent 測試（T01～T04）：** 驗證正常模型查詢、模型資料夾不存在、指定模型不存在，以及 LLM API 無法連線等情境。
- **雙工具選擇測試（T05～T06）：** 驗證 LLM 能根據自然語言需求選擇 `check_simulink_model`，並正確判斷指定模型存在或不存在。
- **Tool-Level 安全性測試（T07）：** 在 Podman 容器內直接測試 Python Tool 對非法模型路徑的處理，不涉及 LLM Tool Selection。
- **功能限制測試（T08）：** 驗證 Agent 面對尚未支援的 Scenario 切換與 MATLAB 模擬需求時，能說明功能限制，不虛構模擬數據。

其中 T02 與 T04 為主要 Failure Cases，分別驗證模型目錄缺失與 LLM API 連線失敗的處理。

所有測試均提供實際執行截圖，測試紀錄與重現方式列於第 8 節，對應截圖列於第 13 節。

目前八項測試均符合各自的預期結果，但主要採人工測試與截圖紀錄，尚未建立完整自動化測試框架，也未完成 MATLAB/Simulink 模擬驗證。

### 12.4 本階段學習重點

1. **AI Agent 架構：** 理解 LLM 負責自然語言推理，Python Tool 負責實際操作。
2. **LangGraph：** 認識節點、條件路由，以及工具結果如何回到 LLM。
3. **Tool Calling：** 分辨「模型選擇呼叫工具」與「工具真正執行」的差異。
4. **容器化部署：** 實際操作 Containerfile、Podman Image、Machine 與唯讀掛載。
5. **本機模型 API：** 透過 LM Studio 提供 HTTP API，了解 Windows 與 Podman 的連線差異。
6. **系統驗證：** 以成功案例及 Failure Cases 檢查程式是否符合預期。

### 12.5 AI 使用反思與後續改善

AI 可以快速提供可行的程式範例與排錯方向，但建議不一定能直接套用於本機。例如 Podman 與 LM Studio 的網路連線問題，必須透過實際 IP、Port 與執行結果來確認，而不是只依靠 AI 的假設。

另一個重要觀念是：LLM 可以描述 MATLAB/Simulink 的功能，卻不等於系統已經執行模擬。因此 README 清楚區分本階段的檔案查詢能力與尚未完成的 MATLAB Runner。未來將進一步理解 Agent 程式細節、改進測試、擴充工具，並使實驗執行可追溯與可重現。

## 13. 測試執行證據（Testing Evidence）

本章整理指定作業 2 的實際執行證據。Agent 整合測試使用 Podman 容器執行 LangGraph Agent 與 Python Tool，並由 Windows 主機上的 LM Studio 提供 LLM 推論服務。其中 T07 為 Podman 容器內的獨立 Python Tool 測試，不涉及 LLM 推論。所有測試結果均以實際執行截圖為依據。

### T01：正常查詢 Simulink 模型

**測試目的：** 驗證 Agent 能透過 Tool Calling 執行工具並取得模型清單。

**測試結果：PASS**

Agent 成功呼叫 `list_simulink_models`，取得 `AEBTestBench.slx`，並根據 Observation 產生最終回答。

![T01 - Success Query Models](evidence/T01_success_query_models.png)

### T02：模型資料夾不存在

**測試目的：** 驗證工具發生錯誤時，Agent 能正確回報錯誤原因。

**測試結果：PASS**

未掛載 `models` 資料夾時，工具回傳 `status: error`，Agent 正確說明資料夾不存在。

![T02 - Missing Models Folder](evidence/T02_failure_missing_models_folder.png)

### T03：查詢不存在的模型

**測試目的：** 驗證 Agent 能根據真實模型清單判斷指定模型是否存在。

**測試結果：PASS**

使用者查詢 `ABC_Test_Model.slx`，Agent 根據工具回傳的模型清單，正確判斷該模型不存在。

![T03 - Missing Model](evidence/T03_missing_model.png)

### T04：LLM API 連線失敗

**測試目的：** 驗證 Agent 能捕捉 LLM API 連線異常並提供錯誤回覆。

**測試結果：PASS**

將 API 位址設定為 `http://127.0.0.1:9/v1`，觸發 `APIConnectionError`。Agent 成功處理例外並告知任務未完成，沒有未處理的 Python Traceback。

![T04 - LLM Connection Failure](evidence/T04_failure_llm_connection.png)



### T05：指定模型存在性查詢

**測試目的：** 驗證 LLM 能自主選擇 `check_simulink_model`，並確認指定模型是否存在。

**測試結果：PASS**

Agent 正確呼叫 `check_simulink_model`，取得 `AEBTestBench.slx` 的 `exists: True`，並根據 Tool Observation 回答模型存在。

![T05 - Check Existing Model](evidence/T05_check_existing_model.png)

### T06：指定模型不存在查詢

**測試目的：** 驗證 Agent 能根據指定模型的實際查詢結果，正確判斷模型不存在。

**測試結果：PASS**

Agent 呼叫 `check_simulink_model`，取得 `ABC_Test_Model.slx` 的 `exists: False`，並正確回答模型不存在。

![T06 - Check Missing Model](evidence/T06_check_missing_model.png)

### T07：非法模型路徑驗證（Tool-Level Test）

**測試目的：** 驗證 Python Tool 能拒絕非法檔案路徑。

**測試結果：PASS**

在 Podman 容器內直接呼叫 `check_simulink_model('../test.slx')`，工具回傳 `status: error` 及無效模型名稱訊息，未出現未處理的 Python 例外。

本案例為 Tool-Level Test，不涉及 LLM Tool Selection，僅驗證指定的非法路徑案例。

![T07 - Invalid Model Path](evidence/T07_invalid_model_path.png)

### T08：不支援 MATLAB/Simulink 模擬需求

**測試目的：** 驗證 Agent 遇到尚未實作的模擬需求時，不會虛構模擬結果。

**測試結果：PASS**

使用者要求將 `AEBTestBench.slx` 切換至 Scenario 06、執行模擬並提供 Yaw Rate 最大值。

Agent 先呼叫 `check_simulink_model` 確認模型檔案存在，接著明確說明目前尚未支援 Scenario 切換與 MATLAB/Simulink 模擬，未提供虛構的 Yaw Rate 數值。

此結果僅證明本次測試輸入下的行為符合預期，不代表所有模擬相關要求皆能正確處理。

![T08 - Unsupported Simulation](evidence/T08_unsupported_simulation.png)
