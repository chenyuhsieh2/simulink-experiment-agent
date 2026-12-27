"""A4.3 deterministic, evidence-gated AEB experiment report engine.
Stdlib only. No MATLAB or LLM execution, no writes to evidence root.
"""
from __future__ import annotations
import csv
import hashlib
import html
import io
import json
import math
import re
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

SCENARIOS = {"06":"scenario_06_AEB_CCRb_6_initialGap_12m",
             "07":"scenario_07_AEB_CCRb_6_initialGap_40m"}
SIGNALS = ("yaw_rate","steering_angle","ego_velocity","ego_acceleration",
           "aeb_status","TTC","headway","collision")
LABELS = {"yaw_rate":"偏航角速度","steering_angle":"轉向角",
          "ego_velocity":"自車速度","ego_acceleration":"自車加速度",
          "aeb_status":"AEB 狀態代碼","TTC":"TTC","headway":"Headway","collision":"碰撞訊號"}
DISCRETE = {"aeb_status","collision"}
ROOTS = ("runner_agent","runner_preflight")
RUN_RE = re.compile(r"batch_s(06|07)_(\d{8}T\d{6}_\d{6}Z)_[0-9a-f]{8}\Z")
HEX = re.compile(r"[0-9a-f]{64}\Z")
TIME_TOL = 1e-9
VALUE_TOL = 1e-8
VERSION = "a4-report-v1"
MAX_TEXT = 16*1024*1024
class EvidenceError(ValueError): pass

def require(ok, message):
    if not ok: raise EvidenceError(message)

def sha_bytes(b): return hashlib.sha256(b).hexdigest()

