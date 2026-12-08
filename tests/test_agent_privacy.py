import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pipelinemedic.agent import MODEL, observe, prepare_request, propose
from pipelinemedic.core import PipelineError, fixed_plan
from pipelinemedic.uploaded_agent import repair_uploaded
from test_pipeline import fixture


class AgentPrivacyTests(unittest.TestCase):
    def test_no_raw_cells_batch_names_or_exception_values_in_request(self):
        b = fixture()
        b['batches'][0]['batch_id'] = 'PRIVATE-BATCH-NAME'
        for row in b['batches'][0]['rows']:
            row['private_note'] = 'PRIVATE-CELL-EMAIL@example.test'
            row['unknown_date_like_id'] = '123-45-6789'
        original = copy.deepcopy(b)
        request = prepare_request(b, {'verifier_findings':['Date failed: PRIVATE-ERROR-VALUE']})
        text = json.dumps(request)
        for secret in ['PRIVATE-BATCH-NAME', 'PRIVATE-CELL-EMAIL', '123-45-6789',
                       'PRIVATE-ERROR-VALUE', 'customer-a', '2017-03-01 00:00:00']:
            self.assertNotIn(secret, text)
        self.assertNotIn('date_samples', text)
        self.assertIn('private_note', text)  # names remain visible in the review
        self.assertIn('DATE_CHECK_FAILED', text)
        self.assertEqual(b, original)
        self.assertTrue(observe(b)['batch_manifest'][0]['date_profiles'])

    @patch('pipelinemedic.agent.cli_version', return_value='test-cli')
    @patch('pipelinemedic.agent.shutil.which', return_value='/mock/claude')
    @patch('pipelinemedic.agent.subprocess.run')
    def test_reviewed_prompt_uses_stdin_and_an_empty_isolated_directory(self, run, which, version):
        b = fixture(); reviewed = prepare_request(b)
        def response(cmd, **kw):
            self.assertEqual(kw['input'], reviewed['prompt'])
            self.assertNotIn(reviewed['prompt'], cmd)
            self.assertIn('--safe-mode', cmd)
            self.assertEqual(cmd[cmd.index('--tools')+1], '')
            self.assertEqual(cmd[cmd.index('--model')+1], MODEL)
            self.assertEqual(list(Path(kw['cwd']).iterdir()), [])
            self.assertEqual(kw['env']['CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC'], '1')
            return SimpleNamespace(returncode=0, stdout=json.dumps({'structured_output':fixed_plan(b), 'total_cost_usd':.01}))
        run.side_effect = response
        _, audit = propose(b, prepared_request=reviewed)
        self.assertEqual(audit['evidence_sha256'], reviewed['evidence_sha256'])
        self.assertTrue(audit['isolated_working_directory'])

    @patch('pipelinemedic.agent.shutil.which', return_value='/mock/claude')
    @patch('pipelinemedic.agent.subprocess.run')
    def test_changed_data_requires_new_review_before_call(self, run, which):
        b = fixture(); reviewed = prepare_request(b)
        b['batches'][0]['rows'][0]['customer_id'] = 'changed'
        with self.assertRaises(PipelineError):
            propose(b, prepared_request=reviewed)
        run.assert_not_called()

    def test_uploaded_call_requires_consent_and_coverage(self):
        b = fixture(); request = prepare_request(b)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'ledger.json'
            for consent, coverage in [(False, False), (True, False), (False, True)]:
                with self.assertRaises(PipelineError):
                    repair_uploaded(b, request, path, consent=consent, usage_covered=coverage,
                                    proposer=lambda *a, **k: self.fail('Provider must not start'))
            self.assertFalse(path.exists())

    def test_uploaded_preview_bound_to_data(self):
        b = fixture(); request = prepare_request(b)
        b['batches'][2]['rows'][0]['payment_value'] = '999.00'
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(PipelineError):
            repair_uploaded(b, request, Path(folder)/'ledger.json', consent=True, usage_covered=True,
                            proposer=lambda *a, **k: self.fail('Changed data cannot be sent'))

    def test_uploaded_plan_is_verified_and_rejected_plan_uses_fallback(self):
        b = fixture(); request = prepare_request(b)
        for bad in [False, True]:
            with self.subTest(bad=bad), tempfile.TemporaryDirectory() as folder:
                calls = []
                def provider(data, **kw):
                    calls.append(kw['prepared_request'])
                    plan = fixed_plan(data)
                    if bad:
                        plan['operations'] = [{'op':'rename_column','table':'payments','source':'payment_value','target':'wrong'}]
                    return plan, {'estimated_cost_usd':.01}
                result = repair_uploaded(b, request, Path(folder)/'ledger.json', consent=True,
                                         usage_covered=True, proposer=provider)
                self.assertEqual(calls, [request])
                self.assertEqual(result['decision'], 'accept')
                self.assertEqual(result['source'] == 'agent', not bad)
                self.assertEqual(result['run']['outcome']['metrics']['payment_total'], '50.00')
                self.assertEqual(result['accounted_session_usd'], .01)
