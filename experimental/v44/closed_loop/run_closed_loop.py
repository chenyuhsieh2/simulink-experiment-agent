"""A44 local controlled closed-loop experiment. No LLM/network/changes to official files."""
from __future__ import annotations
import argparse
import csv
import datetime as dt
import json
import math
from pathlib import Path
import shutil
import statistics
import sys
import uuid
from zipfile import ZipFile, ZIP_DEFLATED
import gap_preflight as gap
import verified_runner as legacy
import replay_core as replay

SCHEMA="a44-closed-loop-v1"
BASELINE_ID="batch_s06_20261227T094001_904386Z_b20f4784"
BASELINE_SHA="7b54212ef6ab52bb77294b94224fe611feb828a13a1126e9330a5a4df65aa609"
SIGNALS=replay.SIGNALS
SIMPLE=("variant_configuration.json","binding_src/"+gap.BASE+".m","variant_src/"+gap.VARIANT+".m",
        "load_trace.txt","geometry_result.json","scenario_geometry.csv","setup_before_sim.json",
        "helper_trace.txt","setup_result.json","matlab_stdout.log","matlab_stderr.log",
        "closed_loop_receipt.json","simulation_result.json","scenario06_raw.mat")
EXPECTED=set(SIMPLE)|{"scenario06/"+f for f in replay.SIGNAL_FILES}
sha=gap.sha256
require=gap.require

def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def record_files(run):
    files=[]
    for n in sorted(EXPECTED):
        p=run/n
        if p.is_file():
            p=gap.regular_under(p,run)
            files.append({"path":n,"bytes":p.stat().st_size,"sha256":sha(p)})
    gap.write_json(run/"closed_loop_manifest.json",{"schema":SCHEMA,"artifacts":files})
    return files

def verify_records(run,expected_hash):
    m=gap.regular_under(run/"closed_loop_manifest.json",run)
    require(sha(m)==expected_hash,"Control manifest anchor mismatch.")
    entries=read(m)["artifacts"]
    require(len(entries)==len(EXPECTED) and {e["path"] for e in entries}==EXPECTED,"Incomplete or duplicated control artifacts.")
    for e in entries:
        p=gap.regular_under(run/e["path"],run)
        require(p.stat().st_size==e["bytes"] and sha(p)==e["sha256"],"Control artifact changed: "+e["path"])
    return len(entries)

def check_actual(run,config):
    geometry=gap.verify_geometry(run,config)
    setup=gap.verify_setup(run,config)
    require(setup["setup_used_variant_factory"] is True,"Explicit helper binding not verified.")
    before=read(run/"setup_before_sim.json")
    require(before=={k:v for k,v in setup.items() if k!="official_path_restored"},"Setup receipt changed during run.")
    actual=read(run/"closed_loop_receipt.json")
    require(actual["schema_version"]==SCHEMA and actual["status"]=="COMPLETED" and
            actual["delta_m"]==config["delta_m"] and actual["base_function"]==gap.BASE and
            actual["variant_function"]==gap.VARIANT and actual["sim_called"] is True and
            actual["setup_confirmed"] is True and actual["csv_verified_count"]==8 and
            actual["stop_event"]=="ModelStop","Invalid closed-loop receipt.")
    require(Path(actual["binding_path_after_sim"]).resolve()==(run/"binding_src"/(gap.BASE+".m")).resolve() and
            Path(actual["variant_path_after_sim"]).resolve()==(run/"variant_src"/(gap.VARIANT+".m")).resolve(),
            "Post-simulation adapter or derivative path mismatch.")
    data=legacy.verify_outputs(run,"06")
    require(math.isclose(actual["sim_wall_seconds"],data["matlab_result"]["wall_clock_seconds"],
                         rel_tol=1e-8,abs_tol=1e-8),"Simulation wall-clock receipt mismatch.")
    return {"geometry":geometry,"setup":setup,"actual":actual,"simulation":data}

