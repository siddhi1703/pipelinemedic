"""Exercise CSV parsing, duplicate-copy checks and one real Claude upload repair.

Uses only three bundled public Olist orders. Run after the research process
finishes: both commands use the same sequential request ledger.
"""
import argparse
import copy
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pipelinemedic.agent import prepare_request, propose
from pipelinemedic.core import execute
from pipelinemedic.data import KEYS, bundle_from_tables, fingerprint, load_sample
from pipelinemedic.evaluate import NOOP, score
from pipelinemedic.uploaded_agent import repair_uploaded
from pipelinemedic.uploads import checked_copy, csv_bytes, inspect_csv, parse_csv

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--allow-model-calls', action='store_true')
p.add_argument('--covered-usage', action='store_true')
p.add_argument('--output', default='artifacts/live_20261208')
a = p.parse_args()
if not (a.allow_model_calls and a.covered_usage):
    p.error('Confirm model calls and account usage coverage explicitly')
out = Path(a.output)
ledger = out / 'requests_budget.json'
state = json.loads(ledger.read_text()) if ledger.exists() else {}
if any(c['status'] == 'pending' for c in state.get('calls', [])):
    p.error('A request is pending; finish the research process before this check')
source = load_sample(ROOT / 'data/olist_5000')
ids = {r['order_id'] for r in source['batches'][0]['rows'][:3]}
tables = {b['table']: [copy.deepcopy(r) for r in b['rows'] if r['order_id'] in ids]
          for b in source['batches']}
gold = execute(bundle_from_tables(copy.deepcopy(tables)), NOOP)
tables['payments'].append(copy.deepcopy(tables['payments'][0]))
for r in tables['items']:
    r['shipping_limit_date'] = datetime.strptime(r['shipping_limit_date'], '%Y-%m-%d %H:%M:%S').strftime('%Y/%m/%d %H:%M:%S')
parsed = {t: parse_csv(csv_bytes(list(rows[0]), rows)) for t, rows in tables.items()}
inspection = inspect_csv(parsed['payments'], KEYS['payments'])
checked = checked_copy(parsed['payments'], KEYS['payments'], confirmed=True)
if checked['verdict']['decision'] != 'accept':
    raise RuntimeError('The independent duplicate-copy check failed')
tables = {t: x['rows'] for t, x in parsed.items()}
tables['payments'] = checked['rows']
bundle = bundle_from_tables(tables)
for batch in bundle['batches']:
    batch['batch_id'] = 'uploaded-' + batch['table']
request = prepare_request(bundle)
out.mkdir(parents=True, exist_ok=True)
(out / 'upload_request_preview.json').write_text(json.dumps(request, indent=2))
audits = []
def provider(data, **kwargs):
    plan, audit = propose(data, audit_path=out / 'live_traces/upload_smoke.json', **kwargs)
    audits.append(audit)
    return plan, audit
result = repair_uploaded(bundle, request, ledger, consent=True, usage_covered=True, proposer=provider)
assessment = score(result['run'], gold)
record = {'created_at_utc': datetime.now(timezone.utc).isoformat(),
          'source': 'three public bundled Olist orders, CSV roundtrip; repeated payment and changed item date format',
          'input_sha256': fingerprint(bundle), 'request_sha256': fingerprint(request),
          'duplicate_rows_detected': inspection['exact_duplicate_rows'],
          'duplicate_copy_verdict': checked['verdict'], 'decision': result['decision'],
          'plan_source': result['source'], 'plan': result['plan'],
          'verifier': result['run']['verdict'], 'score': assessment,
          'metrics': result['run']['outcome'].get('metrics'), 'audit': audits,
          'accounted_session_usd': result['accounted_session_usd']}
(out / 'upload_smoke.json').write_text(json.dumps(record, indent=2))
print(json.dumps(record, indent=2))
if not assessment['correct_recovery'] or result['source'] != 'agent' or len(audits) != 1:
    raise SystemExit('The live upload path did not produce a verified first-model repair; retain this evidence')
