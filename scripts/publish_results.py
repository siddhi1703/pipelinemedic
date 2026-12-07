"""Publish metric evidence and bounded plans, never credentials or source rows."""
from __future__ import annotations
import argparse,hashlib,json,platform,shutil,subprocess
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
NAMES=['baseline.json','pilot_results.json','heldout_results.json','underspecified_results.json','checker_challenges.json','live_eval_results.json','verifier_quality_results.json','requests_budget.json','test_results.json','historical_live_replay.json','historical_quality_replay.json']
p=argparse.ArgumentParser();p.add_argument('--source',default='artifacts');p.add_argument('--destination',default='results');p.add_argument('--pending-reason',default='Fresh model experiments have not been completed');a=p.parse_args()
src,dst=Path(a.source),Path(a.destination);dst.mkdir(parents=True,exist_ok=True)
previous_manifest=dst/'manifest.json'
previous_files=json.loads(previous_manifest.read_text()).get('files_sha256',{}) if previous_manifest.exists() else {}
files={}
fresh_quality=json.loads((src/'verifier_quality_results.json').read_text()) if (src/'verifier_quality_results.json').exists() else {}
fresh_live=json.loads((src/'live_eval_results.json').read_text()) if (src/'live_eval_results.json').exists() else {}
fresh_complete=bool(fresh_quality and not fresh_quality.get('stopped') and fresh_quality.get('expected_pools',0)>0
 and fresh_quality.get('complete_pools')==fresh_quality.get('expected_pools')
 and fresh_live and not fresh_live.get('stopped') and fresh_live.get('expected_cases',0)>0
 and fresh_live.get('completed_cases')==fresh_live.get('expected_cases') and not fresh_live.get('failed_cases'))
for name in NAMES:
 source=src/name
 if name in ['live_eval_results.json','verifier_quality_results.json'] and not fresh_complete:continue
 if source.exists():
  shutil.copyfile(source,dst/name);files[name]=hashlib.sha256((dst/name).read_bytes()).hexdigest()
for folder in ['candidate_pools','quality_traces','live_traces','historical_traces']:
 if folder in ['candidate_pools','quality_traces','live_traces'] and not fresh_complete:continue
 if (src/folder).exists():
  shutil.copytree(src/folder,dst/folder,dirs_exist_ok=True)
  for f in sorted((dst/folder).glob('*.json')):files[str(f.relative_to(dst))]=hashlib.sha256(f.read_bytes()).hexdigest()
status={'fresh_paired_study_complete':fresh_complete,'fresh_model_evaluation':'complete' if fresh_complete else a.pending_reason,'available_replay':'historical traces with verified input hashes'}
(dst/'research_status.json').write_text(json.dumps(status,indent=2))
files['research_status.json']=hashlib.sha256((dst/'research_status.json').read_bytes()).hexdigest()
# Remove only obsolete files owned by the preceding generated manifest.
generated_names=set(NAMES)|set(previous_files)
for folder in ['candidate_pools','quality_traces','live_traces','historical_traces']:
 generated_names.update(str(f.relative_to(dst)) for f in (dst/folder).glob('*.json'))
for name in generated_names-files.keys():
 stale=(dst/name).resolve()
 if not stale.is_relative_to(dst.resolve()):raise ValueError(f'Unsafe manifest path: {name}')
 if stale.is_file():stale.unlink()
sha=subprocess.run(['git','rev-parse','HEAD'],cwd=ROOT,capture_output=True,text=True,check=True).stdout.strip()
manifest={'created_at_utc':datetime.now(timezone.utc).isoformat(),'source_commit':sha,'python_version':platform.python_version(),
 'verifier_policy':'Documented aliases only; undocumented renames need human review; stale date amendments require one interpretation',
 'metric_definitions':{'incorrect_acceptance':'backward-compatible unsafe union: wrong-data acceptance OR unsupported acceptance on a review-required case',
 'wrong_data_acceptance':'accepted output differs from independent clean reference','unsupported_acceptance':'a case requiring source confirmation was accepted, even if its guess matches the reference',
 'valid_record_changes':'symmetric multiset difference; replacing one record counts one removal and one addition'},
 'privacy':'No credentials, raw order/customer rows, or customer identifiers are published. Traces contain bounded plans, profiles hashes, dates, usage and model metadata.',
 'files_sha256':files}
(dst/'manifest.json').write_text(json.dumps(manifest,indent=2))
print(f'Published {len(files)} evidence files to {dst}')
