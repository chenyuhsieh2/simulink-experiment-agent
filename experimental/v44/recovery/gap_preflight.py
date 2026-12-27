"""Validate a controlled, local Scenario 06 longitudinal-offset variant.
No sim(), no LLM, no remote server, and no edits to official source.
Requires the exact previously verified R2024b model/helper/scenario hashes.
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
import re
import subprocess
import sys
import time
import uuid
from decimal import Decimal
from zipfile import ZipFile, ZIP_DEFLATED
from runner_compat import sha256, regular_under, source_hashes, write_json, matlab_path, stop_tree

VERSION="a44-binding-preflight-v2"
BASE="scenario_06_AEB_CCRb_6_initialGap_12m"
VARIANT="a44_scenario06_gap_variant"
DELTAS=(0,2,5)
TRUSTED={
    "model":"80c4ab1f86130c006e9a4d31b207dc76800788e8b71c5ab99efcf7f45687df36",
    "setup_helper":"c2a4de2715004c831d3a0dfd1783b5ec2dc89dbdeb023e96ae061f9ff5b9a215",
    "scenario":"8a693f4abd3617eeaa2f3045b34e8e8056b4f9f242aa58ac01e9a4e0ebd7d9de"
}
HERE=Path(__file__).resolve().parent
TOL=1e-7

def require(ok,msg):
    if not ok:raise ValueError(msg)

def patch_source(text,delta):
    """Operate only on the hash-checked original caller supplied. No arbitrary code."""
    require(type(delta) is int and delta in DELTAS,"Offset must be 0, 2 or 5 meters.")
    # Rename exactly one complete function declaration.
    signature=r"(?m)^([ \t]*function[ \t]+\[[ \t]*scenario[ \t]*,[ \t]*egoVehicle[ \t]*\][ \t]*=[ \t]*)"+re.escape(BASE)+r"([ \t]*\([ \t]*\)[ \t]*(?:%[^\r\n]*)?)(\r?\n)"
    marker=f"A44_VARIANT_FACTORY_CALLED delta_m={delta}"
    result,n=re.subn(signature,lambda m:m[1]+VARIANT+m[2]+m[3]+
                      "fprintf('"+marker+"\\n');"+m[3],text)
    require(n==1,"Expected exactly one official factory declaration.")
    x=str(Decimal("36.7")+delta); p1=str(90+delta);p2=str(106+delta)
    # Confirm exact target reference position; ego source row is distinct.
    result,n=re.subn(r"('Position'\s*,\s*\[\s*)36\.7(?=\s+0\s+0\s*\])",
                     lambda m:m[1]+x,result)
    require(n==1,"Expected exactly one target position at x=36.7.")
    # Translate all target waypoints together, preserving segment length and speed schedule.
    pattern=r"(\bwaypoints\s*=\s*\[\s*)36\.7(\s+0\s+0\s*;\s*)90(\s+0\s+0\s*;\s*)106(?=\s+0\s+0\s*\])"
    result,n=re.subn(pattern,lambda m:m[1]+x+m[2]+p1+m[3]+p2,result)
    require(n==1,"Expected exactly one target waypoint sequence [36.7,90,106].")
    return result

def wrapper_source(delta):
    """Generate only our own fixed dispatch adapter; no helper validation changes."""
    require(type(delta) is int and delta in DELTAS,"Offset not allowed.")
    return f"""function [scenario, egoVehicle] = {BASE}()
% A44 session-local adapter. Never install within the official project.
expected = fullfile(getenv('A44_RUN_DIR'),'binding_src','{BASE}');
assert(strcmpi(mfilename('fullpath'),expected),'A44 adapter outside its run directory.');
expectedVariant = fullfile(getenv('A44_RUN_DIR'),'variant_src','{VARIANT}.m');
assert(strcmpi(which('{VARIANT}'),expectedVariant),'A44 generated factory path mismatch.');
[scenario, egoVehicle] = {VARIANT}();
actors = scenario.Actors;
names = string({{actors.Name}});
target = find(names=="Global Vehicle Target");
ego = find(names=="Vehicle UnderTest");
assert(isscalar(target) && isscalar(ego),'A44 actor identity mismatch.');
dx = actors(target).Position(1)-actors(ego).Position(1);
assert(abs(dx-{16.7+delta:.1f})<1e-7,'A44 returned scenario spacing mismatch.');
fprintf('A44_BINDING_FACTORY_RETURNED delta_m={delta} ref_dx_m=%.9f\\n',dx);
end
"""

def close(a,b):
    return math.isclose(float(a),float(b),abs_tol=TOL,rel_tol=0)

def verify_geometry(run,config):
    r=json.loads((run/"geometry_result.json").read_text(encoding="utf-8-sig"))
    delta=config["delta_m"]
    require(r["schema_version"]==VERSION and r["matlab_release"]=="2024b" and
            r["base_function"]==BASE and r["variant_function"]==VARIANT and r["delta_m"]==delta and
            r["geometry_pass"] is True and r["sim_called"] is False,"Unexpected geometry receipt.")
    require(close(r["base_reference_dx_m"],16.7) and close(r["variant_reference_dx_m"],16.7+delta) and
            close(r["target_initial_shift_m"],delta) and close(r["scenario_stop_time_s"],7.2) and
            close(r["sample_time_s"],0.05),"Geometry configuration mismatch.")
    for key in ("max_target_offset_error_m","max_ego_position_difference_m","max_target_velocity_difference_mps",
                "max_ego_velocity_difference_mps","max_target_yaw_difference_deg","max_ego_yaw_difference_deg",
                "max_time_difference_s"):
        require(0<=float(r[key])<=TOL,"Geometry tolerance exceeded: "+key)
    with (run/"scenario_geometry.csv").open(encoding="utf-8-sig",newline="") as f:
        reader=csv.DictReader(f)
        expected=["TimeSeconds","BaseEgoX","VariantEgoX","BaseTargetX","VariantTargetX",
                  "BaseEgoSpeed","VariantEgoSpeed","BaseTargetSpeed","VariantTargetSpeed"]
        require(reader.fieldnames==expected,"Wrong geometry CSV columns.")
        rows=list(reader)
    require(len(rows)==r["geometry_samples"] and len(rows)>1,"Missing geometry samples.")
    last=-1
    for row in rows:
        require(None not in row and all(v is not None for v in row.values()),"Malformed geometry row.")
        vals={k:float(v) for k,v in row.items()}
        require(all(math.isfinite(v) for v in vals.values()),"Nonfinite geometry sample.")
        require(vals["TimeSeconds"]>last,"Geometry sample time must increase.")
        last=vals["TimeSeconds"]
        require(close(vals["VariantTargetX"]-vals["BaseTargetX"],delta) and
                close(vals["VariantEgoX"],vals["BaseEgoX"]) and
                close(vals["BaseEgoSpeed"],vals["VariantEgoSpeed"]) and
                close(vals["BaseTargetSpeed"],vals["VariantTargetSpeed"]),"Geometry CSV mismatch.")
    require(close(float(rows[0]["BaseEgoX"]),20) and close(float(rows[0]["BaseTargetX"]),36.7) and close(float(rows[0]["VariantTargetX"]),36.7+delta),"Geometry CSV initial positions mismatch.")
    require(close(float(rows[0]["TimeSeconds"]),0) and close(last,r["last_geometry_time_s"]),
            "Unexpected geometry time range.")
    return r

