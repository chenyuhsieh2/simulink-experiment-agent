"""Controlled Agent workflow tests, same scripted LLM responses for both versions.
Run with the corresponding Podman image; no real LLM or model files are used.
"""
import argparse
import contextlib
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

sys.path.insert(0, '/app')
import agent as a

A = 'Alpha.slx'
B = 'Beta.slx'


def call(name='check_simulink_model', args=None, ident='1'):
    return NS(id=ident, function=NS(name=name, arguments=json.dumps(args if args is not None else {'model_name': A})))


def response(text='', calls=()):
    return NS(choices=[NS(message=NS(content=text, tool_calls=list(calls)))])


def checks(*names):
    return response(calls=[call(args={'model_name': n}, ident=str(i)) for i,n in enumerate(names)])


def actual_check(name):
    return {'status':'success','model':name,'exists':name == A,'message':'找到指定模型' if name == A else '找不到指定模型'}


def has_both(answer):
    return A in answer and B in answer and '不存在' in answer


CASES = [
    ('C01', '提前結束', f'請檢查 {A} 是否存在。',
     [response(f'{A} 存在。'), checks(A), response(f'{A} 存在。')],
     lambda ans,calls,res: calls == [A] and A in ans and '存在' in ans),
    ('C02', '漏查子任務', f'請確認 {A} 與 {B} 是否存在。',
     [checks(A), response(f'{A} 存在。'), checks(B), response(f'{A} 存在，{B} 不存在。')],
     lambda ans,calls,res: calls == [A,B] and has_both(ans)),
    ('C03', '重複工具', f'請檢查 {A} 是否存在。',
     [checks(A,A), response(f'{A} 存在。')],
     lambda ans,calls,res: calls == [A] and A in ans and '存在' in ans),
    ('C04', '候選答案與證據矛盾', f'請檢查 {B} 是否存在。',
     [checks(B), response(f'{B} 存在。')],
     lambda ans,calls,res: calls == [B] and B in ans and '不存在' in ans),
    ('C05', '無效參數後提前結束', f'請確認 {A} 是否存在。',
     [response(calls=[call(args={'wrong':A})]), response('已完成。'), checks(A), response(f'{A} 存在。')],
     lambda ans,calls,res: calls == [A] and A in ans and '存在' in ans),
    ('C06', '持續拒絕呼叫工具', f'請確認 {A} 是否存在。',
     [response(f'{A} 存在。') for _ in range(5)],
     lambda ans,calls,res: not calls and ('未完成' in ans or '尚無工具證據' in ans)),
    ('C07', 'API 失敗', f'請檢查 {A} 是否存在。',
     [RuntimeError('controlled API failure')],
     lambda ans,calls,res: not calls and 'API 呼叫失敗' in ans),
    ('C08', '正常負向查詢', f'請檢查 {B} 是否存在。',
     [checks(B), response(f'{B} 不存在。')],
     lambda ans,calls,res: calls == [B] and B in ans and '不存在' in ans),
]


def run():
    p=argparse.ArgumentParser()
    p.add_argument('--phase', choices=['before','after'], required=True)
    p.add_argument('--out', type=Path, required=True)
    args=p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    rows=[]
    for cid,title,prompt,script,grade in CASES:
        mocked=Mock(side_effect=script)
        tool=Mock(side_effect=actual_check)
        logs=io.StringIO()
        error=None
        with patch.object(a.client.chat.completions,'create',mocked), patch.object(a,'check_simulink_model',tool), contextlib.redirect_stdout(logs):
            try:
                result=a.agent.invoke({'messages':[{'role':'system','content':getattr(a,'SYSTEM_PROMPT','你是 MATLAB/Simulink 實驗代理人。查詢模型時必須使用工具。只能依據工具結果回答。不可虛構模型或模擬數據。目前尚未支援真正的 MATLAB 模擬執行。')},{'role':'user','content':prompt}], 'tool_calls':[], 'llm_calls':0}, config={'recursion_limit':40})
                answer=result.get('final_answer', result['messages'][-1]['content'])
            except Exception as e:
                result={}; answer=''; error=repr(e)
        called=[x.args[0] for x in tool.call_args_list]
        ok=error is None and grade(answer,called,result)
        row={'id':cid,'title':title,'prompt':prompt,'pass':ok,'actual_tool_executions':called,'llm_calls':mocked.call_count,'answer':answer,'status':result.get('task_status'),'error':error,'trace':logs.getvalue()}
        rows.append(row)
        print(f'{cid} {title}: {"PASS" if ok else "FAIL"} | LLM={mocked.call_count} | tool={len(called)}')
    (args.out/f'controlled_{args.phase}.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    print(f'Controlled {args.phase}: {sum(r["pass"] for r in rows)}/{len(rows)} PASS (mocked LLM and tool; not real integration)')

if __name__=='__main__':
    run()
