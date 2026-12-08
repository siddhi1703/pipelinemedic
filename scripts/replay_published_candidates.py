"""Recompute published paired outcomes without model access or evidence mutation."""
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pipelinemedic.data import load_sample, split_bundle
from pipelinemedic.experiments import run_quality

root = ROOT / 'results'
status = json.loads((root / 'research_status.json').read_text())
if not status['fresh_paired_study_complete']:
    print('No complete fresh paired study is published; historical replay is separate.')
    raise SystemExit(0)
published = json.loads((root / 'verifier_quality_results.json').read_text())
base = split_bundle(load_sample(ROOT / 'data/olist_5000'), 'test')
with tempfile.TemporaryDirectory(prefix='pipelinemedic-replay-') as folder:
    shutil.copytree(root / 'candidate_pools', Path(folder) / 'candidate_pools')
    replay = run_quality(base, folder, variants=published['variants'],
                         n=published['n'], cached_only=True)
    for key in ['evaluation_identity', 'expected_pools', 'complete_pools',
                'attempted_draws', 'failed_draws', 'summary', 'comparisons', 'models']:
        if replay[key] != published[key]:
            if key=='comparisons':
                for actual,expected in zip(replay[key],published[key]):
                    differences={k:{'replayed':actual.get(k),'published':expected.get(k)}
                                 for k in set(actual)|set(expected) if actual.get(k)!=expected.get(k)}
                    if differences:
                        print(json.dumps({'case':actual['case'],'verifier':actual['verifier'],
                            'candidate_budget':actual['candidate_budget'],'differences':differences},indent=2))
                        break
            raise SystemExit(f'Published paired evidence does not reproduce: {key}')
print(f"Replayed {published['complete_pools']} pools, including failed draws; no model calls.")
