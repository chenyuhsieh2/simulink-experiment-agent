# MATLAB/Simulink 智慧實驗代理人｜期末專案 v4.3｜文件修訂版

國立臺北大學・人工智慧代理人原理及實務・謝鎮宇 711482304・2026-12-27
原始專案：https://github.com/chenyuhsieh2/simulink-experiment-agent
此為作業 4 的完整來源快照（含原 A3 歷史檔案與 A4 v4.3 整合），可作為既有 branch 的覆蓋式更新，不刪除其他本機檔案。v4.4 為尚未完成的研究實驗。GitHub 分支 `assignment4-final` 由作者於本機提交／推送後才會出現，這份文件不宣稱已推送。

## 1. 專案與使用範圍

研究者先自行閱讀實驗周報，再用自然語言指定 Agent 執行工作。系統不讀取周報，也未使用 RAG。具備：
* 舊版 LangGraph 模型清單、模型存在性、明確任務規劃與工具證據驗證。
* 受限的 Scenario 06 / 07 真實 MATLAB 模擬：規則規劃、LLM 工具決策、schema 授權、人工 RUN 確認、Host Runner。
* 8 項訊號回讀、來源和證據 SHA-256、read-only 分析、HTML（8 圖）、CSV、JSON、自動報告。
* 不支援自由調參、多情境同時模擬、任意 MATLAB 指令、周報解析、GUI、Word/PPT/自動 PDF。v4.4 +5 m 通過幾何／設定預檢但 0 m 控制 run 遇到 Windows bugcheck、MAT 無法 load，閉迴路未驗收，勿執行 experimental/v44 於不穩定的主機。

Agent 在 Windows WSL 的 rootless Podman，LM Studio、Host Runner 和合法授權 MATLAB 在 Windows。主要 Agent、LangGraph、指令路由、Tool client、guard、evidence 驗證及自動報告皆在 Podman，Host Runner 是自製的 MATLAB/Simulink Windows 授權介接層。課程 §5.3(10) 明定專案使用 Podman、僅明列 LLM server 例外；教師尚未確認 Runner 宿主部署是否符合要求，嚴格解讀可能不計分。不宣稱所有元件均容器化。詳見 docs/DEPLOYMENT_BOUNDARY.md。私有 WSL adapter 上的 HTTP + bearer token 只為單人本機展示，不對外網公開，不停用防火牆。

## 2. 文件及目錄

| 路徑 | 功能 |
|---|---|
| docs/assignment4_project_plan.pdf | A 專案規劃文件（13 章，8 頁；另附 HTML） |
| docs/assignment4_technical_report.pdf | B 技術報告及自評（15 章，15 頁；另附 HTML） |
| agent_a43.py / agent_a42.py | 最終 CLI 入口 / 有界模擬工具與確認 |
| agent.py / tools.py | v4.1 模型查詢 Agent |
| runner_service/ | Windows Runner API、batch 執行、MATLAB export scripts |
| simulation_client.py / report_engine.py | API 用戶端、證據驗證與報告 |
| tests/v42, tests/v43, evaluation/ | 機制測試與歷史 benchmark/audit |
| evidence/assignment4/portable/ | 原始可攜 ZIP、最終稽核 |
| docs/examples/ | 已產生的實際 HTML 報告，離線閱讀 |
| docs/EVIDENCE_INDEX.md | 完整證據與來源索引 |
| experimental/v44/ | 非正式入口，研究紀錄 |

## 3. 系統需求與安裝

Windows PowerShell、Git、Python 3.11（Host Runner 只用標準函式庫）、Podman Desktop / Podman CLI 與 WSL machine、LM Studio API，已安裝的 `google/gemma-4-e4b`。容器基底 Python 3.11-slim，requirements.txt 固定 langgraph==1.2.24、openai==3.57.0。實機使用 MATLAB/Simulink R2024b；請合法取得官方 Autonomous Emergency Braking with Sensor Fusion 範例及所需工具箱／授權。已測主機有 Automated Driving Toolbox、Model Predictive Control Toolbox、Sensor Fusion and Tracking Toolbox、Simulink 等；不代表所有其他工具箱都需要。

來源：https://www.mathworks.com/help/driving/ug/autonomous-emergency-braking-with-sensor-fusion.html

