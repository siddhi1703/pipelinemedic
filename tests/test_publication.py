"""Finished cohorts retain unsuccessful model calls as measured outcomes."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

class PublicationTests(unittest.TestCase):
    def test_failed_call_is_published_but_an_unattempted_case_is_not_complete(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder)/'source'; source.mkdir()
            quality = {'expected_pools':1,'complete_pools':1,'stopped':None}
            (source/'verifier_quality_results.json').write_text(json.dumps(quality))
            live = {'expected_cases':2,'completed_cases':1,'failed_cases':1,'stopped':None,
                    'cases':[{'case':'completed','runs':{}},{'case':'failed','error':'timeout'}]}
            for finished in [True, False]:
                destination = Path(folder)/str(finished)
                if not finished:
                    live['failed_cases']=0; live['cases']=live['cases'][:1]
                (source/'live_eval_results.json').write_text(json.dumps(live))
                subprocess.run([sys.executable,str(ROOT/'scripts/publish_results.py'),
                    '--source',str(source),'--destination',str(destination)],
                    cwd=ROOT,check=True,capture_output=True,text=True)
                status=json.loads((destination/'research_status.json').read_text())
                self.assertEqual(status['fresh_paired_study_complete'],finished)
                self.assertEqual((destination/'live_eval_results.json').exists(),finished)
                if finished:
                    saved=json.loads((destination/'live_eval_results.json').read_text())
                    self.assertEqual(saved['cases'][1]['error'],'timeout')
                    self.assertEqual(status['failed_live_cases'],1)
