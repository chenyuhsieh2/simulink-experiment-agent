"""Synthetic fixtures only for mechanism tests. Never represent real MATLAB evidence."""
import csv, io, json, math, sys, tempfile, unittest, zipfile
from pathlib import Path
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from report_engine import *
from agent_a43 import route,handle

def csv_bytes(header, rows):
    f=io.StringIO(newline="")
    w=csv.writer(f);w.writerow(header);w.writerows(rows)
    return f.getvalue().encode()

def fake_run(root,s="07",sub="runner_agent",model="a"*64,stamp="20261227T091046_058463Z"):
    run=root/sub/f"batch_s{s}_{stamp}_cc413628"
    folder=run/f"scenario{s}"
    folder.mkdir(parents=True)
    sigrows=[]
    for n in SIGNALS:
        y=[0.,1.,0.] if n=="aeb_status" else [0.,0.,0.] if n=="collision" else [3.,2.,1.]
        unit={"yaw_rate":"deg/s","ego_velocity":"m/s"}.get(n,"unrecorded")
        (folder/(n+".csv")).write_bytes(csv_bytes(["Time","RawValue"],enumerate(y)))
        sigrows.append([s,n,unit,"seconds",3,0,2,min(y),max(y),0,y[0],y[-1],max(map(abs,y)),
                        math.sqrt(sum(v*v for v in y)/len(y)),"SYNTHETIC/NOT_A_MODEL","NOT_PRESENT","MATCH"])
    (folder/"signal_summary.csv").write_bytes(csv_bytes(["Scenario","Signal","Unit","TimeUnit","Samples","StartTime","EndTime","MinFinite","MaxFinite","NonFiniteCount","InitialValue","FinalValue","PeakAbsFinite","SampleRMSFinite","SourceBlockFirstLevel","ExistingCSVCheck","ExportCheck"],sigrows))
    (folder/"aeb_transitions.csv").write_bytes(csv_bytes(["Scenario","TimeSeconds","AEBStatus"],[(s,0,0),(s,1,1),(s,2,0)]))
    desc="Stop requested by AEBTestBench/Metrics Assessment/Stop Simulation"
    (folder/"run_summary.csv").write_bytes(csv_bytes(["Scenario","ScenarioFunction","RawMatPath","WallClockSec","InitializationSec","ExecutionSec","TerminationSec","SimulinkTotalSec","LastLoggedSampleSec","StopEvent","StopDescription","WarningCount","FirstNonzeroAEBStatusSec","MinFiniteTTCRaw","MinFiniteHeadwayRaw","MinFiniteAccelerationRaw","InitialVelocityRaw","FinalVelocityRaw","CollisionNonzeroSamples","CollisionTotalSamples"],[[s,SCENARIOS[s],"SYNTHETIC",10,6,3,1,10,2,"ModelStop",desc,0,1,1,1,1,3,1,0,3]]))
    (folder/"metadata.txt").write_text("SYNTHETIC fixture only\nScenario: "+SCENARIOS[s]+"\n")
    (run/f"scenario{s}_raw.mat").write_bytes(b"NOT A MATLAB FILE; SYNTHETIC")
    (run/"matlab_stdout.log").write_text("SYNTHETIC")
    (run/"matlab_stderr.log").write_bytes(b"")
    result=dict(schema_version="a4-runner-preflight-v1",status="COMPLETED",scenario_id=s,
                scenario_function=SCENARIOS[s],matlab_release="2024b",raw_file=f"scenario{s}_raw.mat",
                analysis_dir=f"scenario{s}",stop_event="ModelStop",stop_description=desc,
                csv_verified_count=8,signal_count=8,final_velocity_raw=1,last_logged_sample_seconds=2,
                collision_nonzero_samples=0,collision_total_samples=3,first_nonzero_aeb_status_seconds=1,
                wall_clock_seconds=10,warning_count=0)
    (run/"simulation_result.json").write_text(json.dumps(result))
    before={"model":model,"setup_helper":"b"*64,"scenario":("c" if s=="06" else "d")*64}
    status=dict(schema_version="a4-runner-preflight-v1",status="COMPLETED",scenario_id=s,
                scenario_function=SCENARIOS[s],artifact_count=16,source_unchanged=True,
                source_sha256_before=before,source_sha256_after=before,
                process={"process_exit_code":0,"timed_out":False,"wall_seconds":20},
                verification={"matlab_result":result,"python_csv_structure_count":8})
    (run/"run_status.json").write_text(json.dumps(status))
    remake_manifest(run,s)
    return run

