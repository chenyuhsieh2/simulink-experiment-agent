# User console receipts — curated from user-supplied conversation, 2026-12-27

This is a concise transcription of user-reported Windows results, NOT a substitute for original logs, full raw MAT, or independent re-execution.

- v4.1 user Podman: `real-module-node: 50/50 PASS; dummy fixture + scripted node calls; no LLM.`
- v4.3 user Podman: `Ran 16 tests in 0.153s`, `OK`; 16 test method names listed in technical report T01–T16.
- Real v4.2 S07 job dec6efc77a5b4a3db42a4af8816d1a14 completed; output confirmed wall_clock_seconds 81.1192921, process_wall_seconds 150.922, last_logged_sample_seconds 8, first_nonzero_aeb_status_seconds 4.05, final_velocity_raw 0.23814751150153574, collision_nonzero_samples 0, collision_total_samples 178, CSV 8/8, source_unchanged true, artifact_count 16. Anchor listed in EVIDENCE_INDEX.
- Real v4.3 S06 job 3ee52c844f7f48deb5d9408570138760 completed; output confirmed wall_clock_seconds 64.1796012, process_wall_seconds 132.656, last_logged_sample_seconds 6.75, first_nonzero_aeb_status_seconds 4.3500000000000005, final_velocity_raw 0.1288534905576524, collision_nonzero_samples 0, collision_total_samples 149, CSV 8/8, source_unchanged true, artifact_count 16.
- S06 E2E verify user output: all eight yaw_rate, steering_angle, ego_velocity, ego_acceleration, aeb_status, TTC, headway, collision PASS; max_abs=0.0; rmse=0.0. `Auto-report: PASS; exact run-link, 3/3 SHA, 8/8 recomputed metrics, 8 plot elements.` Original E2E portable ZIP now included; independent file/CSV/report checks in AUDIT_FINAL.json. The raw MAT remains on the author’s host.
- S07 equivalent replay: all 8 PASS; supplied portable ZIP independently checked.
- Real read-only reports user output: ANALYZE 07 and COMPARE 06 07, both COMPLETED, no MATLAB or LLM call, 16/16 manifest hashes per local input; supplied report ZIP checked here.
- Recovery: user event logs showed Windows bugchecks 0x0000000A and 0x000000E3. v4.4 zero-offset stdout A44_RAW_SAVED delta_m=0 seconds=62.441881; incomplete export; backup matched same raw SHA; recover_control.py inspect-only passed input provenance but full recovery failed. Actual recovery stderr in supplied archive.
