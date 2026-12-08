import json
import tempfile
import unittest
from pathlib import Path
from pipelinemedic.budget import RequestBudget, BudgetExceeded
from pipelinemedic.core import PipelineError, fixed_plan
from pipelinemedic.evaluate import run_live_eval
from test_completion import rich_fixture

class BudgetTests(unittest.TestCase):
    def test_authentication_failure_has_no_inference_cost(self):
        from pipelinemedic.agent import ModelCallError
        with tempfile.TemporaryDirectory() as tmp:
            ledger=RequestBudget(Path(tmp)/'b.json',.1,.1)
            def expired(b,**kw):
                raise ModelCallError('Failed to authenticate',0.0,True)
            with self.assertRaises(ModelCallError):ledger.call(expired,{},case='auth')
            self.assertEqual(float(ledger.accounted),0.0)
            self.assertEqual(ledger.calls[0]['cost_basis'],'preflight')
    def test_reserves_before_call_and_does_not_start_unaffordable_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls=[]
            def fake(b,budget_usd=None,**kw):
                calls.append(budget_usd)
                return fixed_plan(b),{"estimated_cost_usd":.04}
            b=rich_fixture()
            r=run_live_eval({"dev":b,"test":b},tmp,max_usd=.05,call_budget_usd=.04,retries=0,proposer=fake,only={"pilot"})
            self.assertEqual(calls,[.04])
            self.assertEqual(r["spent_usd"],.04)
            self.assertIn("reserve",r["stopped"])

    def test_unknown_cost_failure_remains_reserved_after_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"budget.json"
            def fail(b,**kw):raise PipelineError("timeout")
            ledger=RequestBudget(path,.1,.06)
            with self.assertRaises(PipelineError):ledger.call(fail,{},case="x")
            resumed=RequestBudget(path,.1,.06)
            self.assertEqual(float(resumed.accounted),.06)
            with self.assertRaises(BudgetExceeded):resumed.call(fail,{},case="x")
            self.assertEqual(resumed.calls[0]["status"],"failed")

    def test_failed_case_history_survives_a_successful_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            b=rich_fixture()
            def fail(b,**kw):raise PipelineError("recorded failure")
            first=run_live_eval({"dev":b,"test":b},tmp,max_usd=.2,call_budget_usd=.1,proposer=fail,only={"pilot"})
            self.assertEqual(first["failed_calls"],2)
            def good(b,**kw):return fixed_plan(b),{"estimated_cost_usd":.01}
            later=run_live_eval({"dev":b,"test":b},tmp,max_usd=1.0,call_budget_usd=.1,proposer=good,only={"pilot"})
            self.assertEqual(later["failed_calls"],2)
            self.assertTrue(any(x["status"]=="failed" for x in later["attempt_history"]))
            self.assertTrue(any(x["status"]=="complete" for x in later["attempt_history"]))
            self.assertGreaterEqual(later["spent_usd"],.2)

    def test_invalid_cost_and_budget_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            for maximum,per in [(float('nan'),.1),(1,0),(-1,.1)]:
                with self.assertRaises(ValueError):RequestBudget(Path(tmp)/'b.json',maximum,per)

    def test_provider_overrun_is_recorded_and_stops_further_calls(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger=RequestBudget(Path(tmp)/'b.json',1,.1)
            ledger.call(lambda b: ({}, {"estimated_cost_usd":.2}),{},case='x')
            self.assertTrue(ledger.calls[0]['overrun'])
            with self.assertRaises(BudgetExceeded):ledger.call(lambda b: ({},{}),{},case='y')

    def test_failed_request_overrun_stops_calls_and_survives_restart(self):
        from pipelinemedic.agent import ModelCallError
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'budget.json'
            ledger = RequestBudget(path, 1, .1)
            failure = ModelCallError('simulated request failure', reported_cost_usd=.2)
            def failed(bundle):
                raise failure
            with self.assertRaises(ModelCallError) as caught:
                ledger.call(failed, {}, case='failed-overrun')
            self.assertIs(caught.exception, failure)
            self.assertEqual(float(ledger.accounted), .2)
            self.assertTrue(json.loads(path.read_text())['calls'][0]['overrun'])
            invoked = []
            def followup(bundle):
                invoked.append(True)
                return {}, {'estimated_cost_usd': .01}
            for budget in [ledger, RequestBudget(path, 2, .5)]:
                with self.assertRaises(BudgetExceeded):
                    budget.call(followup, {}, case='must-not-start')
                self.assertEqual(len(budget.calls), 1)
            self.assertEqual(invoked, [])

    def test_failed_request_within_reservation_allows_followup(self):
        from pipelinemedic.agent import ModelCallError
        for cost in [.05, .1]:
            with self.subTest(cost=cost), tempfile.TemporaryDirectory() as tmp:
                ledger = RequestBudget(Path(tmp)/'budget.json', 1, .1)
                def failed(bundle):
                    raise ModelCallError('simulated failure', reported_cost_usd=cost)
                with self.assertRaises(ModelCallError):
                    ledger.call(failed, {}, case='within-reservation')
                self.assertFalse(ledger.calls[0].get('overrun', False))
                ledger.call(lambda b: ({}, {'estimated_cost_usd': .01}), {}, case='followup')
                self.assertEqual(len(ledger.calls), 2)

    def test_legacy_failed_overrun_is_blocked_without_explicit_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'budget.json'
            path.write_text(json.dumps({'calls':[{
                'id':1, 'case':'old-error', 'status':'failed', 'reserved_usd':.1,
                'reported_cost_usd':.2, 'accounted_usd':.2}]}))
            ledger = RequestBudget(path, 2, .5)
            with self.assertRaises(BudgetExceeded):
                ledger.call(lambda b: self.fail('A legacy overrun must block the provider'), {}, case='blocked')
            self.assertEqual(len(ledger.calls), 1)

if __name__=='__main__':unittest.main()