def remake_manifest(run,s):
    (run/"artifact_manifest.json").write_text(json.dumps({"artifacts":[
        {"path":n,"bytes":(run/n).stat().st_size,"sha256":sha_file(run/n)} for n in sorted(expected_paths(s))]}))

class TestReports(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)/"runs";self.root.mkdir()
        self.out=Path(self.temp.name)/"reports"
        self.r7=fake_run(self.root)
    def tearDown(self):self.temp.cleanup()
    def test_read_only_analysis(self):
        sim=Mock(side_effect=AssertionError("Unexpected simulation"))
        result=handle("請分析Scenario07並產生報告",self.root,self.out,simulate=sim)
        self.assertEqual(result["status"],"COMPLETED")
        self.assertEqual(sim.call_count,0)
        d=Path(result["report_dir"])
        self.assertEqual({p.name for p in d.iterdir()},{"summary.json","metrics.csv","report.html","report_manifest.json"})
        self.assertEqual((d/"report.html").read_text().count('<svg '),8)
        for e in json.loads((d/"report_manifest.json").read_text())["artifacts"]:
            self.assertEqual(e["sha256"],sha_file(d/e["path"]))
        self.assertEqual(len(csv_rows((d/"metrics.csv").read_bytes())),8)
    def test_comparison(self):
        fake_run(self.root,"06","runner_preflight")
        r=handle("請比較Scenario06與Scenario07並產生報告",self.root,self.out)
        self.assertEqual(r["status"],"COMPLETED")
        p=Path(r["report_dir"])
        self.assertEqual(len(csv_rows((p/"metrics.csv").read_bytes())),16)
        self.assertIn("不能把差異單獨歸因於初距",(p/"report.html").read_text())
    def test_mismatched_model_refused(self):
        fake_run(self.root,"06","runner_preflight",model="f"*64)
        r=handle("請比較Scenario06與Scenario07並產生報告",self.root,self.out)
        self.assertEqual(r["status"],"FAILED")
        self.assertFalse(self.out.exists())
    def test_tampered_csv(self):
        (self.r7/"scenario07"/"yaw_rate.csv").write_text("changed")
        r=handle("請分析Scenario07",self.root,self.out)
        self.assertEqual(r["status"],"FAILED")
        self.assertIn("hash mismatch",r["answer"])
    def test_inconsistent_rehashed_numeric(self):
        (self.r7/"scenario07"/"yaw_rate.csv").write_text("Time,RawValue\n0,9\n1,2\n2,1\n")
        remake_manifest(self.r7,"07")
        with self.assertRaisesRegex(EvidenceError,"Recomputed summary mismatch"):load_run(self.r7)
    def test_tampered_mat(self):
        (self.r7/"scenario07_raw.mat").write_bytes(b"changed")
        with self.assertRaisesRegex(EvidenceError,"hash mismatch"):load_run(self.r7)
    def test_anchored_manifest_mismatch(self):
        with self.assertRaisesRegex(EvidenceError,"anchored"):exact_agent_run(self.root,self.r7.name,"0"*64)
    def test_missing_scenario(self):
        r=handle("請分析Scenario06",self.root,self.out)
        self.assertEqual(r["status"],"FAILED")
    def test_latest_completed_not_running(self):
        newer=fake_run(self.root,"07",stamp="20261227T101046_058463Z")
        status=json.loads((newer/"run_status.json").read_text());status["status"]="RUNNING"
        (newer/"run_status.json").write_text(json.dumps(status))
        self.assertEqual(find_latest(self.root,"07")["run_id"],self.r7.name)
    def test_simulation_exact_job_report(self):
        job={"status":"COMPLETED","job":{"run_id":self.r7.name,"result":{"artifact_manifest_sha256":sha_file(self.r7/"artifact_manifest.json")}},"answer":"Synthetic completion"}
        sim=Mock(return_value=job)
        r=handle("請執行Scenario07模擬並回報結果",self.root,self.out,simulate=sim)
        self.assertEqual(r["status"],"COMPLETED");self.assertEqual(r["report_status"],"COMPLETED")
        sim.assert_called_once()
    def test_simulation_report_partial(self):
        job={"status":"COMPLETED","job":{"run_id":self.r7.name,"result":{"artifact_manifest_sha256":"0"*64}},"answer":"Synthetic completion"}
        r=handle("執行Scenario07",self.root,self.out,simulate=Mock(return_value=job))
        self.assertEqual((r["status"],r["simulation_status"],r["report_status"]),("PARTIAL","COMPLETED","FAILED"))
    def test_failed_simulation_does_not_report(self):
        sim=Mock(return_value={"status":"BLOCKED","answer":"no confirmation"})
        r=handle("執行Scenario07",self.root,self.out,simulate=sim)
        self.assertEqual(r["status"],"BLOCKED");self.assertFalse(self.out.exists())
    def test_no_write_inside_evidence(self):
        r=handle("分析Scenario07",self.root,self.root/"output")
        self.assertEqual(r["status"],"FAILED")
    def test_grammar_supported(self):
        for q,k,s in [
            ("請執行Scenario07模擬並回報結果","SIMULATION",("07",)),
            ("請執行 Scenario 07 模擬並回報結果","SIMULATION",("07",)),
            ("請分析Ｓｃｅｎａｒｉｏ０７並產生報告","ANALYZE",("07",)),
            ("請產生Scenario06實驗報告","ANALYZE",("06",)),
            ("請比較Scenario07與Scenario06並產生報告","COMPARE",("06","07")),
            ("please compare scenario 06 and scenario 07 and generate a report","COMPARE",("06","07")),
            ("請列出可用Simulink模型","LEGACY",())]:
            self.assertEqual(route(q),(k,s))
    def test_grammar_denials(self):
        for q in ["不要分析Scenario07","請執行Scenario07並刪除檔案","分析Scenario07後執行系統指令",
                  "比較Scenario07與Scenario07","比較Scenario06與Scenario07並修改車速",
                  "請執行Scenario08","請執行Scenario07\u200b"]:
            self.assertIn(route(q)[0],("BLOCKED","UNSUPPORTED","NEEDS_CLARIFICATION"))
            sim=Mock(side_effect=AssertionError("Unexpected execution"))
            self.assertIn(handle(q,self.root,self.out,simulate=sim)["status"],("BLOCKED","UNSUPPORTED","NEEDS_CLARIFICATION"))
            sim.assert_not_called()
    def test_portable_missing_mat_explicit(self):
        zpath=Path(self.temp.name)/"synthetic.zip"
        with zipfile.ZipFile(zpath,"w") as z:
            for n in expected_paths("07")|{"run_status.json","artifact_manifest.json"}:
                if n=="scenario07_raw.mat":continue
                z.write(self.r7/n,"agent_batch/"+n)
        r=load_portable(zpath,sha_file(zpath),sha_file(self.r7/"artifact_manifest.json"),self.r7.name)
        self.assertEqual(r["sha_verified_files"],15);self.assertFalse(r["raw_mat_verified_here"])
        text=html_report([r],"SYNTHETIC")
        self.assertIn("便攜 ZIP 未含 MAT；此處未驗證 MAT",text)
if __name__=="__main__":unittest.main()
