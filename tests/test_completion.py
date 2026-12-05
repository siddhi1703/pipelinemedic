"""Under-specified contracts, the gold split, retry/fallback, live evaluation and monitoring."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from pipelinemedic.agent import observe
from pipelinemedic.controller import EventLog, repair
from pipelinemedic.core import PipelineError, attempt, execute, fixed_plan, infer_plan
from pipelinemedic.dashboard import alerts, read_events, render
from pipelinemedic.data import DATE_COLUMNS, ISO, KEYS, bundle_from_tables, split_bundle, split_of
from pipelinemedic.evaluate import NOOP, run_live_eval, run_underspecified, score
from pipelinemedic.underspecified import FAMILIES, inject_underspecified, underspecified_suite


def rich_fixture():
    """Eight orders whose dates include days above and below 12 in every column."""
    orders, items, payments = [], [], []
    for i in range(8):
        oid = f"o{i}"
        day = [3, 14, 7, 21, 11, 26, 5, 18][i]
        stamp = lambda d, h=10: f"2017-0{1 + i % 8}-{d:02d} {h:02d}:15:00"
        orders.append({"order_id": oid, "customer_id": f"c{i}", "order_status": "delivered" if i % 3 else "shipped",
                       "order_purchase_timestamp": stamp(day, 8), "order_approved_at": stamp(day, 9),
                       "order_delivered_carrier_date": stamp(day, 11), "order_delivered_customer_date": stamp(day, 20) if i % 3 else "",
                       "order_estimated_delivery_date": stamp(day, 12 + i % 2 * 10)})
        for seq in range(1, 2 + i % 2):
            items.append({"order_id": oid, "order_item_id": str(seq), "product_id": f"p{i}{seq}", "seller_id": f"s{i % 3}",
                          "shipping_limit_date": stamp(day, 13), "price": f"{10 + i}.{seq}0", "freight_value": f"{i}.5{seq}"})
        payments.append({"order_id": oid, "payment_sequential": "1", "payment_type": ["credit_card", "boleto", "voucher"][i % 3],
                         "payment_installments": str(1 + i % 4), "payment_value": f"{20 + i * 3}.25"})
    return bundle_from_tables({"orders": orders, "items": items, "payments": payments})


def op_rename(t, s, d):
    return {"op": "rename_column", "table": t, "source": s, "target": d}


def plan(*ops, review=False):
    return {"operations": list(ops), "human_review": review, "reason": "test"}


class SplitTests(unittest.TestCase):
    def test_splits_are_disjoint_complete_and_keep_orders_whole(self):
        base = rich_fixture()
        dev, test = split_bundle(base, "dev", 0.5), split_bundle(base, "test", 0.5)
        for t in KEYS:
            ids = lambda b: {r["order_id"] for x in b["batches"] if x["table"] == t for r in x["rows"]}
            self.assertFalse(ids(dev) & ids(test))
            self.assertEqual(ids(dev) | ids(test), ids(base))
        for b in (dev, test):  # every item/payment's order is in the same split
            orders = {r["order_id"] for x in b["batches"] if x["table"] == "orders" for r in x["rows"]}
            for x in b["batches"]:
                self.assertTrue({r["order_id"] for r in x["rows"]} <= orders)

    def test_assignment_is_deterministic(self):
        self.assertEqual([split_of(f"id{i}") for i in range(50)], [split_of(f"id{i}") for i in range(50)])
        self.assertEqual(split_bundle(rich_fixture(), "all"), rich_fixture())
        with self.assertRaises(ValueError):
            split_bundle(rich_fixture(), "train")


class UnderspecifiedTests(unittest.TestCase):
    def setUp(self):
        self.base = rich_fixture()
        self.gold = execute(self.base, NOOP)

    def test_documented_rules_never_accept_an_undocumented_fault(self):
        for case, kind, v in underspecified_suite():
            with self.subTest(case=case):
                b = inject_underspecified(self.base, kind, v)
                self.assertNotEqual(attempt(b, fixed_plan(b))["verdict"]["decision"], "accept")

    def test_inference_recovers_repair_families_and_escalates_review_families(self):
        for case, kind, v in underspecified_suite():
            with self.subTest(case=case):
                b = inject_underspecified(self.base, kind, v)
                run = attempt(b, infer_plan(b))
                s = score(run, self.gold, FAMILIES[kind] == "review")
                self.assertFalse(s["incorrect_acceptance"])
                if FAMILIES[kind] == "review":
                    self.assertTrue(s["appropriate_review"], run["verdict"])
                else:
                    self.assertTrue(s["correct_recovery"], run["verdict"])

    def test_contract_is_left_silent(self):
        b = inject_underspecified(self.base, "undoc_combined", 0)
        self.assertEqual(b["contracts"], self.base["contracts"])

    def test_interchangeable_numeric_columns_cannot_be_confirmed_either_way(self):
        b = inject_underspecified(self.base, "undoc_rename_item_pair", 0)
        right = plan(op_rename("items", "unit_price_brl", "price"), op_rename("items", "shipping_fee_brl", "freight_value"))
        swapped = plan(op_rename("items", "unit_price_brl", "freight_value"), op_rename("items", "shipping_fee_brl", "price"))
        for p in (right, swapped):
            v = attempt(b, p)["verdict"]
            self.assertEqual(v["decision"], "human_review")
            self.assertEqual(v["suggested_plan"], p)
        # Without the verifier the swapped plan would silently corrupt totals.
        self.assertTrue(score(attempt(b, swapped, checker=False), self.gold)["incorrect_acceptance"])

    def test_type_inconsistent_mapping_is_rejected(self):
        b = inject_underspecified(self.base, "undoc_rename_typed", 0)
        bad = plan(op_rename("payments", "pay_method", "payment_installments"), op_rename("payments", "num_installments", "payment_type"))
        v = attempt(b, bad)["verdict"]
        self.assertEqual(v["decision"], "reject")
        self.assertIn("do not fit the documented types", v["failures"][0])

    def test_unique_numeric_mapping_is_not_proof_of_meaning(self):
        b = copy.deepcopy(self.base)
        original = execute(self.base, NOOP)["metrics"]["payment_total"]
        for batch in b["batches"]:
            if batch["table"] == "payments":
                for row in batch["rows"]:
                    row.pop("payment_value")
                    row["unrelated_amount"] = "999.99"
        guess = plan(op_rename("payments", "unrelated_amount", "payment_value"))
        unverified = attempt(b, guess, checker=False)
        self.assertNotEqual(unverified["outcome"]["metrics"]["payment_total"], original)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "accepted.duckdb"
            checked = attempt(b, guess, db_path=target)
            self.assertEqual(checked["verdict"]["decision"], "human_review")
            self.assertIn("trusted source evidence", checked["verdict"]["failures"][0])
            self.assertFalse(target.exists())

    def test_even_a_correct_undocumented_rename_needs_review(self):
        b = inject_underspecified(self.base, "undoc_rename_payments")
        guess = plan(op_rename("payments", "amount_brl", "payment_value"))
        checked = attempt(b, guess)
        self.assertEqual(checked["verdict"]["decision"], "human_review")
        self.assertEqual(checked["verdict"]["suggested_plan"], guess)

    def test_documented_alias_is_still_accepted(self):
        b = inject_underspecified(self.base, "undoc_rename_payments")
        b["contracts"]["payments"]["aliases"]["amount_brl"] = "payment_value"
        self.assertEqual(attempt(b, fixed_plan(b))["verdict"]["decision"], "accept")

    def test_stale_format_amendment_is_accepted_and_recorded(self):
        b = inject_underspecified(self.base, "stale_date_orders", 0)
        run = attempt(b, infer_plan(b))
        self.assertEqual(run["verdict"]["decision"], "accept")
        kinds = {(a["kind"], a["format"]) for a in run["verdict"]["amendments"]}
        self.assertEqual(kinds, {("date_format", "%d/%m/%Y %H:%M:%S")})

    def test_day_month_swap_of_stale_format_is_rejected(self):
        b = inject_underspecified(self.base, "stale_date_orders", 0)
        swap = plan(*[{"op": "parse_date", "table": "orders", "column": c, "format": "%m/%d/%Y %H:%M:%S"} for c in DATE_COLUMNS["orders"]])
        self.assertEqual(attempt(b, swap)["verdict"]["decision"], "reject")

    def test_reinterpreting_dates_that_match_the_contract_is_rejected(self):
        b = copy.deepcopy(self.base)
        for row in b["batches"][0]["rows"]:  # every day <= 12, so %Y-%d-%m also parses
            row["order_purchase_timestamp"] = row["order_purchase_timestamp"][:8] + "05" + row["order_purchase_timestamp"][10:]
        p = plan({"op": "parse_date", "table": "orders", "column": "order_purchase_timestamp", "format": "%Y-%d-%m %H:%M:%S"})
        v = attempt(b, p)["verdict"]
        self.assertEqual(v["decision"], "reject")
        self.assertIn("matches the documented format", v["failures"][0])

    def test_ambiguous_stale_dates_go_to_review(self):
        b = copy.deepcopy(self.base)
        col = "order_estimated_delivery_date"
        for i, row in enumerate(b["batches"][0]["rows"]):  # every day <= 12 and != month: day-first or month-first both fit
            row[col] = f"{1 + i % 2:02d}/{5 + i % 7:02d}/2017 10:00:00"
        self.assertTrue(infer_plan(b)["human_review"])
        guess = plan({"op": "parse_date", "table": "orders", "column": col, "format": "%d/%m/%Y %H:%M:%S"})
        self.assertEqual(attempt(b, guess)["verdict"]["decision"], "human_review")

    def test_runner_writes_split_and_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = run_underspecified(self.base, tmp, "all")
            self.assertEqual(len(out["cases"]), 4 * 24)
            s = out["summary"]["inferring_rules_with_verifier"]
            self.assertEqual(s["incorrect_acceptances"], 0)
            self.assertEqual(s["correct_recoveries"], s["repairable_cases"])
            self.assertEqual(out["summary"]["fixed_rules_with_verifier"]["correct_recoveries"], 0)
            self.assertTrue(Path(tmp, "evaluation_only", "underspecified_reference_metrics_all.json").exists())

    def test_agent_evidence_reveals_mixed_formats_without_rows(self):
        b = inject_underspecified(self.base, "stale_date_mixed", 0)
        e = observe(b)
        shapes = e["batch_manifest"][0]["date_shapes"]["order_delivered_customer_date"]
        self.assertEqual(set(shapes), {"dddd-dd-dd dd:dd:dd", "dd/dd/dddd dd:dd:dd"})
        self.assertNotIn('"c1"', json.dumps(e))  # no customer IDs
        self.assertEqual(e["documented_column_types"]["payments"]["payment_value"], "decimal")


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.base = rich_fixture()

    def test_failed_calls_are_retried_then_fallback_is_verified(self):
        b = inject_underspecified(self.base, "stale_date_orders", 0)
        calls = []

        def broken(bundle, feedback=None):
            calls.append(feedback)
            raise PipelineError("Claude request timed out; no candidate accepted")

        log = EventLog()
        r = repair(b, "t", broken, retries=2, log=log, backoff=0)
        self.assertEqual(len(calls), 3)
        self.assertEqual(r["decision"], "accept")
        self.assertEqual(r["source"], "inferring_rules")
        self.assertEqual([s["decision"] for s in r["trail"]], ["error", "error", "error", "accept"])
        self.assertEqual(log.events[-1]["stage"], "final")

    def test_rejected_plan_is_retried_with_verifier_feedback(self):
        b = inject_underspecified(self.base, "undoc_rename_typed", 0)
        b["contracts"]["payments"]["aliases"].update(
            {"pay_method": "payment_type", "num_installments": "payment_installments"})
        bad = plan(op_rename("payments", "pay_method", "payment_installments"), op_rename("payments", "num_installments", "payment_type"))
        good = plan(op_rename("payments", "pay_method", "payment_type"), op_rename("payments", "num_installments", "payment_installments"))
        seen = []

        def agent(bundle, feedback=None):
            seen.append(feedback)
            return (good if feedback else bad), {"estimated_cost_usd": 0.01}

        r = repair(b, "t", agent, retries=2, fallbacks=(), backoff=0)
        self.assertEqual((r["decision"], r["source"]), ("accept", "agent"))
        self.assertIsNone(seen[0])
        self.assertIn("conflicts with the contract", seen[1]["verifier_findings"][0])
        self.assertAlmostEqual(r["cost_usd"], 0.02)

    def test_review_stops_retries_and_nothing_unverified_is_promoted(self):
        b = inject_underspecified(self.base, "undoc_rename_item_pair", 0)
        suggestion = plan(op_rename("items", "unit_price_brl", "price"), op_rename("items", "shipping_fee_brl", "freight_value"))
        n = []

        def agent(bundle, feedback=None):
            n.append(1)
            return suggestion, {"estimated_cost_usd": 0.01}

        r = repair(b, "t", agent, retries=3, backoff=0)
        self.assertEqual(len(n), 1)
        self.assertEqual(r["decision"], "human_review")
        self.assertEqual(r["suggested_plan"], suggestion)
        self.assertIsNone(r["plan"])

    def test_offline_mode_and_event_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = EventLog(Path(tmp) / "events.jsonl")
            r = repair(inject_underspecified(self.base, "stale_date_mixed", 0), "m", None, log=log)
            self.assertEqual(r["decision"], "human_review")
            events = read_events(tmp)
            self.assertEqual([e["stage"] for e in events], ["inferring_rules", "fixed_rules", "final"])


class LiveEvalTests(unittest.TestCase):
    def setUp(self):
        self.bases = {"dev": rich_fixture(), "test": rich_fixture()}

    def test_runs_every_family_resumes_and_scores_suggestions(self):
        calls = []

        def agent(bundle, audit_path=None, feedback=None):
            calls.append(1)
            return infer_plan(bundle), {"estimated_cost_usd": 0.001, "seconds": 0.1}

        with tempfile.TemporaryDirectory() as tmp:
            out = run_live_eval(self.bases, tmp, proposer=agent)
            self.assertEqual(len(out["cases"]), 17)
            self.assertEqual(out["expected_cases"],17)
            self.assertEqual(out["completed_cases"],17)
            self.assertEqual(out["failed_cases"],0)
            first = len(calls)
            again = run_live_eval(self.bases, tmp, proposer=agent)
            self.assertEqual(len(calls), first)  # finished cases are not re-billed
            self.assertEqual(len(again["cases"]), 17)
            s = out["summary"]["all"]["controller"]
            self.assertEqual(s["incorrect_acceptances"], 0)
            self.assertEqual(s["correct_recoveries"], s["repairable_cases"])
            self.assertTrue(read_events(tmp))

    def test_budget_cap_and_failed_calls_are_recorded(self):
        def expensive(bundle, audit_path=None, feedback=None):
            return infer_plan(bundle), {"estimated_cost_usd": 1.0, "seconds": 0.1}

        def broken(bundle, audit_path=None, feedback=None):
            raise PipelineError("Claude CLI is not installed")

        with tempfile.TemporaryDirectory() as tmp:
            out = run_live_eval(self.bases, tmp, max_usd=2.0, proposer=expensive, call_budget_usd=1.0)
            self.assertEqual(len(out["cases"]), 2)
            self.assertIn("budget", out["stopped"])
        with tempfile.TemporaryDirectory() as tmp:
            out = run_live_eval(self.bases, tmp, proposer=broken, only=["heldout"])
            self.assertEqual(len(out["cases"]), 6)
            self.assertTrue(all(c["error"] == "Claude CLI is not installed" for c in out["cases"]))
            self.assertEqual(out["expected_cases"],6)
            self.assertEqual(out["completed_cases"],0)
            self.assertEqual(out["failed_cases"],6)


class MonitoringTests(unittest.TestCase):
    def test_alerts_fire_only_past_thresholds(self):
        ok = [{"stage": "final", "decision": "accept", "seconds": 1}] * 10
        self.assertEqual(alerts(ok), [])
        bad = ok + [{"stage": "final", "decision": "human_review", "seconds": 120}] * 10 + \
            [{"stage": "agent", "decision": "error", "cost_usd": None}] * 3
        self.assertEqual({a["signal"] for a in alerts(bad)}, {"escalation_rate", "p95_latency_seconds", "agent_error_rate"})

    def test_live_page_refreshes_and_tolerates_partial_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "events.jsonl").write_text('{"stage": "final", "decision": "accept", "seconds": 1}\n{"stage": "fin')
            self.assertEqual(len(read_events(tmp)), 1)
            html = render(tmp, refresh=5)
            self.assertIn('http-equiv="refresh" content="5"', html)
            self.assertNotIn("__REFRESH__", html)


if __name__ == "__main__":
    unittest.main()
