"""Run both live experiments under one persisted estimated-usage budget."""
import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from pipelinemedic.data import load_sample,split_bundle
from pipelinemedic.experiments import run_quality
from pipelinemedic.evaluate import run_live_eval

p=argparse.ArgumentParser()
p.add_argument('--allow-model-calls',action='store_true')
p.add_argument('--max-usd',type=float,default=3.0)
p.add_argument('--variants',type=int,default=2)
p.add_argument('--output',default='artifacts')
a=p.parse_args()
if not a.allow_model_calls:
    p.error('This command makes real model calls. Use --allow-model-calls after reviewing the budget.')
full=load_sample('data/olist_5000')
bases={s:split_bundle(full,s) for s in ['dev','test']}
quality=run_quality(bases['test'],a.output,variants=a.variants,n=3,max_usd=a.max_usd)
print('PAIRED STUDY',json.dumps(quality['summary']),flush=True)
if quality['stopped']:
    raise SystemExit(quality['stopped'])
live=run_live_eval(bases,a.output,variants=a.variants,max_usd=a.max_usd,call_budget_usd=.10,retries=1)
print('LIVE EVALUATION',json.dumps(live['summary']['all']),flush=True)
