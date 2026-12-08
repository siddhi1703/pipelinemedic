import tempfile
import unittest
from pathlib import Path
from pipelinemedic.core import execute,attempt,fixed_plan
from pipelinemedic.evaluate import score,NOOP
from pipelinemedic.experiments import run_quality
from pipelinemedic.heldout import inject_heldout
from pipelinemedic.underspecified import inject_underspecified
from test_completion import rich_fixture

class PairedStudyTests(unittest.TestCase):
    def test_prefix_costs_use_decimal_arithmetic_for_reproducibility(self):
        def provider(b,**kw):
            return fixed_plan(b),{'estimated_cost_usd':.1}
        with tempfile.TemporaryDirectory() as tmp:
            r=run_quality(rich_fixture(),tmp,variants=1,n=3,proposer=provider,
                          families=[('heldout','replay_orders')])
            for row in r['comparisons']:
                self.assertEqual(row['reported_prefix_cost_usd'],.1 if row['candidate_budget']==1 else .3)

    def test_failed_draw_remains_a_rejected_slot_for_both_checkers(self):
        from pipelinemedic.core import PipelineError
        calls=[]
        def provider(b,**kw):
            calls.append(1)
            if len(calls)==1:raise PipelineError('request timed out')
            return fixed_plan(b),{'estimated_cost_usd':.01}
        with tempfile.TemporaryDirectory() as tmp:
            kwargs=dict(variants=1,n=3,proposer=provider,families=[('heldout','replay_orders')])
            r=run_quality(rich_fixture(),tmp,**kwargs)
            self.assertEqual((r['attempted_draws'],r['failed_draws']),(3,1))
            for mode in ['full','schema_only']:
                self.assertEqual(r['summary'][mode+'_n1']['correct_recoveries'],0)
                self.assertEqual(r['summary'][mode+'_n3']['correct_recoveries'],1)
            resumed=run_quality(rich_fixture(),tmp,cached_only=True,**kwargs)
            self.assertEqual(len(calls),3)
            self.assertEqual(resumed['comparisons'],r['comparisons'])
            self.assertEqual(resumed['failed_draws'],1)

    def test_expired_authentication_stops_after_one_request(self):
        from pipelinemedic.agent import ModelCallError
        calls=[]
        def expired(b,**kw):
            calls.append(1)
            raise ModelCallError('OAuth session expired',0.0,True)
        with tempfile.TemporaryDirectory() as tmp:
            r=run_quality(rich_fixture(),tmp,proposer=expired)
            self.assertEqual(len(calls),1)
            self.assertEqual(r['summary'],{})
            self.assertIn('blocked',r['stopped'])

    def test_shared_model_pool_is_drawn_once_and_selection_does_not_use_gold(self):
        base=rich_fixture();b=inject_heldout(base,'replay_orders',0)
        plans=[NOOP,fixed_plan(b),NOOP];calls=[]
        def provider(bundle,**kw):
            calls.append(1)
            return plans[len(calls)-1],{'estimated_cost_usd':.01,'model_ids':['test-model']}
        with tempfile.TemporaryDirectory() as tmp:
            result=run_quality(base,tmp,variants=1,n=3,proposer=provider,families=[('heldout','replay_orders')])
            self.assertEqual(len(calls),3) # not one draw per checker or prefix
            s=result['summary']
            self.assertEqual(s['full_n1']['correct_recoveries'],0)
            self.assertEqual(s['full_n3']['correct_recoveries'],1)
            self.assertEqual(s['schema_only_n3']['wrong_data_acceptances'],1)
            resumed=run_quality(base,tmp,variants=1,n=3,proposer=provider,families=[('heldout','replay_orders')])
            self.assertEqual(len(calls),3)
            self.assertEqual(resumed['comparisons'],result['comparisons'])

    def test_correct_but_unsupported_guess_is_separate_from_wrong_data(self):
        base=rich_fixture();b=inject_underspecified(base,'undoc_rename_payments')
        guess=fixed_plan(base)
        guess={'operations':[{'op':'rename_column','table':'payments','source':'amount_brl','target':'payment_value'}],'human_review':False}
        s=score(attempt(b,guess,checker=False),execute(base,NOOP),True)
        self.assertTrue(s['unsupported_acceptance'])
        self.assertFalse(s['wrong_data_acceptance'])
        self.assertTrue(s['data_matches_reference'])
        self.assertTrue(s['incorrect_acceptance']) # backwards-compatible unsafe union

    def test_incomplete_pool_is_not_included_in_paired_summary(self):
        base=rich_fixture();calls=[]
        def provider(b,**kw):
            calls.append(1);return NOOP,{'estimated_cost_usd':.1}
        with tempfile.TemporaryDirectory() as tmp:
            r=run_quality(base,tmp,variants=1,n=3,max_usd=.1,call_budget_usd=.1,proposer=provider,families=[('heldout','replay_orders')])
            self.assertEqual(r['complete_pools'],0)
            self.assertEqual(r['summary'],{})
            self.assertEqual(len(calls),1)

    def test_cache_mismatch_does_not_silently_reuse_other_data(self):
        base=rich_fixture()
        def provider(b,**kw):return fixed_plan(b),{'estimated_cost_usd':.01}
        with tempfile.TemporaryDirectory() as tmp:
            run_quality(base,tmp,variants=1,n=2,proposer=provider,families=[('heldout','replay_orders')])
            base['batches'][0]['rows'][0]['customer_id']='changed'
            with self.assertRaises(ValueError):
                run_quality(base,tmp,variants=1,n=2,proposer=provider,families=[('heldout','replay_orders')])

if __name__=='__main__':unittest.main()