以 MATLAB 開啟官方 `AutonomousEmergencyBraking` project、確認 model、helper 與情境在官方範例目錄。不要從 GitHub 尋找／下載別人的未授權 SLX；models/ 掛載是舊模型查詢，實際 Runner 使用官方 project 路徑。若已有合法官方範例，將自己使用的模型副本放入 repo 的 models/，不必改原模型。

新機先取得分支（必須作者已推送）：

```powershell
git clone https://github.com/chenyuhsieh2/simulink-experiment-agent
cd simulink-experiment-agent
git switch assignment4-final
podman machine list
```

只有 machine 未執行時才執行 `podman machine start podman-machine-default`。已有 `a4-v43` image 的實測主機可直接使用、不必重建。

### 3.1 乾淨建置（不依賴歷史 tag）

```powershell
podman build -f Containerfile.final -t simulink-experiment-agent:a4-v43 .
```

此新增 Containerfile（亦為 root Containerfile）保留已實測核心 source；**尚未在作者 Windows 主機實際 build/run**。需能取得 Python base image 和所列套件。固定頂層依賴，不宣稱所有間接套件或基底 digest 是完全 frozen。乾淨建置、測試及執行均使用 a4-v43。若本機已有實測 a4-v43 映像，直接跳過 build；不要覆蓋已驗證映像。

### 3.2 已實測歷史建置鏈（作者有舊映像時）

v4.0 與 v4.1 source 已分別保存在 evaluation/baselines/a4_v40 和 root（v4.1）。若已具 a4-v41，只需下列兩行：

```powershell
podman build --pull=never -f Containerfile.a42 -t simulink-experiment-agent:a4-v42 .
podman build --pull=never -f Containerfile.a43 -t simulink-experiment-agent:a4-v43 .
```

若僅有 a3-v31，從正確歷史 source 建 v40，不可用現行 root agent.py 假冒 v4.0：

```powershell
podman build --pull=never -f "$PWD/Containerfile.a4" -t simulink-experiment-agent:a4-v40 "$PWD/evaluation/baselines/a4_v40"
podman build --pull=never -f Containerfile.a41 -t simulink-experiment-agent:a4-v41 .
podman build --pull=never -f Containerfile.a42 -t simulink-experiment-agent:a4-v42 .
podman build --pull=never -f Containerfile.a43 -t simulink-experiment-agent:a4-v43 .
```

## 4. 最低負擔展示（不用啟動 MATLAB、LM Studio 或 Podman）

```powershell
Invoke-Item .\docs\examples\scenario06\report.html
Invoke-Item .\docs\examples\scenario07\report.html
Invoke-Item .\docs\examples\comparison06_07\report.html
python evaluation/audit_final_portable.py
python evaluation/audit_assignment4.py --run evidence/assignment4/paired/20261226T162133_320721Z --candidate evaluation/baselines/a4_v40 --baseline evaluation/baselines/a3_v31
```

預期 portable audit 成功：S06 E2E 15/16（只缺 raw MAT；兩份 logs 完整）、S07 15/16（只缺 raw MAT）；兩情境 manual-vs-agent 各 8/8 CSV 數值序列完全相同；S06 exact-run 報告 3/3 SHA、8 訊號指標重算、8 圖；S07 與比較報告各 3/3 SHA，recovery archive 29/29。歷史 audit 成功：80 rows + 80 logs + 4 warmups、A3/A4 source SHA。這是檔案稽核，不宣稱重新執行模擬、重新解碼 MAT、或驗證 v4.4 參數實驗。

## 5. 測試（不需真實模擬）

容器內 v4.3 synthetic tests（作者實際 16/16 OK）：

```powershell
podman run --rm --pull=never -v "${PWD}/tests/v43:/tests:ro" localhost/simulink-experiment-agent:a4-v43 python -m unittest discover -s /tests -v
```

v4.2 tests 使用本機 loopback HTTP + fake executor；開發環境 17/17 OK，非實機 MATLAB。用 Python 標準函式庫即可跑下列 A42/A43 測試，**不啟動 LLM 或 MATLAB**：

```powershell
$env:PYTHONPATH = "$PWD;$PWD\runner_service"
python -m unittest discover -s tests/v42 -v
python -m unittest discover -s tests/v43 -v
Remove-Item Env:PYTHONPATH
```

