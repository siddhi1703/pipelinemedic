"""Headless dashboard integration with public CSVs and one REAL Claude response.

Only the browser's file-selection boundary is simulated. CSV inspection,
confirmation controls, request preview, Claude CLI and verification are real.
Run sequentially after other live checks; all share one usage ledger.
"""
import argparse
import copy
import io
import json
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from streamlit.testing.v1 import AppTest
from pipelinemedic.agent import propose as real_propose
from pipelinemedic.core import execute
from pipelinemedic.data import bundle_from_tables, fingerprint, load_sample
from pipelinemedic.evaluate import NOOP, score
from pipelinemedic.upload_ui import example_zip
from pipelinemedic.uploads import csv_bytes, parse_csv

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--allow-model-calls', action='store_true')
p.add_argument('--covered-usage', action='store_true')
p.add_argument('--output', default='artifacts/live_20261208')
a = p.parse_args()
if not (a.allow_model_calls and a.covered_usage):
    p.error('Confirm model calls and account usage coverage explicitly')
out = Path(a.output).resolve()
ledger = out/'requests_budget.json'
state = json.loads(ledger.read_text()) if ledger.exists() else {}
if any(c['status']=='pending' for c in state.get('calls',[])):
    p.error('Finish pending model calls before this check')
source = load_sample(ROOT/'data/olist_5000')
ids = {r['order_id'] for r in source['batches'][0]['rows'][:3]}
gold = execute(bundle_from_tables({b['table']:[copy.deepcopy(r) for r in b['rows']
    if r['order_id'] in ids] for b in source['batches']}), NOOP)
files = []
with zipfile.ZipFile(io.BytesIO(example_zip(source))) as archive:
    for name in archive.namelist():
        if not name.endswith('.csv'):continue
        parsed = parse_csv(archive.read(name))
        if 'shipping_limit_date' in parsed['columns']:
            for r in parsed['rows']:
                r['shipping_limit_date'] = datetime.strptime(r['shipping_limit_date'], '%Y-%m-%d %H:%M:%S').strftime('%Y/%m/%d %H:%M:%S')
        payload = csv_bytes(parsed['columns'],parsed['rows'])
        files.append(SimpleNamespace(name=name,size=len(payload),getvalue=lambda data=payload:data))

calls,audits = [],[]
preview = None
def recording_provider(bundle, **kwargs):
    reviewed = kwargs['prepared_request']
    actual = {k:reviewed[k] for k in ['model','system_prompt','prompt']}
    if actual != preview:raise RuntimeError('The model request differs from the dashboard preview')
    calls.append(reviewed)
    out.mkdir(parents=True,exist_ok=True)
    (out/'upload_ui_request_preview.json').write_text(json.dumps(reviewed,indent=2))
    plan,audit = real_propose(bundle,audit_path=out/'live_traces/upload_ui_smoke.json',**kwargs)
    audits.append(audit)
    return plan,audit

def healthy(at):
    if at.exception:raise RuntimeError(str(at.exception))
def banners(at):
    return [x.value for x in [*at.success,*at.warning,*at.error,*at.info]]

with patch('streamlit.file_uploader',return_value=files), \
     patch('pipelinemedic.upload_ui.UPLOAD_LEDGER_DIR',out), \
     patch('pipelinemedic.uploaded_agent.propose',new=recording_provider):
    at = AppTest.from_file(str(ROOT/'app.py'),default_timeout=180).run()
    healthy(at)
    at.session_state['upload_budget_id']='requests_budget'
    at.button(key='upload_check').click().run();healthy(at)
    duplicate_detected = any('Found 1 extra exact' in s for s in banners(at))
    if not duplicate_detected:raise RuntimeError('The duplicate was not shown in the dashboard')
    next(c for c in at.checkbox if (c.key or '').startswith('upload_confirm_')).check().run()
    next(b for b in at.button if (b.key or '').startswith('upload_copy_')).click().run()
    healthy(at)
    copies=at.session_state['upload_copies']
    copy_checks=[{'decision':r['verdict']['decision'],'removed_rows':r['removed_rows']} for r in copies.values()]
    at.checkbox(key='upload_use_claude').check().run();healthy(at)
    if not at.button(key='upload_run_pipeline').disabled or calls:
        raise RuntimeError('Claude ran before request review and confirmations')
    for element in at.json:
        value=json.loads(element.value) if isinstance(element.value,str) else element.value
        if isinstance(value,dict) and {'model','system_prompt','prompt'}<=set(value):preview=value
    if preview is None:raise RuntimeError('The dashboard request preview is missing')
    next(c for c in at.checkbox if (c.key or '').startswith('upload_consent_')).check().run()
    if not at.button(key='upload_run_pipeline').disabled or calls:
        raise RuntimeError('Usage coverage confirmation was bypassed')
    at.checkbox(key='upload_usage_covered').check().run()
    print('Sending one reviewed request through the dashboard to the real Claude CLI.',flush=True)
    at.button(key='upload_run_pipeline').click().run();healthy(at)
    result=at.session_state['upload_pipeline'][1]
    assessment=score(result['run'],gold) if result['run'] else None
    accepted_banner=any('Uploaded pipeline report accepted' in s for s in banners(at))
    successful=bool(accepted_banner and result['source']=='agent' and assessment
        and assessment['correct_recovery'] and len(calls)==len(audits)==1)
    record={'created_at_utc':datetime.now(timezone.utc).isoformat(),
        'source':'three bundled public Olist orders, repeated payment and changed item dates',
        'harness':'Streamlit AppTest with simulated file selection; actual dashboard controls and real Claude CLI',
        'file_selection_simulated':True,'model_responses_mocked':False,
        'duplicate_detected_in_ui':duplicate_detected,'copy_checks':copy_checks,
        'preview_matched_sent_request':bool(calls),'request_count':len(calls),
        'request_sha256':fingerprint(calls[0]) if calls else None,
        'accepted_banner':accepted_banner,'decision':result['decision'],
        'plan_source':result['source'],'plan':result['plan'],
        'verifier':result['run']['verdict'] if result['run'] else None,
        'score':assessment,'metrics':result['run']['outcome'].get('metrics') if result['run'] else None,
        'audit':audits,'accounted_session_usd':result['accounted_session_usd'],'successful':successful}
    (out/'upload_ui_smoke.json').write_text(json.dumps(record,indent=2))
    print(json.dumps(record,indent=2))
    if not successful:raise SystemExit('Live dashboard check did not pass; result and failure evidence retained')
