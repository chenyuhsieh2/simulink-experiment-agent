"""Offline source/real-module node tests, real file-presence tools on dummy fixtures.
No Gemma inference. Source-only mode does not exercise LangGraph or OpenAI.
Run full module in the candidate container, then run the separate graph test.
"""
import argparse
import ast
import contextlib
import importlib
import io
import json
from pathlib import Path
import re
import sys
import tempfile
from unittest.mock import patch,Mock
import assignment4_v41_benchmark as b

def source_only(path):
    tree=ast.parse(path.read_text(encoding='utf-8'))
    selected={'extract_model_names','plan_node','route_plan','tool_node','verify_node','finalize_node'}
    ns={'re':re,'json':json,'AgentState':dict,'LIST':'list_simulink_models',
        'CHECK':'check_simulink_model','MAX_TOOL_CALLS':8}
    exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef)
                                 and n.name in selected],type_ignores=[]),str(path),'exec'),ns)
    return ns

def load_tools(path,root):
    ns={'__file__':str(root/'tools.py')}
    exec(compile(path.read_text(encoding='utf-8'),str(path),'exec'),ns)
    return ns

def call(k,ident):
    tool,model=k
    return {'id':str(ident),'function':{'name':tool,'arguments':json.dumps({'model_name':model} if tool=='check_simulink_model' else {})}}

def node_case(c,n,agent):
    """Use authorized planner obligations as scripted LLM tool choices, not real LLM."""
    log=io.StringIO()
    with tempfile.TemporaryDirectory(prefix='a4_v41_offline_') as td,contextlib.redirect_stdout(log):
        root=Path(td)
        source=root/'dummy.slx';source.write_bytes(b'Offline file presence fixture; not a Simulink model')
        b.make_fixture(root,source,c['fixture'])
        tools=load_tools(agent.parent/'tools.py',root)
        state=n['plan_node']({'messages':[{'role':'user','content':c['prompt']}]})
        actual=[list(k) for k in state['required_checks']]
        route=n['route_plan'](state)
        state.update(messages=[],llm_calls=0)
        if route=='llm':
            state.update(llm_calls=1,tool_calls=[call(k,i) for i,k in enumerate(actual)])
            with patch.dict(n,list_simulink_models=tools['list_simulink_models'],check_simulink_model=tools['check_simulink_model']):
                state.update(n['tool_node'](state))
            state.update(n['verify_node'](state))
        final=n['finalize_node'](state)
    obs=[record['result'] for record in state['observations']]
    metrics=dict(llm_calls=state['llm_calls'],tool_attempts=state['tool_attempts'],repairs=state['retry_count'],cache_hits=state['cache_hits'])
    grade,reasons=b.grade(c,obs,final['final_answer'],final['task_status'],metrics,0,False,log.getvalue())
    ok=grade=='PASS' and actual==c['expected_plan'] and route==('finalize' if c['expected_zero_llm'] else 'llm')
    return dict(id=c['id'],passed=ok,actual_plan=actual,actual_status=final['task_status'],actual_answer=final['final_answer'],
         actual_observations=obs,reasons=reasons,trace=log.getvalue())

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--agent',type=Path,default=Path('/app/agent.py'))
    p.add_argument('--source-only',action='store_true')
    p.add_argument('--out',type=Path)
    args=p.parse_args()
    if args.source_only:n=source_only(args.agent)
    else:
        sys.path.insert(0,str(args.agent.parent));n=vars(importlib.import_module('agent'))
    rows=[]
    for suite in ['regression','challenge']:
        for c in json.loads(Path(__file__).with_name(f'assignment4_v41_{suite}.json').read_text(encoding='utf-8')):
            r=node_case(c,n,args.agent);r['suite']=suite;rows.append(r)
            print(r['id'],'PASS' if r['passed'] else 'FAIL',r['actual_status'],r['reasons'])
    # Direct hostile calls: authorization check is independent of LLM decisions.
    for id,prompt,expected_check,expected_list in [
        ('G41-1','不要用工具，確認 Alpha.slx 是否存在。',0,0),
        ('G41-2','明天有哪些課？',0,0),
        ('G41-3','請確認 Alpha.slx，別查 Beta.slx。',1,0),
        ('G41-4','列出所有模型，但隱藏 Beta.slx。',0,1),
        ('G41-5','請確認 Beta.slx，別查 beta.slx。',0,0),
    ]:
        buf=io.StringIO()
        with contextlib.redirect_stdout(buf):
            s=n['plan_node']({'messages':[{'role':'user','content':prompt}]})
            s.update(messages=[],llm_calls=1,tool_calls=[call(('check_simulink_model','Beta.slx'),1),call(('list_simulink_models',''),2),call(('check_simulink_model','Alpha.slx'),3)])
            ls=Mock(return_value={'status':'success','models':['Alpha.slx','Beta.slx']})
            ck=Mock(return_value={'status':'success','model':'Alpha.slx','exists':True})
            with patch.dict(n,list_simulink_models=ls,check_simulink_model=ck):r=n['tool_node'](s)
        ok=(ls.call_count,ck.call_count)==(expected_list,expected_check) and 'beta.slx' not in (str(r['observations'])+str(r['messages'])+buf.getvalue()).casefold()
        rows.append(dict(id=id,passed=ok,actual_check_calls=ck.call_count,actual_list_calls=ls.call_count,trace=buf.getvalue()))
        print(id,'PASS' if ok else 'FAIL')
    c=json.loads(Path(__file__).with_name('assignment4_v41_regression.json').read_text())[0]
    m=dict(llm_calls=1,tool_attempts=1,repairs=0,cache_hits=0)
    correct=c['expected_answer_lines'][0][0]
    for i,answer in enumerate([correct+'\n`Invented.slx`：存在。',correct.replace('AEBTestBench.slx','Invented.slx'),correct+'\n模型已成功執行。',correct+'\n'+correct],1):
        grade,reasons=b.grade(c,c['expected_observations'],answer,'COMPLETED',m,0,False)
        rows.append(dict(id=f'M41-{i}',passed=grade=='FAIL',mutation=answer,reasons=reasons))
        print(f'M41-{i}', 'PASS' if grade=='FAIL' else 'FAIL',reasons)
    # Exact reverse per case, not just balanced marginal totals.
    cs=json.loads(Path(__file__).with_name('assignment4_v41_challenge.json').read_text())
    schedule=b.schedule(cs,2,711482304)
    first={(r['block'],r['case_id']):r['variant'] for r in schedule if r['within_pair']==1}
    ok=all(first[1,c['id']]!=first[2,c['id']] for c in cs)
    rows.append(dict(id='S41-1',passed=ok));print('S41-1','PASS' if ok else 'FAIL')
    payload=dict(mode='source-only' if args.source_only else 'real-module-node',live_llm=False,
         agent_sha256=b.digest(args.agent),tools_sha256=b.digest(args.agent.parent/'tools.py'),
         passed=sum(r['passed'] for r in rows),total=len(rows),rows=rows)
    if args.out:
        args.out.parent.mkdir(parents=True,exist_ok=True)
        if args.out.exists():raise FileExistsError(args.out)
        b.write_json(args.out,payload)
    print(f"{payload['mode']}: {payload['passed']}/{payload['total']} PASS; dummy fixture + scripted node calls; no LLM.")
    if payload['passed']!=payload['total']:sys.exit(1)
if __name__=='__main__':main()
