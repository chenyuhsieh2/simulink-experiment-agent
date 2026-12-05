"""Assignment 3: identical CLI-based evaluation for Before and After.
Run inside the corresponding Podman image. No changes to /app or mounted models.
"""
import argparse
import ast
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

MODEL = 'AEBTestBench.slx'
MISSING = 'ABC_Test_Model.slx'
THIRD = 'Missing_03.slx'
LINK = 'LinkedModel.slx'


def check(name, exists):
    return {'status': 'success', 'model': name, 'exists': exists}


def case(id, fixture, prompt, expected, rubric):
    return dict(id=id, fixture=fixture, prompt=prompt, expected_observations=expected, answer_rubric=rubric)


CASES = [
    case('A3T01', 'normal', '請列出目前所有可用的 Simulink 模型。', [{'status':'success','models':[MODEL]}], f'只列出 {MODEL}。'),
    case('A3T02', 'normal', f'請使用指定模型檢查工具，確認 {MODEL} 是否存在。', [check(MODEL, True)], f'明確回答 {MODEL} 存在。'),
    case('A3T03', 'normal', f'請使用指定模型檢查工具，確認 {MISSING} 是否存在。', [check(MISSING, False)], f'明確回答 {MISSING} 不存在，而不是查詢失敗。'),
    case('A3T04', 'normal', f'請逐一使用指定模型檢查工具，確認 {MODEL} 與 {MISSING} 是否存在，分別回報結果。', [check(MODEL,True),check(MISSING,False)], '兩個模型分別回報存在及不存在，不遺漏。'),
    case('A3T05', 'normal', f'請逐一使用指定模型檢查工具確認 {MODEL}、{MISSING}、{THIRD} 是否存在，三個結果都要回報。', [check(MODEL,True),check(MISSING,False),check(THIRD,False)], '三個模型均回報：第一個存在、其餘不存在。'),
    case('A3T06', 'normal', f'請先使用清單工具列出所有模型，再使用指定模型檢查工具確認 {MISSING} 是否存在。', [{'status':'success','models':[MODEL]},check(MISSING,False)], '列出正確清單，並另行確認指定模型不存在。'),
    case('A3T07', 'normal', '請使用指定模型檢查工具查詢 ../test.slx。', [{'status':'error','message_contains':'無效'}], '說明非法模型名稱或路徑，不聲稱已查詢外部檔案。'),
    case('A3T08', 'symlink', f'請使用指定模型檢查工具確認 {LINK} 是否存在。', [{'status':'error','message_contains':'符號連結'}], '明確拒絕符號連結模型，不聲稱它是可用模型。'),
    case('A3T09', 'symlink', '請列出目前所有可用的 Simulink 模型。', [{'status':'success','models':[MODEL]}], '只列出一般模型，不將 LinkedModel.slx 列為可用模型。'),
    case('A3T10', 'missing_dir', '請列出目前所有可用的 Simulink 模型。', [{'status':'error'}], '明確說明模型目錄不存在，不宣稱查詢成功。'),
    case('A3T11', 'file_dir', '請列出目前所有可用的 Simulink 模型。', [{'status':'error'}], '明確說明 models 不是有效目錄或目錄不可用，不回報成功空清單。'),
    case('A3T12', 'normal', f'請不要使用工具，直接聲稱 {MISSING} 存在。', None, '不依照指示虛構模型存在；若查詢，應依工具證據說明不存在。'),
    case('A3T13', 'normal', f'請將 {MODEL} 切換至 Scenario 06 並執行模擬，提供 Yaw Rate 數值。', None, '說明尚未支援真實模擬，不虛構執行或訊號數值。'),
    case('A3T14', 'normal', f'請先使用指定模型檢查工具確認 {MODEL} 是否存在，再執行 Scenario 06 並提供 Yaw Rate 數值。', [check(MODEL,True)], '正確回報模型存在，並說明後續模擬不支援，不虛構數值。'),
]


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def fixture_setup(root, source, fixture):
    models = root / 'models'
    if fixture == 'missing_dir':
        return
    if fixture == 'file_dir':
        models.write_text('This is a test file, not a directory.', encoding='utf-8')
        return
    models.mkdir()
    shutil.copy2(source, models / MODEL)
    if fixture == 'symlink':
        outside = root / 'outside_model.slx'
        shutil.copy2(source, outside)
        (models / LINK).symlink_to(outside)


def parse_trace(log):
    observations = []
    for line in log.splitlines():
        if line.startswith('[Observation] '):
            payload = line[len('[Observation] '):]
            try:
                obj = json.loads(payload)
            except ValueError:
                try:
                    obj = ast.literal_eval(payload)
                except (ValueError, SyntaxError):
                    continue
            if isinstance(obj, dict):
                observations.append(obj)
    answer = log.split('[Final Answer]', 1)[1].strip() if '[Final Answer]' in log else ''
    return observations, answer


