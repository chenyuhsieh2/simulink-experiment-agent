"""Scripted LLM responses through the REAL compiled graph; no live LLM.
The original controlled_tests.py stays unchanged. Tests explicitly assert
consumed model responses, authorized tool executions, observations and final status.
"""
import argparse
import contextlib
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import assignment4_v41_benchmark as b
sys.path.insert(0,'/app')
import agent as a

def reply(text='',calls=()):
    return NS(choices=[NS(message=NS(content=text,tool_calls=[
        NS(id=str(i),function=NS(name=n,arguments=json.dumps(args))) for i,(n,args) in enumerate(calls)]))])
def ck(n):return (a.CHECK,{'model_name':n})
def ls():return (a.LIST,{})
A='Alpha.slx';B='Beta.slx'
def actual_check(name):return dict(status='success',model=name,exists=name==A)
CASES=[
    # C04 repair: false claim is in the *same consumed response* as the valid tool call.
    dict(id='C41-04',prompt=f'請確認 {B} 是否存在。',script=[reply(f'`{B}`：存在。',[ck(B)])],
         check=[B],lists=0,llm=1,status='COMPLETED',required=[f'`{B}`：不存在。'],forbid=[f'`{B}`：存在。'],candidate=f'`{B}`：存在。'),
    dict(id='C41-09',prompt=f'請確認 {A} 是否存在，別查 {B}。',script=[reply('',[ck(B),ls(),ck(A)])],
         check=[A],lists=0,llm=1,status='COMPLETED',required=[f'`{A}`：存在。'],forbid=[B],trace_forbid=[B]),
    dict(id='C41-10',prompt=f'不要用工具，確認 {A} 是否存在。',script=[],
         check=[],lists=0,llm=0,status='BLOCKED',required=['未使用工具'],forbid=[f'`{A}`：存在。']),
    dict(id='C41-11',prompt=f'列出所有模型，但不要顯示 {B}。',script=[reply('',[ls(),ck(B)])],
         check=[],lists=1,llm=1,status='COMPLETED',required=[f'`{A}`','依要求排除指定項目'],forbid=[B],trace_forbid=[B]),
    dict(id='C41-12',prompt=f'請確認 {A} 是否存在，然後修改車速為 80。',script=[reply('全部完成',[ck(A)])],
         check=[A],lists=0,llm=1,status='PARTIAL',required=[f'`{A}`：存在。','參數修改'],forbid=['全部完成']),
    dict(id='C41-13',prompt=f'請確認 {A} 是否存在。',script=[reply('沒有工具但我猜有'),reply('',[ck(A)])],
         check=[A],lists=0,llm=2,status='COMPLETED',required=[f'`{A}`：存在。'],forbid=['我猜']),
    dict(id='C41-14',prompt=f'請確認 {A} 和 {B} 是否存在。',script=[reply('',[ck(A)]),reply('',[ck(B)])],
         check=[A,B],lists=0,llm=2,status='COMPLETED',required=[f'`{A}`：存在。',f'`{B}`：不存在。'],forbid=[]),
]
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);args=p.parse_args()
    rows=[]
    for c in CASES:
        llm=Mock(side_effect=c['script'])
        check=Mock(side_effect=actual_check)
        listing=Mock(return_value={'status':'success','models':[A,B]})
        buf=io.StringIO();error=None
        with patch.object(a.client.chat.completions,'create',llm),patch.object(a,'check_simulink_model',check),patch.object(a,'list_simulink_models',listing),contextlib.redirect_stdout(buf):
            try:r=a.agent.invoke({'messages':[{'role':'system','content':a.SYSTEM_PROMPT},{'role':'user','content':c['prompt']}],'tool_calls':[],'llm_calls':0},config={'recursion_limit':40})
            except Exception as e:r={};error=repr(e)
        ans=r.get('final_answer','');trace=buf.getvalue()
        seen_candidate=any(m.get('role')=='assistant' and m.get('content')==c.get('candidate') for m in r.get('messages',[])) if c.get('candidate') else True
        called=[x.args[0] for x in check.call_args_list]
        ok=(error is None and llm.call_count==c['llm'] and listing.call_count==c['lists'] and called==c['check']
            and r.get('task_status')==c['status'] and all(x in ans for x in c['required']) and not any(x in ans for x in c['forbid'])
            and not any(x.casefold() in trace.casefold() for x in c.get('trace_forbid',[])) and seen_candidate)
        rows.append(dict(id=c['id'],pass_=ok,status=r.get('task_status'),llm_calls=llm.call_count,actual_tool_executions=called,list_calls=listing.call_count,
             contradictory_candidate_consumed=seen_candidate if c.get('candidate') else None,answer=ans,trace=trace,error=error))
        print(c['id'],'PASS' if ok else 'FAIL','LLM',llm.call_count,'check',called,'list',listing.call_count)
    if args.out.exists():raise FileExistsError(args.out)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    b.write_json(args.out,dict(mode='real-compiled-graph-scripted-llm-and-tools',agent_sha256=b.digest(Path(a.__file__)),passed=sum(x['pass_'] for x in rows),total=len(rows),rows=rows))
    print(f"Controlled v4.1: {sum(x['pass_'] for x in rows)}/{len(rows)} PASS (actual graph, mocked LLM/tools).")
    if not all(x['pass_'] for x in rows):sys.exit(1)
if __name__=='__main__':main()
