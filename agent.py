
import json
import os
import re
from typing import TypedDict

from openai import OpenAI
from tools import list_simulink_models, check_simulink_model
from langgraph.graph import StateGraph, START, END


client = OpenAI(
    base_url=os.getenv(
        "LM_STUDIO_BASE_URL",
        "http://172.21.208.1:1234/v1"
    ),
    api_key="lm-studio",
    timeout=120.0,
    max_retries=0
)

MODEL = "google/gemma-4-e4b"

TOOLS = [{
    "type": "function",
    "function": {
        "name": "list_simulink_models",
        "description": "查詢專案中實際存在的 Simulink 模型",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": []
        }
    }
}]


TOOLS.append({
    "type": "function",
    "function": {
        "name": "check_simulink_model",
        "description": "檢查指定的 Simulink .slx 模型檔案是否存在",
        "parameters": {
            "type": "object",
            "properties": {
                "model_name": {
                    "type": "string",
                    "description": "要查詢的模型檔名，例如 AEBTestBench.slx"
                }
            },
            "required": ["model_name"],
            "additionalProperties": False
        }
    }
})


# A3: explicit task obligations, evidence ledger, bounded recovery and grounded output.
MAX_LLM_CALLS = 5
MAX_TOOL_CALLS = 8
MAX_REPAIRS = 2
LIST = "list_simulink_models"
CHECK = "check_simulink_model"
SYSTEM_PROMPT = (
    "你是 MATLAB/Simulink 實驗代理人。查詢模型時必須使用工具。"
    "只能依據工具結果回答。不可虛構模型或模擬數據。"
    "目前僅檢查模型檔案是否存在，尚未支援真正的 MATLAB 模擬執行。"
    "逐一完成明確要求的模型查詢；不要重複已取得結果的相同工具呼叫。"
)


class AgentState(TypedDict, total=False):
    messages: list[dict]
    tool_calls: list[dict]
    llm_calls: int
    required_checks: list[tuple[str, str]]
    observations: list[dict]
    tool_attempts: int
    retry_count: int
    cache_hits: int
    unsupported: bool
    no_tool: bool
    needs_name: bool
    forbid_list: bool
    unresolved: bool
    excluded_names: list[str]
    api_error: str
    task_status: str
    pending: list[tuple[str, str]]
    final_answer: str


def extract_model_names(question: str) -> list[str]:
    """Quoted names are atomic; recognize common unquoted ASCII/CJK names."""
    found = []
    quoted = r'「([^」]+)」|『([^』]+)』|“([^”]+)”|"([^"\n]+)"|`([^`]+)`'
    def take_quote(m):
        value = next(g for g in m.groups() if g is not None).strip()
        if value.lower().endswith('.slx'):
            found.append((m.start(), value))
        return ';' * len(m.group())
    rest = re.sub(quoted, take_quote, question)
    # ASCII boundary, not Unicode \w: 確認Alpha.slx is a valid request.
    ascii_name = r'(?<![A-Za-z0-9_.])[A-Za-z0-9_./\\:\-]+(?:[ \t]+[A-Za-z0-9_./\\:\-]+)*?\.slx(?![A-Za-z0-9_])'
    prefixes = re.compile(r'^(?:(?:please|can|could|would|you|is|are|does|do|check|confirm|verify|query|inspect|whether|tell|me|if|know|find|out|and|or|then|simulate|run|the|model|file|hide|show|display|exclude|excluding|except|omit|skip|not)\s+)+', re.I)
    rest = re.sub(r'以及|並且|與|和|及(?=\s)', lambda m: ';' * len(m.group()), rest)
    for m in re.finditer(ascii_name, rest, re.I):
        value = prefixes.sub('', m.group()).strip()
        if value:
            found.append((m.start(), value))
    for m in re.finditer(r'[\u3400-\u9fff]+\.slx(?![A-Za-z0-9_])', rest, re.I):
        value = re.sub(r'^(?:請幫我|麻煩|請問|請|逐一|檢查|確認|查詢|驗證|查|模型|是否|有|隱藏|顯示|排除|略過)+', '', m.group())
        if value and value.lower() != '.slx':
            found.append((m.start(), value))
    return list(dict.fromkeys(name for _, name in sorted(found)))