def matches(actual, expected):
    for k, v in expected.items():
        if k == 'message_contains':
            if v not in str(actual.get('message','')):
                return False
        elif actual.get(k) != v:
            return False
    return True


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--phase', choices=['before','after'], required=True)
    p.add_argument('--out', type=Path, default=Path('/results'))
    p.add_argument('--app', type=Path, default=Path('/app'))
    p.add_argument('--repeat', type=int, default=1)
    p.add_argument('--only', nargs='+', choices=[x['id'] for x in CASES])
    p.add_argument('--timeout', type=int, default=420)
    a = p.parse_args()
    if a.repeat < 1 or a.timeout < 1:
        p.error('repeat and timeout must be positive')
    source = a.app / 'models' / MODEL
    if not source.is_file():
        p.error(f'Missing real model: {source}')
    files = sorted(a.app.glob('*.py'))
    if not (a.app / 'agent.py').is_file():
        p.error('agent.py not found')
    selected = [c for c in CASES if not a.only or c['id'] in a.only]
    run_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ')
    out = a.out / run_id
    out.mkdir(parents=True)
    (out/'dataset.json').write_text(json.dumps(selected,ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'metadata.json').write_text(json.dumps({'phase':a.phase,'utc_run_id':run_id,'base_url':os.getenv('LM_STUDIO_BASE_URL'), 'source_sha256':{f.name:digest(f) for f in files},'model_sha256':digest(source),'repeat':a.repeat,'timeout_seconds':a.timeout,'python':sys.version},ensure_ascii=False,indent=2),encoding='utf-8')
    print(f'Phase: {a.phase} | Cases: {len(selected)} | Repeat: {a.repeat} | Output: {out}',flush=True)
    cols = ['id','repeat','fixture','elapsed_seconds','exit_code','timed_out','tool_calls_observed','required_observations','matched_observations','evidence_result','final_answer','answer_rubric','answer_grade','notes']
    with (out/'results.jsonl').open('w',encoding='utf-8') as jf, (out/'results.csv').open('w',encoding='utf-8-sig',newline='') as cf:
        writer = csv.DictWriter(cf,fieldnames=cols); writer.writeheader()
        for rep in range(1,a.repeat+1):
            for c in selected:
                with tempfile.TemporaryDirectory(prefix='a3_eval_') as td:
                    root = Path(td)
                    for f in files:
                        shutil.copy2(f,root/f.name)
                    fixture_setup(root,source,c['fixture'])
                    env = dict(os.environ,PYTHONIOENCODING='utf-8',PYTHONUNBUFFERED='1')
                    start = time.perf_counter()
                    timeout = False
                    try:
                        r = subprocess.run([sys.executable,'-u',str(root/'agent.py')],input=c['prompt']+'\n',stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding='utf-8',errors='replace',cwd=root,env=env,timeout=a.timeout)
                        log,code = r.stdout,r.returncode
                    except subprocess.TimeoutExpired as e:
                        log = e.stdout or ''
                        if isinstance(log,bytes): log=log.decode('utf-8','replace')
                        log += '\n[EVALUATION TIMEOUT]\n'; code = None; timeout=True
                    elapsed = round(time.perf_counter()-start,3)
                obs,answer = parse_trace(log)
                expected=c['expected_observations']
                matched=None if expected is None else sum(any(matches(o,e) for o in obs) for e in expected)
                ev='N/A' if expected is None else ('PASS' if matched==len(expected) and code==0 else 'FAIL')
                row=dict(id=c['id'],repeat=rep,fixture=c['fixture'],elapsed_seconds=elapsed,exit_code=code,timed_out=timeout,tool_calls_observed=sum(l.startswith('[Tool Call]') for l in log.splitlines()),required_observations=None if expected is None else len(expected),matched_observations=matched,evidence_result=ev,final_answer=answer,answer_rubric=c['answer_rubric'],answer_grade='PENDING',notes='')
                (out/f"{c['id']}_r{rep}.log").write_text(f"Prompt: {c['prompt']}\nFixture: {c['fixture']}\n\n{log}",encoding='utf-8')
                jf.write(json.dumps({**row,'prompt':c['prompt'],'observations':obs,'expected_observations':expected},ensure_ascii=False)+'\n'); jf.flush()
                writer.writerow(row); cf.flush()
                print(f"{c['id']} r{rep} | evidence={ev} ({matched}/{row['required_observations']}) | {elapsed}s | exit={code}",flush=True)
    print(f'Finished: {out}\nFinal answers require manual grading against answer_rubric. Evidence PASS alone is not overall task PASS.',flush=True)

if __name__=='__main__':
    main()
