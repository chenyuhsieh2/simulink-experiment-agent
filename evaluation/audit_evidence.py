"""Offline reconciliation of saved A3 evidence; no inference, no model access.
Run from any directory: python evaluation/audit_evidence.py [--write PATH].
This validates record consistency, not correctness of the original answer grades.
"""
import argparse
import csv
import json
import math
import statistics
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'evidence' / 'assignment3'


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def audit():
    summary = read_csv(ROOT / 'final_experiment_summary.csv')
    reviews = read_csv(ROOT / 'final_answer_review.csv')
    require(len(summary) == 7 and len(reviews) == 276, 'Unexpected record count')
    require(len({(r['dataset'], r['group']) for r in summary}) == 7, 'Duplicate groups')
    output = []
    seen = set()
    for s in summary:
        label = f"{s['dataset']}/{s['group']}"
        dirs = list(ROOT.rglob(s['run_id']))
        require(len(dirs) == 1, f'{label}: run directory ambiguous or missing')
        folder = dirs[0]
        rows = read_csv(folder / 'results.csv')
        meta = json.loads((folder / 'metadata.json').read_text(encoding='utf-8-sig'))
        rev = [r for r in reviews if r['run_id'] == s['run_id']]
        key = lambda r: (r['id'], r['repeat'])
        raw = {key(r): r for r in rows}
        require(len(raw) == len(rows) == len(rev) == int(s['runs']), f'{label}: counts')
        require(len({key(r) for r in rev}) == len(rev), f'{label}: duplicate review')
        for r in rev:
            require((r['dataset'], r['group']) == (s['dataset'], s['group']), f'{label}: review group')
            x = raw[key(r)]
            for field in ('evidence_result', 'final_answer', 'answer_rubric', 'elapsed_seconds', 'tool_calls_observed'):
                require(x[field] == r[field], f'{label}/{key(r)}: {field} mismatch')
            require((ROOT / r['log_path']).resolve() == (folder / f"{r['id']}_r{r['repeat']}.log").resolve() and (ROOT / r['log_path']).is_file(), f'{label}: missing/mismatched log')
            seen.add((s['run_id'], *key(r)))
        evidence = Counter(r['evidence_result'] for r in rows)
        counts = {'overall_pass': sum(r['overall_grade'] == 'PASS' for r in rev),
                  'evidence_pass': evidence['PASS'], 'evidence_fail': evidence['FAIL'], 'evidence_na': evidence['N/A'],
                  'matched_observations': sum(int(r['matched_observations'] or 0) for r in rows),
                  'required_observations': sum(int(r['required_observations'] or 0) for r in rows),
                  'llm_decisions_total': sum(int(r['llm_decisions']) for r in rev),
                  'tool_calls_total': sum(int(r['tool_calls_observed']) for r in rows),
                  'timeouts': sum(r['timed_out'].lower() == 'true' for r in rows),
                  'nonzero_exits': sum(r['exit_code'] != '0' for r in rows)}
        for k,v in counts.items():
            require(v == int(s[k]), f'{label}: {k}: {v} != {s[k]}')
        for name in ('agent', 'tools'):
            require(meta['source_sha256'][name+'.py'] == s[name+'_sha256'], f'{label}: {name} metadata hash')
        require(meta['model_sha256'] == s['model_sha256'], f'{label}: model metadata hash')
        times = sorted(float(r['elapsed_seconds']) for r in rows)
        require(all(math.isfinite(t) and t >= 0 for t in times), f'{label}: invalid latency')
        require(abs(statistics.mean(times) - float(s['mean_elapsed_s'])) < 1e-6, f'{label}: mean mismatch')
        output.append(dict(dataset=s['dataset'], group=s['group'], n=len(times), overall_pass=counts['overall_pass'],
                           mean_s=f'{statistics.mean(times):.3f}', median_s=f'{statistics.median(times):.3f}',
                           sample_sd_s=f'{statistics.stdev(times):.3f}', p95_nearest_rank_s=f'{times[math.ceil(.95*len(times))-1]:.3f}',
                           min_s=f'{times[0]:.3f}', max_s=f'{times[-1]:.3f}'))
    require(len(seen) == 276, 'Review coverage mismatch')
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', type=Path, help='Optional new derived CSV; refuses to overwrite')
    args = parser.parse_args()
    rows = audit()
    if args.write:
        with args.write.open('x', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=rows[0].keys()); w.writeheader(); w.writerows(rows)
    for row in rows:
        print(', '.join(f'{k}={v}' for k,v in row.items()))
    print('PASS: 7 group summaries, 276 records and review/log links reconciled. No LLM rerun or regrading.')


if __name__ == '__main__':
    main()
