"""Read-only A4 experiment consistency audit. No LLM inference or regrading by humans."""
import argparse
import collections
import csv
import json
from pathlib import Path
import statistics
import sys

import assignment4_benchmark as b


def need(condition, message):
    if not condition:
        raise ValueError(message)


def audit(run, candidate, baseline=None):
    meta=json.loads((run/'metadata.json').read_text(encoding='utf-8'))
    rows=[json.loads(x) for x in (run/'results.jsonl').read_text(encoding='utf-8').splitlines()]
    cases=json.loads((run/'dataset.json').read_text(encoding='utf-8'))
    stored_schedule=json.loads((run/'schedule.json').read_text(encoding='utf-8'))
    need(meta['run_id']==run.name,'run ID mismatch')
    need(not meta['subset'] and len(cases)==20 and meta['repeat']==2,'not the full delivered run')
    need(len(rows)==80 and len(stored_schedule)==80,'missing measured rows')
    need(b.digest(candidate/'evaluation/assignment4_dataset.json')==meta['dataset_sha256'],'dataset SHA mismatch')
    need(json.loads((candidate/'evaluation/assignment4_dataset.json').read_text(encoding='utf-8'))==cases,'dataset content mismatch')
    for label,root in [('A4',candidate),('A3',baseline)]:
        if root is None:continue
        for f in ('agent.py','tools.py'):
            need(b.digest(root/f)==meta['source_sha256'][label][f],f'{label}/{f} SHA mismatch (check Git line endings)')
    need(meta['source_sha256']['A3']['tools.py']==meta['source_sha256']['A4']['tools.py'],'tool versions differ')
    need(b.schedule(cases,meta['repeat'],meta['seed'])==stored_schedule,'schedule regeneration mismatch')
    case_by_id={x['id']:x for x in cases}
    with (run/'results.csv').open(encoding='utf-8-sig',newline='') as f:
        csv_rows=list(csv.DictReader(f))
    need(len(csv_rows)==len(rows),'CSV length mismatch')
    counts=collections.Counter()
    for i,(row,expected,record) in enumerate(zip(rows,stored_schedule,csv_rows),1):
        need(row['sequence']==i and all(row[k]==v for k,v in expected.items()),f'row {i} order')
        need(all(('' if row.get(k) is None else str(row[k]))==v for k,v in record.items()),f'row {i}: CSV/JSONL')
        c=case_by_id[row['case_id']]
        need(row['prompt']==c['prompt'] and row['fixture']==c['fixture'] and row['expected_status']==c['expected_status'] and row['expected_observations']==c['expected_observations'],f'row {i} case content')
        name=f"b{row['block']}_p{row['pair']:02}_{row['case_id']}_{row['variant']}.log"
        need(row['log_path']==name,f'row {i} log name')
        log=(run/name).read_text(encoding='utf-8')
        need(log.startswith(f"Prompt: {c['prompt']}\nFixture: {c['fixture']}\n\n"),f'row {i} log header')
        o,answer,status,metrics=b.parse(log)
        need(o==row['observations'] and answer==row['final_answer'] and status==row['actual_status'],f'row {i} log trace')
        need(all(row.get(k)==v for k,v in metrics.items()),f'row {i} metrics')
        grade,reasons=b.grade(c,o,answer,status,metrics,row['exit_code'],row['timed_out'])
        need(grade==row['auto_grade'] and ';'.join(reasons)==row['failure_reasons'],f'row {i} rubric')
        counts[(row['block'],row['within_pair'],row['variant'])]+=1
    need(len(counts)==8 and all(v==10 for v in counts.values()),'unbalanced paired order')
    need(b.summarize(rows)==json.loads((run/'summary.json').read_text(encoding='utf-8')),'summary mismatch')
    with (run/'summary.csv').open(encoding='utf-8-sig',newline='') as f:
        raw_summary=list(csv.DictReader(f))
    need(len(raw_summary)==2 and all(all(('' if obj[k] is None else str(obj[k]))==v for k,v in rec.items()) for obj,rec in zip(b.summarize(rows),raw_summary)),'summary CSV mismatch')
    for block in (1,2):
        for variant in ('A3','A4'):
            p=run/f'warmup_b{block}_{variant}.json'
            w=json.loads(p.read_text(encoding='utf-8'))
            o,a,s,m=b.parse(p.with_suffix('.log').read_text(encoding='utf-8'))
            need(w['auto_grade']=='PASS' and w['actual_status']==s=='COMPLETED' and o==w['observations'] and a==w['final_answer'] and m['llm_calls']>=1,f'{p.name} warmup')
    print('PASS: 80 JSONL/CSV rows, 80 raw logs, 20-case dataset SHA/content, 80-step regenerated schedule, 4 warmups, and 2 summaries verified.')
    print('PASS: A4 source SHA and identical tools; A3 source SHA '+('verified' if baseline else 'not checked (no --baseline supplied)')+'.')
    for s in b.summarize(rows):print(json.dumps(s,ensure_ascii=False))
    return rows


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',type=Path,required=True)
    p.add_argument('--candidate',type=Path,default=Path(__file__).resolve().parents[1])
    p.add_argument('--baseline',type=Path)
    a=p.parse_args()
    audit(a.run,a.candidate,a.baseline)