def plan_node(state: AgentState):
    """Conservative clause-scoped authorization, with explicit negative precedence.

    This is a bounded pattern matcher, not natural-language understanding.
    Mixed/unrecognized requests are surfaced as unhandled, not silently completed.
    """
    question = next(m['content'] for m in reversed(state['messages']) if m['role'] == 'user')
    neg = r'(?:不要|不用|無須|不必|禁止|別|請勿|不准|不得|不能|不應|不可以|停止)'
    en_neg = r"(?:do not|don't|don’t|never|no need to|must not|should not|without)"
    list_verb = r'(?:列出|列舉|列一下|列給我|清單|列表|有哪些|哪些|\blist\b|\benumerate\b|\b(?:show|display|give|what|which)\b)'
    check_verb = r'(?:檢查|確認|查詢|驗證|查找|查|\b(?:check|confirm|verify|query|inspect)\b)'
    domain = r'(?:Simulink|MATLAB|模型|\.slx|\bmodels?\b)'
    exists = r'(?:是否存在|存不存在|找得到|有沒有|\b(?:exist\w*|available|there|present)\b|(?:手上|目前|系統|專案).{0,8}有|有.{0,60}(?:嗎|嗎？))'
    unsupported_pattern = (
        r'執行.{0,12}模擬|重新模擬|(?:幫我|請|開始|進行|跑)\s*模擬|'
        r'切換.{0,12}(?:Scenario|情境|場景)|'
        r'(?:修改|調整|設定|變更|改變|更改|更新|刪除|移除|新增|建立|寫入|覆寫|下載|上傳|讀取|開啟|分析|擷取).{0,24}(?:車速|速度|參數|訊號|信號|模型內容|模型檔|模擬結果|轉向|檔案內容|檔案|模型|\.slx|情境|場景|Yaw\s*Rate|Scenario)|'
        r'(?:取得|提供|報告).{0,24}(?:車速|速度|訊號|信號|模擬結果|轉向|Yaw\s*Rate)|'
        r'\b(?:simulat(?:e|es|ed|ing)|(?:run|execute|perform)\b.{0,30}\bsimulations?)\b|'
        r'(?:取得|提供|報告).{0,24}(?:車速|速度|訊號|信號|模擬結果|轉向|Yaw\s*Rate)|'
        r'\b(?:simulation results?|simulation outputs?|yaw rate|steering angle|vehicle velocity)\b|'
        r'\b(?:modify|change|adjust|set|update|delete|remove|create|write|overwrite|download|upload|read|open|analy[sz]e|extract|switch)\b.{0,45}\b(?:speed|parameters?|signals?|models?|files?|scenario|velocity)\b|\b(?:modify|change|adjust|set|update|delete|remove|create|write|overwrite|read|open)\b.{0,45}\.slx'
    )
    # Protect filenames from punctuation, connectors and negation within quotes.
    quoted = r'「[^」]+」|『[^』]+』|“[^”]+”|"[^"\n]+"|`[^`]+`'
    quotes = []
    def protect(m):
        quotes.append(m.group())
        return f'\ue000{len(quotes)-1}\ue001'
    masked = re.sub(quoted, protect, question)
    def restore(s):
        return re.sub(r'\ue000(\d+)\ue001', lambda m: quotes[int(m.group(1))], s)
    # Split explicit operation clauses, not filenames or "A.slx and B.slx".
    action = r'(?:請|只|要|不要|不用|別|禁止|請勿|列|查|確認|檢查|驗證|顯示|隱藏|執行|跑|進行|模擬|修改|調整|設定|變更|更改|刪除|分析|讀取|開啟|提供|切換|擷取|取得|告訴|回答)'
    en_action = r'(?:please|only|do not|don.t|never|list|check|confirm|verify|query|inspect|show|display|hide|omit|exclude|run|execute|perform|simulate|modify|change|adjust|set|update|switch|delete|remove|read|open|analy[sz]e|extract|report|tell|give|write)\b'
    split = (r'[，。；！？,;!?\n]|\.(?=\s|$)|'
             rf'(?:但是|但|而是|然後|接著|並且|並|再|後)(?=\s*{action})|'
             rf'\b(?:but|instead|then|and then|and)(?=\s+{en_action})|(?=\b(?:except|excluding)\s+)|(?=不包含|不包括)|'
             rf'(?={neg}\s*(?:再|額外|另外)?\s*(?:用|使用|呼叫|調用|查|確認|檢查|驗證|列|顯示|執行|跑|修改|調整))')
    clauses = [s.strip() for s in re.split(split, masked, flags=re.I) if s.strip()]
    # The zero-width negation split may leave a courtesy prefix; harmless.
    no_tool = bool(re.search(
        rf'{neg}\s*(?:(?:再|任何|用到)\s*)?(?:(?:使?用|呼叫|調用|動用|執行)\s*)?(?:任何|所有|全部)?\s*工具|'
        rf'{neg}\s*{check_verb}\s*(?:任何|所有|全部)(?:的)?(?:模型|檔案|文件)|'
        r'不使用工具|不准用工具|'
        rf'{en_neg}\s+(?:(?:use|call|invoke|using|calling|invoking)\s+)?(?:any\s+)?tools?\b|'
        rf'{en_neg}\s+(?:check|query|inspect)\s+any\s+(?:model|file)', masked, re.I))
    excluded = set()
    forbid_list = False
    positive = []
    for clause in clauses:
        raw = restore(clause)
        names = extract_model_names(raw)
        negative = bool(re.search(rf'{neg}|\b{en_neg}\b', clause, re.I))
        hide = bool(re.search(r'隱藏|排除|略過|不顯示|不列出|不包含|不包括|不查(?:詢)?|\b(?:hide|exclude|excluding|except|omit|skip)\b', clause, re.I))
        if negative or hide:
            # Explicit named denial applies to queries and displayed lists. It never
            # authorizes a tool. Quoted filenames are protected when matching verbs.
            if names and (hide or re.search(rf'{check_verb}|{list_verb}|顯示|呈現|包含|包括', clause, re.I)):
                excluded.update(n.casefold() for n in names)
            elif re.search(list_verb, clause, re.I) and not re.search(unsupported_pattern, clause, re.I):
                forbid_list = True
            continue
        positive.append((clause, raw, names))
    required = []
    unresolved = False
    unsupported = False
    needs_name = False
    previous_check = False
    for clause, raw, names in positive:
        names = [n for n in names if n.casefold() not in excluded]
        # Bare "list files" or "有哪些課" is NOT a model-list request.
        model_context = bool(re.search(domain, clause, re.I) or names)
        wants_list = model_context and bool(re.search(list_verb, clause, re.I)) and not forbid_list
        # A named "show/check exists" should not authorize an unrelated list.
        if names and (re.search(exists, clause, re.I) or not re.search(
                r'所有模型|全部模型|模型清單|模型列表|\b(?:all|available)\s+(?:Simulink\s+|simulation\s+)?models?\b', clause, re.I)):
            wants_list = False
        wants_check = (model_context and bool(re.search(rf'{check_verb}|{exists}', clause, re.I)) and not wants_list)
        # Do not carry check intent into arbitrary unrelated text. A detached, bare
        # file name can continue a prior explicit query (e.g. comma-separated names).
        if not wants_check and previous_check and names:
            name_remainder = raw
            for n in names:
                name_remainder = name_remainder.replace(n, '')
            if re.fullmatch(r'[「」『』“”"`\s、與和及]*(?:是否存在|都存在嗎|嗎|exists?)?', name_remainder, re.I):
                wants_check = True
        out_of_scope = bool(re.search(unsupported_pattern, clause, re.I) or (names and re.search(
            r'修改|調整|設定|變更|更改|刪除|移除|新增|建立|寫入|覆寫|讀取|開啟|\b(?:modify|change|adjust|set|update|delete|remove|create|write|overwrite|read|open)\b', clause, re.I)))
        if out_of_scope:
            unsupported = True
            # An unsplittable mixed clause is ambiguous: do not authorize its names.
            previous_check = False
            continue
        if wants_list:
            required.append((LIST, ''))
        if wants_check:
            if names:
                required.extend((CHECK, n) for n in names)
            elif not extract_model_names(raw):
                needs_name = True
        if not (wants_check or wants_list):
            # Courtesy/connector alone is not an unhandled task.
            if not re.fullmatch(r'(?:請|麻煩|謝謝|感謝|你好|好|可以|please|thanks|thank you|ok|only|just|只要|只需|只|先|再|然後|and|but|then|instead)[\s]*', clause, re.I):
                unresolved = True
        previous_check = wants_check
    required = list(dict.fromkeys(required))
    if no_tool:
        required = []
        needs_name = False
    # Keep recognized subtasks even when another positive request needs clarification.
    print(f'[Task Plan] {required}; unsupported={unsupported}; no_tool={no_tool}; forbid_list={forbid_list}; needs_name={needs_name}; unresolved={unresolved}')
    if excluded:
        print(f'[Scope Plan] excluded_named_targets={len(excluded)}')
    return dict(required_checks=required, observations=[], tool_attempts=0,
                retry_count=0, cache_hits=0, unsupported=unsupported, unresolved=unresolved,
                excluded_names=sorted(excluded), no_tool=no_tool, needs_name=needs_name,
                forbid_list=forbid_list, api_error='', task_status='RUNNING', pending=required)


