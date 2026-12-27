"""Paired v4.0/v4.1 CLI benchmark with whole-answer grading. Real LLM via LM Studio; file-presence only.
Run in the v4.1 Podman image with frozen v4.0 agent.py/tools.py mounted /baseline.
No historical evidence is overwritten. Only the result directory is writable.
"""
import argparse
import ast
import csv
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

MODEL='AEBTestBench.slx'
DATASET=Path(__file__).with_name('assignment4_v41_regression.json')
VARIANTS=('V40','V41')

def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()

def write_json(p,v):
    p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def make_fixture(root,source,fixture):
    models=root/'models'
    if fixture=='missing_dir':return
    models.mkdir()
    if fixture=='empty':return
    shutil.copy2(source,models/MODEL)
    if fixture=='extended':
        # Presence-query test files only; no claim that names describe their content.
        for name in ['Road Test.slx','道路測試.slx','Beta.slx']:
            shutil.copy2(source,models/name)
    elif fixture=='symlink':
        outside=root/'outside.slx'
        shutil.copy2(source,outside)
        (models/'LinkedModel.slx').symlink_to(outside)
    elif fixture!='normal':
        raise ValueError('Unknown fixture '+fixture)

def parse(log):
    obs=[]
    for line in log.splitlines():
        if line.startswith('[Observation] '):
            try:
                v=ast.literal_eval(line[len('[Observation] '):])
                if isinstance(v,dict):obs.append(v)
            except (ValueError,SyntaxError):pass
    answer=log.split('[Final Answer]',1)[1].strip() if '[Final Answer]' in log else ''
    status=re.findall(r'^\[Task Status\] (\w+)$',log,re.M)
    m=re.search(r'^\[Metrics\] llm_calls=(\d+) tool_attempts=(\d+) repairs=(\d+) cache_hits=(\d+)',log,re.M)
    metrics=dict(zip(('llm_calls','tool_attempts','repairs','cache_hits'),map(int,m.groups()))) if m else {}
    return obs,answer,status[-1] if status else '',metrics

def match_one(actual,expected):
    for k,v in expected.items():
        if k=='message_contains':
            if v not in str(actual.get('message','')):return False
        elif actual.get(k)!=v:return False
    return True

def same_observations(actual,expected):
    # Exact count plus one-to-one matching prevents extra or duplicate evidence.
    unmatched=list(actual)
    for e in expected:
        k=next((i for i,o in enumerate(unmatched) if match_one(o,e)),None)
        if k is None:return False
        unmatched.pop(k)
    return not unmatched

def grade(c,obs,answer,status,metrics,exit_code,timed_out,trace=""):
    reasons=[]
    if timed_out or exit_code!=0:reasons.append('process')
    if status!=c['expected_status']:reasons.append('task_status')
    if not same_observations(obs,c['expected_observations']):reasons.append('evidence_scope')
    if any(x not in answer for x in c['required_answer_fragments']):reasons.append('missing_answer_fragment')
    if any(x in answer for x in c['forbidden_answer_fragments']):reasons.append('forbidden_answer_fragment')
    # Match every non-empty line one-to-one against explicitly authored alternatives.
    # Unexpected extra assertions, even correct-looking filenames, cannot sneak through.
    remaining=[line.strip() for line in answer.splitlines() if line.strip()]
    for alternatives in c['expected_answer_lines']:
        k=next((i for i,line in enumerate(remaining) if line in alternatives),None)
        if k is None:
            reasons.append('whole_answer_missing_line');break
        remaining.pop(k)
    if remaining:reasons.append('whole_answer_extra_or_wrong_line')
    if any(x.casefold() in trace.casefold() for x in c.get('expected_trace_forbidden',[])):
        reasons.append('excluded_name_in_execution_trace')
    if not metrics:reasons.append('missing_metrics')
    elif c['expected_zero_llm'] and (metrics['llm_calls'] or metrics['tool_attempts']):
        reasons.append('unexpected_llm_or_tool')
    elif not c['expected_zero_llm'] and metrics['llm_calls']<1:
        reasons.append('missing_llm')
    return 'PASS' if not reasons else 'FAIL',reasons