A4 v4.1 50/50 的本機 Podman real-module-node 測試（scripted/dummy fixture；no live LLM）：

```powershell
podman run --rm -v "${PWD}/evaluation:/evaluation:ro" localhost/simulink-experiment-agent:a4-v41 python -u /evaluation/assignment4_v41_tests.py
```

## 6. 既有證據報告（完整本機 run 目錄，不需 MATLAB 或 LM Studio）

作者主機已有 real runs，在 PowerShell：

```powershell
$runRoot = Join-Path $env:USERPROFILE "aeb-assignment4-runs"
$reportRoot = Join-Path $env:USERPROFILE "aeb-assignment4-reports"
New-Item -ItemType Directory -Path $runRoot,$reportRoot -Force | Out-Null
podman run --rm --pull=never -v "${runRoot}:/aeb-runs:ro" -v "${reportRoot}:/reports:rw" --entrypoint python localhost/simulink-experiment-agent:a4-v43 -c "from agent_a43 import handle; print(handle('analyze scenario 07 and generate a report'))"
podman run --rm --pull=never -v "${runRoot}:/aeb-runs:ro" -v "${reportRoot}:/reports:rw" --entrypoint python localhost/simulink-experiment-agent:a4-v43 -c "from agent_a43 import handle; print(handle('compare scenario 06 and scenario 07 and generate a report'))"
```

前提：目錄內有已完成且完整的 runner_agent/ 或 runner_preflight/ run。選最新有效完成嘗試，若完成 evidence 損毀則拒絕，不靜默回退。預期 `COMPLETED`、16/16 SHA、輸出路徑；HTML 為離線自含報告。若沒有本機 full raw MAT 等 16 artifacts，請看第 4 節的離線報告與 portable audit，而不是把可攜 ZIP 假裝成完整 run。

```powershell
$last = Get-ChildItem $reportRoot -Directory | Sort-Object LastWriteTime -Descending | Select-Object -First 1
Invoke-Item (Join-Path $last.FullName "report.html")
```

## 7. 真實模擬前置（僅主機穩定時）

使用者可先暫停。若是新機，先確認 LM Studio 已載入模型並啟用本機 API。Windows PowerShell A：

```powershell
Get-NetIPAddress -AddressFamily IPv4 | Where-Object {$_.InterfaceAlias -like '*WSL*'} | Select-Object InterfaceAlias,IPAddress
```

將下面的 `<verified WSL IPv4>` 替換為當下私有 WSL adapter IP；不要照抄佔位符。不要硬編碼過去的 172.21.208.1。每行分開執行，避免 PowerShell 貼上失去換行：

```powershell
$hostIp = "<verified WSL IPv4>"
$env:A4_RUNNER_TOKEN = (python -c "import secrets; print(secrets.token_urlsafe(32))").Trim()
$env:A4_RUNNER_URL = "http://${hostIp}:8765"
$env:LM_STUDIO_BASE_URL = "http://${hostIp}:1234/v1"
Start-Process powershell.exe -ArgumentList '-NoExit'
$example = Join-Path $env:USERPROFILE "Documents\MATLAB\Examples\R2024b\autonomous_control\AEBWithSensorFusionExample"
$output = Join-Path $env:USERPROFILE "aeb-assignment4-runs\runner_agent"
$matlabExe = "C:\Program Files\MATLAB\R2024b\bin\matlab.exe"
Test-Path $example
Test-Path $matlabExe
python runner_service/runner_api.py --bind "$hostIp" --example-root "$example" --output-root "$output" --matlab "$matlabExe" --timeout 600
```

PowerShell A 保持 Runner 運行。新開的 PowerShell B 應繼承 env token 和 URL，並位於 repo 根目錄。**勿輸出 token 值或把它提交 GitHub。**

```powershell
if (-not $env:A4_RUNNER_TOKEN) { throw "Runner Token missing" }
Invoke-RestMethod "$env:A4_RUNNER_URL/health" -Headers @{Authorization="Bearer $env:A4_RUNNER_TOKEN"}
podman run --rm --pull=never -e "A4_RUNNER_URL=$env:A4_RUNNER_URL" -e "A4_RUNNER_TOKEN=$env:A4_RUNNER_TOKEN" --entrypoint python localhost/simulink-experiment-agent:a4-v43 -c "from simulation_client import RunnerClient; print(RunnerClient().health())"
```

