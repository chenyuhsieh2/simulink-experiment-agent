# Assignment 4 — v4.4 parameter preflight (phase 1)

## Purpose

Validate a controlled Scenario 06 variant before connecting parameter changes to the Agent. The professor supplies natural-language instructions after reading the researcher's weekly report; the Agent will not ingest or parse that weekly report.

- Existing v4.3 is not replaced or rebuilt.
- This package inspects the R2024b drivingScenario factories and the official helper setup. It never calls Simulink sim(), never calls an LLM and never starts the network runner.
- Only the known Scenario 06 source is accepted (three SHA-256 hashes pinned to prior verified batch runs). A fresh local copy of its factory is patched under the unique evidence directory. The original MathWorks source, model and helper are not deliberately edited or saved; their before/after hashes are checked. Other files and MATLAB caches are not covered by this three-file check.
- The target actor initial position and all its longitudinal waypoints shift by the same allowlisted amount (0, 2 or 5 m). Ego position, target speeds and configured scenario duration/sample time are preserved. The offset corresponds to a nominal 12 → 17 m gap for +5 m, not a verified bumper-to-bumper or sensor distance. The actual reference-point separation is 16.7 → 21.7 m.
- The chosen offsets are provisional software test values, not vehicle safety limits.

## Running on Windows

Close or leave idle any existing MATLAB/runner job before starting; save work first. LM Studio and Podman are not needed. Python 3.10+ and MATLAB R2024b with the previously used example and required toolboxes are required.

Run each PowerShell line separately (from your project directory or any working directory):

```powershell
python -m zipfile -t "$env:USERPROFILE\Downloads\assignment4-v44-gap-preflight.zip"
python -m zipfile -e "$env:USERPROFILE\Downloads\assignment4-v44-gap-preflight.zip" "$env:USERPROFILE\Downloads"
$candidate44 = Join-Path $env:USERPROFILE "Downloads\assignment4-v44-gap-preflight"
$example = Join-Path $env:USERPROFILE "Documents\MATLAB\Examples\R2024b\autonomous_control\AEBWithSensorFusionExample"
$parameterOutput = Join-Path $env:USERPROFILE "aeb-assignment4-runs\parameter_preflight"
python "$candidate44\gap_preflight.py" --example-root "$example" --output-root "$parameterOutput" --delta-m 5 --matlab "C:\Program Files\MATLAB\R2024b\bin\matlab.exe" --timeout 300
```

MATLAB is invoked in batch mode without the normal desktop. The two independent drivingScenario factory instances are stepped using advance(); no closed-loop Simulink experiment is run. The official helper is then invoked with the variant name and its trace is checked for the generated function's marker specifically during setup.

### Status interpretation

- PREFLIGHT_PASSED: the geometry measurements and independent CSV checks passed, the expected model settings/path were confirmed, and the helper trace contains the new factory invocation marker. This is not proof of the full closed-loop run.
- REVIEW_SETUP_BINDING: geometry and setup settings passed but the factory-invocation marker was not seen; the helper may defer resolution. Inspect logs before proceeding.
- FAILED / TIMEOUT / CANCELLED: stop and review logs and receipts. A successful geometry receipt alone is insufficient.
- PREPARED_ONLY: optional --prepare-only mode generates the local factory and configuration without MATLAB; not an inspection pass.

The output includes a unique run directory, geometry CSV/JSON, setup trace/JSON, stdout/stderr, status, manifest, and compact parameter_preflight_evidence.zip. The local generated factory is hash-committed but omitted from the portable ZIP intentionally. Share the ZIP and console result for review, not the generated MathWorks-derived factory.

## Testing and next stages

The included SOURCE_ONLY_TESTS.txt records ten Python synthetic-fixture tests; these are not MATLAB results. For local test reruns, cd into this package and use python -m unittest discover -s tests -v.

After actual preflight acceptance, validate a zero-offset closed-loop replay first; then run the +5 m variant and compare the recorded signals with baseline. Only afterward extend the Agent to parameterized, schema-validated tool actions, explicit confirmation, and reproducible experiment reports. The preflight does not add these features yet.

## Official documentation

- [Autonomous Emergency Braking with Sensor Fusion](https://www.mathworks.com/help/driving/ug/autonomous-emergency-braking-with-sensor-fusion.html)
- [trajectory](https://www.mathworks.com/help/driving/ref/drivingscenario.trajectory.html)
- [advance](https://www.mathworks.com/help/driving/ref/drivingscenario.advance.html)
- [MATLAB Windows startup options](https://www.mathworks.com/help/matlab/ref/matlabwindows.html)

The documentation links may show a later release by default; the package explicitly requires R2024b and uses the local previously verified source as the authoritative experimental input.