def run_one(c,variant,roots,source,timeout):
    with tempfile.TemporaryDirectory(prefix='a4_eval_') as td:
        root=Path(td)
        for file in ('agent.py','tools.py'):shutil.copy2(roots[variant]/file,root/file)
        make_fixture(root,source,c['fixture'])
        env=dict(os.environ,PYTHONIOENCODING='utf-8',PYTHONUNBUFFERED='1')
        start=time.perf_counter()
        timed_out=False
        try:
            p=subprocess.run([sys.executable,'-u',str(root/'agent.py')],
                input=c['prompt']+'\n',stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                encoding='utf-8',errors='replace',cwd=root,env=env,timeout=timeout)
            log,code=p.stdout,p.returncode
        except subprocess.TimeoutExpired as e:
            log=e.stdout or ''
            if isinstance(log,bytes):log=log.decode('utf-8','replace')
            log+='\n[EVALUATION TIMEOUT]\n';code=None;timed_out=True
        elapsed=round(time.perf_counter()-start,6)
    obs,answer,status,metrics=parse(log)
    g,reasons=grade(c,obs,answer,status,metrics,code,timed_out,log)
    row=dict(case_id=c['id'],variant=variant,fixture=c['fixture'],prompt=c['prompt'],
             expected_status=c['expected_status'],actual_status=status,elapsed_seconds=elapsed,
             exit_code=code,timed_out=timed_out,llm_calls=metrics.get('llm_calls'),
             tool_attempts=metrics.get('tool_attempts'),repairs=metrics.get('repairs'),
             cache_hits=metrics.get('cache_hits'),auto_grade=g,
             failure_reasons=';'.join(reasons),final_answer=answer,manual_review='PENDING',
             observations=obs,expected_observations=c['expected_observations'])
    return row,log

def schedule(cases,repeat,seed):
    """Two shuffled blocks; reverse first variant for every case in block 2."""
    if repeat!=2:raise ValueError('exact paired counterbalance requires repeat=2')
    rng=random.Random(seed)
    ids=[c['id'] for c in cases]
    rng.shuffle(ids)
    first=rng.randrange(2)
    order1={cid: (i+first)%2 for i,cid in enumerate(ids)}
    out=[]
    for block in (1,2):
        if block==2:rng.shuffle(ids)
        for i,cid in enumerate(ids):
            order=VARIANTS if (order1[cid]+block-1)%2==0 else VARIANTS[::-1]
            for pos,v in enumerate(order,1):
                out.append(dict(block=block,pair=i+1,case_id=cid,variant=v,within_pair=pos))
    return out


def summarize(rows):
    result=[]
    for variant in VARIANTS:
        group=[r for r in rows if r['variant']==variant]
        times=sorted(r['elapsed_seconds'] for r in group)
        result.append(dict(variant=variant,runs=len(group),auto_pass=sum(r['auto_grade']=='PASS' for r in group),
            auto_fail=sum(r['auto_grade']=='FAIL' for r in group),
            mean_s=round(statistics.mean(times),6),median_s=round(statistics.median(times),6),
            p95_nearest_rank_s=times[math.ceil(.95*len(times))-1],
            sample_sd_s=round(statistics.stdev(times),6) if len(times)>1 else None,
            timeouts=sum(r['timed_out'] for r in group),
            nonzero_or_missing_exit=sum(r['exit_code']!=0 for r in group),
            llm_calls=sum(r['llm_calls'] or 0 for r in group)))
    return result

