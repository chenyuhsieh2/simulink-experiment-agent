# A4 evidence index

All times in run IDs are UTC; course date and Windows transcript timestamps use Taipei time. All report/replay assertions below are restricted to supplied evidence. Historical code and data are not re-labeled as v4.3. Raw MAT files remain local on the author's Windows host; the final package contains no raw MAT or proprietary example model.

| Evidence / path | What it supports | Verification scope |
|---|---|---|
| evidence/assignment4/paired/20261226T162133_320721Z | v4.0 paired A3 vs A4; 20 cases, 2 repeats each variant | 80 JSONL/CSV rows, 80 logs, 4 warmups, schedule, 2 summaries independently audited with historical source files |
| evidence/assignment4/v41/preflight | historical source-only tests, stricter regrade | not a v4.3 live LLM benchmark |
| evidence/assignment4/v42/development | 17 synthetic source tests, final source recheck | loopback fake executor, no live simulation |
| evidence/assignment4/v43/development | 16 synthetic source tests, final source recheck | user Podman previously 16/16 too; no live simulation in synthetic tests |
| evidence/assignment4/portable/scenario06_agent_e2e_evidence.zip | real v4.3 S06 exact-run simulation, manual replay, two logs and generated report | ZIP anchor; 15/16 run artifact SHA, 3/3 report SHA, 8/8 exact CSV series, 8 signal metric sets recomputed and 8 SVG plots; raw omitted |
| evidence/assignment4/portable/scenario07_agent_replay_evidence.zip | real Agent v4.2 S07 run and manual replay | 15/16 available hashes; 8/8 time/value CSV series exactly equal independently; raw omitted |
| evidence/assignment4/portable/a4-v43-reports-evidence.zip | real read-only Analyze and Compare | 3/3 artifact hash each; exact report outputs duplicated in docs/examples |
| evidence/assignment4/portable/parameter_preflight_evidence.zip | v4.4 geometry +5 m passes; setup fails allowlist | 5/6 manifest artifacts available; generated variant omitted |
| evidence/assignment4/portable/parameter_preflight_evidence(1).zip | v4.4 controlled binding passes | 9/10 available; generated variant omitted; no sim call |
| evidence/assignment4/portable/a44_recovered_control_evidence.zip | v4.4 recovery FAIL and original v4.3 S06 baseline subset | 29/29 recovery manifest artifacts; baseline 13/16 (raw + 2 logs omitted) |
| evidence/assignment4/portable/AUDIT_FINAL.json | independent manifest/CRC and S07 replay audit | available portable data only |
| evidence/assignment4/portable/USER_CONSOLE_RECEIPT.md | user-reported actual Windows Podman, MATLAB and audit results, curated from conversation | transcription, not new raw runner logs |

### Exact run identifiers / anchors

Scenario 06 v4.3 E2E (user console + original portable archive independently re-audited):
- job `3ee52c844f7f48deb5d9408570138760`
- run `batch_s06_20261227T094001_904386Z_b20f4784`
- manifest SHA-256 `7b54212ef6ab52bb77294b94224fe611feb828a13a1126e9330a5a4df65aa609`
- exact report `report_s06_20261227T094216_613774Z_7e2579be`; user reported report manifest `5f854be304527cb0158c18744c2cc72226de9d0b4c87c65940ea47c255fb5695` with 3/3 artifacts, 8/8 recomputed metrics and 8 plot elements.
- Full portable E2E ZIP generated on author host: `%USERPROFILE%\aeb-assignment4-runs\runner_agent\manual_vs_agent_s06_20261227T094522_777070Z\scenario06_agent_e2e_evidence.zip`, SHA `be6ae6bf043d03ff28a52ca72a3e9abf0a20d5201497f359e336ec15f1eb5569`. The original ZIP is now included unchanged. 15/16 run artifacts (including both logs; only raw MAT omitted) and 3/3 report artifacts verified; independently recomputed 8 signal metric sets, counted 8 plots, confirmed exact run/manifest linkage and 8/8 exact time/value series. The original recovery ZIP separately contains a 13-artifact subset.
- User local raw/CSV and replay: all 8 signals zero max abs/RMSE, no independent MAT decoding.

Scenario 07 v4.2 actual:
- job `dec6efc77a5b4a3db42a4af8816d1a14`
- run `batch_s07_20261227T091046_058463Z_cc413628`
- manifest SHA-256 `f9fc95d810d5522392b0e68c0ea583157205e9e12daef55e065d15268733ffe7`
- portable ZIP SHA-256 `e0c3df8731897a2355bb0b2802f83a4709a01a55f628a0bb9079daed1150433e`

Actual report generation:
- `report_s07_20261227T093547_446930Z_392f822b` references S07 Agent run.
- `report_s06_07_20261227T093554_823586Z_e390dfda` references S06 preflight `batch_s06_20261227T083802_202918Z_fe0168c1` (manifest anchor 318900369c833e52a0d18f5b2cedcbd6b19de5cf2b5a87ff8d418eb37265ee6d) + S07 Agent run. It precedes the later S06 E2E, therefore not the later exact-run report.
- report archive sha: 0ae6399da5e5cae087f233a4852f418e718f874df41af1b409ae5b9cb15255b7.

v4.4 failure:
- initial preflight zip: 43d32ef5c347c41c2a3f1b5ebf609e691d813766d8fcb7b772d1996623bd15ca
- binding preflight zip: c4721fe5a9c870d5bdba75938c2961bfa02b0749920851db89e643c03a5561ea
- interrupted raw SHA d684ad262f5f19b5e087004593302d66e218ceac915888b6db5f305dc9aab24b (identical backup, but unreadable)
- recovery zip SHA 607efcaedd062996bebca7edebad71a6d334851c2be4dabf6e734b1874c21b55
- error: MATLAB load unable to read MAT-file; file might be corrupt. Recovery failed. Do not infer +5 m control performance.

### Official references

- Course rubric §8 and final assignment notice https://lms3.ntpu.edu.tw/mod/forum/view.php?id=252301
- Original project https://github.com/chenyuhsieh2/simulink-experiment-agent
- Official AEB https://www.mathworks.com/help/driving/ug/autonomous-emergency-braking-with-sensor-fusion.html (running local R2024b example, web version may differ)
- Windows batch https://www.mathworks.com/help/matlab/ref/matlabwindows.html
- Simulink SimulationInput https://www.mathworks.com/help/simulink/slref/simulink.simulationinput.html
- Podman https://docs.podman.io/en/latest/markdown/podman-run.1.html
