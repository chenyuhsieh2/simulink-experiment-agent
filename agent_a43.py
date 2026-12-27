"""A4.3 candidate: bounded read-only reports + unchanged A4.2 simulation gate."""
from __future__ import annotations
import os
import re
import unicodedata
from pathlib import Path
import agent_a42 as a42
from report_engine import EvidenceError, find_latest, exact_agent_run, write_report

PREFIX=r"(?:請幫我|請|麻煩|幫我)?\s*"
SC=r"(?:scenario|情境|場景)\s*#?\s*(0?[67])"
END=r"\s*[。.!！?？]?"
REPORT_SUFFIX=r"(?:\s*[,，]?\s*(?:並|及|且)\s*(?:產生|生成|輸出|製作)(?:實驗|分析|比較)?報告)?"
ANALYZE=re.compile(PREFIX+r"(?:分析|檢視|整理)\s*"+SC+r"\s*(?:的)?\s*(?:最新)?\s*(?:模擬|實驗)?\s*(?:結果|紀錄|記錄)?"+REPORT_SUFFIX+END,re.I)
REPORT=re.compile(PREFIX+r"(?:產生|生成|輸出|製作)\s*"+SC+r"\s*(?:的)?\s*(?:最新)?\s*(?:實驗|模擬|分析)?報告"+END,re.I)
COMPARE=re.compile(PREFIX+r"比較\s*"+SC+r"\s*(?:與|和|及|、|vs\.?|versus)\s*"+SC+r"\s*(?:的)?\s*(?:最新)?\s*(?:模擬|實驗)?\s*(?:結果|紀錄|記錄)?"+REPORT_SUFFIX+END,re.I)
EN_ANALYZE=re.compile(r"(?:please\s+)?(?:analyze|report on)\s+"+SC+r"(?:\s+(?:results?|latest\s+run))?(?:\s+and\s+generate\s+(?:a\s+)?report)?"+END,re.I)
EN_COMPARE=re.compile(r"(?:please\s+)?compare\s+"+SC+r"\s+(?:and|vs\.?|versus)\s+"+SC+r"(?:\s+results?)?(?:\s+and\s+generate\s+(?:a\s+)?report)?"+END,re.I)
REPORT_WORD=re.compile(r"分析|整理|比較|報告|\banaly[sz]e\b|\bcompare\b|\breport\b",re.I)

def normalized(q):
    # NFKC handles fullwidth input; no invisible-format character removal.
    return unicodedata.normalize("NFKC",q).strip()

def route(question):
    q=normalized(question)
    matches=a42.SCENARIO.findall(q)
    if matches and a42.NEG.search(q):return "BLOCKED",()
    if matches and any(s not in {"6","7","06","07"} for s in matches):return "UNSUPPORTED",()
    m=COMPARE.fullmatch(q) or EN_COMPARE.fullmatch(q)
    if m:
        scenarios=tuple(x.zfill(2) for x in m.groups())
        return ("COMPARE",tuple(sorted(scenarios))) if set(scenarios)=={"06","07"} else ("NEEDS_CLARIFICATION",())
    m=ANALYZE.fullmatch(q) or REPORT.fullmatch(q) or EN_ANALYZE.fullmatch(q)
    if m:return "ANALYZE",(m[1].zfill(2),)
    kind,s=a42.plan(q)
    if kind=="SIMULATION":return kind,(s,)
    # Reject mixed/unknown report+scenario requests instead of running legacy tools.
    if matches and REPORT_WORD.search(q):return "NEEDS_CLARIFICATION",()
    return kind,() if s is None else (s,)

def report_roots(evidence_root=None,output_root=None):
    i=Path(evidence_root or os.environ.get("A4_EVIDENCE_ROOT","/aeb-runs")).resolve()
    o=Path(output_root or os.environ.get("A4_REPORT_ROOT","/reports")).resolve()
    if i==o or o.is_relative_to(i) or i.is_relative_to(o):
        raise EvidenceError("Evidence and report output roots must be separate")
    return i,o

def handle(question,evidence_root=None,output_root=None,simulate=None):
    kind,scenarios=route(question)
    q=normalized(question)
    if kind=="LEGACY":return None
    if kind not in ("ANALYZE","COMPARE","SIMULATION"):
        return {"status":kind,"answer":"未執行模擬或產生報告。請指定已允許的單一情境，或明確比較 Scenario 06 與 07。"}
    if kind=="SIMULATION":
        result=(simulate or a42.handle)(q)
        if not isinstance(result,dict) or result.get("status")!="COMPLETED":return result
        try:
            i,o=report_roots(evidence_root,output_root)
            job=result["job"]
            run=exact_agent_run(i,job["run_id"],job["result"]["artifact_manifest_sha256"])
            if run["scenario_id"]!=scenarios[0]:raise EvidenceError("Scenario mismatch")
            path,summary=write_report([run],o)
            result.update(report_status="COMPLETED",report_dir=str(path),
                          answer=result["answer"]+"\n自動實驗報告："+str(path/"report.html"))
        except Exception as exc:
            # Simulation already completed; failure to produce a report never changes its evidence.
            result.update(status="PARTIAL",simulation_status="COMPLETED",report_status="FAILED",
                          answer=result["answer"]+"\n報告未完成，已保留模擬成果；請檢查掛載與證據："+type(exc).__name__+": "+str(exc))
        return result
    try:
        i,o=report_roots(evidence_root,output_root)
        print("[Report Decision]",kind,*scenarios,flush=True)
        print("[Scope] Read-only existing evidence; no MATLAB or LLM call.",flush=True)
        runs=[find_latest(i,s) for s in scenarios]
        for run in runs:
            print("[Evidence]",run["run_id"],f'{run["sha_verified_files"]}/16 SHA files',run["manifest_sha256"],flush=True)
        path,summary=write_report(runs,o)
        return {"status":"COMPLETED","report_status":"COMPLETED","report_dir":str(path),
                "answer":"既有實驗證據已驗證，報告已產生。\n"+
                         "\n".join(f'Scenario {r["scenario_id"]}: 最終車速 {r["signals"]["ego_velocity"]["metrics"]["final"]:.6f} m/s，碰撞非零樣本 {r["collision_nonzero_samples"]}/{r["collision_total_samples"]}' for r in runs)+
                         "\n報告："+str(path/"report.html")}
    except Exception as exc:
        return {"status":"FAILED","report_status":"FAILED","answer":"未產生已驗證報告："+type(exc).__name__+": "+str(exc)}

def main():
    question=input("請輸入實驗需求：\n> ")
    result=handle(question)
    if result is None:
        import agent as legacy
        result=legacy.agent.invoke({"messages":[{"role":"system","content":legacy.SYSTEM_PROMPT},
                                                {"role":"user","content":question}],"tool_calls":[],"llm_calls":0},
                                   config={"recursion_limit":40})
        print("\n[Final Answer]\n"+result["final_answer"])
    else:
        print("[Task Status]",result["status"])
        if result.get("report_status"):print("[Report Status]",result["report_status"])
        print("\n[Final Answer]\n"+result["answer"])
if __name__=="__main__":main()