def route_plan(state: AgentState):
    # Unrecognized intent no longer grants the LLM an unrestricted tool scope.
    if state['no_tool'] or not state['required_checks']:
        return 'finalize'
    return 'llm'


def llm_node(state: AgentState):
    if state['llm_calls'] >= MAX_LLM_CALLS:
        return {'tool_calls': []}
    count = state['llm_calls'] + 1
    try:
        message = client.chat.completions.create(
            model=MODEL, messages=state['messages'], tools=TOOLS,
            tool_choice='auto', temperature=0
        ).choices[0].message
        calls = [{
            'id': c.id, 'type': 'function', 'function': {
                'name': c.function.name, 'arguments': c.function.arguments
            }
        } for c in (message.tool_calls or [])]
        msg = {'role': 'assistant', 'content': message.content or ''}
        if calls:
            msg['tool_calls'] = calls
        print('[Decision] LLM 決定呼叫工具' if calls else '[Decision] LLM 產生候選回答')
        return {'messages': state['messages'] + [msg], 'tool_calls': calls, 'llm_calls': count}
    except Exception as exc:
        error = type(exc).__name__
        print(f'[Error] LLM API 呼叫失敗：{error}')
        return {'tool_calls': [], 'llm_calls': count, 'api_error': error}


def route_llm(state: AgentState):
    return 'tool' if state['tool_calls'] else 'verify'


