#!/usr/bin/env python3
"""Local operator-only MATLAB batch preflight, not a network service.

Python standard library only. Fixed scenario allowlist. No LLM-provided
MATLAB expressions or shell execution. Creates a fresh output directory.
"""
from __future__ import annotations
import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
import uuid

SCENARIOS = {
    "06": "scenario_06_AEB_CCRb_6_initialGap_12m",
    "07": "scenario_07_AEB_CCRb_6_initialGap_40m",
}
SIGNALS = ("yaw_rate", "steering_angle", "ego_velocity", "ego_acceleration",
           "aeb_status", "TTC", "headway", "collision")
FINITE = {"yaw_rate", "steering_angle", "ego_velocity", "aeb_status", "collision"}
SCRIPT_DIR = Path(__file__).resolve().parent
VERSION = "a4-runner-preflight-v1"

def sha256(path: Path) -> str:
    out = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024*1024), b""):
            out.update(block)
    return out.hexdigest()

def regular_under(path: Path, root: Path) -> Path:
    path = path.resolve(strict=True)
    if not path.is_file() or not path.is_relative_to(root.resolve(strict=True)):
        raise ValueError(f"File missing or outside trusted root: {path}")
    return path

def source_hashes(root: Path, scenario: str) -> dict[str, str]:
    if scenario not in SCENARIOS:
        raise ValueError("Unsupported scenario")
    model_base = root / "AutonomousEmergencyBraking" / "TestBench"
    scenario_base = root / "AEBTestScenarios" / "AutonomousEmergencyBraking"
    files = {
        "model": model_base / "AEBTestBench.slx",
        "setup_helper": model_base / "helperSLAEBSetup.m",
        "scenario": scenario_base / (SCENARIOS[scenario] + ".m"),
    }
    return {key: sha256(regular_under(path, root)) for key, path in files.items()}

def write_json(path: Path, obj: dict) -> None:
    temp = path.with_name(path.name + ".tmp")
    with temp.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    temp.replace(path)

def new_run(output_root: Path, scenario: str) -> Path:
    output_root.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    run = output_root / f"batch_s{scenario}_{stamp}_{uuid.uuid4().hex[:8]}"
    run.mkdir(exist_ok=False)
    return run.resolve()

def matlab_path(explicit: str | None) -> Path:
    if explicit:
        candidate = Path(explicit).expanduser()
    else:
        found = shutil.which("matlab")
        if found:
            candidate = Path(found)
        elif os.name == "nt":
            candidate = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "MATLAB/R2024b/bin/matlab.exe"
        else:
            raise FileNotFoundError("MATLAB is not on PATH; specify --matlab.")
    p = candidate.resolve(strict=True)
    if not p.is_file():
        raise FileNotFoundError(str(p))
    return p

def matlab_args(exe: Path) -> list[str]:
    args = [str(exe)]
    if os.name == "nt":
        args.append("-wait")
    return args + ["-sd", str(SCRIPT_DIR / "matlab"), "-batch", "a4_run_experiment"]

def stop_tree(proc: subprocess.Popen) -> bool:
    """Best effort process-tree cleanup; never report timeout as success."""
    if proc.poll() is not None:
        return True
    try:
        if os.name == "nt":
            # Only the PID of the process launched by this invocation.
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, timeout=20, check=False)
        else:
            os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            if os.name != "nt":
                os.killpg(proc.pid, signal.SIGKILL)
            else:
                proc.kill()
            proc.wait(timeout=10)
        return proc.poll() is not None
    except (OSError, subprocess.TimeoutExpired):
        return False

