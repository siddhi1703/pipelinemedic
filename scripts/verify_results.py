"""Verify published evidence; historical mode is explicit and makes no model calls."""
import argparse,hashlib,json
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--allow-historical',action='store_true');a=p.parse_args()
root=Path('results');m=json.loads((root/'manifest.json').read_text())
actual={str(f.relative_to(root)) for f in root.rglob('*.json') if f.name!='manifest.json'}
assert actual==set(m['files_sha256']),'Unmanifested or missing result files'
for name,digest in m['files_sha256'].items():
 f=root/name
 assert f.is_file(),name
 assert hashlib.sha256(f.read_bytes()).hexdigest()==digest,name
for name,method in [('pilot_results.json','fixed_rules_with_verifier'),('heldout_results.json','fixed_rules_with_verifier'),('underspecified_results.json','inferring_rules_with_verifier')]:
 d=json.loads((root/name).read_text());s=d['summary'][method]
 assert s['incorrect_acceptances']==0,(name,s)
 assert s['correct_recoveries']==s['repairable_cases'],(name,s)
 assert s['appropriate_reviews']==s['review_cases'],(name,s)
status=json.loads((root/'research_status.json').read_text())
if status['fresh_paired_study_complete']:
 q=json.loads((root/'verifier_quality_results.json').read_text())
 assert q['complete_pools']==q['expected_pools'] and not q['stopped'],q
 assert set(q['summary'])=={'full_n1','full_n3','schema_only_n1','schema_only_n3'}
 live=json.loads((root/'live_eval_results.json').read_text())
 assert live['expected_cases']>0 and live['completed_cases']+live['failed_cases']==live['expected_cases'] and not live['stopped'],live
 assert len({c['case'] for c in live['cases']})==len(live['cases'])==live['expected_cases']
 assert sum('runs' in c for c in live['cases'])==live['completed_cases']
 assert sum('error' in c for c in live['cases'])==live['failed_cases']
 # Integrity does not depend on favorable model results. Unsafe outcomes must
 # remain visible rather than being rejected or removed from publication.
else:
 assert a.allow_historical,'Fresh live evaluation is pending. Use --allow-historical only to validate the labeled historical replay.'
 q=json.loads((root/'historical_quality_replay.json').read_text())
 assert len(q['pools'])==2 and all(x['input_hash_verified'] for x in q['pools'])
 live=json.loads((root/'historical_live_replay.json').read_text())
 assert len(live['cases'])==4 and all(x['input_hash_verified'] for x in live['cases'])
 assert next(x for x in live['cases'] if x['family']=='date')['runs']['agent_with_verifier']['correct_recovery'] is False
 print('Historical replay validated; fresh live-study status remains pending.')
t=json.loads((root/'test_results.json').read_text());assert t['successful'] and t['tests_run']>0,t
if status.get('live_upload_ui_verified'):
 u=json.loads((root/'upload_ui_smoke.json').read_text())
 assert u['successful'] and not u['model_responses_mocked'] and u['file_selection_simulated']
 assert u['request_count']==1 and u['preview_matched_sent_request'] and u['accepted_banner']
 assert u['decision']==u['verifier']['decision']=='accept' and u['plan_source']=='agent'
 assert u['score']['correct_recovery'] and u['score']['valid_record_changes']==0 and u['score']['payment_error']=='0.00'
 assert len(u['audit'])==1 and u['audit'][0]['provider']=='Claude CLI' and not u['audit'][0]['tools_enabled']
 assert u['copy_checks']==[{'decision':'accept','removed_rows':1}]
print(f'Validated {len(m["files_sha256"])} hashes, offline results, research labels and actual executed test evidence.')
