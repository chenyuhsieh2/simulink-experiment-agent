"""Read-only paired v4.1 verification. No LLM or model execution."""
import argparse,csv,json
from pathlib import Path
import assignment4_v41_benchmark as b

def need(ok,msg):
    if not ok:raise ValueError(msg)
def audit(run,root):
    meta=json.loads((run/'metadata.json').read_text(encoding='utf-8'))
    suite=meta['suite'];dataset=root/'evaluation'/f'assignment4_v41_{suite}.json'
    cases=json.loads(dataset.read_text(encoding='utf-8'))
    need(meta['run_id']==run.name and not meta['subset'] and meta['repeat']==2 and meta['case_count']==len(cases),'not full run')
    host=meta['host_metadata']
    need(host and 'google/gemma-4-e4b' in host['loaded_model_ids'] and host['local_model_sha256'].lower()==meta['source_model_sha256'],'host metadata model/source mismatch')
    need(host['image_v40_id']!=host['image_v41_id'],'source image IDs equal')
    need(meta['dataset_sha256']==b.digest(dataset) and cases==json.loads((run/'dataset.json').read_text(encoding='utf-8')),'dataset mismatch')
    need(meta['evaluator_sha256']==b.digest(Path(b.__file__)),'evaluator SHA mismatch')
    for v,r in [('V40',root/'evaluation/baselines/a4_v40'),('V41',root)]:
        for f in ('agent.py','tools.py'):
            need(meta['source_sha256'][v][f]==b.digest(r/f),f'{v}/{f} SHA mismatch')
    need(meta['source_sha256']['V40']['tools.py']==meta['source_sha256']['V41']['tools.py'],'tools differ')
    schedule=json.loads((run/'schedule.json').read_text(encoding='utf-8'))
    need(schedule==b.schedule(cases,2,meta['seed']),'schedule mismatch')
    first={(r['block'],r['case_id']):r['variant'] for r in schedule if r['within_pair']==1}
    need(all(first[1,c['id']]!=first[2,c['id']] for c in cases),'case order not reversed')
    rows=[json.loads(x) for x in (run/'results.jsonl').read_text(encoding='utf-8').splitlines()]
    with (run/'results.csv').open(encoding='utf-8-sig',newline='') as f:csv_rows=list(csv.DictReader(f))
    need(len(rows)==len(csv_rows)==len(schedule)==4*len(cases),'incomplete measured rows')
    byid={c['id']:c for c in cases}
    for i,(r,record,seq) in enumerate(zip(rows,csv_rows,schedule),1):
        need(r['sequence']==i and all(r[k]==v for k,v in seq.items()),f'row {i} ordering')
        need(all(('' if r.get(k) is None else str(r[k]))==v for k,v in record.items()),f'row {i} CSV mismatch')
        c=byid[r['case_id']]
        need(all(r[k]==c[k] for k in ('prompt','fixture','expected_status','expected_observations')),f'row {i} case mismatch')
        name=f'b{r["block"]}_p{r["pair"]:02}_{c["id"]}_{r["variant"]}.log'
        need(r['log_path']==name,f'row {i} name mismatch')
        log=(run/name).read_text(encoding='utf-8')
        header=f"Prompt: {c['prompt']}\nFixture: {c['fixture']}\n\n"
        need(log.startswith(header),f'row {i} log header')
        trace=log[len(header):]
        o,a,s,m=b.parse(trace)
        need(o==r['observations'] and a==r['final_answer'] and s==r['actual_status'],f'row {i} trace mismatch')
        need(all(r.get(k)==v for k,v in m.items()),f'row {i} metrics mismatch')
        grade,reasons=b.grade(c,o,a,s,m,r['exit_code'],r['timed_out'],trace)
        need(grade==r['auto_grade'] and ';'.join(reasons)==r['failure_reasons'],f'row {i} grade mismatch')
    warm=dict(expected_status='COMPLETED',expected_observations=[dict(status='success',model=b.MODEL,exists=True)],
              required_answer_fragments=[f'`{b.MODEL}`：存在。'],forbidden_answer_fragments=[],expected_zero_llm=False,
              expected_answer_lines=[[f'`{b.MODEL}`：存在。']],expected_trace_forbidden=[])
    for block in (1,2):
        for v in b.VARIANTS:
            base=run/f'warmup_b{block}_{v}'
            r=json.loads(base.with_suffix('.json').read_text(encoding='utf-8'))
            o,a,s,m=b.parse(base.with_suffix('.log').read_text(encoding='utf-8'))
            need(o==r['observations'] and a==r['final_answer'] and s==r['actual_status'] and all(r.get(k)==val for k,val in m.items()),'warmup mismatch')
            g,why=b.grade(warm,o,a,s,m,r['exit_code'],r['timed_out'])
            need(g==r['auto_grade']=='PASS','warmup failed')
    summary=b.summarize(rows)
    need(summary==json.loads((run/'summary.json').read_text(encoding='utf-8')),'summary JSON mismatch')
    with (run/'summary.csv').open(encoding='utf-8-sig',newline='') as f:rs=list(csv.DictReader(f))
    need(len(rs)==2 and all(all(('' if x[k] is None else str(x[k]))==v for k,v in rec.items()) for x,rec in zip(summary,rs)),'summary CSV mismatch')
    print(f'PASS: {suite}: {len(rows)} rows/logs, source/dataset/evaluator hashes, exact per-case counterbalance, grading, CSV/JSONL, 4 warmups, 2 summaries.')
    for x in summary:print(json.dumps(x,ensure_ascii=False))
    return rows
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',type=Path,required=True);p.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1]);a=p.parse_args();audit(a.run,a.root)