def execute(exe: Path, root: Path, run: Path, scenario: str, timeout: int) -> dict:
    env = os.environ.copy()
    env.update(A4_EXAMPLE_ROOT=str(root), A4_RUN_DIR=str(run), A4_SCENARIO_ID=scenario)
    start = time.monotonic()
    opts = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    with (run / "matlab_stdout.log").open("wb") as stdout, (run / "matlab_stderr.log").open("wb") as stderr:
        proc = subprocess.Popen(matlab_args(exe), cwd=SCRIPT_DIR / "matlab",
                                env=env, stdout=stdout, stderr=stderr,
                                shell=False, **opts)
        timed_out = False
        cleanup_confirmed = None
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            cleanup_confirmed = stop_tree(proc)
        except KeyboardInterrupt:
            stop_tree(proc)
            raise
    return {"process_exit_code": proc.poll(), "timed_out": timed_out,
            "launcher_exit_observed": cleanup_confirmed,
            "wall_seconds": round(time.monotonic() - start, 6)}

def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)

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

def artifact_hashes(run: Path, scenario: str) -> list[dict]:
    paths = [run / "matlab_stdout.log", run / "matlab_stderr.log",
             run / "simulation_result.json", run / f"scenario{scenario}_raw.mat"]
    dest = run / f"scenario{scenario}"
    paths.extend(dest / (name + ".csv") for name in SIGNALS)
    paths.extend(dest / f for f in ("signal_summary.csv", "aeb_transitions.csv", "run_summary.csv", "metadata.txt"))
    return [{"path": str(regular_under(p, run).relative_to(run)).replace(os.sep,"/"),
             "bytes": p.stat().st_size, "sha256": sha256(p)} for p in paths]

def run_once(exe: Path, root: Path, output: Path, scenario: str, timeout: int) -> tuple[Path, dict]:
    require(scenario in SCENARIOS, "Unsupported scenario")
    require(30 <= timeout <= 3600, "Timeout must be 30–3600 seconds")
    root = root.resolve(strict=True)
    before = source_hashes(root, scenario)
    run = new_run(output, scenario)
    print(f"Run directory: {run}", flush=True)
    status = {"schema_version": VERSION, "status": "RUNNING", "scenario_id": scenario,
              "scenario_function": SCENARIOS[scenario], "timeout_seconds": timeout,
              "source_sha256_before": before}
    write_json(run / "run_status.json", status)
    try:
        status["process"] = execute(exe, root, run, scenario, timeout)
        after = source_hashes(root, scenario)
        status["source_sha256_after"] = after
        status["source_unchanged"] = before == after
        if status["process"]["timed_out"]:
            status.update(status="TIMEOUT", error="MATLAB process exceeded timeout; inspect logs and check for remaining child processes.")
        elif status["process"]["process_exit_code"] != 0:
            status.update(status="FAILED", error="MATLAB returned nonzero exit code; inspect logs.")
        elif before != after:
            status.update(status="FAILED", error="One or more source files changed.")
        else:
            status["verification"] = verify_outputs(run, scenario)
            manifest = artifact_hashes(run, scenario)
            write_json(run / "artifact_manifest.json", {"artifacts": manifest})
            status.update(status="COMPLETED", artifact_count=len(manifest))
    except KeyboardInterrupt:
        status.update(status="CANCELLED", error="Interrupted by operator; review remaining MATLAB processes.")
    except Exception as exc:
        status.update(status="FAILED", error=f"{type(exc).__name__}: {exc}")
    write_json(run / "run_status.json", status)
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return run,status

def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--scenario", choices=sorted(SCENARIOS), required=True)
    p.add_argument("--example-root", type=Path, required=True)
    p.add_argument("--output-root", type=Path, required=True)
    p.add_argument("--matlab", help="Path to MATLAB R2024b executable")
    p.add_argument("--timeout", type=int, default=600, help="Whole subprocess wall timeout in seconds (default 600)")
    return p

def main() -> int:
    args = parser().parse_args()
    try:
        _, status = run_once(matlab_path(args.matlab), args.example_root, args.output_root,
                             args.scenario,args.timeout)
        return 0 if status["status"] == "COMPLETED" else 1
    except Exception as exc:
        print(f"Preflight failed before completion: {type(exc).__name__}: {exc}",file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
