from zipfile import ZipFile
from pathlib import Path
from hashlib import sha256
import json,csv,io,math
u=Path(__file__).resolve().parents[1]/'evidence'/'assignment4'/'portable'
def sha(b):return sha256(b).hexdigest()
def verify(z,manifest,base='',allow=()):
 d=json.loads(z.read(manifest)); missing=[]
 for e in d['artifacts']:
  p=base+e['path']
  if p not in z.namelist():
   assert e['path'] in allow,p
   missing.append(e['path']);continue
  b=z.read(p);assert len(b)==e['bytes'] and sha(b)==e['sha256'],p
 return {'verified':len(d['artifacts'])-len(missing),'missing':missing,'manifest_sha256':sha(z.read(manifest))}
res={}
for n in ['a44_recovered_control_evidence.zip','scenario07_agent_replay_evidence.zip','scenario06_agent_e2e_evidence.zip','parameter_preflight_evidence.zip','parameter_preflight_evidence(1).zip','a4-v43-reports-evidence.zip','assignment4-evidence.zip']:
 p=u/n
 with ZipFile(p) as z: assert z.testzip() is None
 res[n]={'zip_sha256':sha(p.read_bytes()),'zip_crc':'PASS'}
with ZipFile(u/'a44_recovered_control_evidence.zip') as z:
 res['recovery_manifest']=verify(z,'recovery_manifest.json')
 res['s06_baseline']=verify(z,'baseline_v43/artifact_manifest.json','baseline_v43/',('scenario06_raw.mat','matlab_stdout.log','matlab_stderr.log'))
 res['s06_result']=json.loads(z.read('baseline_v43/simulation_result.json'))
 assert res['s06_baseline']['manifest_sha256']=='7b54212ef6ab52bb77294b94224fe611feb828a13a1126e9330a5a4df65aa609'
 res['recovery_status']=json.loads(z.read('recovery_status.json'))['status']
with ZipFile(u/'scenario07_agent_replay_evidence.zip') as z:
 res['s07_baseline']=verify(z,'agent_batch/artifact_manifest.json','agent_batch/',('scenario07_raw.mat',))
 assert res['s07_baseline']['manifest_sha256']=='f9fc95d810d5522392b0e68c0ea583157205e9e12daef55e065d15268733ffe7'
 res['s07_result']=json.loads(z.read('agent_batch/simulation_result.json'))
 sigs=['yaw_rate','steering_angle','ego_velocity','ego_acceleration','aeb_status','TTC','headway','collision']
 def read(n):return [(float(r['Time']),float(r['RawValue'])) for r in csv.DictReader(io.StringIO(z.read(n).decode('utf-8-sig')))]
 for s in sigs:
  a=read('manual_analysis/'+s+'.csv');b=read('agent_batch/scenario07/'+s+'.csv')
  assert a==b,s
 res['s07_replay']={'exact_numeric_series_count':8,'independent_mat_decode':False}
with ZipFile(u/'a4-v43-reports-evidence.zip') as z:
 for m in z.namelist():
  if m.endswith('report_manifest.json'):res[m]=verify(z,m,m.rsplit('/',1)[0]+'/')
for name in ['parameter_preflight_evidence.zip','parameter_preflight_evidence(1).zip']:
 with ZipFile(u/name) as z:res[name]['manifest']=verify(z,'preflight_artifact_manifest.json',allow=('variant_src/a44_scenario06_gap_variant.m',))


# S06 full portable E2E receipt, externally anchored by the original run, report and ZIP SHA.
p06=u/'scenario06_agent_e2e_evidence.zip'
assert sha(p06.read_bytes())=='be6ae6bf043d03ff28a52ca72a3e9abf0a20d5201497f359e336ec15f1eb5569'
with ZipFile(p06) as z:
 res['s06_e2e']=verify(z,'agent_batch/artifact_manifest.json','agent_batch/',('scenario06_raw.mat',))
 assert res['s06_e2e']['manifest_sha256']=='7b54212ef6ab52bb77294b94224fe611feb828a13a1126e9330a5a4df65aa609'
 assert res['s06_e2e']['verified']==15 and res['s06_e2e']['missing']==['scenario06_raw.mat']
 report=verify(z,'auto_report/report_manifest.json','auto_report/')
 assert report['manifest_sha256']=='5f854be304527cb0158c18744c2cc72226de9d0b4c87c65940ea47c255fb5695'
 assert report['verified']==3 and not report['missing']
 summary=json.loads(z.read('auto_report/summary.json'))
 run=summary['runs'][0]
 assert summary['status']=='COMPLETED' and len(summary['runs'])==1
 assert run['run_id']=='batch_s06_20261227T094001_904386Z_b20f4784'
 assert run['manifest_sha256']==res['s06_e2e']['manifest_sha256'] and run['manifest_anchored'] is True
 rows=list(csv.DictReader(io.StringIO(z.read('auto_report/metrics.csv').decode('utf-8-sig'))))
 assert len(rows)==8 and set(r['signal'] for r in rows)==set(sigs)
 rows={r['signal']:r for r in rows}
 def series(n):
  return [(float(r['Time']),float(r['RawValue'])) for r in csv.DictReader(io.StringIO(z.read(n).decode('utf-8-sig')))]
 for sig in sigs:
  a=series('manual_analysis/'+sig+'.csv');b=series('agent_batch/scenario06/'+sig+'.csv')
  assert a==b,sig
  x,y=zip(*b); r=rows[sig]
  assert r['scenario']=='06' and r['run_id']==run['run_id'] and int(r['samples'])==len(b)
  metrics={'start_s':x[0],'end_s':x[-1],'minimum':min(y),'maximum':max(y),'initial':y[0],'final':y[-1],'peak_abs':max(map(abs,y)),'sample_rms':math.sqrt(sum(v*v for v in y)/len(y))}
  assert r['unit']==run['signals'][sig]['unit']
  for k,v in metrics.items():
   assert math.isclose(float(r[k]),v,rel_tol=1e-10,abs_tol=1e-12),(sig,k)
   assert math.isclose(float(run['signals'][sig]['metrics'][k]),v,rel_tol=1e-10,abs_tol=1e-12),(sig,k)
 plots=z.read('auto_report/report.html').count(b'<svg')
 assert plots==8,plots
 res['s06_e2e_report']={**report,'run_id':run['run_id'],'exact_run_anchor':True,'recomputed_metrics_signals':8,'svg_plot_elements':plots}
 res['s06_e2e_replay']={'exact_numeric_series_count':8,'independent_mat_decode':False}

print(json.dumps(res,indent=2,ensure_ascii=False))
