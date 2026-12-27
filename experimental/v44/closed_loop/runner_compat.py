"""Minimal helpers retained from the previously validated local runner."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess

SCENARIOS = {"06": "scenario_06_AEB_CCRb_6_initialGap_12m"}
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

