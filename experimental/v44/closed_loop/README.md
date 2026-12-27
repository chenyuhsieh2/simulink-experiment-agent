# Assignment 4 — v4.4 closed-loop parameter experiment

## Confirmed evidence

The user's v2 binding preflight returned PREFLIGHT_PASSED with 144 geometry samples and an explicit helper-return marker of 21.7 m actor-reference separation. BINDING_PREFLIGHT_AUDIT.json records independent checks of the uploaded portable ZIP. This is still not a closed-loop result.

## Purpose and controls

This local package reuses the validated session-local scenario adapter and the previously executed A4 export/CSV verification logic. The same allowed Scenario 06 name goes through the fixed adapter; the adapter remains on the session path throughout sim(). The generated derivative and adapter are saved and hashed, as are the three pinned official source files. The ordinary scenario function resolution is restored afterward. The legacy MATLAB export retains the allowed base name; variant_configuration.json, closed_loop_receipt.json and the raw MAT variables identify the actual derivative and offset. New runs deliberately use closed_loop_status.json and closed_loop_manifest.json, not the old runner schema, to prevent v4.3's report engine from selecting a derivative as an ordinary baseline.

This is separate from v4.3 and does not start Podman, LM Studio or a network runner. No official model or helper or scenario edits and no persistent savepath. Source hash scope is limited to the three named official files. The model must remain R2024b, ode45, StopTime=inf, normal mode; the drivingScenario duration remains 7.2 s, sample time 0.05 s. Raw MAT is saved immediately after sim(), before export. MATLAB confirms all eight CSV round-trips; Python rechecks structure and independently compares CSVs, not MAT internals.

## Run on Windows

Save any open work. Ensure no other MATLAB simulation/Runner job is active. Use the known prior Scenario 06 Agent run, anchored to its actual 16-file manifest SHA-256. Do not delete the old baseline or prior preflight evidence.

```powershell
python -m zipfile -t "$env:USERPROFILE\Downloads\assignment4-v44-closed-loop.zip"
python -m zipfile -e "$env:USERPROFILE\Downloads\assignment4-v44-closed-loop.zip" "$env:USERPROFILE\Downloads"
$candidate44c = Join-Path $env:USERPROFILE "Downloads\assignment4-v44-closed-loop"; $example = Join-Path $env:USERPROFILE "Documents\MATLAB\Examples\R2024b\autonomous_control\AEBWithSensorFusionExample"; $baseline06 = Join-Path $env:USERPROFILE "aeb-assignment4-runs\runner_agent\batch_s06_20261227T094001_904386Z_b20f4784"; $closedLoopRoot = Join-Path $env:USERPROFILE "aeb-assignment4-runs\parameter_experiments"
Test-Path "$candidate44c\run_closed_loop.py"; Test-Path $example; Test-Path "$baseline06\artifact_manifest.json"
python "$candidate44c\run_closed_loop.py" --example-root "$example" --output-root "$closedLoopRoot" --baseline "$baseline06" --matlab "C:\Program Files\MATLAB\R2024b\bin\matlab.exe" --stage control --timeout 600
```

The recommended first stage runs **only** the zero-offset control. Expected status CONTROL_PASSED if all eight signals reproduce the anchored v4.3 baseline (time tolerance 1e-9 s, abs and relative tolerance 1e-8, exact discrete states, no resampling). A differing signal means REVIEW_CONTROL_REPLAY; do not start the shifted experiment. On failure share the actual stdout/stderr/receipt. Numerical replay is a single paired comparison, not a population claim.

After reviewing the control, use --stage variant with --control-run <exact control run directory printed by first stage> and --control-manifest-sha256 <actual control manifest SHA printed by first stage>. It independently verifies and replays the existing control before launching +5 m. The optional --stage both performs both sequentially and stops before +5 m if the control fails. The +5 m effect check requires a median early (0–1 s) headway raw delta within [4.5, 5.5] with at least ten equal-time paired samples and no resampling. This is a provisional software effect criterion based on the expected direction and magnitude, not validation of physical bumper-gap units. An unexpected stop event or nonfinite data is retained for review; result claims are not forced. Full-series metrics are descriptive sample metrics, not time-weighted metrics. A changed simulation can end at a different time, so no pointwise full-run comparison is claimed. Collision signal is a simulation observation only.

Each invocation creates a unique experiment directory and new run directories. The portable ZIP keeps logs, manifests, CSVs, JSON receipts, baseline CSVs and the fixed dispatch adapter; the large MAT files and local MathWorks-derived variant factory remain in their original local run folders, omitted from portable ZIP. The original baseline raw MAT and logs are checked using the known anchored manifest but are not copied. The original control and variant local manifests commit their raw MAT/factory hashes.

## Tests, remaining work

SOURCE_ONLY_TESTS.txt contains 26 synthetic Python tests (including failure gating); this package has **not yet been executed in MATLAB**. Do not claim actual simulation until real receipts are reviewed. The +5 m variant is not yet integrated into Agent natural-language routing or automated report; those stages follow real simulation verification.

## References

- [Simulink.SimulationInput](https://www.mathworks.com/help/simulink/slref/simulink.simulationinput.html)
- [sim](https://www.mathworks.com/help/simulink/slref/sim.html)
- [Function precedence order](https://www.mathworks.com/help/matlab/matlab_prog/function-precedence-order.html)
- [AEB with Sensor Fusion](https://www.mathworks.com/help/driving/ug/autonomous-emergency-braking-with-sensor-fusion.html)

Online docs may show a newer release; actual execution evidence and pinned sources are from R2024b.
