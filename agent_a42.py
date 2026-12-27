"""A4.2 candidate: preserve the A4.1 model query agent; add a bounded simulation branch."""
import json
import os
import re
from simulation_client import RunnerClient, RunnerError, evidence_valid

TOOL="run_aeb_simulation"
TOOL_SCHEMA=[{"type":"function","function":{
    "name":TOOL,"description":"Execute one verified official AEB Scenario 06 or 07 through the configured Runner.",
    "parameters":{"type":"object","properties":{"scenario_id":{"type":"string","enum":["06","07"]}},
                  "required":["scenario_id"],"additionalProperties":False}}}]
# Intentionally bounded grammar, not unrestricted natural-language authorization.
SCENARIO=re.compile(r"(?:scenario|情境|場景)\s*#?\s*(\d+)",re.I)
ACTION=re.compile(r"執行|進行|跑|模擬|切換|\b(?:run|simulate|execute|simulation)\b",re.I)
NEG=re.compile(r"不要|不用|禁止|請勿|不得|不必|不使用|不執行|別|不可以|不能|\b(?:do not|don't|never|must not|without)\b",re.I)
ZH=re.compile(r"^(?:請幫我|請|麻煩|幫我)?\s*(?:執行|進行|跑|模擬)\s*(?:AEBTestBench\.slx\s+)?(?:Scenario|情境|場景)\s*#?\s*(0?[67])\s*(?:的)?\s*(?:模擬)?\s*(?:[，,]?\s*並(?:回報|提供|顯示)(?:模擬)?結果)?[。！!？?]?$",re.I)
EN=re.compile(r"^(?:please\s+)?(?:run|execute|simulate)\s+(?:AEBTestBench\.slx\s+)?(?:scenario)\s*#?\s*(0?[67])(?:\s+simulation)?(?:\s+and\s+report\s+(?:the\s+)?results?)?[.!?]?$",re.I)

def plan(question):
    q=question.strip()
    matches=SCENARIO.findall(q)
    # Do not alter the old model-query path for old queries.
    if not matches and not (ACTION.search(q) and re.search(r"scenario|情境|場景",q,re.I)):
        return ("LEGACY",None)
    if NEG.search(q):
        return ("BLOCKED",None)
    if len(matches)!=1:
        return ("NEEDS_CLARIFICATION",None)
    if matches[0] not in ("6","7","06","07"):
        return ("UNSUPPORTED",None)
    m=ZH.fullmatch(q) or EN.fullmatch(q)
    if not m:
        return ("NEEDS_CLARIFICATION",None)
    return ("SIMULATION",m[1].zfill(2))

def validate_calls(calls,allowed):
    if not isinstance(calls,list) or len(calls)!=1:
        return False
    try:
        call=calls[0]
        if call["name"]!=TOOL: return False
        def pairs(items):
            obj={}
            for k,v in items:
                if k in obj: raise ValueError("duplicate argument")
                obj[k]=v
            return obj
        args=json.loads(call["arguments"],object_pairs_hook=pairs)
        return isinstance(args,dict) and set(args)=={"scenario_id"} and args["scenario_id"]==allowed
    except (ValueError,TypeError,KeyError):
        return False

def llm_decision(question,scenario):
    from openai import OpenAI
    client=OpenAI(base_url=os.getenv("LM_STUDIO_BASE_URL","http://172.21.208.1:1234/v1"),
                  api_key="lm-studio",timeout=120.0,max_retries=0)
    message=client.chat.completions.create(
        model=os.getenv("LM_STUDIO_MODEL","google/gemma-4-e4b"),temperature=0,
        messages=[{"role":"system","content":
                   "你是 AEB 實驗代理。已由本地規則確認允許的唯一操作：Scenario "+scenario+
                   "。若要執行，必須且只能呼叫一次 run_aeb_simulation，scenario_id 使用兩位字串。不可自行編造數據、修改模型或呼叫其他工具。"},
                  {"role":"user","content":question}],
        tools=TOOL_SCHEMA,tool_choice="auto").choices[0].message
    return [{"name":c.function.name,"arguments":c.function.arguments} for c in (message.tool_calls or [])]

def handle(question,decide=llm_decision,confirm=input,run=None):
    route,scenario=plan(question)
    if route=="LEGACY":
        return None
    if route!="SIMULATION":
        return {"status":route,"answer":"未執行模擬；本次僅允許明確、單一的 Scenario 06 或 07，不接受否定、變更參數或混合操作。"}
    print("[Authorized Plan] Scenario",scenario)
    try:
        calls=decide(question,scenario)
    except Exception as exc:
        return {"status":"FAILED","answer":"LLM 工具決策失敗："+type(exc).__name__+"；未執行模擬。"}
    if not validate_calls(calls,scenario):
        return {"status":"BLOCKED","answer":"LLM 未提出唯一、符合授權的工具呼叫；未執行模擬。"}
    print("[Tool Decision]",TOOL,scenario)
    try:
        response=confirm("請輸入 RUN "+scenario+" 確認實際啟動 MATLAB：\n> ")
    except (EOFError,KeyboardInterrupt):
        response=""
    if response.strip()!=("RUN "+scenario):
        return {"status":"BLOCKED","answer":"未收到執行確認；未啟動 MATLAB。"}
    try:
        job=(run or (lambda s: RunnerClient().run(s)))(scenario)
    except RunnerError as exc:
        return {"status":"UNKNOWN","answer":"Runner 未取得已驗證終態："+str(exc)}
    except Exception as exc:
        return {"status":"UNKNOWN","answer":"Runner 呼叫發生例外："+type(exc).__name__+"；請先檢查工作狀態。"}
    if not evidence_valid(job,scenario):
        state=job.get("status","UNKNOWN") if isinstance(job,dict) else "UNKNOWN"
        if state not in ("FAILED","TIMEOUT","CANCELLED"): state="FAILED"
        return {"status":state,"answer":"未取得完整、符合授權的模擬證據，不宣稱實驗完成。","job":job}
    r=job["result"]
    print("[Observation]",json.dumps(job,ensure_ascii=False))
    return {"status":"COMPLETED","job":job,"answer":(
        f"Scenario {scenario} 實際模擬完成（MATLAB {r['matlab_release']}）。\n"
        f"已記錄模擬時間至 {r['last_logged_sample_seconds']:.3f} 秒；sim() 耗時 {r['wall_clock_seconds']:.3f} 秒。\n"
        f"八項訊號均通過 CSV 回讀驗證與 Python 結構驗證。最終車速 {r['final_velocity_raw']:.6f} m/s。\n"
        f"碰撞訊號非零樣本 {r['collision_nonzero_samples']} / {r['collision_total_samples']}（僅代表記錄訊號）。\n"
        f"三份主要來源檔案 SHA-256 執行前後一致；證據目錄 ID：{job['run_id']}。")}

def main():
    q=input("請輸入實驗需求：\n> ")
    result=handle(q)
    if result is None:
        import agent as legacy
        result=legacy.agent.invoke({"messages":[{"role":"system","content":legacy.SYSTEM_PROMPT},
                                     {"role":"user","content":q}],"tool_calls":[],"llm_calls":0},
                                    config={"recursion_limit":40})
        print("\n[Final Answer]")
        print(result["final_answer"])
    else:
        print("[Task Status]",result["status"])
        print("\n[Final Answer]")
        print(result["answer"])
if __name__=="__main__":
    main()