def run_one(exe,root,pair,delta,timeout):
    run,variant,config=gap.prepare(root,pair,delta)
    print("Actual closed-loop run:",run,flush=True)
    cert={"schema":SCHEMA,"status":"RUNNING","delta_m":delta,
          "source_sha256_before":config["source_sha256_before"],
          "variant_sha256_before":config["variant_sha256"],"binding_sha256_before":config["binding_sha256"]}
    gap.write_json(run/"closed_loop_status.json",cert)
    try:
        cert["process"]=gap.execute(exe,root,run,delta,timeout,full_simulation=True)
        if cert["process"]["timed_out"]:
            cert.update(status="TIMEOUT",error="MATLAB timed out; check remaining processes.")
        elif cert["process"]["process_exit_code"]!=0:
            cert.update(status="FAILED",error="MATLAB returned nonzero exit; inspect logs.")
        else:
            cert["verification"]=check_actual(run,config)
            cert["status"]="COMPLETED"
    except KeyboardInterrupt:
        cert.update(status="CANCELLED",error="Cancelled by operator; check remaining processes.")
    except Exception as exc:
        cert.update(status="FAILED",error=f"{type(exc).__name__}: {exc}")
    try:
        cert["source_sha256_after"]=gap.source_hashes(root,"06")
        cert["variant_sha256_after"]=sha(variant)
        cert["binding_sha256_after"]=sha(run/"binding_src"/(gap.BASE+".m"))
        cert["source_unchanged"]=cert["source_sha256_after"]==cert["source_sha256_before"]
        require(cert["source_unchanged"] and cert["variant_sha256_after"]==cert["variant_sha256_before"] and
                cert["binding_sha256_after"]==cert["binding_sha256_before"],"Source integrity failure.")
    except Exception as exc:
        cert.update(status="FAILED",error=f"Integrity check: {exc}")
    records=record_files(run)
    cert["artifact_count"]=len(records)
    cert["manifest_sha256"]=sha(run/"closed_loop_manifest.json")
    if cert["status"]=="COMPLETED" and len(records)!=len(EXPECTED):
        cert.update(status="FAILED",error="Incomplete closed-loop artifact set.")
    gap.write_json(run/"closed_loop_status.json",cert)
    print(json.dumps({k:cert[k] for k in ("status","delta_m","artifact_count","manifest_sha256")},indent=2),flush=True)
    return run,cert

def baseline_checked(path):
    path=path.resolve(strict=True)
    require(path.name==BASELINE_ID,"Select the exact previously verified v4.3 Scenario 06 Agent baseline.")
    result=replay.verify_batch(path,BASELINE_SHA)
    require(read(path/"run_status.json")["source_sha256_before"]==gap.TRUSTED,"Baseline source differs from pinned inputs.")
    legacy.verify_outputs(path,"06")
    return replay.read_signal_set(path/"scenario06"),result

def zero_replay(baseline,control):
    rows=replay.compare(baseline,control)
    return {"status":"PASS_NUMERICAL_REPLAY" if all(r["status"]=="PASS" for r in rows) else "REVIEW_REPLAY",
            "signals_passed":sum(r["status"]=="PASS" for r in rows),"signals_tested":len(rows),
            "criteria":{"time_abs_tol_seconds":replay.TIME_TOL,"value_abs_tol":replay.ABS_TOL,
                        "value_rel_tol":replay.REL_TOL,"discrete_exact":True,"resampling":False},"signals":rows}

def verify_existing_control(run,manifest_sha,baseline):
    require(verify_records(run,manifest_sha)==len(EXPECTED),"Control artifacts not verified.")
    cert=read(run/"closed_loop_status.json");config=read(run/"variant_configuration.json")
    require(cert["status"]=="COMPLETED" and cert["delta_m"]==config["delta_m"]==0 and
            cert["manifest_sha256"]==manifest_sha and cert["source_unchanged"] is True and
            cert["source_sha256_before"]==cert["source_sha256_after"]==gap.TRUSTED and
            cert["process"]["process_exit_code"]==0 and cert["process"]["timed_out"] is False,
            "Unexpected control status.")
    require(cert["variant_sha256_before"]==cert["variant_sha256_after"]==config["variant_sha256"]==
            sha(run/"variant_src"/(gap.VARIANT+".m")) and
            cert["binding_sha256_before"]==cert["binding_sha256_after"]==config["binding_sha256"]==
            sha(run/"binding_src"/(gap.BASE+".m")),"Generated source hash mismatch.")
    check_actual(run,config)
    s=replay.read_signal_set(run/"scenario06")
    receipt=zero_replay(baseline,s)
    require(receipt["status"]=="PASS_NUMERICAL_REPLAY","Control replay did not pass.")
    return s,receipt

