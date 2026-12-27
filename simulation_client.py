"""Container-side controlled client for the authenticated Runner API."""
from __future__ import annotations
import json
import math
import os
import re
import time
import uuid
import urllib.request
import urllib.error
from urllib.parse import urlsplit

VERSION="a4-runner-api-v1"
class RunnerError(Exception): pass

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise RunnerError("Runner redirect rejected")

class RunnerClient:
    def __init__(self,url=None,token=None,timeout=660):
        self.url=(url or os.environ.get("A4_RUNNER_URL","")).rstrip("/")
        self.token=token or os.environ.get("A4_RUNNER_TOKEN","")
        p=urlsplit(self.url)
        if p.scheme not in ("http","https") or not p.hostname or p.username or p.password or p.path or p.query or p.fragment:
            raise RunnerError("A4_RUNNER_URL must be an operator-configured origin")
        if not re.fullmatch(r"[A-Za-z0-9_-]{32,256}",self.token):
            raise RunnerError("Runner token not configured")
        self.timeout=timeout
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def _call(self,path,body=None):
        data=None if body is None else json.dumps(body).encode()
        req=urllib.request.Request(self.url+path,data=data,headers={
            "Authorization":"Bearer "+self.token,"Content-Type":"application/json","Accept":"application/json"})
        try:
            with self.opener.open(req,timeout=12) as response:
                value=json.loads(response.read(65537))
            if not isinstance(value,dict):
                raise RunnerError("Invalid Runner response")
            return value
        except urllib.error.HTTPError as exc:
            raise RunnerError(f"Runner HTTP {exc.code}") from None
        except (OSError,ValueError) as exc:
            raise RunnerError(f"Runner communication failed: {type(exc).__name__}") from None
    def health(self):
        result=self._call("/health")
        if result.get("schema_version")!=VERSION or result.get("status")!="READY":
            raise RunnerError("Unexpected Runner health/schema")
        return result
    def run(self,scenario):
        if scenario not in ("06","07"): raise RunnerError("Scenario not authorized")
        self.health()
        jid=uuid.uuid4().hex
        print("[Runner Job]",jid,flush=True)
        try:
            # POST only once; same job ID can be inspected if communication breaks.
            job=self._call("/v1/jobs",{"scenario_id":scenario,"request_id":jid})
            deadline=time.monotonic()+self.timeout
            while True:
                if job.get("job_id")!=jid or job.get("scenario_id")!=scenario:
                    raise RunnerError("Runner job identity mismatch")
                if job.get("status") in ("COMPLETED","FAILED","TIMEOUT","CANCELLED"):
                    return job
                if job.get("status") not in ("QUEUED","RUNNING"):
                    raise RunnerError("Unknown Runner job status")
                if time.monotonic()>=deadline:
                    raise RunnerError("Polling deadline reached")
                time.sleep(2)
                job=self._call("/v1/jobs/"+jid)
        except RunnerError as exc:
            raise RunnerError(f"{exc}; Job {jid}, status may be unknown. Do not automatically resubmit.") from None

def evidence_valid(job,scenario):
    if not isinstance(job,dict) or job.get("status")!="COMPLETED" or job.get("scenario_id")!=scenario:
        return False
    r=job.get("result")
    if not isinstance(r,dict): return False
    expected={"06":"scenario_06_AEB_CCRb_6_initialGap_12m","07":"scenario_07_AEB_CCRb_6_initialGap_40m"}
    if not (r.get("scenario_id")==scenario and r.get("scenario_function")==expected.get(scenario) and
            r.get("matlab_release")=="2024b" and r.get("stop_event")=="ModelStop" and
            r.get("source_unchanged") is True and r.get("signal_count")==8 and
            r.get("csv_verified_count")==8 and r.get("python_csv_structure_count")==8 and
            r.get("artifact_count")==16 and re.fullmatch(r"[0-9a-f]{64}",str(r.get("artifact_manifest_sha256","")))):
        return False
    for key in ("wall_clock_seconds","process_wall_seconds","last_logged_sample_seconds","final_velocity_raw"):
        x=r.get(key)
        if type(x) not in (int,float) or not math.isfinite(x): return False
    c,n=r.get("collision_nonzero_samples"),r.get("collision_total_samples")
    if type(c)!=int or type(n)!=int or not 0<=c<=n or n<=0: return False
    a=r.get("first_nonzero_aeb_status_seconds")
    if a is not None and (type(a) not in (int,float) or not math.isfinite(a) or not 0<=a<=r["last_logged_sample_seconds"]):
        return False
    return (r["wall_clock_seconds"]>0 and r["process_wall_seconds"]>0 and
            r["last_logged_sample_seconds"]>=0 and
            re.fullmatch(r"[0-9a-f]{32}",str(job.get("job_id",""))) is not None and
            re.fullmatch(r"batch_s(?:06|07)_[0-9TZ_]+_[0-9a-f]{8}",str(job.get("run_id",""))) is not None and
            str(job.get("run_id")).startswith("batch_s"+scenario+"_"))
