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

def prepare(root,outroot,delta):
    root=root.resolve(strict=True)
    outroot=outroot.resolve()
    require(not outroot.is_relative_to(root),"Output must not be inside the official example.")
    before=source_hashes(root,"06")
    require(before==TRUSTED,"Official source hash differs from previously verified Scenario 06. Stop and review.")
    require(type(delta) is int and delta in DELTAS,"Offset not allowed.")
    original=regular_under(root/"AEBTestScenarios"/"AutonomousEmergencyBraking"/(BASE+".m"),root)
    text=original.read_text(encoding="utf-8-sig")
    patched=patch_source(text,delta)
    stamp=dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    run=outroot/f"binding_s06_d{delta}_{stamp}_{uuid.uuid4().hex[:8]}"
    run.mkdir(parents=True,exist_ok=False)
    variant_dir=run/"variant_src";variant_dir.mkdir()
    variant=variant_dir/(VARIANT+".m")
    variant.write_text(patched,encoding="utf-8",newline="\n")
    binding_dir=run/"binding_src";binding_dir.mkdir()
    binding=binding_dir/(BASE+".m")
    binding.write_text(wrapper_source(delta),encoding="utf-8",newline="\n")
    config={"schema_version":VERSION,"base_scenario":"06","base_function":BASE,
            "variant_function":VARIANT,"parameter":"target_longitudinal_offset_m",
            "delta_m":delta,"base_nominal_gap_m":12,"variant_nominal_gap_m":12+delta,
            "base_target_reference_x_m":36.7,"variant_target_reference_x_m":36.7+delta,
            "base_ego_reference_x_m":20.0,
            "base_target_waypoints_x_m":[36.7,90,106],
            "variant_target_waypoints_x_m":[36.7+delta,90+delta,106+delta],
            "target_waypoint_speeds_mps":[13.89,13.89,0],
            "base_scenario_stop_time_s":7.2,"base_sample_time_s":0.05,
            "source_sha256_before":before,"variant_sha256":sha256(variant),
            "binding_function":BASE,"binding_sha256":sha256(binding),
            "binding_mode":"session_local_dispatch_adapter",
            "note":"Nominal gap is derived from the official scenario name. Offset is applied to actor reference positions and all target waypoints, not a claim about measured bumper gap. No original file is modified."}
    write_json(run/"variant_configuration.json",config)
    return run,variant,config