def metrics(s):
    m={}
    for name,(unit,series) in s.items():
        times=[t for t,_ in series];values=[v for _,v in series]
        m[name]={"unit":unit,"samples":len(values),"start_s":times[0],"end_s":times[-1],
                 "initial":values[0],"final":values[-1],"min":min(values),"max":max(values),
                 "peak_abs":max(abs(v) for v in values),"sample_rms":math.sqrt(math.fsum(v*v for v in values)/len(values))}
    m["collision"]["nonzero_samples"]=sum(y!=0 for _,y in s["collision"][1])
    m["aeb_status"]["first_nonzero_s"]=next((t for t,y in s["aeb_status"][1] if y!=0),None)
    m["aeb_status"]["transitions"]=[{"t_s":t,"status":y} for i,(t,y) in enumerate(s["aeb_status"][1])
                                   if i==0 or y!=s["aeb_status"][1][i-1][1]]
    return m

def early_headway(control,variant):
    # Exact pairing by timestamps within tolerance, no interpolation. Engineering
    # effect check in unrecorded raw units, not physical bumper-gap measurement.
    cu,c=control["headway"];vu,v=variant["headway"]
    require(cu==vu,"Headway signal unit labels differ.")
    c=[(t,y) for t,y in c if 0<=t<=1+replay.TIME_TOL]
    v=[(t,y) for t,y in v if 0<=t<=1+replay.TIME_TOL]
    require(len(c)==len(v) and len(c)>=10 and all(abs(a[0]-b[0])<=replay.TIME_TOL for a,b in zip(c,v)),
            "Early headway sampling cannot be paired without interpolation.")
    diffs=[b[1]-a[1] for a,b in zip(c,v)]
    med=statistics.median(diffs)
    return {"status":"PASS_EFFECT_CHECK" if 4.5<=med<=5.5 else "REVIEW_EFFECT",
            "window_seconds":[0,1],"paired_samples":len(diffs),"median_raw_delta":med,
            "min_raw_delta":min(diffs),"max_raw_delta":max(diffs),"unit":cu,
            "predeclared_criterion":"median raw delta in [4.5,5.5], at least 10 paired samples; no resampling",
            "scope":"Engineering signal-response check; raw headway units not inferred or validated as bumper gap."}

def pair_comparison(control,variant):
    effect=early_headway(control,variant)
    a,b=metrics(control),metrics(variant)
    # No per-sample alignment for full runs: they can end at different times.
    return {"status":"PASS_EFFECT_CHECK" if effect["status"]=="PASS_EFFECT_CHECK" else "REVIEW_EFFECT",
            "early_headway_effect":effect,"control_delta_m":0,"variant_delta_m":5,
            "control_metrics":a,"variant_metrics":b,
            "scope":"Two closed-loop runs, descriptive sample metrics only; no safety or statistical claim."}

def make_pair_dir(outroot,root):
    outroot=outroot.resolve()
    require(not outroot.is_relative_to(root.resolve()),"Cannot write within official source tree.")
    stamp=dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    pair=outroot/f"paired_s06_{stamp}_{uuid.uuid4().hex[:8]}"
    pair.mkdir(parents=True,exist_ok=False)
    return pair

def export_baseline_receipt(pair,baseline):
    dest=pair/"baseline_v43"
    dest.mkdir()
    for n in ("artifact_manifest.json","run_status.json","simulation_result.json"):
        shutil.copy2(baseline/n,dest/n)
    (dest/"scenario06").mkdir()
    for n in replay.SIGNAL_FILES:shutil.copy2(baseline/"scenario06"/n,dest/"scenario06"/n)
    # The original large MAT and two logs were checked against the prior anchored
    # manifest, but are not duplicated in this archive.
    require(sha(dest/"artifact_manifest.json")==BASELINE_SHA,"Baseline manifest copy mismatch.")
    entries=read(dest/"artifact_manifest.json")["artifacts"]
    for e in entries:
        p=dest/e["path"]
        if p.is_file():require(sha(p)==e["sha256"] and p.stat().st_size==e["bytes"],"Baseline copy mismatch.")

