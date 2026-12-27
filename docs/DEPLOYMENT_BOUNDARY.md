# Podman 部署界線與課程合規（v4.3）

依課程規範 §5.3(10)：「除了 LLM server，開發之專案必須使用 Podman 容器技術，否則不予計分。」來源：課程作業與評分規範及 [LMS 第四次作業公告](https://lms3.ntpu.edu.tw/mod/forum/view.php?id=252301)。

| 元件 | 實際位置 | 責任 |
|---|---|---|
| Agent 主程式、LangGraph、intent routing、LLM tool client、驗證、報告分析 | Podman rootless Linux container | 決策、task guard、流程、資料驗證、報告 |
| LM Studio | Windows host | LLM server，課程明文例外 |
| 自製 Host Runner / API | Windows host | 白名單 job、MATLAB batch 啟動、結果輸出 |
| MATLAB / Simulink R2024b | 合法授權 Windows host | 官方 AEB model 06/07 實際數值模擬 |

建置與執行證據：v4.3 author 實測 image tag、16/16 synthetic tests；06 E2E 與 07 replay ZIP（兩情境實際 Agent/Runner 互動）；README 第 3、5–7 節。

**狀態**：Agent 的核心與報告引擎實際使用 Podman；但 Host Runner 是自製介接層，並非 §5.3(10) 明列的 LLM server 例外。此版本不宣稱全部元件容器化；教師尚未確認是否接受宿主 MATLAB 與 Runner。若規範嚴格要求 Runner 也容器化，仍存在不計分風險。若需要全容器部署，須依法取得相容的 MATLAB 環境／授權，完成介接及重新驗收，不以未測設計冒稱實測。

本機示範僅於私有 WSL 網段使用 bearer token，不對外提供 API。主機曾發生 bugcheck；保持已驗證的 v4.3，不為確認文件修正重跑 MATLAB。