def execute(exe,root,run,delta,timeout,*,full_simulation=False):
    env=os.environ.copy()
    env.update(A44_EXAMPLE_ROOT=str(root),A44_RUN_DIR=str(run),A44_GAP_DELTA=str(delta),A44_FULL_SIMULATION="1" if full_simulation else "0")
    args=[str(exe)]+(["-wait"] if os.name=="nt" else [])+["-sd",str(HERE/"matlab"),"-batch","a44_inspect_gap"]
    start=time.monotonic()
    opts={"creationflags":subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=="nt" else {"start_new_session":True}
    with (run/"matlab_stdout.log").open("wb") as stdout,(run/"matlab_stderr.log").open("wb") as stderr:
        proc=subprocess.Popen(args,cwd=HERE/"matlab",env=env,stdout=stdout,stderr=stderr,shell=False,**opts)
        timed_out=False;cleanup=None
        try:proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out=True;cleanup=stop_tree(proc)
        except KeyboardInterrupt:
            stop_tree(proc);raise
    return {"process_exit_code":proc.poll(),"timed_out":timed_out,"launcher_exit_observed":cleanup,
            "wall_seconds":round(time.monotonic()-start,6)}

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

def verify_setup(run,config):
    r=json.loads((run/"setup_result.json").read_text(encoding="utf-8-sig"))
    delta=config["delta_m"]
    require(r["schema_version"]==VERSION and r["matlab_release"]=="2024b" and
            r["variant_function"]==VARIANT and r["binding_function"]==BASE and r["delta_m"]==delta and
            r["solver"]=="ode45" and r["stop_time_setting"]=="inf" and r["simulation_mode"]=="normal" and
            r["sim_called"] is False and r["variant_path_verified"] is True and
            r["binding_path_verified"] is True and r["official_path_restored"] is True,"Unexpected setup receipt.")
    expected=(run/"binding_src"/(BASE+".m")).resolve()
    require(Path(r["binding_path_before_helper"]).resolve()==expected and
            Path(r["binding_path_after_helper"]).resolve()==expected,"Binding path mismatch.")
    trace=(run/"helper_trace.txt").read_text(encoding="utf-8-sig")
    marker=f"A44_VARIANT_FACTORY_CALLED delta_m={delta}"
    matches=re.findall(r"(?m)^A44_BINDING_FACTORY_RETURNED delta_m="+str(delta)+r" ref_dx_m=([0-9.]+)\s*$",trace)
    binding_ok=bool(matches) and all(close(v,16.7+delta) for v in matches)
    require(r["setup_used_variant_factory"]==(marker in trace and binding_ok),"Setup marker/trace mismatch.")
    require(r["setup_binding_return_count"]==len(matches),"Returned factory count mismatch.")
    require(not matches or binding_ok,"Returned geometry mismatch.")
    return r

def finalize_archive(run,status,variant):
    # Local manifest commits available outputs, including the local generated code.
    names=["variant_configuration.json","variant_src/"+variant.name,"binding_src/"+BASE+".m",
           "load_trace.txt",
           "geometry_result.json","scenario_geometry.csv","setup_result.json","helper_trace.txt",
           "matlab_stdout.log","matlab_stderr.log"]
    files=[]
    for name in names:
        p=run/name
        if p.is_file():
            files.append({"path":name,"bytes":p.stat().st_size,"sha256":sha256(p)})
    write_json(run/"preflight_artifact_manifest.json",{"artifacts":files})
    status["local_artifact_count"]=len(files)
    status["variant_source_omitted_from_zip"]=True
    write_json(run/"preflight_status.json",status)
    path=run/"parameter_preflight_evidence.zip"
    with ZipFile(path,"x",compression=ZIP_DEFLATED) as z:
        for e in files:
            if not e["path"].startswith("variant_src/"):
                z.write(run/e["path"],e["path"])
        for n in ("preflight_status.json","preflight_artifact_manifest.json"):
            z.write(run/n,n)
    with ZipFile(path) as z:require(z.testzip() is None,"ZIP validation failed.")
    print("Evidence ZIP:",path)
    print("Evidence ZIP SHA-256:",sha256(path))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--example-root",type=Path,required=True)
    p.add_argument("--output-root",type=Path,required=True)
    p.add_argument("--delta-m",type=int,choices=DELTAS,default=5)
    p.add_argument("--matlab",help="Path to MATLAB R2024b executable.")
    p.add_argument("--timeout",type=int,default=300)
    p.add_argument("--prepare-only",action="store_true",help="Generate variant and record hashes without launching MATLAB.")
    args=p.parse_args()
    require(30<=args.timeout<=600,"Timeout must be 30-600 seconds.")
    root=args.example_root.resolve(strict=True)
    run,variant,config=prepare(root,args.output_root,args.delta_m)
    print("Run directory:",run,flush=True)
    print("Parameter:",config["parameter"],"delta_m =",args.delta_m,flush=True)
    status={"schema_version":VERSION,"status":"RUNNING","delta_m":args.delta_m,
            "mode":"PREPARE_ONLY" if args.prepare_only else "GEOMETRY_AND_SETUP_INSPECTION",
            "source_sha256_before":config["source_sha256_before"],"variant_sha256_before":config["variant_sha256"],
            "binding_sha256_before":config["binding_sha256"],
            "sim_called":False}
    write_json(run/"preflight_status.json",status)
    try:
        if args.prepare_only:
            status["status"]="PREPARED_ONLY"
        else:
            status["process"]=execute(matlab_path(args.matlab),root,run,args.delta_m,args.timeout)
            if (run/"geometry_result.json").is_file():
                status["geometry"]=verify_geometry(run,config)
            if status["process"]["timed_out"]:
                status.update(status="TIMEOUT",error="MATLAB inspection exceeded timeout; check remaining processes.")
            elif status["process"]["process_exit_code"]!=0:
                status.update(status="FAILED",error="MATLAB inspection process failed; inspect stdout/stderr.")
            else:
                require("geometry" in status,"Missing geometry verification.")
                status["setup"]=verify_setup(run,config)
                status["status"]="PREFLIGHT_PASSED" if status["setup"]["setup_used_variant_factory"] else "REVIEW_SETUP_BINDING"
    except KeyboardInterrupt:
        status.update(status="CANCELLED",error="Operator cancelled; check MATLAB processes.")
    except Exception as exc:
        status.update(status="FAILED",error=f"{type(exc).__name__}: {exc}")
    try:
        status["source_sha256_after"]=source_hashes(root,"06")
        status["variant_sha256_after"]=sha256(variant)
        status["binding_sha256_after"]=sha256(run/"binding_src"/(BASE+".m"))
        status["source_unchanged"]=status["source_sha256_before"]==status["source_sha256_after"]
        require(status["source_unchanged"] and status["variant_sha256_before"]==status["variant_sha256_after"] and status["binding_sha256_before"]==status["binding_sha256_after"],
                "Official or generated source changed.")
    except Exception as exc:
        status.update(status="FAILED",error=f"Source integrity: {exc}")
    print(json.dumps(status,indent=2,ensure_ascii=False))
    finalize_archive(run,status,variant)
    return 0 if status["status"] in ("PREFLIGHT_PASSED","PREPARED_ONLY") else 1

if __name__=="__main__":
    try:raise SystemExit(main())
    except (OSError,ValueError,KeyError,TypeError) as exc:
        print(f"Preflight rejected: {type(exc).__name__}: {exc}",file=sys.stderr)
        raise SystemExit(2)
