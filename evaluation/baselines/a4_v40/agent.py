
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
    api_error: str
    task_status: str
    pending: list[tuple[str, str]]
    final_answer: str


def extract_model_names(question: str) -> list[str]:
    """Extract quoted filenames atomically, then bounded unquoted names.

    Unquoted multiword names are inherently ambiguous; strip common request
    prefixes and prefer quoted names for unusual filenames.
    """
    found = []
    # Keep quoted spans atomic: never parse a second suffix inside them.
    quoted = r'「([^」]+)」|『([^』]+)』|“([^”]+)”|"([^"\n]+)"|`([^`]+)`'
    def take_quote(m):
        value = next(g for g in m.groups() if g is not None).strip()
        if value.lower().endswith('.slx'):
            found.append((m.start(), value))
        return ';' * len(m.group())
    rest = re.sub(quoted, take_quote, question)
    # ASCII names with internal spaces, bounded by punctuation or CJK prose.
    # Strip common English request words, not arbitrary filename components.
    ascii_name = r'(?<![\w.])[A-Za-z0-9_./\\:\-]+(?:[ \t]+[A-Za-z0-9_./\\:\-]+)*?\.slx(?![A-Za-z0-9_])'
    prefixes = re.compile(r'^(?:(?:please|can|could|would|you|is|are|does|do|check|confirm|verify|whether|tell|me|if|know|find|out|and|or|then|simulate|run|the|model|file)\s+)+', re.I)
    # Mask connectors used between Chinese filenames; preserve positions.
    rest = re.sub(r'以及|並且|與|和|及(?=\s)', lambda m: ';' * len(m.group()), rest)
    for m in re.finditer(ascii_name, rest, re.I):
        value = prefixes.sub('', m.group()).strip()
        if value:
            found.append((m.start(), value))
    # Unquoted CJK names immediately before the extension. Remove recognizable
    # request prefixes; other ambiguous names should be quoted by the user.
    for m in re.finditer(r'[\u3400-\u9fff]+\.slx(?![A-Za-z0-9_])', rest, re.I):
        value = re.sub(r'^(?:請幫我|請|逐一|檢查|確認|查詢|驗證|模型|是否|有)+', '', m.group())
        if value and value.lower() != '.slx':
            found.append((m.start(), value))
    return list(dict.fromkeys(name for _, name in sorted(found)))


