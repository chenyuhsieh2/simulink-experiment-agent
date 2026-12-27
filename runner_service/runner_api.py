"""Authenticated single-job adapter for the already-verified MATLAB preflight."""
from __future__ import annotations
import argparse
import hmac
import ipaddress
import json
import os
from pathlib import Path
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from copy import deepcopy
from run_preflight import run_once, matlab_path, source_hashes, sha256, SCENARIOS

VERSION="a4-runner-api-v1"
ID_RE=re.compile(r"[0-9a-f]{32}")

class JobStore:
    def __init__(self,execute,max_jobs=100):
        self.execute=execute
        self.max_jobs=max_jobs
        self.lock=threading.Lock()
        self.jobs={}
        self.active=None
        self.worker=None
    def health(self):
        with self.lock:
            return {"schema_version":VERSION,"status":"READY","scenarios":["06","07"],
                    "busy":self.active is not None}
    def get(self,jid):
        with self.lock:
            return deepcopy(self.jobs.get(jid))
    def submit(self,jid,scenario):
        if not isinstance(jid,str) or not ID_RE.fullmatch(jid) or not isinstance(scenario,str) or scenario not in SCENARIOS:
            return 400,{"error":"INVALID_JOB"}
        with self.lock:
            if jid in self.jobs:
                job=self.jobs[jid]
                if job["scenario_id"]!=scenario:
                    return 409,{"error":"REQUEST_ID_CONFLICT"}
                return 200,deepcopy(job)
            if self.active is not None:
                return 409,{"error":"RUNNER_BUSY"}
            if len(self.jobs)>=self.max_jobs:
                return 503,{"error":"JOB_LIMIT_REACHED"}
            job=dict(job_id=jid,scenario_id=scenario,status="QUEUED")
            self.jobs[jid]=job
            self.active=jid
            initial=deepcopy(job)
            self.worker=threading.Thread(target=self._work,args=(jid,scenario),daemon=False)
            self.worker.start()
            return 202,initial
    def _work(self,jid,scenario):
        with self.lock:
            self.jobs[jid]["status"]="RUNNING"
        result={"status":"FAILED","error":"RUNNER_INTERNAL_ERROR"}
        try:
            candidate=self.execute(scenario)
            if isinstance(candidate,dict) and candidate.get("status") in {"COMPLETED","FAILED","TIMEOUT","CANCELLED"}:
                result={k:v for k,v in candidate.items() if k not in ("job_id","scenario_id")}
            else:
                result={"status":"FAILED","error":"INVALID_RUNNER_RESULT"}
        except Exception as exc:
            print("Runner worker exception:",type(exc).__name__,flush=True)
        finally:
            with self.lock:
                self.jobs[jid].update(result)
                self.active=None
    def wait_active(self):
        with self.lock:
            worker=self.worker
        if worker is not None:
            worker.join()

def backend(exe,root,output,timeout):
    def execute(scenario):
        run,status=run_once(exe,root,output,scenario,timeout)
        state=status["status"]
        if state!="COMPLETED":
            return {"status":state,"run_id":run.name,"error":"RUNNER_"+state}
        verification=status["verification"]
        result=verification["matlab_result"]
        # Whitelist only observed facts; no host paths, raw log strings or tokens.
        if not (status.get("source_unchanged") is True and
                status["process"]["process_exit_code"]==0 and
                status["process"]["timed_out"] is False and
                result["scenario_id"]==scenario and
                result["csv_verified_count"]==8 and verification["python_csv_structure_count"]==8):
            return {"status":"FAILED","run_id":run.name,"error":"EVIDENCE_GUARD"}
        fields=("scenario_id","scenario_function","matlab_release","signal_count","csv_verified_count",
                "wall_clock_seconds","last_logged_sample_seconds","stop_event","warning_count",
                "first_nonzero_aeb_status_seconds","collision_nonzero_samples","collision_total_samples",
                "final_velocity_raw")
        evidence={k:result[k] for k in fields}
        evidence.update(source_unchanged=True,python_csv_structure_count=8,
                        process_wall_seconds=status["process"]["wall_seconds"],
                        artifact_count=status["artifact_count"],
                        artifact_manifest_sha256=sha256(run/"artifact_manifest.json"))
        return {"status":"COMPLETED","run_id":run.name,"result":evidence}
    return execute

