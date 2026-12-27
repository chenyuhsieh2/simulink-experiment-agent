"""CSV structural verifier retained from successfully executed v4.2/v4.3 runner."""
from pathlib import Path
import csv
import json
import math
from runner_compat import regular_under
SCENARIOS={"06":"scenario_06_AEB_CCRb_6_initialGap_12m"}
SIGNALS=("yaw_rate","steering_angle","ego_velocity","ego_acceleration","aeb_status","TTC","headway","collision")
FINITE={"yaw_rate","steering_angle","ego_velocity","aeb_status","collision"}
VERSION="a4-runner-preflight-v1"
def require(ok,message):
    if not ok: raise ValueError(message)

def verify_outputs(run: Path, scenario: str) -> dict:
    p = regular_under(run / "simulation_result.json", run)
    result = json.loads(p.read_text(encoding="utf-8-sig"))
    require(result.get("schema_version") == VERSION, "Unexpected MATLAB schema")
    require(result.get("status") == "COMPLETED", "MATLAB has not completed")
    require(result.get("scenario_id") == scenario, "Wrong scenario")
    require(result.get("scenario_function") == SCENARIOS[scenario], "Wrong scenario function")
    require(result.get("matlab_release") == "2024b", "Wrong MATLAB release")
    require(result.get("stop_event") == "ModelStop", "Wrong stop event")
    require("AEBTestBench/Metrics Assessment/Stop Simulation" in str(result.get("stop_description")),
            "Wrong stop source")
    require(result.get("csv_verified_count") == len(SIGNALS) == result.get("signal_count"),
            "MATLAB CSV verification count mismatch")
    require(result.get("raw_file") == f"scenario{scenario}_raw.mat", "Wrong raw path")
    require(result.get("analysis_dir") == f"scenario{scenario}", "Wrong analysis path")
    raw = regular_under(run / f"scenario{scenario}_raw.mat", run)
    require(raw.stat().st_size > 0, "Empty MAT file")
    dest = run / f"scenario{scenario}"
    with regular_under(dest / "signal_summary.csv", run).open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    require(len(rows) == len(SIGNALS) and {r["Signal"] for r in rows} == set(SIGNALS),
            "Signal summary names mismatch")
    independently_checked = 0
    collision_nonzero = None
    collision_count = None
    for row in rows:
        name = row["Signal"]
        require(row["Scenario"] == scenario, f"Wrong summary scenario: {name}")
        require(row["ExportCheck"] == "MATCH", f"MATLAB round-trip not verified: {name}")
        expected_n = int(row["Samples"])
        require(expected_n > 0, f"No samples for {name}")
        count = 0
        nonfinite = 0
        previous = -math.inf
        nonzero = 0
        with regular_under(dest / (name + ".csv"), run).open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            require(reader.fieldnames == ["Time", "RawValue"], f"Wrong CSV header: {name}")
            for sample in reader:
                require(None not in sample, f"Unexpected extra columns: {name}")
                t = float(sample["Time"])
                raw_y = sample["RawValue"]
                y = float(raw_y) if raw_y not in ("", None) else math.nan
                require(math.isfinite(t) and t >= previous, f"Invalid time axis: {name}")
                previous = t
                if not math.isfinite(y):
                    nonfinite += 1
                if name == "collision":
                    require(y in (0.0, 1.0), "Invalid collision status")
                    nonzero += int(y != 0.0)
                count += 1
        require(count == expected_n, f"Sample count mismatch: {name}")
        require(nonfinite == int(row["NonFiniteCount"]), f"Nonfinite count mismatch: {name}")
        if name in FINITE:
            require(nonfinite == 0, f"Nonfinite required signal: {name}")
        if name == "collision":
            collision_nonzero = nonzero
            collision_count = count
        independently_checked += 1
    require(result.get("collision_nonzero_samples") == collision_nonzero and
            result.get("collision_total_samples") == collision_count, "Collision summary mismatch")
    for filename in ("aeb_transitions.csv", "run_summary.csv", "metadata.txt"):
        require(regular_under(dest / filename, run).stat().st_size > 0, f"Missing {filename}")
    return {"matlab_result": result, "python_csv_structure_count": independently_checked,
            "python_mat_numeric_comparison": "not_performed; MATLAB round-trip verified"}