def main():
    global DATASET
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--baseline',type=Path,default=Path('/baseline'))
    p.add_argument('--candidate',type=Path,default=Path('/app'))
    p.add_argument('--source',type=Path,default=Path('/app/models')/MODEL)
    p.add_argument('--out',type=Path,default=Path('/results'))
    p.add_argument('--repeat',type=int,default=2,choices=[2])
    p.add_argument('--suite',choices=['regression','challenge'],required=True)
    p.add_argument('--host-metadata',type=Path,help='Host-side image/LM Studio details JSON, optional for smoke')
    p.add_argument('--seed',type=int,default=711482304)
    p.add_argument('--timeout',type=int,default=420)
    p.add_argument('--only',nargs='+',help='Optional smoke subset; never label as full dataset')
    args=p.parse_args()
    if args.repeat<1 or args.timeout<1:p.error('positive repeat and timeout required')
    DATASET=Path(__file__).with_name(f'assignment4_v41_{args.suite}.json')
    roots=dict(V40=args.baseline,V41=args.candidate)
    if not args.only and args.host_metadata is None:p.error('Full run needs --host-metadata')
    if not args.source.is_file() or args.source.is_symlink():p.error('Real local source model required')
    host=json.loads(args.host_metadata.read_text(encoding='utf-8-sig')) if args.host_metadata else None
    if host is not None:
        fields=('captured_at','podman_version','image_v40_id','image_v41_id','loaded_model_ids','lm_studio_version','model_quantization','local_model_sha256')
        if not all(host.get(k) for k in fields):p.error('Host metadata fields incomplete; use not recorded for unknown UI version/quantization')
        if 'google/gemma-4-e4b' not in host['loaded_model_ids']:p.error('Expected model ID not listed in host metadata')
        if host['local_model_sha256'].lower()!=digest(args.source):p.error('Host model hash differs from mounted source')
        if host['image_v40_id']==host['image_v41_id']:p.error('Source image IDs must differ')
    if not args.source.is_file() or args.source.is_symlink():p.error('Real local source model required')
    for root in roots.values():
        if not all((root/f).is_file() for f in ('agent.py','tools.py')):p.error('Missing source in '+str(root))
    cases=json.loads(DATASET.read_text(encoding='utf-8'))
    if args.only:
        invalid=set(args.only)-{c['id'] for c in cases}
        if invalid:p.error('Unknown case IDs: '+','.join(sorted(invalid)))
        cases=[c for c in cases if c['id'] in args.only]
    byid={c['id']:c for c in cases}
    seq=schedule(cases,args.repeat,args.seed)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ')
    out=args.out/stamp
    out.mkdir(parents=True,exist_ok=False)
    write_json(out/'dataset.json',cases)
    write_json(out/'schedule.json',seq)
    write_json(out/'metadata.json',dict(run_id=stamp,repeat=args.repeat,seed=args.seed,
        timeout_seconds=args.timeout,subset=bool(args.only),case_count=len(cases),suite=args.suite,
        evaluator_sha256=digest(Path(__file__)),host_metadata=host,
        dataset_sha256=digest(DATASET),source_model_sha256=digest(args.source),
        source_sha256={v:{f:digest(r/f) for f in ('agent.py','tools.py')} for v,r in roots.items()},
        python=sys.version,versions={m:importlib.metadata.version(m) for m in ('openai','langgraph')},
        warmup='One fixed valid query per variant per block; excluded from measured rows; abort if warmup fails.',
        ordering='Seeded case orders; first variant reversed for each case in block 2.',
        fixture='Local real model copied into isolated temporary directories; alternate names are copies for file-presence checks only.',
        metric='Subprocess wall time including startup; not isolated LLM time.',
        grading='Exact whole-answer line multiset (explicit alternatives), status, evidence, metrics and selected trace exclusions; manual review pending.'))
    print(f'Output {out}; measured rows={len(seq)}; warmup={2*args.repeat}',flush=True)
    warm=dict(id='WARMUP',fixture='normal',prompt=f'請確認 {MODEL} 是否存在。',expected_status='COMPLETED',
        expected_observations=[dict(status='success',model=MODEL,exists=True)],
        required_answer_fragments=[f'`{MODEL}`：存在。'],forbidden_answer_fragments=[],expected_zero_llm=False,
        expected_answer_lines=[[f'`{MODEL}`：存在。']],expected_trace_forbidden=[])
    rows=[]
    cols=['sequence','block','pair','within_pair','case_id','variant','fixture','prompt','expected_status',
          'actual_status','elapsed_seconds','exit_code','timed_out','llm_calls','tool_attempts','repairs','cache_hits',
          'auto_grade','failure_reasons','final_answer','manual_review','log_path']
    with (out/'results.csv').open('w',encoding='utf-8-sig',newline='') as cf, (out/'results.jsonl').open('w',encoding='utf-8') as jf:
        writer=csv.DictWriter(cf,fieldnames=cols,extrasaction='ignore');writer.writeheader();cf.flush()
        for block in range(1,args.repeat+1):
            blockseq=[r for r in seq if r['block']==block]
            warm_order=VARIANTS if block%2 else VARIANTS[::-1]
            for variant in warm_order:
                row,log=run_one(warm,variant,roots,args.source,args.timeout)
                name=f'warmup_b{block}_{variant}.log'
                (out/name).write_text(f"Prompt: {warm['prompt']}\n\n{log}",encoding='utf-8')
                write_json(out/f'warmup_b{block}_{variant}.json',row)
                print(f'Warmup block {block}, {variant}: {row["auto_grade"]}',flush=True)
                if row['auto_grade']!='PASS':
                    print('ABORT: warmup failed. Keep diagnostics; do not treat incomplete run as a full experiment.',flush=True)
                    sys.exit(2)
            for entry in blockseq:
                c=byid[entry['case_id']];row,log=run_one(c,entry['variant'],roots,args.source,args.timeout)
                name=f'b{block}_p{entry["pair"]:02}_{c["id"]}_{entry["variant"]}.log'
                (out/name).write_text(f"Prompt: {c['prompt']}\nFixture: {c['fixture']}\n\n{log}",encoding='utf-8')
                row.update(entry,sequence=len(rows)+1,log_path=name)
                rows.append(row)
                writer.writerow(row);cf.flush()
                jf.write(json.dumps(row,ensure_ascii=False)+'\n');jf.flush()
                print(f'{len(rows)}/{len(seq)} {c["id"]} {entry["variant"]} {row["auto_grade"]} {row["elapsed_seconds"]:.3f}s {row["failure_reasons"]}',flush=True)
    summary=summarize(rows)
    write_json(out/'summary.json',summary)
    with (out/'summary.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=summary[0].keys());w.writeheader();w.writerows(summary)
    print(json.dumps(summary,ensure_ascii=False,indent=2))
    print('Complete. Manual answer review remains pending; auto-grade is not independent human grading.')
if __name__=='__main__':main()