class Server(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=True
    def __init__(self,address,store,token):
        self.store=store
        self.token=token
        super().__init__(address,Handler)

class Handler(BaseHTTPRequestHandler):
    protocol_version="HTTP/1.0"
    def setup(self):
        super().setup()
        self.connection.settimeout(12)
    def respond(self,code,body):
        data=json.dumps(body,ensure_ascii=True,allow_nan=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.end_headers()
        self.wfile.write(data)
    def authenticated(self):
        credential=self.headers.get("Authorization","")
        try:
            return hmac.compare_digest(credential.encode("utf-8"),("Bearer "+self.server.token).encode("utf-8"))
        except (TypeError,UnicodeError):
            return False
    def do_GET(self):
        if not self.authenticated():
            return self.respond(401,{"error":"UNAUTHORIZED"})
        if self.path=="/health":
            return self.respond(200,self.server.store.health())
        m=re.fullmatch(r"/v1/jobs/([0-9a-f]{32})",self.path)
        if not m:
            return self.respond(404,{"error":"NOT_FOUND"})
        job=self.server.store.get(m[1])
        return self.respond(200,job) if job else self.respond(404,{"error":"UNKNOWN_JOB"})
    def do_POST(self):
        if not self.authenticated():
            return self.respond(401,{"error":"UNAUTHORIZED"})
        if self.path!="/v1/jobs":
            return self.respond(404,{"error":"NOT_FOUND"})
        try:
            size=int(self.headers.get("Content-Length","0"))
            if not 1<=size<=2048 or self.headers.get_content_type()!="application/json":
                raise ValueError()
            def strict_pairs(pairs):
                obj={}
                for k,v in pairs:
                    if k in obj: raise ValueError("duplicate JSON key")
                    obj[k]=v
                return obj
            data=json.loads(self.rfile.read(size),object_pairs_hook=strict_pairs)
            if not isinstance(data,dict) or set(data)!={"request_id","scenario_id"}:
                raise ValueError()
            if not isinstance(data["scenario_id"],str) or data["scenario_id"] not in SCENARIOS:
                raise ValueError()
            if not isinstance(data["request_id"],str) or not ID_RE.fullmatch(data["request_id"]):
                raise ValueError()
        except (ValueError,TypeError,UnicodeError,OSError):
            return self.respond(400,{"error":"INVALID_REQUEST"})
        code,job=self.server.store.submit(data["request_id"],data["scenario_id"])
        self.respond(code,job)
    def log_message(self,format,*args):
        # Only local endpoint status; request body/token is never logged.
        print("Runner HTTP:",format%args,flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bind",default="127.0.0.1")
    p.add_argument("--port",type=int,default=8765)
    p.add_argument("--example-root",type=Path,required=True)
    p.add_argument("--output-root",type=Path,required=True)
    p.add_argument("--matlab")
    p.add_argument("--timeout",type=int,default=600)
    a=p.parse_args()
    addr=ipaddress.ip_address(a.bind)
    if addr.version!=4 or addr.is_unspecified or addr.is_multicast or not (addr.is_private or addr.is_loopback):
        p.error("Use an explicit private IPv4 interface or loopback; wildcard/public bind is not allowed.")
    token=os.environ.get("A4_RUNNER_TOKEN","")
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,256}",token):
        p.error("Set a long random A4_RUNNER_TOKEN in the environment (do not share it).")
    if not 30<=a.timeout<=3600: p.error("Invalid timeout")
    root=a.example_root.resolve(strict=True)
    for scenario in SCENARIOS: source_hashes(root,scenario)
    exe=matlab_path(a.matlab)
    store=JobStore(backend(exe,root,a.output_root.resolve(),a.timeout))
    server=Server((a.bind,a.port),store,token)
    print(f"Runner API {VERSION} listening on http://{a.bind}:{a.port}; no simulation started.",flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopping accepts; waiting for any active bounded job. Do not force-close MATLAB.",flush=True)
    finally:
        server.server_close()
        store.wait_active()
if __name__=="__main__":
    main()
