# A44 recovery: interrupted zero-offset control

## Observed evidence

The 2026-12-27 original run logged A44_RAW_SAVED delta_m=0 seconds=62.441881 before Windows bugcheck interrupted the subsequent CSV export. The user independently copied and hashed the 47,045,698-byte MAT; both hashes were d684ad262f5f19b5e087004593302d66e218ceac915888b6db5f305dc9aab24b. The original status was left RUNNING; no final simulation/export/path-restoration receipt should be manufactured. The recovery code leaves original and backup immutable.

## Safety and diagnosis

Do not rerun Simulink while the repeated system-level crashes remain unexplained. This recovery has no sim(), load_system, openProject, or helper invocation. It uses a fresh MATLAB batch job only to load the already saved trusted MAT and extract the eight scalar series; it writes one JSON signal file, checks its numeric round trip against the MAT-derived data, then Python exports CSV and replays against the independently anchored, previously verified v4.3 baseline. This avoids the original sequence of multiple MATLAB writetable/readtable operations, but is not a fix for the Windows driver/kernel problem. If unstable, use a suitable stable licensed MATLAB machine or IT support; the hardcoded historical source model path check is tailored to the current machine. See Microsoft WinDbg docs for crash-dump analysis; do not upload a full memory dump.

## Stage 1: read-only provenance inspection (no MATLAB)

```powershell
python -m zipfile -e "$env:USERPROFILE\Downloads\assignment4-v44-recover-control.zip" "$env:USERPROFILE\Downloads"
$candidate44r = Join-Path $env:USERPROFILE "Downloads\assignment4-v44-recover-control"; $interruptedRun = Join-Path $env:USERPROFILE "aeb-assignment4-runs\parameter_experiments\paired_s06_20261227T102109_760221Z_0bbbbd50\binding_s06_d0_20261227T102109_819612Z_1f29287d"; $backup = Join-Path $env:USERPROFILE "aeb-recovery-backup_20261227_182928"
$example = Join-Path $env:USERPROFILE "Documents\MATLAB\Examples\R2024b\autonomous_control\AEBWithSensorFusionExample"; $baseline06 = Join-Path $env:USERPROFILE "aeb-assignment4-runs\runner_agent\batch_s06_20261227T094001_904386Z_b20f4784"; $recoveryRoot = Join-Path $env:USERPROFILE "aeb-assignment4-runs\parameter_recovery"
python "$candidate44r\recover_control.py" --original "$interruptedRun" --backup "$backup" --example-root "$example" --baseline "$baseline06" --output-root "$recoveryRoot" --matlab "C:\Program Files\MATLAB\R2024b\bin\matlab.exe" --inspect-only
```

Expected INPUT_PROVENANCE_VERIFIED. This checks exact original/backup raw hash, all critical interrupted evidence hashes, deterministic derivative, current official source hashes, baseline manifest (16 files), geometry and pre-sim helper receipt. It does not load the MAT.

## Stage 2: recovery only after the host is stable enough

Run the same command without --inspect-only. MATLAB is started in Batch mode with a 180-s default timeout. A new unique directory is made every time. Expected RECOVERED_CONTROL_NUMERICAL_REPLAY if all eight signals match. This does not reclassify the original interrupted process as normal completion. Recovery writes recovered data and a portable evidence ZIP, not the missing normal-run receipts. No raw MAT, MathWorks-derived variant source or Windows crash dump is included in the archive. Logs copied from the interrupted run retain the pre-sim receipt. History cannot be reconstructed for immediate post-sim path restoration or original clean process exit; hashes of current source checked during this recovery are not historical immediate post-sim hashes.

Full simulation +5 m is NOT started here. Review recovered data and decide on a valid control acceptance strategy after hardware/system diagnosis.

SOURCE_ONLY_TESTS.txt contains ten synthetic Python tests. No actual MATLAB recovery has been executed on this host.
