"""Recover already-saved Scenario 06 zero-offset MAT after interrupted export. Never simulate."""
from __future__ import annotations
import argparse
import csv
import datetime as dt
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid
from zipfile import ZipFile, ZIP_DEFLATED
import gap_preflight as gap
import replay_core as replay
import verified_runner as legacy

SCHEMA="a44-recovery-v1"
RAW_SHA="d684ad262f5f19b5e087004593302d66e218ceac915888b6db5f305dc9aab24b"
RAW_BYTES=47045698
BASELINE_ID="batch_s06_20261227T094001_904386Z_b20f4784"
BASELINE_SHA="7b54212ef6ab52bb77294b94224fe611feb828a13a1126e9330a5a4df65aa609"
ORIGINAL_ID="binding_s06_d0_20261227T102109_819612Z_1f29287d"
HERE=Path(__file__).resolve().parent
CRITICAL=("variant_configuration.json","closed_loop_status.json","geometry_result.json","scenario_geometry.csv",
          "setup_before_sim.json","helper_trace.txt","load_trace.txt","matlab_stdout.log","matlab_stderr.log",
          "binding_src/"+gap.BASE+".m","variant_src/"+gap.VARIANT+".m","scenario06_raw.mat")
require=gap.require
sha=gap.sha256

def read(p):return json.loads(p.read_text(encoding="utf-8-sig"))

def verify_inputs(original,backup,official):
    require(original.name==ORIGINAL_ID,"Wrong interrupted run.")
    require(original!=backup,"Original and backup must be distinct.")
    orig_raw=original/"scenario06_raw.mat";copy_raw=backup/"scenario06_raw.mat"
    for raw in (orig_raw,copy_raw):
        require(raw.is_file() and raw.stat().st_size==RAW_BYTES and sha(raw)==RAW_SHA,
                "Raw MAT does not match the previously observed backup anchor.")
    files=[]
    for n in CRITICAL:
        a=gap.regular_under(original/n,original);b=gap.regular_under(backup/n,backup)
        h=sha(a);require(sha(b)==h and a.stat().st_size==b.stat().st_size,"Backup differs: "+n)
        files.append({"path":n,"bytes":a.stat().st_size,"sha256":h})
    source=gap.source_hashes(official,"06");require(source==gap.TRUSTED,"Official sources differ from pinned hashes.")
    conf=read(original/"variant_configuration.json")
    state=read(original/"closed_loop_status.json")
    require(conf["schema_version"]==gap.VERSION and conf["delta_m"]==0 and conf["base_function"]==gap.BASE and
            conf["variant_function"]==gap.VARIANT and conf["source_sha256_before"]==source,"Wrong original parameter configuration.")
    require(state["schema"]=="a44-closed-loop-v1" and state["status"]=="RUNNING" and state["delta_m"]==0 and
            state["source_sha256_before"]==source,"Original status not interrupted zero-offset run.")
    variant=original/"variant_src"/(gap.VARIANT+".m");adapter=original/"binding_src"/(gap.BASE+".m")
    require(sha(variant)==conf["variant_sha256"]==state["variant_sha256_before"] and
            sha(adapter)==conf["binding_sha256"]==state["binding_sha256_before"],"Generated source hash mismatch.")
    factory=official/"AEBTestScenarios"/"AutonomousEmergencyBraking"/(gap.BASE+".m")
    require(variant.read_text(encoding="utf-8-sig")==gap.patch_source(factory.read_text(encoding="utf-8-sig"),0) and
            adapter.read_text(encoding="utf-8-sig")==gap.wrapper_source(0),"Generated source no longer matches deterministic transformation.")
    geom=gap.verify_geometry(original,conf)
    setup=read(original/"setup_before_sim.json")
    require(setup["schema_version"]==gap.VERSION and setup["matlab_release"]=="2024b" and setup["delta_m"]==0 and
            setup["variant_function"]==gap.VARIANT and setup["binding_function"]==gap.BASE and
            setup["setup_used_variant_factory"] is True and setup["variant_path_verified"] is True and
            setup["binding_path_verified"] is True and setup["sim_called"] is False and
            setup["solver"]=="ode45" and setup["stop_time_setting"]=="inf" and setup["simulation_mode"]=="normal",
            "Pre-sim setup receipt mismatch.")
    require(Path(setup["binding_path_before_helper"]).resolve()==adapter.resolve() and
            Path(setup["binding_path_after_helper"]).resolve()==adapter.resolve(),"Pre-sim adapter path mismatch.")
    trace=(original/"helper_trace.txt").read_text(encoding="utf-8-sig")
    returns=re.findall(r"(?m)^A44_BINDING_FACTORY_RETURNED delta_m=0 ref_dx_m=([0-9.]+)\s*$",trace)
    require("A44_VARIANT_FACTORY_CALLED delta_m=0" in trace and len(returns)==setup["setup_binding_return_count"]>0 and
            all(gap.close(v,16.7) for v in returns),"Explicit helper invocation not established.")
    stdout=(original/"matlab_stdout.log").read_text(encoding="utf-8-sig")
    require("A44_SIMULATE delta_m=0" in stdout and "A44_RAW_SAVED delta_m=0 seconds=62.441881" in stdout,
            "Missing actual sim invocation or raw-save marker.")
    return {"schema":SCHEMA,"raw_sha256":RAW_SHA,"raw_bytes":RAW_BYTES,"original_and_backup_verified":files,
            "official_source_sha256_rehashed_now":source,"geometry":geom,"pre_sim_setup":setup,
            "interrupted_runner_status":"RUNNING","missing_normal_post_sim_receipts":["closed_loop_receipt.json","setup_result.json","closed_loop_manifest.json"],
            "scope":"Official file hashes rechecked after interruption, not historical immediate post-sim hashes. No historical path-restoration receipt is recreated."}