def portable_zip(pair,runs,status):
    gap.write_json(pair/"pair_status.json",status)
    out=pair/"a44_closed_loop_evidence.zip"
    with ZipFile(out,"x",compression=ZIP_DEFLATED) as z:
        for p in sorted(pair.rglob("*")):
            if not p.is_file() or p==out or p.suffix==".mat" or "variant_src" in p.parts:continue
            z.write(p,p.relative_to(pair).as_posix())
        # Resumed control can be in a previous experiment directory.
        for run in runs:
            if run.is_relative_to(pair):continue
            for p in sorted(run.rglob("*")):
                if p.is_file() and p.suffix!=".mat" and "variant_src" not in p.parts:
                    z.write(p,"resumed_control/"+p.relative_to(run).as_posix())
    with ZipFile(out) as z:require(z.testzip() is None,"Portable ZIP corruption.")
    print("Evidence ZIP:",out,flush=True)
    print("Evidence ZIP SHA-256:",sha(out),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--example-root",type=Path,required=True);p.add_argument("--output-root",type=Path,required=True)
    p.add_argument("--baseline",type=Path,required=True);p.add_argument("--matlab",required=True)
    p.add_argument("--timeout",type=int,default=600);p.add_argument("--stage",choices=("control","both","variant"),default="control")
    p.add_argument("--control-run",type=Path);p.add_argument("--control-manifest-sha256")
    args=p.parse_args()
    require(30<=args.timeout<=900,"Timeout must be 30-900 seconds per run.")
    root=args.example_root.resolve(strict=True);exe=gap.matlab_path(args.matlab)
    require(gap.source_hashes(root,"06")==gap.TRUSTED,"Source differs from verified Scenario 06.")
    base,base_result=baseline_checked(args.baseline)
    print("Baseline anchored: 16/16 files verified.",flush=True)
    pair=make_pair_dir(args.output_root,root)
    print("Experiment directory:",pair,flush=True)
    status={"schema":SCHEMA,"status":"RUNNING","baseline_id":BASELINE_ID,"baseline_manifest_sha256":BASELINE_SHA,
            "stage":args.stage,"archive_scope":"Raw MAT and MathWorks-derived factory stay in original local run folders; portable ZIP omits them. No independent MAT decoding."}
    runs=[]
    try:
        export_baseline_receipt(pair,args.baseline.resolve())
        if args.stage=="variant":
            require(args.control_run is not None and args.control_manifest_sha256 is not None,"Variant requires anchored control run.")
            control_run=args.control_run.resolve(strict=True)
            control_series,zero=verify_existing_control(control_run,args.control_manifest_sha256,base)
            runs.append(control_run)
            status["control"]={"run":str(control_run),"manifest_sha256":args.control_manifest_sha256,"status":"COMPLETED"}
        else:
            control_run,control_status=run_one(exe,root,pair,0,args.timeout);runs.append(control_run)
            status["control"]={"run":str(control_run),"manifest_sha256":control_status["manifest_sha256"],"status":control_status["status"]}
            require(control_status["status"]=="COMPLETED","Control simulation did not complete. No variant started.")
            control_series=replay.read_signal_set(control_run/"scenario06")
            zero=zero_replay(base,control_series)
        gap.write_json(pair/"zero_replay.json",zero)
        status["zero_replay_status"]=zero["status"]
        status["zero_replay_passed"]=zero["signals_passed"]
        for row in zero["signals"]:print("Zero replay",row["signal"],row["status"],"max_abs",row["max_abs"],flush=True)
        if zero["status"]!="PASS_NUMERICAL_REPLAY":
            status["status"]="REVIEW_CONTROL_REPLAY"
        elif args.stage=="control":
            status["status"]="CONTROL_PASSED"
        else:
            vrun,vs=run_one(exe,root,pair,5,args.timeout);runs.append(vrun)
            status["variant"]={"run":str(vrun),"manifest_sha256":vs["manifest_sha256"],"status":vs["status"]}
            require(vs["status"]=="COMPLETED","Variant simulation did not complete.")
            variant_series=replay.read_signal_set(vrun/"scenario06")
            comp=pair_comparison(control_series,variant_series)
            gap.write_json(pair/"comparison.json",comp)
            status["effect"]=comp["early_headway_effect"]
            status["status"]="PAIR_COMPLETED" if comp["status"]=="PASS_EFFECT_CHECK" else "REVIEW_EFFECT"
    except KeyboardInterrupt:
        status.update(status="CANCELLED",error="Interrupted; check MATLAB process state.")
    except Exception as exc:
        status.update(status="FAILED",error=f"{type(exc).__name__}: {exc}")
    print(json.dumps(status,indent=2,ensure_ascii=False),flush=True)
    portable_zip(pair,runs,status)
    return 0 if status["status"] in ("CONTROL_PASSED","PAIR_COMPLETED") else 1

if __name__=="__main__":
    try:raise SystemExit(main())
    except (OSError,ValueError,KeyError,TypeError) as exc:
        print(f"Experiment rejected: {type(exc).__name__}: {exc}",file=sys.stderr)
        raise SystemExit(2)
