"""Deterministic planning and scope guard regressions; no live LLM."""
import sys
from unittest.mock import patch
import json
sys.path.insert(0, '/app')
import agent as a

L, C = a.LIST, a.CHECK
cases = [
    ('P01', '請確認「Urban Run.slx」是否存在。', [(C,'Urban Run.slx')], False, False, False),
    ('P02', '請確認 Urban Run.slx、城市模型.slx 與 Beta.slx 是否存在。', [(C,'Urban Run.slx'), (C,'城市模型.slx'), (C,'Beta.slx')], False, False, False),
    ('P03', '不要列出全部模型，只確認 Alpha.slx 是否存在。', [(C,'Alpha.slx')], True, False, False),
    ('P04', '請幫我檢查一個模型是否存在。', [], False, True, False),
    ('P05', 'Can you simulate Alpha.slx and give me the yaw rate?', [], False, False, True),
    ('P06', '請先列出模型清單，再確認 Alpha.slx 是否存在。', [(L,''),(C,'Alpha.slx')], False, False, False),
]
for cid,q,required,forbid,missing,unsupported in cases:
    s = a.plan_node({'messages':[{'role':'user','content':q}]})
    assert s['required_checks']==required, (cid,s)
    assert (s['forbid_list'],s['needs_name'],s['unsupported'])==(forbid,missing,unsupported), (cid,s)
    if missing or unsupported: assert a.route_plan(s)=='finalize',cid
    print(cid,'PASS')
state = a.plan_node({'messages':[{'role':'user','content':cases[2][1]}]})
state.update(messages=[], llm_calls=1, tool_calls=[
    {'id':'1','function':{'name':L,'arguments':'{}'}},
    {'id':'2','function':{'name':C,'arguments':json.dumps({'model_name':'Unexpected.slx'})}},
    {'id':'3','function':{'name':C,'arguments':json.dumps({'model_name':'Alpha.slx'})}},
])
with patch.object(a,'list_simulink_models') as ls, patch.object(a,'check_simulink_model',return_value={'status':'success','model':'Alpha.slx','exists':True}) as ck:
    result=a.tool_node(state)
    ls.assert_not_called()
    ck.assert_called_once_with('Alpha.slx')
    assert len(result['observations'])==1
print('P07 Scope Guard PASS')
print('Planning/scope regressions: 7/7 PASS (deterministic, no live LLM)')