def launch(exe,raw,model,out,timeout):
    env=os.environ.copy()
    env.update(A44_RECOVERY_RAW=str(raw),A44_RECOVERY_OUT=str(out),A44_RECOVERY_MODEL=str(model))
    args=[str(exe)]+(["-wait"] if os.name=="nt" else [])+["-sd",str(HERE/"matlab"),"-batch","a44_recover_control"]
    options={"creationflags":subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=="nt" else {"start_new_session":True}
    start=time.monotonic()
    with (out/"recovery_stdout.log").open("wb") as stdout,(out/"recovery_stderr.log").open("wb") as stderr:
        proc=subprocess.Popen(args,cwd=HERE/"matlab",env=env,stdout=stdout,stderr=stderr,shell=False,**options)
        timed_out=False
        try:proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out=True;gap.stop_tree(proc)
        except KeyboardInterrupt:
            gap.stop_tree(proc);raise
    return {"process_exit_code":proc.poll(),"timed_out":timed_out,"wall_seconds":round(time.monotonic()-start,6)}

def recovered_signal_set(out,raw,model):
    r=read(out/"recovered_signals.json");rec=read(out/"matlab_recovery_receipt.json")
    require(r["schema_version"]==rec["schema_version"]==SCHEMA and r["matlab_release"]=="2024b" and
            rec["status"]=="MAT_READ_AND_JSON_VERIFIED" and rec["verified_signals"]==8 and
            r["sim_called_during_recovery"] is False and rec["sim_called_during_recovery"] is False and
            Path(rec["raw_input"]).resolve()==raw.resolve(),"MATLAB recovery receipt invalid.")
    require(r["scenario_function"]==gap.BASE and r["variant_function"]==gap.VARIANT and r["offset_m"]==0 and
            r["solver"]=="ode45" and r["stop_time_setting"]=="inf" and r["simulation_mode"]=="normal" and
            Path(r["model_file"]).resolve()==model.resolve() and r["stop_event"]=="ModelStop" and
            "AEBTestBench/Metrics Assessment/Stop Simulation" in r["stop_description"] and
            abs(r["original_sim_elapsed_seconds"]-62.441881)<1e-6,"Wrong recovered simulation provenance.")
    require(len(r["series"])==8 and {s["name"] for s in r["series"]}==set(replay.SIGNALS),"Signal names invalid.")
    series={}
    for sig in r["series"]:
        name=sig["name"];t=sig["time"];v=sig["values"]
        require(isinstance(t,list) and isinstance(v,list) and len(t)==len(v)>1,"Bad recovered data shape.")
        require(sig["time_unit"].lower() in ("seconds","second","s") and
                all(type(x) in (int,float) and math.isfinite(x) for x in t+v),"Invalid recovered sample.")
        require(all(b>=a for a,b in zip(t,t[1:])),"Invalid time order.")
        if name=="collision":require(all(x in (0,1) for x in v),"Invalid collision state.")
        if name=="aeb_status":require(all(float(x).is_integer() for x in v),"Invalid AEB state.")
        series[name]=(sig["unit"],list(zip(t,v)))
    require(series["yaw_rate"][0]=="deg/s" and series["ego_velocity"][0]=="m/s","Unexpected recovered units.")
    return r,series

def export_csv(out,series):
    dest=out/"recovered_csv";dest.mkdir()
    for name,(unit,pts) in series.items():
        path=dest/(name+".csv")
        with path.open("w",newline="",encoding="utf-8") as f:
            writer=csv.writer(f);writer.writerow(["Time","RawValue"]);writer.writerows(pts)
        with path.open(newline="",encoding="utf-8") as f:
            rd=csv.DictReader(f);require(rd.fieldnames==["Time","RawValue"],"Unexpected exported columns.")
            roundtrip=[(float(r["Time"]),float(r["RawValue"])) for r in rd]
        require(roundtrip==pts,"Python CSV round trip failed: "+name)
    return len(series)

def save_evidence(out,status):
    gap.write_json(out/"recovery_status.json",status)
    entries=[]
    for p in sorted(out.rglob("*")):
        if p.is_file() and p.name not in ("recovery_manifest.json","a44_recovered_control_evidence.zip"):
            entries.append({"path":p.relative_to(out).as_posix(),"bytes":p.stat().st_size,"sha256":sha(p)})
    gap.write_json(out/"recovery_manifest.json",{"schema":SCHEMA,"artifacts":entries})
    archive=out/"a44_recovered_control_evidence.zip"
    with ZipFile(archive,"x",compression=ZIP_DEFLATED) as z:
        for e in entries:z.write(out/e["path"],e["path"])
        z.write(out/"recovery_manifest.json","recovery_manifest.json")
    with ZipFile(archive) as z:require(z.testzip() is None,"Evidence zip CRC failure.")
    print("Recovery manifest SHA-256:",sha(out/"recovery_manifest.json"))
    print("Evidence ZIP:",archive)
    print("Evidence ZIP SHA-256:",sha(archive))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("original","backup","example-root","baseline","output-root"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--matlab",required=True);p.add_argument("--timeout",type=int,default=180)
    p.add_argument("--inspect-only",action="store_true",help="Hash/source/log validation only, no MATLAB launch.")
    args=p.parse_args();require(30<=args.timeout<=600,"Timeout out of range.")
    original=args.original.resolve(strict=True);backup=args.backup.resolve(strict=True)
    official=args.example_root.resolve(strict=True);baseline=args.baseline.resolve(strict=True)
    outroot=args.output_root.resolve()
    require(all(not outroot.is_relative_to(x) for x in (original,backup,official,baseline)),"Choose a separate recovery output directory.")
    provenance=verify_inputs(original,backup,official)
    require(baseline.name==BASELINE_ID,"Wrong prior v4.3 baseline.")
    replay.verify_batch(baseline,BASELINE_SHA);legacy.verify_outputs(baseline,"06")
    require(read(baseline/"run_status.json")["source_sha256_before"]==gap.TRUSTED,"Baseline source mismatch.")
    base=replay.read_signal_set(baseline/"scenario06")
    stamp=dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    out=outroot/f"recovered_s06_d0_{stamp}_{uuid.uuid4().hex[:8]}";out.mkdir(parents=True,exist_ok=False)
    print("Recovery directory:",out,flush=True)
    gap.write_json(out/"interrupted_provenance.json",provenance)
    # Preserve the observed input evidence without raw/MathWorks-derived source.
    prior=out/"interrupted_evidence";prior.mkdir()
    for n in CRITICAL:
        if n.endswith(".mat") or n.startswith("variant_src/"):continue
        target=prior/n;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(original/n,target)
    old=out/"baseline_v43";old.mkdir();(old/"scenario06").mkdir()
    for n in ("artifact_manifest.json","run_status.json","simulation_result.json"):shutil.copy2(baseline/n,old/n)
    for n in replay.SIGNAL_FILES:shutil.copy2(baseline/"scenario06"/n,old/"scenario06"/n)
    status={"schema":SCHEMA,"status":"RUNNING","raw_sha256":RAW_SHA,"baseline_manifest_sha256":BASELINE_SHA,
            "baseline_verified_files":16,"sim_called_during_recovery":False,
            "normal_runner_completed":False,"scope":"Recovered data only; original Runner ended during export. Full raw MAT stays local."}
    gap.write_json(out/"recovery_status.json",status)
    try:
        if args.inspect_only:status["status"]="INPUT_PROVENANCE_VERIFIED"
        else:
            exe=gap.matlab_path(args.matlab);raw=backup/"scenario06_raw.mat"
            model=official/"AutonomousEmergencyBraking"/"TestBench"/"AEBTestBench.slx"
            status["process"]=launch(exe,raw,model,out,args.timeout)
            require(status["process"]["process_exit_code"]==0 and not status["process"]["timed_out"],"MATLAB recovery interrupted; inspect logs.")
            r,series=recovered_signal_set(out,raw,model)
            status["matlab_json_verified_signals"]=8
            status["python_csv_verified_signals"]=export_csv(out,series)
            rows=replay.compare(base,series)
            result={"schema":SCHEMA,"status":"PASS_NUMERICAL_REPLAY" if all(row["status"]=="PASS" for row in rows) else "REVIEW_REPLAY",
                    "criteria":{"time_abs_tol_seconds":replay.TIME_TOL,"value_abs_tol":replay.ABS_TOL,
                                "value_rel_tol":replay.REL_TOL,"exact_discrete":True,"resampling":False},
                    "signals":rows}
            gap.write_json(out/"zero_replay.json",result)
            status["signals_passed"]=sum(row["status"]=="PASS" for row in rows)
            status["signals_tested"]=8
            status["original_stop_event"]=r["stop_event"]
            status["original_sim_elapsed_seconds"]=r["original_sim_elapsed_seconds"]
            status["status"]="RECOVERED_CONTROL_NUMERICAL_REPLAY" if status["signals_passed"]==8 else "RECOVERED_REVIEW_REPLAY"
            for row in rows:print(row["signal"],row["status"],"max_abs",row["max_abs"],"rmse",row["rmse"],flush=True)
        require(sha(original/"scenario06_raw.mat")==sha(backup/"scenario06_raw.mat")==RAW_SHA,"Raw MAT hash changed.")
        require(gap.source_hashes(official,"06")==gap.TRUSTED,"Official source changed during recovery.")
        for e in provenance["original_and_backup_verified"]:
            require(sha(original/e["path"])==sha(backup/e["path"])==e["sha256"],"Interrupted evidence changed.")
        status["raw_unchanged"]=True
        status["official_source_unchanged_during_recovery"]=True
    except KeyboardInterrupt:status.update(status="CANCELLED",error="Interrupted recovery; originals preserved.")
    except Exception as exc:status.update(status="RECOVERY_FAILED",error=f"{type(exc).__name__}: {exc}")
    print(json.dumps(status,indent=2,ensure_ascii=False),flush=True)
    save_evidence(out,status)
    return 0 if status["status"] in ("INPUT_PROVENANCE_VERIFIED","RECOVERED_CONTROL_NUMERICAL_REPLAY") else 1

if __name__=="__main__":
    try:raise SystemExit(main())
    except (OSError,ValueError,KeyError,TypeError) as exc:
        print(f"Recovery rejected: {type(exc).__name__}: {exc}",file=sys.stderr);raise SystemExit(2)