def sha_file(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
    return h.hexdigest()

def norm_hash(s):
    require(isinstance(s,str) and HEX.fullmatch(s), "Invalid SHA-256")
    return s

def near(a,b,tol=VALUE_TOL):
    return math.isclose(float(a),float(b),rel_tol=tol,abs_tol=tol)

def jread(b):
    def unique(items):
        result={}
        for k,v in items:
            require(k not in result, "Duplicate JSON key")
            result[k]=v
        return result
    def constant(v): raise EvidenceError("Nonfinite JSON constant")
    return json.loads(b.decode("utf-8-sig"), object_pairs_hook=unique, parse_constant=constant)

def csv_rows(b, fields=None):
    r=csv.DictReader(io.StringIO(b.decode("utf-8-sig"),newline=""))
    require(r.fieldnames is not None and len(set(r.fieldnames))==len(r.fieldnames), "Invalid CSV header")
    if fields is not None: require(r.fieldnames==fields, "Unexpected CSV columns")
    rows=list(r)
    require(all(None not in row and all(v is not None for v in row.values()) for row in rows), "Malformed CSV row")
    return rows

def expected_paths(s):
    return {"matlab_stdout.log","matlab_stderr.log","simulation_result.json",f"scenario{s}_raw.mat"} | {
        f"scenario{s}/{n}" for n in [*(sig+".csv" for sig in SIGNALS),"signal_summary.csv",
                                    "aeb_transitions.csv","run_summary.csv","metadata.txt"]}

class DirectorySource:
    def __init__(self,root):
        self.root=Path(root).resolve(strict=True)
        require(self.root.is_dir(),"Missing run directory")
    def path(self,name):
        path=self.root/name
        require(path.resolve(strict=True).is_relative_to(self.root) and path.is_file() and
                not any(x.is_symlink() for x in [path,*path.parents] if x!=self.root and x.is_relative_to(self.root)),
                "Unsafe or missing evidence file: "+name)
        return path
    def read(self,name):
        p=self.path(name)
        require(p.stat().st_size<=MAX_TEXT, "Text artifact too large: "+name)
        return p.read_bytes()
    def checksum(self,name):
        p=self.path(name)
        return p.stat().st_size,sha_file(p)

class PortableSource:
    """Only for a user-supplied portable evidence ZIP, never claims raw MAT verification."""
    def __init__(self,z):
        self.z=z
        ns=z.namelist()
        require(len(ns)==len(set(ns)),"Duplicate ZIP members")
        require(all(not PurePosixPath(n).is_absolute() and ".." not in PurePosixPath(n).parts for n in ns),
                "Unsafe ZIP member")
    def read(self,name):
        item=self.z.getinfo("agent_batch/"+name)
        require(item.file_size<=MAX_TEXT,"ZIP text artifact too large")
        return self.z.read(item)
    def checksum(self,name):
        data=self.read(name)
        return len(data),sha_bytes(data)

def _load(source,run_id,origin,expected_manifest=None,portable=False,archive_hash=None):
    match=RUN_RE.fullmatch(run_id)
    require(match is not None,"Invalid run identifier")
    s=match[1]; prefix=f"scenario{s}/"
    manifest_bytes=source.read("artifact_manifest.json")
    manifest_sha=sha_bytes(manifest_bytes)
    if expected_manifest is not None:
        require(manifest_sha==norm_hash(expected_manifest),"Manifest differs from anchored Agent observation")
    manifest=jread(manifest_bytes)
    entries=manifest["artifacts"]
    require(isinstance(entries,list) and len(entries)==16 and {e["path"] for e in entries}==expected_paths(s),
            "Unexpected manifest artifact set")
    raw=f"scenario{s}_raw.mat"
    verified=0; manifest_by_path={}; verified_text={}
    for e in entries:
        name=e["path"]
        require(type(e["bytes"]) is int and e["bytes"]>=0,"Invalid artifact size")
        norm_hash(e["sha256"]); manifest_by_path[name]=e
        if name==raw: require(e["bytes"]>0,"Empty raw MAT artifact")
        if portable and name==raw: continue
        if name.startswith(prefix) or name=="simulation_result.json":
            payload=source.read(name)
            n,digest=len(payload),sha_bytes(payload)
            verified_text[name]=payload
        else:
            n,digest=source.checksum(name)
        require(n==e["bytes"] and digest==e["sha256"],"Artifact size/hash mismatch: "+name)
        verified+=1
    # Status is not itself in the artifact manifest; validate against result and source fields.
    status=jread(source.read("run_status.json"))
    result=jread(verified_text["simulation_result.json"])
    require(status["schema_version"]==result["schema_version"]=="a4-runner-preflight-v1",
            "Unexpected Runner schema")
    require(status["status"]==result["status"]=="COMPLETED" and status["scenario_id"]==result["scenario_id"]==s and
            status["scenario_function"]==result["scenario_function"]==SCENARIOS[s] and status["artifact_count"]==16,
            "Run status or scenario mismatch")
    before=status["source_sha256_before"]
    require(set(before)=={"model","setup_helper","scenario"} and
            before==status["source_sha256_after"] and status["source_unchanged"] is True,"Source integrity mismatch")
    for digest in before.values():norm_hash(digest)
    process=status["process"]
    require(process["process_exit_code"]==0 and process["timed_out"] is False and
            math.isfinite(process["wall_seconds"]) and process["wall_seconds"]>0,"Invalid process result")
    require(result["matlab_release"]=="2024b" and result["raw_file"]==raw and
            result["analysis_dir"]==f"scenario{s}" and result["stop_event"]=="ModelStop" and
            "AEBTestBench/Metrics Assessment/Stop Simulation" in result["stop_description"] and
            result["csv_verified_count"]==result["signal_count"]==8 and
            status["verification"]["python_csv_structure_count"]==8 and
            status["verification"]["matlab_result"]==result,"MATLAB result mismatch")
    metadata=verified_text[prefix+"metadata.txt"].decode("utf-8-sig")
    require("Scenario: "+SCENARIOS[s] in metadata.splitlines(),"Metadata scenario mismatch")
    summaries=csv_rows(verified_text[prefix+"signal_summary.csv"])
    require(len(summaries)==8 and {r["Signal"] for r in summaries}==set(SIGNALS),"Invalid signal summary")
    data={}
    for row in summaries:
        name=row["Signal"]
        require(row["Scenario"]==s and row["ExportCheck"]=="MATCH" and row["TimeUnit"].lower() in {"s","second","seconds"},
                "Unverified signal: "+name)
        rows=csv_rows(verified_text[prefix+name+".csv"],["Time","RawValue"])
        values=[(float(r["Time"]),float(r["RawValue"])) for r in rows]
        require(0<len(values)<=100000 and len(values)==int(row["Samples"]) and int(row["NonFiniteCount"])==0,
                "Unexpected sample count or nonfinite count: "+name)
        require(all(math.isfinite(t) and math.isfinite(y) and t>=0 for t,y in values) and
                all(a[0]<=b[0] for a,b in zip(values,values[1:])),"Invalid time/value samples: "+name)
        if name=="collision": require(all(y in (0,1) for _,y in values),"Invalid collision state")
        if name=="aeb_status": require(all(y.is_integer() for _,y in values),"Invalid AEB state")
        t,y=zip(*values)
        metrics={"samples":len(y),"start_s":t[0],"end_s":t[-1],"minimum":min(y),"maximum":max(y),
                 "initial":y[0],"final":y[-1],"peak_abs":max(map(abs,y)),
                 "sample_rms":math.sqrt(math.fsum(v*v for v in y)/len(y))}
        for key,col in [("start_s","StartTime"),("end_s","EndTime"),("minimum","MinFinite"),
                        ("maximum","MaxFinite"),("initial","InitialValue"),("final","FinalValue"),
                        ("peak_abs","PeakAbsFinite"),("sample_rms","SampleRMSFinite")]:
            require(near(metrics[key],row[col]),"Recomputed summary mismatch: "+name+" "+col)
        data[name]={"unit":row["Unit"],"metrics":metrics,"points":values,
                    "source_block":row["SourceBlockFirstLevel"]}
    require(data["yaw_rate"]["unit"]=="deg/s" and data["ego_velocity"]["unit"]=="m/s","Unexpected known units")
    transition=[]
    for t,y in data["aeb_status"]["points"]:
        if not transition or y!=transition[-1][1]:transition.append((t,int(y)))
    first=next((t for t,y in transition if y!=0),None)
    recorded_transitions=csv_rows(verified_text[prefix+"aeb_transitions.csv"])
    require(len(recorded_transitions)==len(transition) and all(r["Scenario"]==s and
            abs(float(r["TimeSeconds"])-t)<=TIME_TOL and float(r["AEBStatus"])==y
             for r,(t,y) in zip(recorded_transitions,transition)),"AEB transition mismatch")
    collision=data["collision"]["points"]
    count=sum(y!=0 for _,y in collision)
    last=max(v["metrics"]["end_s"] for v in data.values())
    final=data["ego_velocity"]["metrics"]["final"]
    require(near(result["final_velocity_raw"],final) and abs(float(result["last_logged_sample_seconds"])-last)<=TIME_TOL
            and result["collision_nonzero_samples"]==count and result["collision_total_samples"]==len(collision)
            and ((first is None and result["first_nonzero_aeb_status_seconds"] is None) or
                 (first is not None and result["first_nonzero_aeb_status_seconds"] is not None and
                  abs(float(result["first_nonzero_aeb_status_seconds"])-first)<=TIME_TOL)),
            "Result/CSV numerical mismatch")
    run_rows=csv_rows(verified_text[prefix+"run_summary.csv"])
    require(len(run_rows)==1,"Expected one run summary")
    rr=run_rows[0]
    require(rr["Scenario"]==s and rr["ScenarioFunction"]==SCENARIOS[s] and rr["StopEvent"]=="ModelStop" and
            rr["StopDescription"]==result["stop_description"] and int(rr["CollisionNonzeroSamples"])==count and
            int(rr["CollisionTotalSamples"])==len(collision) and int(rr["WarningCount"])==result["warning_count"],
            "Run summary/provenance mismatch")
    for key,value in [("WallClockSec",result["wall_clock_seconds"]),("LastLoggedSampleSec",last),
                      ("MinFiniteTTCRaw",data["TTC"]["metrics"]["minimum"]),
                      ("MinFiniteHeadwayRaw",data["headway"]["metrics"]["minimum"]),
                      ("MinFiniteAccelerationRaw",data["ego_acceleration"]["metrics"]["minimum"]),
                      ("InitialVelocityRaw",data["ego_velocity"]["metrics"]["initial"]),("FinalVelocityRaw",final)]:
        require(near(rr[key],value),"Run summary metric mismatch: "+key)
    # No independent MAT decoding performed; verification is of exported CSV and artifact hashes.
    require(math.isfinite(result["wall_clock_seconds"]) and result["wall_clock_seconds"]>0 and
            type(result["warning_count"]) is int and result["warning_count"]>=0,"Invalid result timing")
    timing={key:float(rr[key]) for key in ("InitializationSec","ExecutionSec","TerminationSec","SimulinkTotalSec")}
    require(all(math.isfinite(v) and v>=0 for v in timing.values()),"Invalid timing")
    return {"scenario_id":s,"scenario_function":SCENARIOS[s],"run_id":run_id,"origin":origin,
            "manifest_sha256":manifest_sha,"manifest_anchored":expected_manifest is not None,
            "source_sha256":before,"sha_verified_files":verified,"manifest_files":16,
            "raw_mat_verified_here":not portable,"portable_archive_sha256":archive_hash,
            "matlab_release":result["matlab_release"],"stop_event":result["stop_event"],
            "stop_description":result["stop_description"],"warning_count":result["warning_count"],
            "sim_wall_seconds":result["wall_clock_seconds"],"process_wall_seconds":process["wall_seconds"],
            "timing":timing,"last_logged_seconds":last,"first_nonzero_aeb_s":first,
            "collision_nonzero_samples":count,"collision_total_samples":len(collision),
            "transitions":transition,"signals":data}

def load_run(path,expected_manifest=None,origin=None):
    p=Path(path)
    require(not p.is_symlink(),"Symlink run directory rejected")
    return _load(DirectorySource(p),p.name,origin or p.parent.name,expected_manifest)

def load_portable(path,expected_archive,expected_manifest,run_id):
    p=Path(path)
    digest=sha_file(p)
    require(digest==norm_hash(expected_archive),"Portable archive SHA mismatch")
    with zipfile.ZipFile(p) as z:
        return _load(PortableSource(z),run_id,"portable evidence ZIP",expected_manifest,True,digest)

def find_latest(root,s):
    require(s in SCENARIOS,"Unsupported scenario")
    root=Path(root).resolve(strict=True)
    candidates=[]
    for sub in ROOTS:
        d=root/sub
        if not d.exists():continue
        require(d.is_dir() and not d.is_symlink() and d.resolve().parent==root,"Unsafe evidence root")
        for p in d.iterdir():
            m=RUN_RE.fullmatch(p.name)
            if m and m[1]==s and p.is_dir() and not p.is_symlink():
                candidates.append((m[2],p))
    # Lexicographic UTC timestamp. Non-completed runs are excluded, not silently treated as success.
    for _,p in sorted(candidates,key=lambda x:(x[0],x[1].name,x[1].parent.name),reverse=True):
        status=jread(DirectorySource(p).read("run_status.json"))
        if status.get("status")=="COMPLETED":
            return load_run(p)
    raise EvidenceError("No completed verified run for Scenario "+s)

def exact_agent_run(root,run_id,expected_manifest):
    require(RUN_RE.fullmatch(run_id) is not None,"Invalid Runner run ID")
    root=Path(root).resolve(strict=True)
    d=root/"runner_agent"
    require(d.is_dir() and not d.is_symlink() and d.resolve().parent==root,"Unsafe Agent evidence root")
    return load_run(d/run_id,expected_manifest,"runner_agent")

def compare_guard(runs):
    require(len(runs) in (1,2),"Expected one or two runs")
    if len(runs)==2:
        require({r["scenario_id"] for r in runs}=={"06","07"},"Comparison requires 06 and 07")
        for key in ("model","setup_helper"):
            require(runs[0]["source_sha256"][key]==runs[1]["source_sha256"][key],
                    "Model or setup helper differs; comparison refused: "+key)
        for n in SIGNALS:
            require(runs[0]["signals"][n]["unit"]==runs[1]["signals"][n]["unit"],
                    "Cannot overlay mismatched recorded units: "+n)

def fmt(v):
    if v is None:return "無"
    return f"{v:.6g}" if isinstance(v,(float,int)) else str(v)

def esc(v):return html.escape(str(v),quote=True)

def plot(runs,n):
    W,H=640,240; left,right,top,bottom=88,18,22,50
    x0,x1=left,W-right; y0,y1=top,H-bottom
    allpts=[p for r in runs for p in r["signals"][n]["points"]]
    lo,hi=min(y for _,y in allpts),max(y for _,y in allpts)
    xmax=max(t for t,_ in allpts)
    if xmax<=0:xmax=1
    if lo==hi: pad=max(abs(lo)*.05,1.0);lo-=pad;hi+=pad
    else:pad=(hi-lo)*.075;lo-=pad;hi+=pad
    X=lambda t:x0+(x1-x0)*t/xmax
    Y=lambda y:y1-(y1-y0)*(y-lo)/(hi-lo)
    parts=[f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{esc(n)} time series" xmlns="http://www.w3.org/2000/svg">',
           '<rect width="640" height="240" fill="white"/>']
    for i in range(5):
        x=x0+(x1-x0)*i/4;y=y1-(y1-y0)*i/4
        parts += [f'<path d="M{x:.2f} {y0}V{y1} M{x0} {y:.2f}H{x1}" stroke="#e1e7ef" fill="none"/>',
                  f'<text x="{x:.2f}" y="{y1+20}" text-anchor="middle">{fmt(xmax*i/4)}</text>',
                  f'<text x="{x0-8}" y="{y+4:.2f}" text-anchor="end">{fmt(lo+(hi-lo)*i/4)}</text>']
    parts.append(f'<path d="M{x0} {y0}V{y1}H{x1}" stroke="#718198" fill="none"/>')
    for idx,r in enumerate(runs):
        pts=r["signals"][n]["points"]
        # Continuous traces connect sampled values visually only. State codes use steps.
        first=pts[0]; d=f"M{X(first[0]):.3f} {Y(first[1]):.3f}"
        for t,y in pts[1:]:
            d+=f"H{X(t):.3f}V{Y(y):.3f}" if n in DISCRETE else f"L{X(t):.3f} {Y(y):.3f}"
        color=("#1763a6","#b45f22")[idx]
        dash=' stroke-dasharray="7 4"' if idx else ""
        parts.append(f'<path d="{d}" stroke="{color}" stroke-width="2" fill="none"{dash}/>')
    parts.append(f'<text x="{(x0+x1)/2:.2f}" y="{H-7}" text-anchor="middle">模擬時間 (s)</text></svg>')
    return "".join(parts)

def html_report(runs,generated):
    title="AEB 實驗比較報告" if len(runs)==2 else "AEB 實驗結果報告"
    heads="".join(f'<th>Scenario {r["scenario_id"]}</th>' for r in runs)
    def row(label,fn):
        return f'<tr><th>{esc(label)}</th>'+''.join(f'<td>{esc(fmt(fn(r)))}</td>' for r in runs)+'</tr>'
    info="".join(row(k,f) for k,f in [
        ("最後記錄時間 (s)",lambda r:r["last_logged_seconds"]),
        ("sim() wall-clock (s)",lambda r:r["sim_wall_seconds"]),
        ("Runner process wall-clock (s)",lambda r:r["process_wall_seconds"]),
        ("初始化 (s)",lambda r:r["timing"]["InitializationSec"]),
        ("模型執行 (s)",lambda r:r["timing"]["ExecutionSec"]),
        ("起始車速 (m/s)",lambda r:r["signals"]["ego_velocity"]["metrics"]["initial"]),
        ("最後車速 (m/s)",lambda r:r["signals"]["ego_velocity"]["metrics"]["final"]),
        ("最小加速度 (原始值)",lambda r:r["signals"]["ego_acceleration"]["metrics"]["minimum"]),
        ("最小 TTC (原始值)",lambda r:r["signals"]["TTC"]["metrics"]["minimum"]),
        ("最小 Headway (原始值)",lambda r:r["signals"]["headway"]["metrics"]["minimum"]),
        ("首次非零 AEB 狀態 (s)",lambda r:r["first_nonzero_aeb_s"]),
        ("碰撞非零 / 總樣本",lambda r:f'{r["collision_nonzero_samples"]} / {r["collision_total_samples"]}'),
        ("模擬警告數",lambda r:r["warning_count"]),
        ("停止事件",lambda r:r["stop_event"]),
        ("證據 SHA 檔案驗證",lambda r:f'{r["sha_verified_files"]} / 16')])
    plots=""
    for n in SIGNALS:
        unit=runs[0]["signals"][n]["unit"]
        label=unit if unit!="unrecorded" else "原始值（單位未記錄）"
        stats="".join(f'<tr><td>{r["scenario_id"]}</td><td>{r["signals"][n]["metrics"]["samples"]}</td>'+
            "".join(f'<td>{esc(fmt(r["signals"][n]["metrics"][k]))}</td>' for k in ("minimum","maximum","peak_abs","sample_rms"))+"</tr>" for r in runs)
        plots+=f'<article class="plot"><h3>{esc(LABELS[n])} <span>{esc(n)} · {esc(label)}</span></h3>{plot(runs,n)}<table class="small"><thead><tr><th>情境</th><th>樣本</th><th>最小</th><th>最大</th><th>峰值絕對值</th><th>樣本 RMS</th></tr></thead><tbody>{stats}</tbody></table></article>'
    details=""
    for r in runs:
        h=r["source_sha256"]
        trs="".join(f"<tr><td>{fmt(t)}</td><td>{state}</td></tr>" for t,state in r["transitions"])
        anchor="與呼叫端/提供時的 SHA 錨定值比對" if r["manifest_anchored"] else "本機 manifest 自一致檢查（無額外獨立 SHA 錨）"
        raw="已於本次讀取原始 MAT 並核對雜湊" if r["raw_mat_verified_here"] else "便攜 ZIP 未含 MAT；此處未驗證 MAT"
        details+=f'<article class="provenance"><h3>Scenario {r["scenario_id"]}</h3><p class="mono">{esc(r["scenario_function"])}</p><dl><dt>Run ID</dt><dd class="mono">{esc(r["run_id"])}</dd><dt>來源</dt><dd>{esc(r["origin"])}</dd><dt>MATLAB</dt><dd>{esc(r["matlab_release"])}</dd><dt>Manifest SHA-256</dt><dd class="mono">{r["manifest_sha256"]}</dd><dt>驗證範圍</dt><dd>{anchor}；{raw}</dd><dt>Model SHA-256</dt><dd class="mono">{h["model"]}</dd><dt>Helper SHA-256</dt><dd class="mono">{h["setup_helper"]}</dd><dt>Scenario SHA-256</dt><dd class="mono">{h["scenario"]}</dd><dt>停止原因</dt><dd>{esc(r["stop_description"])}</dd></dl><h4>AEB 狀態轉換</h4><table><thead><tr><th>時間 (s)</th><th>原始狀態代碼</th></tr></thead><tbody>{trs}</tbody></table></article>'
    comparison=("兩次模擬的模型與 setup helper SHA-256 相同。Scenario 06（名義初距 12 m）與 07（名義初距 40 m）是不同官方情境：初始位置、前車減速起點與情境時限亦不同，不能把差異單獨歸因於初距。兩條曲線保留各自記錄時間與樣本，不做重新取樣或外插。" if len(runs)==2 else
                "本報告僅分析指定的已完成單次模擬，不代表其他情境或重複實驗。")
    legend="".join(f'<span><i class="line l{i}"></i>Scenario {r["scenario_id"]}</span>' for i,r in enumerate(runs))
    return f"""<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<style>
:root{{--ink:#172b42;--muted:#52657a;--line:#d7e2ee;--blue:#1763a6}}*{{box-sizing:border-box}}body{{margin:0;background:#eef3f8;color:var(--ink);font-family:system-ui,"Microsoft JhengHei","Noto Sans TC",sans-serif;line-height:1.55}}main{{max-width:1180px;margin:0 auto;padding:32px}}header{{padding:32px;background:#153554;color:white;border-radius:14px}}header p{{margin:8px 0 0;color:#d9e8f4}}h1{{font-size:32px;line-height:1.2;margin:0}}h2{{font-size:22px;margin:32px 0 12px}}h3{{font-size:17px;margin:0 0 10px}}h3 span{{font-size:12px;color:var(--muted);font-weight:400;display:block}}section{{margin:22px 0}}.panel,.plot,.provenance{{background:white;border:1px solid var(--line);border-radius:10px;padding:20px}}.grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}}.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin:14px 0}}.metric{{background:white;border:1px solid var(--line);border-radius:10px;padding:17px}}.metric strong{{display:block;font-size:26px;color:#1763a6}}.metric span{{font-size:13px;color:var(--muted)}}table{{border-collapse:collapse;width:100%;font-size:14px}}th,td{{border-bottom:1px solid var(--line);padding:10px 9px;text-align:left;vertical-align:top}}thead th{{background:#edf4fa}}tbody th{{font-weight:500}}.small{{font-size:11px}}.small th,.small td{{padding:6px 4px}}svg{{display:block;width:100%;height:auto;font:12px system-ui,sans-serif;fill:#52657a}}.legend{{display:flex;gap:20px;align-items:center;flex-wrap:wrap;color:#334d66}}.line{{display:inline-block;width:25px;border-top:3px solid #1763a6;vertical-align:middle;margin-right:7px}}.l1{{border-top:3px dashed #b45f22}}.mono{{font-family:ui-monospace,Consolas,monospace;font-size:12px;overflow-wrap:anywhere}}dl{{display:grid;grid-template-columns:125px 1fr;gap:7px 10px;font-size:13px}}dt{{font-weight:600}}dd{{margin:0;overflow-wrap:anywhere}}.note{{border-left:4px solid #b45f22;background:#fff8ee;padding:13px 16px;margin:14px 0;font-size:14px}}footer{{font-size:12px;color:var(--muted);margin-top:30px}}@media(max-width:800px){{main{{padding:14px}}.grid{{grid-template-columns:1fr}}header{{padding:21px}}h1{{font-size:26px}}}}@media print{{body{{background:white}}main{{max-width:none;padding:0}}header{{background:white;color:#172b42;border-bottom:2px solid #153554;border-radius:0;padding:14px 0}}header p{{color:#52657a}}.grid{{grid-template-columns:1fr 1fr}}.panel,.plot,.provenance,.metric{{break-inside:avoid;border-radius:0}}h2{{break-after:avoid}}.provenance{{grid-column:1/-1}}.small{{font-size:9px}}@page{{size:A4;margin:12mm}}}}
</style></head><body><main><header><h1>{title}</h1><p>Simulink AEBTestBench · MATLAB R2024b · 機器產生的證據分析</p><p>{esc(generated)} UTC</p></header>
<section><div class="cards">{''.join(f'<div class="metric"><span>Scenario {r["scenario_id"]} · 最終車速</span><strong>{fmt(r["signals"]["ego_velocity"]["metrics"]["final"])} m/s</strong><span>碰撞非零樣本 {r["collision_nonzero_samples"]}/{r["collision_total_samples"]}</span></div>' for r in runs)}<div class="metric"><span>CSV 訊號檢查</span><strong>{8*len(runs)}/{8*len(runs)}</strong><span>已在本次重新計算與核對</span></div></div></section>
<h2>實驗摘要與量測</h2><section class="panel"><table><thead><tr><th>指標</th>{heads}</tr></thead><tbody>{info}</tbody></table><p class="note">{comparison} 碰撞非零樣本為零只描述記錄訊號，不保證車輛安全；末速非零也不等於完全停止。初始化時間與執行時間受系統負載等影響，不是效能排名。</p></section>
<h2>八項訊號時間序列</h2><p class="legend">{legend}</p><p>每張圖使用原記錄值。連線僅為視覺表示，狀態訊號使用階梯圖；RMS 是離散樣本 RMS，非時間加權。未知單位不做換算。</p><section class="grid">{plots}</section>
<h2>證據、來源與限制</h2><section class="grid">{details}</section><p class="note">本報告以已完成且驗證過的 CSV 重新計算，沒有獨立解碼 MAT；manifest 檔案雜湊驗證不是簽章或實驗真實性的獨立證明。AEB 狀態碼未自行賦予物理定義。未使用 LLM 生成測量數字。</p>
<footer>版本 {VERSION} · <a href="https://www.mathworks.com/help/releases/R2024b/driving/ug/autonomous-emergency-braking-with-sensor-fusion.html">MathWorks R2024b 官方 AEB 範例</a> · 可使用瀏覽器列印為 PDF。此為實驗結果報告，不是作業第四次正式技術文件。</footer></main></body></html>"""

def write_report(runs,output_root):
    compare_guard(runs)
    output=Path(output_root)
    output.mkdir(parents=True,exist_ok=True)
    generated=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    tag="_".join(r["scenario_id"] for r in runs)
    name="report_s"+tag+"_"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")+"_"+uuid.uuid4().hex[:8]
    dest=output/name
    dest.mkdir(exist_ok=False)
    # Only numeric summaries, no original absolute paths or authentication secrets.
    summaries=[]
    for r in runs:
        v={k:x for k,x in r.items() if k!="signals"}
        v["signals"]={n:{k:x for k,x in s.items() if k!="points"} for n,s in r["signals"].items()}
        summaries.append(v)
    summary={"schema":VERSION,"status":"COMPLETED","generated_utc":generated,
             "runs":summaries,"comparison_is_causal":False,"independent_mat_decoding":False,
             "scope":"Recomputed CSV metrics; no interpolation, no vehicle safety or causal claim."}
    (dest/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    with (dest/"metrics.csv").open("w",newline="",encoding="utf-8-sig") as f:
        w=csv.writer(f)
        keys=["samples","start_s","end_s","minimum","maximum","initial","final","peak_abs","sample_rms"]
        w.writerow(["scenario","run_id","signal","unit",*keys])
        for r in runs:
            for n in SIGNALS:
                v=r["signals"][n];w.writerow([r["scenario_id"],r["run_id"],n,v["unit"],*[v["metrics"][k] for k in keys]])
    (dest/"report.html").write_text(html_report(runs,generated),encoding="utf-8")
    files=[{"path":n,"bytes":(dest/n).stat().st_size,"sha256":sha_file(dest/n)}
           for n in ("summary.json","metrics.csv","report.html")]
    (dest/"report_manifest.json").write_text(json.dumps({"schema":VERSION,"artifacts":files},indent=2)+"\n",encoding="utf-8")
    return dest,summary