def tool_node(state: AgentState):
    messages = list(state['messages'])
    records = list(state['observations'])
    attempts, hits = state['tool_attempts'], state['cache_hits']
    for call in state['tool_calls']:
        name = call['function']['name']
        key = None
        try:
            args = json.loads(call['function']['arguments'])
            if name == LIST and args == {}:
                key = (LIST, '')
            elif name == CHECK and isinstance(args, dict) and set(args) == {'model_name'} and isinstance(args['model_name'], str):
                key = (CHECK, args['model_name'])
        except (ValueError, TypeError):
            pass
        prior = next((r for r in records if key is not None and r['key'] == key and r['terminal']), None)
        forbidden = key is not None and (
            state.get('no_tool', False) or
            (state.get('forbid_list', False) and key[0] == LIST) or
            (key[0] == CHECK and key[1].casefold() in state.get('excluded_names', [])) or
            (key not in state['required_checks']))
        if forbidden:
            result = {'status': 'error', 'message': '工具呼叫不在已確認的任務範圍內'}
            print('[Scope Guard] rejected unauthorized tool or model')
        elif prior:
            result = prior['result']
            hits += 1
            print(f'[Cache Hit] {key}')
        elif attempts >= MAX_TOOL_CALLS:
            result = {'status': 'error', 'message': '已達工具呼叫上限'}
            print('[Loop Control] tool budget exhausted')
        else:
            attempts += 1
            print(f'[Tool Call] {name}')
            terminal = False
            try:
                if key is None:
                    result = {'status': 'error', 'message': '未知工具或無效參數'}
                elif key[0] == LIST:
                    result = list_simulink_models()
                    if result.get('status') == 'success':
                        # Filter before logging, storing evidence or returning to LLM.
                        result = dict(result, models=[m for m in result.get('models', [])
                            if m.casefold() not in state.get('excluded_names', [])])
                        if 'message' in result and result['models']:
                            result.pop('message', None)
                    terminal = True
                else:
                    result = check_simulink_model(key[1])
                    terminal = True
            except Exception as exc:
                result = {'status': 'error', 'message': f'工具執行例外：{type(exc).__name__}'}
            records.append({'key': key, 'result': result, 'terminal': terminal})
            print(f'[Observation] {result}')
        messages.append({'role': 'tool', 'tool_call_id': call['id'],
                         'content': json.dumps(result, ensure_ascii=False)})
    return dict(messages=messages, observations=records, tool_calls=[], tool_attempts=attempts, cache_hits=hits)


