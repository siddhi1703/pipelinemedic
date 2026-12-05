"""Verify and replay real archived Claude traces without making model calls.

This is a historical full-sample replay, not a new held-out model experiment.
Every archived evidence hash must match a reconstruction of its original input.
"""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from pipelinemedic.data import load_sample,DATE_COLUMNS,fingerprint
from pipelinemedic.scenarios import inject
from pipelinemedic.core import execute,attempt
from pipelinemedic.evaluate import NOOP,score,save_json

p=argparse.ArgumentParser();p.add_argument('--archive',default='artifacts/history/before-final-20261205');p.add_argument('--output',default='artifacts');a=p.parse_args()
source,out=Path(a.archive),Path(a.output)
if not source.exists():source=Path('results/historical_traces')
base=load_sample('data/olist_5000');gold=execute(base,NOOP)

def legacy_hash(bundle):
 manifest=[]
 for b in bundle['batches']:
  t=b['table'];cols=list(b['rows'][0])
  dates={c:list(dict.fromkeys(r[c] for r in b['rows'] if r.get(c)))[:3] for c in DATE_COLUMNS[t] if c in cols}
  manifest.append({'table':t,'batch_id':b['batch_id'],'row_count':len(b['rows']),'sha256':fingerprint(b['rows']),'columns':cols,'date_samples':dates})
 return fingerprint({'contracts':bundle['contracts'],'batch_manifest':manifest})

def get_trace(path,bundle):
 d=json.loads(path.read_text())
 if legacy_hash(bundle)!=d['evidence_sha256']:raise ValueError(f'Archived trace input mismatch: {path}')
 return d

cases=[];dest=out/'historical_traces';dest.mkdir(parents=True,exist_ok=True)
for kind in ['rename','date','replay','ambiguous']:
 b=inject(base,kind,0);trace=get_trace((source/'claude_traces'/f'{kind}.json') if (source/'claude_traces').exists() else (source/f'pilot_{kind}.json'),b)
 runs={}
 for method,checked in [('agent_alone',False),('agent_with_verifier',True)]:
  r=attempt(b,trace['plan'],checker=checked)
  runs[method]={'decision':r['verdict']['decision'],'failures':r['verdict']['failures'],**score(r,gold,kind=='ambiguous')}
 save_json(dest/f'pilot_{kind}.json',trace)
 cases.append({'family':kind,'input_hash_verified':True,'reported_original_cost_usd':trace.get('estimated_cost_usd'),'original_model_seconds':trace.get('seconds'),'runs':runs})
save_json(out/'historical_live_replay.json',{'status':'Historical full-sample replay; not a new model call or held-out evaluation; model identity was not recorded in the original traces','orders':5000,'cases':cases})
comparisons=[];pools=[]
for kind in ['date','rename']:
 b=inject(base,kind,0);traces=[get_trace((source/'candidate_traces'/kind/f'candidate_{i}.json') if (source/'candidate_traces').exists() else (source/f'pool_{kind}_{i}.json'),b) for i in range(1,4)]
 for i,t in enumerate(traces,1):save_json(dest/f'pool_{kind}_{i}.json',t)
 pools.append({'family':kind,'input_hash_verified':True,'candidates':3})
 for mode in ['full','schema_only']:
  evaluated=[attempt(b,t['plan'],mode=mode) for t in traces]
  for n in [1,3]:
   prefix=evaluated[:n]
   idx=next((i for i,r in enumerate(prefix) if r['verdict']['decision']=='accept'),None)
   if idx is None:idx=next((i for i,r in enumerate(prefix) if r['verdict']['decision']=='human_review'),n-1)
   comparisons.append({'case':f'historical/{kind}','verifier':mode,'candidate_budget':n,'selected_candidate':idx+1,'decision':prefix[idx]['verdict']['decision'],**score(prefix[idx],gold)})
summary={}
for mode in ['full','schema_only']:
 for n in [1,3]:
  rows=[r for r in comparisons if r['verifier']==mode and r['candidate_budget']==n]
  summary[f'{mode}_n{n}']={'cases':len(rows),'correct_recoveries':sum(r['correct_recovery'] for r in rows),'unsafe_acceptances':sum(r['incorrect_acceptance'] for r in rows),'wrong_data_acceptances':sum(r['wrong_data_acceptance'] for r in rows)}
save_json(out/'historical_quality_replay.json',{'status':'Historical same-pool replay on two full-sample cases; no new model calls; original model version unavailable','pools':pools,'comparisons':comparisons,'summary':summary})
print(json.dumps({'live_cases':cases,'paired_summary':summary},indent=2))
