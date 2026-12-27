# Assignment 4 — v4.3 evidence analysis candidate
This isolated extension builds from the successful v4.2 Podman image and does not modify v4.1/v4.2, the host Runner, existing evidence, or original model. No new Python packages are required. The host MATLAB/Podman boundary is unchanged.

## What is implemented
- Controlled natural-language routes for one supported simulation, read-only report of the latest completed Scenario 06 or 07 run, and comparison of the latest completed 06/07 runs.
- Unicode NFKC normalization for common full-width inputs, while preserving the existing v4.2 bounded tool authorization and typed confirmation. Invisible characters are not silently stripped. Existing model-query requests delegate to the unchanged v4.1 graph. This is not unrestricted natural-language interpretation.
- Read-only analysis scans only batch run directories under `runner_agent` and `runner_preflight`. Selects latest completed attempt by UTC timestamp. Malformed/tampered completed evidence fails rather than silently falling back. Comparison requires matching model and setup-helper hashes and matching recorded units.
- All 16 manifest artifact sizes/hashes verified for local full runs; source hashes and Runner/MATLAB status checked; eight CSVs independently parsed, summary values and AEB transitions recomputed; raw MAT hash checked but not independently decoded. Exact post-simulation reports additionally anchor the manifest to the Runner response. An offline portable ZIP verification mode is for analysis of the available 15 artifacts and must not claim the raw MAT was verified here.
- Each report has eight self-contained plots in an offline HTML file, `metrics.csv`, `summary.json`, and `report_manifest.json`. Browser print-to-PDF is available manually; automated PDF/Word/PowerPoint exports, report intake, and an interactive user-facing dashboard are NOT yet implemented. Generated HTML is an experiment output, not the two final course documents.
- Existing-evidence report operations do not invoke LM Studio or MATLAB. For a new simulation, existing v4.2 confirmation is still required. A completed simulation followed by report failure is PARTIAL: do not rerun the successful simulation to fix report output.
- Unknown signal units remain unknown; no causal inference from cross-scenario comparisons, no real-world safety claim. Distinct official scenarios differ in more than nominal gap.

## Install & build (PowerShell)
Download the ZIP into Downloads. Extract into Downloads without copying files over your Git repository. Existing local image tag `localhost/simulink-experiment-agent:a4-v42` is required. Commands below are independent lines.

```powershell
Expand-Archive -LiteralPath "$env:USERPROFILE\Downloads\assignment4-v43-analysis.zip" -DestinationPath "$env:USERPROFILE\Downloads"
$candidate43 = Join-Path $env:USERPROFILE "Downloads\assignment4-v43-analysis"
podman build --pull=never -f "$candidate43\Containerfile.a43" -t simulink-experiment-agent:a4-v43 "$candidate43"
```

## In-container mechanism tests (synthetic only)
```powershell
podman run --rm --pull=never -v "${candidate43}/tests:/a43-tests:ro" localhost/simulink-experiment-agent:a4-v43 python -m unittest discover -s /a43-tests -v
```

## Read-only report with actual preexisting evidence
```powershell
$runRoot = Join-Path $env:USERPROFILE "aeb-assignment4-runs"
$reportRoot = Join-Path $env:USERPROFILE "aeb-assignment4-reports"
New-Item -ItemType Directory -Path $reportRoot -Force | Out-Null
podman run --rm -it --pull=never -v "${runRoot}:/aeb-runs:ro" -v "${reportRoot}:/reports:rw" localhost/simulink-experiment-agent:a4-v43
```
Enter:
```text
請分析Scenario07並產生報告
```
For comparison, launch the same container again and enter:
```text
請比較Scenario06與Scenario07並產生報告
```
Open the newest report:
```powershell
$lastReport = Get-ChildItem $reportRoot -Directory | Sort-Object LastWriteTime -Descending | Select-Object -First 1
Invoke-Item (Join-Path $lastReport.FullName "report.html")
```
Only after both read-only reports succeed, consider a new simulation test. The unchanged Runner and LM Studio must be running, with the valid token and existing URLs in the PowerShell environment; no new simulation is needed to create the existing reports.

## Tests and evidence limits
`SOURCE_ONLY_TESTS.txt` records 16 successful synthetic tests. The original v4.2 17-test suite also passed again unchanged in the development environment. `REAL_PORTABLE_CHECK.txt` records a separate independent check of the user-provided Scenario 07 ZIP's available 15 hashed artifacts, and exact equality of all eight manual/Agent exported time/value series. This is separate from synthetic fixture results. No actual Podman/MATLAB/LM Studio execution of v4.3 was performed by the developer. HTML structure was inspected; browser visual rendering was unavailable in the development environment. Perform the Windows/Podman and browser readability checks above before claiming final integration success. Numerical data are not invented by the LLM.

Reference: https://www.mathworks.com/help/releases/R2024b/driving/ug/autonomous-emergency-braking-with-sensor-fusion.html ; https://docs.podman.io/en/latest/markdown/podman-run.1.html