def verify_node(state: AgentState):
    done = {r['key'] for r in state['observations'] if r['terminal']}
    pending = [key for key in state['required_checks'] if key not in done]
    print(f'[Verification] pending={pending}; llm_calls={state["llm_calls"]}; tool_attempts={state["tool_attempts"]}; cache_hits={state["cache_hits"]}')
    return {'pending': pending}


def route_verify(state: AgentState):
    if state['api_error'] or state['llm_calls'] >= MAX_LLM_CALLS:
        return 'finalize'
    if state['pending']:
        if state['retry_count'] < MAX_REPAIRS and state['tool_attempts'] < MAX_TOOL_CALLS:
            return 'repair'
        return 'finalize'
    # If no explicit obligations were recognized and LLM emitted a tool call,
    # still finish with evidence. No need for another LLM if work is verified.
    return 'finalize'


def repair_node(state: AgentState):
    count = state['retry_count'] + 1
    pending = [{'tool': k[0], 'model_name': k[1]} for k in state['pending']]
    print(f'[Repair] {count}/{MAX_REPAIRS}: {pending}')
    # Send the verifier feedback as a new user-role message for compatibility
    # with the existing OpenAI-compatible chat endpoint.
    feedback = ('系統任務驗證：尚缺下列工具證據，請只呼叫必要工具，不可直接宣稱完成：'
                + json.dumps(pending, ensure_ascii=False))
    return {'retry_count': count, 'messages': state['messages'] + [{'role': 'user', 'content': feedback}]}


