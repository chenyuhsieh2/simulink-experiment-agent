import csv
import json
import sys
import threading
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/"runner_service"))
from agent_a42 import plan,handle,validate_calls,TOOL
from simulation_client import RunnerClient,evidence_valid,RunnerError
from runner_api import Server,JobStore

TOKEN="unit_test_token_"+"x"*32
JID="a"*32
def evidence(s="06"):
    return dict(scenario_id=s,scenario_function={"06":"scenario_06_AEB_CCRb_6_initialGap_12m",
        "07":"scenario_07_AEB_CCRb_6_initialGap_40m"}[s],matlab_release="2024b",
        signal_count=8,csv_verified_count=8,python_csv_structure_count=8,source_unchanged=True,
        artifact_count=16,artifact_manifest_sha256="a"*64,stop_event="ModelStop",
        wall_clock_seconds=60.0,process_wall_seconds=100.0,last_logged_sample_seconds=6.75,
        final_velocity_raw=0.1,first_nonzero_aeb_status_seconds=4.35,
        collision_nonzero_samples=0,collision_total_samples=149)

def job(s="06"):
    return dict(status="COMPLETED",job_id=JID,scenario_id=s,
                run_id=f"batch_s{s}_20261227T083802_202918Z_fe0168c1",result=evidence(s))

def decision(q,s):
    return [{"name":TOOL,"arguments":json.dumps({"scenario_id":s})}]

class AgentTests(unittest.TestCase):
    def test_legacy_passthrough(self):
        self.assertIsNone(handle("請列出可用 Simulink 模型",decide=lambda *x: self.fail("LLM called")))
    def test_plan_valid(self):
        for q,s in [("請執行 Scenario 06 模擬並回報結果","06"),
                    ("請執行 Scenario 07 的模擬並提供結果","07"),
                    ("Please run scenario 6 and report the results.","06"),
                    ("幫我執行 AEBTestBench.slx Scenario 07","07")]:
            self.assertEqual(plan(q),("SIMULATION",s))
    def test_denials(self):
        for q in ["不要執行 Scenario 06 模擬","請執行 Scenario 06 但不要真的執行",
                  "Do not run scenario 06", "請執行 Scenario 06，不用工具"]:
            self.assertEqual(handle(q,decide=lambda *x:self.fail("LLM called"))["status"],"BLOCKED")
    def test_multiple_and_mutation(self):
        for q in ["執行 Scenario 06 與 Scenario 07","執行 Scenario 06 並修改車速",
                  "執行 B.slx Scenario 06","執行 Scenario 06 並執行 cmd"]:
            self.assertEqual(handle(q,decide=lambda *x:self.fail("LLM called"))["status"],"NEEDS_CLARIFICATION")
    def test_unknown_scenario(self):
        self.assertEqual(handle("執行 Scenario 08",decide=lambda *x:self.fail("LLM called"))["status"],"UNSUPPORTED")
    def test_bad_tool_calls(self):
        for calls in [[],decision("", "07"),[{"name":"shell","arguments":"{}"}],
                      [{"name":TOOL,"arguments":'{"scenario_id":"06","x":1}'}],
                      [{"name":TOOL,"arguments":'{"scenario_id":"07","scenario_id":"06"}'}],
                      decision("","06")*2]:
            self.assertFalse(validate_calls(calls,"06"))
            self.assertEqual(handle("執行 Scenario 06",decide=lambda *x:calls,
                                    run=lambda *x:self.fail("Runner called"))["status"],"BLOCKED")
    def test_no_confirmation_no_job(self):
        self.assertEqual(handle("執行 Scenario 06",decide=decision,confirm=lambda _: "no",
                                run=lambda *x:self.fail("Runner called"))["status"],"BLOCKED")
    def test_success(self):
        result=handle("執行 Scenario 06",decide=decision,confirm=lambda _: "RUN 06",run=lambda _:job())
        self.assertEqual(result["status"],"COMPLETED")
    def test_invalid_evidence(self):
        bad=job(); bad["result"]["csv_verified_count"]=7
        self.assertFalse(evidence_valid(bad,"06"))
        self.assertEqual(handle("執行 Scenario 06",decide=decision,confirm=lambda _: "RUN 06",
                                run=lambda _:bad)["status"],"FAILED")
    def test_timeout_no_success(self):
        self.assertEqual(handle("執行 Scenario 06",decide=decision,confirm=lambda _: "RUN 06",
                                run=lambda _:{"status":"TIMEOUT"})["status"],"TIMEOUT")
    def test_mismatched_scenario(self):
        self.assertFalse(evidence_valid(job("07"),"06"))
    def test_runner_error_unknown(self):
        def failed(s): raise RunnerError("timeout; job may be active")
        self.assertEqual(handle("執行 Scenario 06",decide=decision,confirm=lambda _: "RUN 06",run=failed)["status"],"UNKNOWN")

class HttpTests(unittest.TestCase):
    def setUp(self):
        self.gate=threading.Event()
        self.count=0
        def execute(s):
            self.count+=1
            self.gate.wait(3)
            return {k:v for k,v in job(s).items() if k not in ("job_id","scenario_id")}
        self.store=JobStore(execute)
        self.server=Server(("127.0.0.1",0),self.store,TOKEN)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.url="http://127.0.0.1:"+str(self.server.server_port)
    def tearDown(self):
        self.gate.set()
        self.server.shutdown()
        self.server.server_close()
        self.store.wait_active()
        self.thread.join()
    def req(self,path,body=None,token=TOKEN):
        req=Request(self.url+path,data=None if body is None else json.dumps(body).encode(),
                    headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"})
        try:
            with urlopen(req,timeout=2) as r:return r.status,json.load(r)
        except HTTPError as e:return e.code,json.load(e)
    def test_health_and_auth(self):
        self.assertEqual(self.req("/health",token="wrong")[0],401)
        self.assertEqual(RunnerClient(self.url,TOKEN).health()["status"],"READY")
    def test_schema(self):
        for body in [{"request_id":JID,"scenario_id":"08"},{"request_id":JID,"scenario_id":"06","command":"x"},
                     {"request_id":"../x","scenario_id":"06"},{"request_id":JID,"scenario_id":["06"]}]:
            self.assertEqual(self.req("/v1/jobs",body)[0],400)
        self.assertEqual(self.count,0)
    def test_idempotency_and_busy(self):
        self.assertEqual(self.req("/v1/jobs",{"request_id":JID,"scenario_id":"06"})[0],202)
        self.assertEqual(self.req("/v1/jobs",{"request_id":JID,"scenario_id":"06"})[0],200)
        self.assertEqual(self.req("/v1/jobs",{"request_id":JID,"scenario_id":"07"})[0],409)
        self.assertEqual(self.req("/v1/jobs",{"request_id":"b"*32,"scenario_id":"07"})[0],409)
        self.gate.set()
        self.store.wait_active()
        self.assertEqual(self.count,1)
        self.assertEqual(self.req("/v1/jobs/"+JID)[1]["status"],"COMPLETED")
    def test_http_client(self):
        self.gate.set()
        client=RunnerClient(self.url,TOKEN,timeout=10)
        response=client.run("07")
        self.assertTrue(evidence_valid(response,"07"))
        self.assertEqual(self.count,1)
    def test_unknown_job(self):
        self.assertEqual(self.req("/v1/jobs/"+JID)[0],404)

if __name__=="__main__":
    unittest.main()
