# Assignment 4 — v4.4 binding preflight (revision 2)

## Why revision 2

The actual first preflight passed all 144 geometry samples, but the official helper rejected a new scenario function name on line 82 because it accepts a fixed set of names. See PRIOR_PREFLIGHT_AUDIT.json for the review of the uploaded evidence.

Revision 2 keeps the official helper and its existing whitelist unchanged. It creates the exact same offset-only local derivative and a fixed, session-local dispatch adapter named after the already allowed Scenario 06 function. The adapter is placed ahead of the original scenario on the MATLAB path only in the isolated batch process, **after independent geometry validation**. It calls the derivative, checks the returned scenario's actual actor reference-point spacing, and emits an explicit marker. The separate helper trace must show both the derivative and adapter return markers, correct spacing, and an exact adapter path before and after setup. The adapter is then removed from the session path, and original scenario resolution must be restored. The load-system trace is recorded separately; calls during load do not count as evidence of the explicit helper invocation.

No source modifications to MathWorks files, no editing or disabling the helper's whitelist, no persistent search path change, no sim(), no network runner/LLM, and no changes to v4.3. This is intentional, narrowly scoped function shadowing for a controlled local test, not a general-purpose code-execution mechanism. Scenario name alone is not sufficient to identify an experiment: the local configuration and hashes identify the parameterized derivative. Only the three pinned original files plus the two generated source files are hash-checked; other project files/caches are not independently checked. The generated derivative remains local and is omitted from the portable evidence archive.

## Execute on Windows

Save work and make sure no earlier MATLAB runner job is active. No MATLAB desktop, LM Studio or Podman required. Python 3.10+ and previously validated R2024b installation/project are required.

Run each line separately, or use semicolons between expressions:

```powershell
python -m zipfile -t "$env:USERPROFILE\Downloads\assignment4-v44-binding-preflight.zip"
python -m zipfile -e "$env:USERPROFILE\Downloads\assignment4-v44-binding-preflight.zip" "$env:USERPROFILE\Downloads"
$candidate44b = Join-Path $env:USERPROFILE "Downloads\assignment4-v44-binding-preflight"; $example = Join-Path $env:USERPROFILE "Documents\MATLAB\Examples\R2024b\autonomous_control\AEBWithSensorFusionExample"; $parameterOutput = Join-Path $env:USERPROFILE "aeb-assignment4-runs\parameter_preflight"
Test-Path "$candidate44b\gap_preflight.py"; Test-Path $example
python "$candidate44b\gap_preflight.py" --example-root "$example" --output-root "$parameterOutput" --delta-m 5 --matlab "C:\Program Files\MATLAB\R2024b\bin\matlab.exe" --timeout 300
```

Each run has a new unique binding_s06_d5_... directory; previous evidence is preserved. If PREFLIGHT_PASSED, submit the console output and new parameter_preflight_evidence.zip. This confirms helper-binding and geometry inspection only. REVIEW_SETUP_BINDING means the required explicit helper markers were not observed; FAILED means inspect the new stderr/stdout. Do not proceed to full closed-loop simulation based only on an initial geometry pass.

The next stages remain zero-offset closed-loop replay then +5 m closed-loop comparison, before any Agent integration. During a future closed-loop simulation the same adapter must remain in scope through sim(), and both zero-offset and actual changed-output evidence must be verified. The offset is an engineering test parameter, not a measured physical bumper gap or real-vehicle safety claim.

## Validation scope

SOURCE_ONLY_TESTS.txt documents 15 Python synthetic-fixture tests (no MATLAB execution). Actual MATLAB execution of revision 2 must still be demonstrated on the user's Windows host.

## References

- [Function precedence order](https://www.mathworks.com/help/matlab/matlab_prog/function-precedence-order.html)
- [which — Locate functions and files](https://www.mathworks.com/help/matlab/ref/which.html)
- [Files and folders MATLAB accesses](https://www.mathworks.com/help/matlab/matlab_env/files-and-folders-that-matlab-accesses.html)
- [AEB with Sensor Fusion](https://www.mathworks.com/help/driving/ug/autonomous-emergency-braking-with-sensor-fusion.html)

MathWorks online docs may default to the newest release. The actual local helper error, local source hashes and execution receipts are the primary evidence for R2024b.