def finalize_node(state: AgentState):
    # Final answer is rendered from observations, never from the LLM's draft.
    lines = []
    terminal = [r for r in state['observations'] if r['terminal']]
    if state.get('needs_name') and not state['no_tool']:
        lines.append('請提供要檢查的模型名稱（完整 .slx 檔名）；該項尚未執行查詢。')
    if state['no_tool']:
        lines.append('未使用工具，沒有可驗證的模型資訊，因此不能聲稱模型存在或不存在。')
    for r in terminal:
        name, model = r['key']
        result = r['result']
        if result.get('status') != 'success':
            label = '模型清單' if name == LIST else f'`{model}`'
            lines.append(f'{label}：查詢失敗。{result.get("message", "未知錯誤")}。')
        elif name == LIST:
            models = result.get('models', [])
            # The returned list is evidence for the authorized view, not a full inventory.
            label = '目前可用的 Simulink 模型（依要求排除指定項目）：' if state.get('excluded_names') else '目前可用的 Simulink 模型：'
            empty = '授權顯示範圍內沒有模型' if state.get('excluded_names') else '目前沒有找到 Simulink 模型'
            lines.append(label + ('、'.join(f'`{x}`' for x in models) if models else empty) + '。')
        elif name == CHECK:
            lines.append(f'`{model}`：{"存在" if result.get("exists") is True else "不存在"}。')
    if state['pending'] and not state['no_tool']:
        lines.append('以下任務未完成，尚無工具證據：' + '、'.join(k[1] or '模型清單' for k in state['pending']) + '。')
    if state['api_error']:
        lines.append(f'LM Studio API 呼叫失敗（{state["api_error"]}），請確認 Server、IP 及 Port。')
    if state['unsupported']:
        lines.append('目前尚未支援真正的 MATLAB/Simulink 模擬、Scenario 切換、參數修改或訊號數值擷取，因此無法執行該項要求。')
    if state.get('unresolved') and terminal:
        lines.append('另有未辨識的需求，尚未完成；請提供明確的查詢指令。')
    if not lines:
        lines.append('目前僅支援模型清單與指定 .slx 檔案存在性檢查；尚無工具證據，請提供明確的查詢需求。')
    has_error = any(r['result'].get('status') != 'success' for r in terminal)
    if state['no_tool']:
        status = 'BLOCKED'
    elif state.get('needs_name') and not terminal:
        status = 'NEEDS_CLARIFICATION'
    elif state['api_error'] or state['pending'] or has_error:
        status = 'PARTIAL' if any(r['result'].get('status') == 'success' for r in terminal) else 'FAILED'
    elif state['unsupported']:
        status = 'PARTIAL' if terminal else 'UNSUPPORTED'
    elif (state.get('unresolved') or state.get('needs_name')) and terminal:
        status = 'PARTIAL'
    elif terminal:
        status = 'COMPLETED'
    else:
        status = 'NEEDS_CLARIFICATION'
    print(f'[Task Status] {status}')
    print(f'[Metrics] llm_calls={state["llm_calls"]} tool_attempts={state["tool_attempts"]} repairs={state["retry_count"]} cache_hits={state["cache_hits"]}')
    answer = '\n'.join(lines)
    return {'task_status': status, 'final_answer': answer,
            'messages': state['messages'] + [{'role': 'assistant', 'content': answer}]}


builder = StateGraph(AgentState)
for name, node in [('plan', plan_node), ('llm', llm_node), ('tool', tool_node),
                   ('verify', verify_node), ('repair', repair_node), ('finalize', finalize_node)]:
    builder.add_node(name, node)
builder.add_edge(START, 'plan')
builder.add_conditional_edges('plan', route_plan, {'llm': 'llm', 'finalize': 'finalize'})
builder.add_conditional_edges('llm', route_llm, {'tool': 'tool', 'verify': 'verify'})
builder.add_edge('tool', 'verify')
builder.add_conditional_edges('verify', route_verify, {'repair': 'repair', 'finalize': 'finalize'})
builder.add_edge('repair', 'llm')
builder.add_edge('finalize', END)
agent = builder.compile()


if __name__ == '__main__':
    question = input('請輸入實驗需求：\n> ')
    result = agent.invoke({'messages': [{'role': 'system', 'content': SYSTEM_PROMPT},
                                        {'role': 'user', 'content': question}],
                           'tool_calls': [], 'llm_calls': 0}, config={'recursion_limit': 40})
    print('\n[Final Answer]')
    print(result['final_answer'])