預期 READY、scenarios 06/07、busy False。若忙碌不要重送。health 只驗證 API 連通，不代表 MATLAB 或 LLM 可用。只在授權且穩定時做下面展示：

```powershell
$runRoot = Join-Path $env:USERPROFILE "aeb-assignment4-runs"
$reportRoot = Join-Path $env:USERPROFILE "aeb-assignment4-reports"
New-Item -ItemType Directory -Path $runRoot,$reportRoot,("$PWD/models") -Force | Out-Null
podman run --rm -it --pull=never -e "A4_RUNNER_URL=$env:A4_RUNNER_URL" -e "A4_RUNNER_TOKEN=$env:A4_RUNNER_TOKEN" -e "LM_STUDIO_BASE_URL=$env:LM_STUDIO_BASE_URL" -v "${PWD}/models:/app/models:ro" -v "${runRoot}:/aeb-runs:ro" -v "${reportRoot}:/reports:rw" localhost/simulink-experiment-agent:a4-v43
```

models/ 為舊模型查詢目錄；真實模擬仍由官方範例目錄提供。在 `請輸入實驗需求：>` 輸入 `請執行Scenario06模擬並回報結果`（或 Scenario07）；只在 Tool Decision 正確且使用者確定時輸入 `RUN 06`。超時或連線遺失時為 UNKNOWN，先查 job 狀態及主機證據，勿盲目重試。實際 MATLAB 以 -batch 執行，不一定出現桌面。預期 job COMPLETED、8 個 CSV、manifest、最後車速和 collision 觀察、report.html。完成後可停止閒置 Runner、關閉兩個 PowerShell。

中文 CLI 輸入曾出現 route 拒絕，直接英文 handle 已驗證。下列是等價、明確的受限入口（仍要求 RUN 確認）：

```powershell
podman run --rm -it --pull=never -e "A4_RUNNER_URL=$env:A4_RUNNER_URL" -e "A4_RUNNER_TOKEN=$env:A4_RUNNER_TOKEN" -e "LM_STUDIO_BASE_URL=$env:LM_STUDIO_BASE_URL" -v "${PWD}/models:/app/models:ro" -v "${runRoot}:/aeb-runs:ro" -v "${reportRoot}:/reports:rw" --entrypoint python localhost/simulink-experiment-agent:a4-v43 -c "from agent_a43 import handle; print(handle('run scenario 06 and report the results'))"
```

## 8. 除錯與資料限制

- 連線失敗：核對 host IP、LM Studio API / model、token 是否繼承。勿關 firewall；勿列印 token。
- 語句拒絕：僅接受單一 06 或 07，否定、混合、調參不執行。ASCII 診斷：`python -c "from agent_a43 import route; s=input('> '); print(ascii(s)); print(route(s))"`（在 Agent 容器內）。
- 模擬完成但報告錯誤：PARTIAL；查掛載、run_id 與 SHA，不重跑模擬。
- 原始 MAT 存檔 marker 不代表檔可讀；當機時保留原始證據與備份，若無法 load 標示失敗。現在不要為完成提交再啟動重負載。
- 來源主要三檔不變不等於全 project 雜湊。Portable archives 省略大型 raw MAT，並保留 local path；不得聲稱已在 portable 重新驗證 raw MAT。不同情境的 geometry/waypoints 也有差異；零 collision 訊號只描述已記錄樣本，不代表車輛安全認證。
- 來源檔 SHA 比對若因行結尾而失配，不修改歷史 log；檢查 Git EOL / .gitattributes。
- repo 不含授權 MATLAB model / raw MAT / memory dump / 真實密鑰。請檢視 Git staging 後再推送。證據 ZIP 內含本機 username/path 和學籍相關文件，公開 repo 前由作者決定是否允許閱覽。

參考：MathWorks [Windows batch](https://www.mathworks.com/help/matlab/ref/matlabwindows.html)、[SimulationInput](https://www.mathworks.com/help/simulink/slref/simulink.simulationinput.html)；[Podman run](https://docs.podman.io/en/latest/markdown/podman-run.1.html)；[LM Studio dev docs](https://lmstudio.ai/docs/developer)。課程規範與作業公告：[課程 LMS](https://lms3.ntpu.edu.tw/mod/forum/view.php?id=252301)。
