"""Read-only replay functions from the verified v4.3 Scenario 06 audit."""
import csv
import hashlib
import json
import math
from pathlib import Path

SCENARIO = "06"
FUNCTION = "scenario_06_AEB_CCRb_6_initialGap_12m"
SIGNALS = ("yaw_rate", "steering_angle", "ego_velocity", "ego_acceleration",
           "aeb_status", "TTC", "headway", "collision")
EXTRAS = ("signal_summary.csv", "run_summary.csv", "aeb_transitions.csv", "metadata.txt")
SIGNAL_FILES = [n + ".csv" for n in SIGNALS] + list(EXTRAS)
EXPECTED = {"matlab_stdout.log", "matlab_stderr.log", "simulation_result.json",
            "scenario06_raw.mat"} | {"scenario06/" + n for n in SIGNAL_FILES}
TIME_TOL, ABS_TOL, REL_TOL = 1e-9, 1e-8, 1e-8
DISCRETE = {"aeb_status", "collision"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as f:
        h = hashlib.sha256()
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
        return h.hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def table(path):
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def verify_batch(batch, expected_hash):
    manifest = batch / "artifact_manifest.json"
    require(sha(manifest).lower() == expected_hash.lower(), "Manifest SHA does not match Agent observation.")
    entries = read_json(manifest)["artifacts"]
    require(len(entries) == 16 and {e["path"] for e in entries} == EXPECTED,
            "Unexpected or duplicate manifest entries.")
    for e in entries:
        path = batch / e["path"]
        require(path.is_file() and not path.is_symlink() and
                batch.resolve() in path.resolve().parents, f"Missing or unsafe artifact: {e['path']}")
        require(path.stat().st_size == e["bytes"] and sha(path) == e["sha256"],
                f"Artifact size/hash mismatch: {e['path']}")
    status = read_json(batch / "run_status.json")
    result = read_json(batch / "simulation_result.json")
    before = status.get("source_sha256_before")
    require(status["status"] == "COMPLETED" and status["scenario_id"] == SCENARIO
            and status["scenario_function"] == FUNCTION and status["artifact_count"] == 16,
            "Unexpected Runner status.")
    require(status["source_unchanged"] is True and isinstance(before, dict)
            and set(before) == {"model", "setup_helper", "scenario"}
            and all(isinstance(v, str) and len(v) == 64 and all(c in "0123456789abcdef" for c in v) for v in before.values())
            and before == status["source_sha256_after"], "Source hash validation failed.")
    require(status["process"]["process_exit_code"] == 0 and status["process"]["timed_out"] is False,
            "Batch process did not finish cleanly.")
    require(result["status"] == "COMPLETED" and result["scenario_id"] == SCENARIO
            and result["scenario_function"] == FUNCTION and result["matlab_release"] == "2024b"
            and result["signal_count"] == result["csv_verified_count"] == 8
            and result["stop_event"] == "ModelStop"
            and "AEBTestBench/Metrics Assessment/Stop Simulation" in result["stop_description"]
            and result["raw_file"] == "scenario06_raw.mat"
            and result["analysis_dir"] == "scenario06", "Unexpected MATLAB result.")
    require(status["verification"]["matlab_result"] == result
            and status["verification"]["python_csv_structure_count"] == 8,
            "Runner/MATLAB result mismatch.")
    return result


def read_signal_set(directory):
    summary = table(directory / "signal_summary.csv")
    require(len(summary) == 8 and {r["Signal"] for r in summary} == set(SIGNALS),
            f"Bad signal summary in {directory}")
    meta = (directory / "metadata.txt").read_text(encoding="utf-8-sig")
    require(f"Scenario: {FUNCTION}" in meta.splitlines(), f"Wrong scenario metadata in {directory}")
    s = {}
    for r in summary:
        name = r["Signal"]
        require(r["Scenario"] == SCENARIO and r["ExportCheck"] == "MATCH",
                f"Wrong scenario or unverified export: {name} in {directory}")
        require(r["TimeUnit"].lower() in {"seconds", "second", "s"},
                f"Unrecognized time unit: {name}")
        with (directory / (name + ".csv")).open(newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            require(reader.fieldnames == ["Time", "RawValue"], f"Incorrect CSV header: {name}")
            rows = list(reader)
        require(all(None not in row and len(row) == 2 for row in rows), f"Bad CSV row: {name}")
        values = [(float(row["Time"]), float(row["RawValue"])) for row in rows]
        require(len(values) == int(r["Samples"]) and len(values) > 0,
                f"Sample count mismatch: {name}")
        # The two real Scenario 06 datasets are expected to have finite values.
        # Do not silently interpolate, drop or impute a missing sample.
        require(all(math.isfinite(t) and math.isfinite(y) for t, y in values)
                and int(r["NonFiniteCount"]) == 0, f"Nonfinite samples: {name}")
        require(all(b[0] >= a[0] for a, b in zip(values, values[1:])), f"Unsorted time: {name}")
        if name == "collision":
            require(all(y in (0, 1) for t, y in values), "Invalid collision state.")
        if name == "aeb_status":
            require(all(y.is_integer() for t, y in values), "Invalid AEB state.")
        s[name] = (r["Unit"], values)
    require(s["yaw_rate"][0] == "deg/s" and s["ego_velocity"][0] == "m/s",
            "Unexpected recorded core signal units.")
    return s


def compare(manual, batch_series):
    out = []
    for name in SIGNALS:
        unit_m, m = manual[name]
        unit_b, b = batch_series[name]
        row = dict(signal=name, manual_samples=len(m), batch_samples=len(b),
                   manual_unit=unit_m, batch_unit=unit_b, max_time_delta_s=None,
                   max_abs=None, rmse=None, time_mismatches=None, value_mismatches=None)
        if len(m) == len(b):
            dt = [abs(t-u) for (t, _), (u, _) in zip(m, b)]
            dy = [abs(y-v) for (_, y), (_, v) in zip(m, b)]
            tm = sum(d > TIME_TOL for d in dt)
            vm = sum(not (y == v if name in DISCRETE else math.isclose(y, v, rel_tol=REL_TOL, abs_tol=ABS_TOL))
                     for (_, y), (_, v) in zip(m, b))
            row.update(max_time_delta_s=max(dt), max_abs=max(dy),
                       rmse=math.sqrt(math.fsum(d*d for d in dy)/len(dy)),
                       time_mismatches=tm, value_mismatches=vm)
            row["status"] = "PASS" if not tm and not vm and unit_m == unit_b else "REVIEW"
        else:
            row["status"] = "REVIEW"
        out.append(row)
    return out


