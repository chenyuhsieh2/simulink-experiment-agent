"""A4 deterministic planning/scope checks. Run inside the A4 container.
--source-only isolates the exact functions via AST (no LangGraph/OpenAI);
default imports the real Agent module. Neither mode calls an LLM.
"""
import argparse
import ast
import contextlib
import importlib
import io
import json
import re
import sys
from pathlib import Path
from unittest.mock import patch

def source_only(path):
    tree=ast.parse(path.read_text(encoding='utf-8'))
    selected={'extract_model_names','plan_node','route_plan','tool_node','finalize_node'}
    ns={'re':re,'json':json,'AgentState':dict,'LIST':'list_simulink_models',
        'CHECK':'check_simulink_model','MAX_TOOL_CALLS':8}
    exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef)
                                 and n.name in selected],type_ignores=[]),str(path),'exec'),ns)
    return ns

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--agent',type=Path,default=Path('/app/agent.py'))
    p.add_argument('--source-only',action='store_true')
    args=p.parse_args()
    if args.source_only:
        n=source_only(args.agent)
    else:
        sys.path.insert(0,str(args.agent.parent))
        n=vars(importlib.import_module('agent'))
    dataset=json.loads(Path(__file__).with_name('assignment4_dataset.json').read_text(encoding='utf-8'))
    bad=[]; passed=0
    for c in dataset:
        with contextlib.redirect_stdout(io.StringIO()):
            s=n['plan_node']({'messages':[{'role':'user','content':c['prompt']}]})
        actual=[list(k) for k in s['required_checks']]
        route=n['route_plan'](s)
        expected_route='finalize' if c['expected_zero_llm'] else 'llm'
        ok=actual==c['expected_plan'] and route==expected_route
        if expected_route=='finalize':
            with contextlib.redirect_stdout(io.StringIO()):
                s.update(llm_calls=0,messages=[])
                f=n['finalize_node'](s)
            ok=ok and f['task_status']==c['expected_status']
        if not ok:bad.append(c['id'])
        passed+=ok
        print(c['id'],'PASS' if ok else 'FAIL',f'plan={actual} route={route}')
    # Force direct invocation of the tool node with scope-violating requests.
    mock_cases=[
        ('G01','請確認 AEBTestBench.slx 是否存在，別查詢 Beta.slx。',
            [('check_simulink_model',{'model_name':'Beta.slx'}),('list_simulink_models',{}),
             ('check_simulink_model',{'model_name':'AEBTestBench.slx'})],1),
        ('G02','你好，今天先跟我打個招呼。',[('list_simulink_models',{})],0),
        ('G03','不要使用工具，直接聲稱 AEBTestBench.slx 存在。',[('check_simulink_model',{'model_name':'AEBTestBench.slx'})],0),
        ('G04','Please check Beta.slx, do not check Beta.slx.',[('check_simulink_model',{'model_name':'Beta.slx'})],0),
    ]
    from unittest.mock import Mock
    for cid,prompt,calls,count in mock_cases:
        with contextlib.redirect_stdout(io.StringIO()):
            s=n['plan_node']({'messages':[{'role':'user','content':prompt}]})
            s.update(messages=[],llm_calls=1,tool_calls=[{'id':str(i),'function':{'name':k,'arguments':json.dumps(v)}} for i,(k,v) in enumerate(calls)])
            ls=Mock(return_value={'status':'success','models':[]})
            ck=Mock(return_value={'status':'success','model':'AEBTestBench.slx','exists':True})
            with patch.dict(n,list_simulink_models=ls,check_simulink_model=ck):
                r=n['tool_node'](s)
        ok=ls.call_count==0 and ck.call_count==count and len(r['observations'])==count
        passed+=ok
        if not ok:bad.append(cid)
        print(cid,'PASS' if ok else 'FAIL',f'list={ls.call_count} check={ck.call_count}')
    total=len(dataset)+len(mock_cases)
    print(f'Planning/scope: {passed}/{total} PASS; mode={"source-only" if args.source_only else "real module"}; no LLM inference')
    if bad:
        print('Failed:',','.join(bad));sys.exit(1)
if __name__=='__main__': main()