def plan_node(state: AgentState):
    """A4: conservative allow-listed planning; ambiguous intent fails closed."""
    question = next(m['content'] for m in reversed(state['messages']) if m['role'] == 'user')
    # Separate operational prohibitions from positive clauses. Quoted filenames
    # remain atomic when extracted; unsupported phrasings still require clarification.
    neg = r'(?:不要|不用|無須|不必|禁止|別|請勿|不准)'
    en_neg = r"(?:do not|don't|never|no need to|must not)"
    list_verb = r'(?:列出|列舉|列一下|清單|列表)'
    check_verb = r'(?:查詢|檢查|確認|驗證)'
    boundary = r'[^，。；！？,;!?\n]*'
    no_tool = bool(re.search(
        rf'{neg}\s*(?:使用|呼叫|調用)?\s*(?:任何)?\s*工具|'
        rf'{neg}\s*{check_verb}\s*(?:任何|所有|全部)(?:的)?(?:模型|檔案|文件)|'
        r'不使用工具|without (?:using|calling) (?:any )?tools|'
        rf"{en_neg}\s+(?:use|call)\s+(?:any\s+)?tools|"
        rf"{en_neg}\s+(?:check|query|inspect)\s+any\s+(?:model|file)",
        question, re.I))
    list_negative = rf'{neg}\s*(?:使用)?[^，。；！？,;!?\n]{{0,12}}?{list_verb}{boundary}|{en_neg}\s+(?:list|enumerate|show|display)\b{boundary}'
    forbid_list = bool(re.search(list_negative, question, re.I))
    # Mask the negative list clause only up to an explicit positive connector.
    stop = r'(?=，|。|；|！|？|,|;|!|\?|\n|但|而是|只(?:要|需|確認|檢查|查詢)|\bbut\b|\binstead\b|$)'
    list_clause = rf'(?:{neg}\s*(?:使用)?[^，。；！？,;!?\n]{{0,12}}?{list_verb}|{en_neg}\s+(?:list|enumerate|show|display)\b).*?{stop}'
    positive = re.sub(list_clause, ' ', question, flags=re.I)
    # Named exclusions are always removed from the allow-list, even if repeated.
    excluded = set()
    check_clause = rf'(?:{neg}\s*(?:再|另外|額外)?\s*{check_verb}|{en_neg}\s+(?:check|query|inspect|verify|confirm)\b)(?P<target>.*?){stop}'
    def exclude(m):
        excluded.update(extract_model_names(m.group("target")))
        return ' '
    positive = re.sub(check_clause, exclude, positive, flags=re.I)
    names = [n for n in extract_model_names(positive) if n.casefold() not in {x.casefold() for x in excluded}]
    wants_list = bool(re.search(
        r'列出|列舉|列一下|列給我|清單|列表|有哪些|'
        r'\b(?:list|enumerate)\b|'
        r'\b(?:show|display|give|what|which)\b.{0,60}\b(?:models?|files?)\b',
        positive, re.I)) and not forbid_list
    wants_check = bool(re.search(
        r'檢查|確認|查詢|驗證|是否存在|存不存在|找得到|有沒有|'
        r'\b(?:check|confirm|verify|exist\w*|available|there|present)\b|'
        r'(?:手上|目前|系統|專案).{0,8}有',
        positive, re.I))
    if wants_list and not names:
        wants_check = False
    # "simulation models" is not a request to execute a simulation.
    unsupported = bool(re.search(
        r'執行.{0,12}模擬|重新模擬|(?:幫我|請|開始|進行|跑)\s*模擬|'
        r'切換.{0,12}(?:Scenario|情境|場景)|'
        r'\bsimulat(?:e|es|ed|ing)\b|\b(?:run|execute|perform)\b.{0,30}\bsimulations?\b|'
        r'\b(?:simulation results?|simulation outputs?|yaw rate|steering angle|vehicle velocity)\b',
        positive, re.I))
    required = []
    if wants_list and not no_tool:
        required.append((LIST, ''))
    if wants_check and not no_tool:
        required.extend((CHECK, n) for n in names)
    needs_name = wants_check and not names and not wants_list and not no_tool and not unsupported
    print(f'[Task Plan] {required}; unsupported={unsupported}; no_tool={no_tool}; forbid_list={forbid_list}; needs_name={needs_name}')
    if excluded:
        print(f'[Scope Plan] excluded_names={sorted(excluded)}')
    return dict(required_checks=required, observations=[], tool_attempts=0,
                retry_count=0, cache_hits=0, unsupported=unsupported,
                no_tool=no_tool, needs_name=needs_name, forbid_list=forbid_list,
                api_error='', task_status='RUNNING', pending=required)


def route_plan(state: AgentState):
    # Unrecognized intent no longer grants the LLM an unrestricted tool scope.
    if state['no_tool'] or state['needs_name'] or not state['required_checks']:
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
            (key not in state['required_checks']))
        if forbidden:
            result = {'status': 'error', 'message': '工具呼叫不在已確認的任務範圍內'}
            print(f'[Scope Guard] rejected {key}')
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
        lines.append('請提供要檢查的模型名稱（完整 .slx 檔名）；目前尚未執行查詢。')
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
            lines.append('目前可用的 Simulink 模型：' + ('、'.join(f'`{x}`' for x in models) if models else '目前沒有找到 Simulink 模型') + '。')
        elif name == CHECK:
            lines.append(f'`{model}`：{"存在" if result.get("exists") is True else "不存在"}。')
    if state['pending'] and not state['no_tool']:
        lines.append('以下任務未完成，尚無工具證據：' + '、'.join(k[1] or '模型清單' for k in state['pending']) + '。')
    if state['api_error']:
        lines.append(f'LM Studio API 呼叫失敗（{state["api_error"]}），請確認 Server、IP 及 Port。')
    if state['unsupported']:
        lines.append('目前尚未支援真正的 MATLAB/Simulink 模擬、Scenario 切換或訊號數值擷取，因此無法提供實際模擬結果。')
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
