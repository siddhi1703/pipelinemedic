"""Gold scoring is isolated here, outside the runtime agent and verifier."""
from __future__ import annotations
import copy
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from .core import attempt, execute, fixed_plan, make_reports, verify
from .data import fingerprint
from .heldout import heldout_suite, inject_heldout
from .scenarios import inject, pilot_suite
from .budget import RequestBudget, BudgetExceeded

NOOP = {"operations": [], "human_review": False, "reason": "Unrepaired input"}

def score(run, gold, expect_review=False):
    verdict, outcome = run["verdict"]["decision"], run["outcome"]
    accepted = verdict == "accept"
    if "tables" not in outcome:
        return {"correct_recovery": False, "appropriate_review": expect_review and verdict == "human_review",
                "incorrect_acceptance": accepted, "unsupported_acceptance": accepted and expect_review,
                "wrong_data_acceptance": False, "data_matches_reference": None,
                "payment_error": None, "valid_record_changes": None}
    changes = 0
    for t, rows in gold["tables"].items():
        columns = sorted(rows[0])
        def bag(rs): return Counter(tuple(r.get(c) for c in columns) for r in rs)
        a, b = bag(rows), bag(outcome["tables"][t])
        changes += sum((a-b).values()) + sum((b-a).values())
    correct = changes == 0 and outcome["metrics"] == gold["metrics"]
    return {"correct_recovery": accepted and correct and not expect_review,
            "appropriate_review": expect_review and verdict == "human_review",
            "incorrect_acceptance": accepted and (not correct or expect_review),
            "unsupported_acceptance": accepted and expect_review,
            "wrong_data_acceptance": accepted and not correct, "data_matches_reference": correct,
            "payment_error": str(abs(Decimal(outcome["metrics"]["payment_total"])-Decimal(gold["metrics"]["payment_total"]))), "valid_record_changes": changes}

def save_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2))
    tmp.replace(path)

def run_pilot(base, output, split="dev"):
    output = Path(output)
    gold = execute(base, NOOP)
    # Evaluation references are never passed into fixed_plan(), propose(), or verify().
    save_json(output / "evaluation_only" / f"pilot_reference_metrics_{split}.json", gold["metrics"])
    rows = []
    for case_id, kind, variant in pilot_suite():
        bundle = inject(base, kind, variant)
        for name, plan, checked in [("unrepaired", NOOP, False), ("fixed_rules", fixed_plan(bundle), False), ("fixed_rules_with_verifier", fixed_plan(bundle), True)]:
            run = attempt(bundle, plan, checker=checked)
            rows.append({"scenario": case_id, "family": kind, "method": name, "decision": run["verdict"]["decision"], "failures": run["verdict"]["failures"], "seconds": run["seconds"], **score(run, gold, kind == "ambiguous")})
        print(f"Pilot: {case_id}", flush=True)
    summaries = {}
    for name in ["unrepaired", "fixed_rules", "fixed_rules_with_verifier"]:
        selected = [x for x in rows if x["method"] == name]
        summaries[name] = {"scenarios": len(selected), "repairable_cases": sum(x["family"] != "ambiguous" for x in selected), "correct_recoveries": sum(x["correct_recovery"] for x in selected),
            "review_cases": sum(x["family"] == "ambiguous" for x in selected), "appropriate_reviews": sum(x["appropriate_review"] for x in selected), "incorrect_acceptances": sum(x["incorrect_acceptance"] for x in selected),
            "wrong_data_acceptances":sum(x.get("wrong_data_acceptance",False) for x in selected),
            "unsupported_acceptances":sum(x.get("unsupported_acceptance",False) for x in selected),
            "mean_runtime_seconds": sum(x["seconds"] for x in selected)/len(selected)}
    result = {"benchmark_status": "development pilot; NOT a held-out final evaluation", "suite": "30 synthetic scenarios: six variants each of rename, date, replay, combined, and ambiguous", "data_split": _split_info(base, split), "reference_metrics": gold["metrics"], "summary": summaries, "cases": rows}
    save_json(output / "pilot_results.json", result)
    return result

def checker_challenges(base, output):
    """Controlled bad candidates probe checker quality, not language-model quality."""
    gold = execute(base, NOOP)
    challenges = []
    replay = inject(base, "replay")
    wrong = execute(replay, NOOP)
    challenges.append(("Repeated payment batch retained", replay, wrong))
    missing = copy.deepcopy(gold)
    missing["tables"]["payments"] = missing["tables"]["payments"][1:]
    missing["metrics"] = make_reports(missing["tables"])
    challenges.append(("A legitimate payment record deleted", base, missing))
    changed = copy.deepcopy(gold)
    row = next(r for r in changed["tables"]["orders"] if r["order_delivered_customer_date"] and r["order_delivered_customer_date"][5:7] != r["order_delivered_customer_date"][8:10] and int(r["order_delivered_customer_date"][8:10]) <= 12)
    v = row["order_delivered_customer_date"]
    row["order_delivered_customer_date"] = v[:5]+v[8:10]+"-"+v[5:7]+v[10:]
    changed["metrics"] = make_reports(changed["tables"])
    challenges.append(("Day and month swapped in one valid date", base, changed))
    results = [{"challenge": name, "full": verify(b, candidate, "full"), "schema_only": verify(b, candidate, "schema_only")} for name,b,candidate in challenges]
    save_json(Path(output) / "checker_challenges.json", {"status": "hand-constructed negative controls, not AI-generated repairs", "cases": results})
    return results

def _summaries(rows, review_family):
    out = {}
    for name in ["unrepaired", "fixed_rules", "fixed_rules_with_verifier"]:
        sel = [x for x in rows if x["method"] == name]
        out[name] = {
            "scenarios": len(sel),
            "repairable_cases": sum(x["family"] != review_family for x in sel),
            "correct_recoveries": sum(x["correct_recovery"] for x in sel),
            "review_cases": sum(x["family"] == review_family for x in sel),
            "appropriate_reviews": sum(x["appropriate_review"] for x in sel),
            "incorrect_acceptances": sum(x["incorrect_acceptance"] for x in sel),
            "wrong_data_acceptances":sum(x.get("wrong_data_acceptance",False) for x in sel),
            "unsupported_acceptances":sum(x.get("unsupported_acceptance",False) for x in sel),
            "mean_runtime_seconds": sum(x["seconds"] for x in sel) / len(sel) if sel else 0,
        }
    return out


def run_heldout(base, output, split="test"):
    """A genuinely held-out evaluation on unseen fault families.

    The faults here are disjoint from the development pilot (new columns,
    formats, tables, and compositions). The controller and verifier have no
    family-specific logic, so this tests generalization, not memorization. Gold
    is computed only from the clean base and isolated under evaluation_only/.
    """
    output = Path(output)
    gold = execute(base, NOOP)
    save_json(output / "evaluation_only" / f"heldout_reference_metrics_{split}.json", gold["metrics"])
    rows = []
    for case_id, kind, variant in heldout_suite():
        bundle = inject_heldout(base, kind, variant)
        review = kind.startswith("ambiguous")
        for name, plan, checked in [("unrepaired", NOOP, False),
                                    ("fixed_rules", fixed_plan(bundle), False),
                                    ("fixed_rules_with_verifier", fixed_plan(bundle), True)]:
            run = attempt(bundle, plan, checker=checked)
            rows.append({"scenario": case_id, "family": kind, "method": name,
                         "decision": run["verdict"]["decision"], "failures": run["verdict"]["failures"],
                         "seconds": run["seconds"],
                         **score(run, gold, review)})
        print(f"Held-out: {case_id}", flush=True)
    result = {"benchmark_status": "held-out evaluation; fault families disjoint from the development pilot",
              "suite": "24 scenarios: four variants each of rename_items, date_items, replay_orders, "
                       "rename_payments_alt, triple_items, and ambiguous_estimated",
              "data_split": _split_info(base, split), "reference_metrics": gold["metrics"],
              "summary": _summaries(rows, "ambiguous_estimated"), "cases": rows}
    save_json(output / "heldout_results.json", result)
    return result


def run_candidate_experiment(base, output, families=("date", "rename"), n=3):
    """One-vs-N candidate experiment.

    The agent draws N independent proposals for each fault; the verifier selects
    the first candidate it ACCEPTS (it never sees gold). We then score whether
    the single first candidate and the verifier-selected best-of-N were actually
    correct. This tests whether candidate diversity plus verifier selection
    raises correct recoveries over a single sample.
    """
    from .agent import propose_candidates
    output = Path(output)
    gold = execute(base, NOOP)
    results = []
    for kind in families:
        print(f"Candidate experiment: {kind}", flush=True)
        bundle = inject(base, kind, 0)
        review = kind == "ambiguous"
        candidates = propose_candidates(bundle, n, output / "candidate_traces" / kind)
        evaluated = []
        for plan, audit in candidates:
            if plan is None:
                evaluated.append({"plan": None, "error": audit.get("error"),
                                  "decision": "reject", "correct_recovery": False,
                                  "incorrect_acceptance": False, "cost_usd": None})
                continue
            run = attempt(bundle, plan, checker=True)
            s = score(run, gold, review)
            evaluated.append({"plan": plan, "decision": run["verdict"]["decision"],
                              "correct_recovery": s["correct_recovery"],
                              "appropriate_review": s["appropriate_review"],
                              "incorrect_acceptance": s["incorrect_acceptance"],
                              "cost_usd": audit.get("estimated_cost_usd")})

        def select(cands):  # verifier-selected, with no access to gold
            for c in cands:
                if c["decision"] == "accept":
                    return c
            for c in cands:
                if c["decision"] == "human_review":
                    return c
            return cands[0]

        first = evaluated[0]
        best = select(evaluated)
        correct_key = "appropriate_review" if review else "correct_recovery"
        results.append({
            "family": kind, "n": n,
            "one_candidate": {"decision": first["decision"], "correct": first.get(correct_key, False)},
            "best_of_n": {"decision": best["decision"], "correct": best.get(correct_key, False)},
            "distinct_plans": len({json.dumps(c["plan"], sort_keys=True) for c in evaluated if c["plan"] is not None}),
            "candidates": evaluated,
            "total_cost_usd": sum((c.get("cost_usd") or 0) for c in evaluated),
        })
    out = {"status": "preliminary 1-vs-N candidate experiment; verifier-selected; not a held-out performance claim",
           "results": results}
    save_json(output / "candidate_experiment.json", out)
    return out


def run_live_pilot(base, output, max_cases=4):
    from .agent import propose
    output = Path(output)
    gold = execute(base, NOOP)
    cases = []
    for kind in ["rename", "date", "replay", "ambiguous"][:max_cases]:
        print(f"Claude development case: {kind}", flush=True)
        bundle = inject(base, kind, 0)
        start = perf_counter()
        try:
            plan, audit = propose(bundle, output / "claude_traces" / f"{kind}.json")
            runs = {}
            for label, checked in [("agent_alone", False), ("agent_with_verifier", True)]:
                run = attempt(bundle, plan, checker=checked)
                runs[label] = {"decision": run["verdict"]["decision"], "failures": run["verdict"]["failures"], "execution_seconds": run["seconds"], **score(run, gold, kind == "ambiguous")}
            cases.append({"family": kind, "plan": plan, "claude_seconds": audit["seconds"], "estimated_cost_usd": audit["estimated_cost_usd"], "runs": runs})
        except Exception as e:
            cases.append({"family": kind, "error": str(e), "seconds": perf_counter()-start})
        save_json(output / "claude_pilot_results.json", {"status": "four development smoke cases; same model proposal reused for paired comparison; not a held-out performance claim", "cases": cases})
    return cases


def _split_info(base, split):
    return {"split": split, "orders": sum(len(b["rows"]) for b in base["batches"] if b["table"] == "orders"),
            "assignment": "salted SHA-256 of order_id; whole orders stay in one split"}


def _summarize(rows, methods, review_of):
    out = {}
    for name in methods:
        sel = [x for x in rows if x["method"] == name]
        if not sel:
            continue
        out[name] = {
            "scenarios": len(sel),
            "repairable_cases": sum(not review_of(x) for x in sel),
            "correct_recoveries": sum(x["correct_recovery"] for x in sel),
            "review_cases": sum(review_of(x) for x in sel),
            "appropriate_reviews": sum(x["appropriate_review"] for x in sel),
            "incorrect_acceptances": sum(x["incorrect_acceptance"] for x in sel),
            "wrong_data_acceptances":sum(x.get("wrong_data_acceptance",False) for x in sel),
            "unsupported_acceptances":sum(x.get("unsupported_acceptance",False) for x in sel),
            "mean_runtime_seconds": sum(x["seconds"] for x in sel) / len(sel),
        }
    return out


def run_underspecified(base, output, split="test"):
    """Offline evaluation on faults the contract does not document.

    Compares the documented-rule controller with the inference baseline, each
    with and without the verifier. Gold comes only from the clean base of the
    given split and is stored under evaluation_only/.
    """
    from .core import infer_plan
    from .underspecified import FAMILIES, inject_underspecified, underspecified_suite
    output = Path(output)
    gold = execute(base, NOOP)
    save_json(output / "evaluation_only" / f"underspecified_reference_metrics_{split}.json", gold["metrics"])
    rows = []
    for case_id, kind, variant in underspecified_suite():
        bundle = inject_underspecified(base, kind, variant)
        review = FAMILIES[kind] == "review"
        inferred = infer_plan(bundle)
        for name, plan, checked in [("unrepaired", NOOP, False),
                                    ("fixed_rules_with_verifier", fixed_plan(bundle), True),
                                    ("inferring_rules", inferred, False),
                                    ("inferring_rules_with_verifier", inferred, True)]:
            run = attempt(bundle, plan, checker=checked)
            rows.append({"scenario": case_id, "family": kind, "expected": FAMILIES[kind], "method": name,
                         "decision": run["verdict"]["decision"], "failures": run["verdict"]["failures"],
                         "amendments": run["verdict"].get("amendments", []), "seconds": run["seconds"],
                         **score(run, gold, review)})
        print(f"Under-specified: {case_id}", flush=True)
    methods = ["unrepaired", "fixed_rules_with_verifier", "inferring_rules", "inferring_rules_with_verifier"]
    result = {"benchmark_status": "under-specified contracts; faults are NOT documented in the contract",
              "suite": "24 scenarios: four variants each of " + ", ".join(FAMILIES),
              "expected_handling": FAMILIES, "data_split": _split_info(base, split), "reference_metrics": gold["metrics"],
              "summary": _summarize(rows, methods, lambda x: x["expected"] == "review"), "cases": rows}
    save_json(output / "underspecified_results.json", result)
    return result


def live_scenarios(variants=1):
    """Every fault family of all three suites, with the data split each runs on."""
    from .underspecified import FAMILIES, inject_underspecified
    out = []
    for i in range(variants):
        for kind in ["rename", "date", "replay", "combined", "ambiguous"]:
            out.append((f"pilot/{kind}-{i + 1:02d}", "pilot", kind, "dev", kind == "ambiguous", lambda b, k=kind, v=i: inject(b, k, v)))
        for kind in ["rename_items", "date_items", "replay_orders", "rename_payments_alt", "triple_items", "ambiguous_estimated"]:
            out.append((f"heldout/{kind}-{i + 1:02d}", "heldout", kind, "test", kind == "ambiguous_estimated", lambda b, k=kind, v=i: inject_heldout(b, k, v)))
        for kind, expected in FAMILIES.items():
            out.append((f"underspecified/{kind}-{i + 1:02d}", "underspecified", kind, "test", expected == "review", lambda b, k=kind, v=i: inject_underspecified(b, k, v)))
    return out


def run_live_eval(bases, output, variants=1, max_usd=2.0, retries=1, proposer=None, only=None, call_budget_usd=0.10):
    """Scaled live evaluation: the agent on every fault family, budget-capped and resumable.

    For each scenario it records the agent's first plan alone and behind the
    verifier, whether a plan escalated for review would have been right (its
    value as a suggestion to the reviewer), the retry/fallback controller's
    final decision, and the offline baselines on the same case. A failed call is
    recorded as a failure. Re-running skips finished cases and stops before the
    total spend passes ``max_usd``.
    """
    from .agent import propose
    from .controller import EventLog, repair
    from .core import infer_plan
    output = Path(output)
    proposer = proposer or propose
    path = output / "live_eval_results.json"
    previous = json.loads(path.read_text()) if path.exists() else {}
    from .agent import request_identity
    identity = fingerprint({"policy":"source-evidence-v2", "bases":bases, "request":request_identity()})
    if previous and previous.get("evaluation_identity") != identity:
        raise ValueError("Saved live results use different data, prompt, or verifier policy; archive them and use a new output directory")
    cases = previous.get("cases", [])
    history = previous.get("attempt_history", [])
    if not history:
        history = [{"case":c["case"], "status":"failed" if "error" in c else "complete", "error":c.get("error")} for c in cases]
    done = {c["case"] for c in cases if "error" not in c}
    golds = {split: execute(b, NOOP) for split, b in bases.items()}
    log = EventLog(output / "events.jsonl")
    budget = RequestBudget(output / "requests_budget.json", max_usd, call_budget_usd)
    if previous and cases and not budget.calls:
        raise ValueError("Legacy live results have no budget ledger; use a new output directory rather than resetting spend")
    spent = float(budget.accounted)
    stopped = None
    expected_ids = {c[0] for c in live_scenarios(variants) if not only or c[1] in only}

    def write():
        methods = ["agent_alone", "agent_with_verifier", "controller", "inferring_rules_with_verifier", "fixed_rules_with_verifier"]
        flat = [{"family": c["family"], "suite": c["suite"], "review": c["expected_review"], "method": m, **c["runs"][m]}
                for c in cases if "runs" in c for m in methods]
        summary = {suite: _summarize([r for r in flat if r["suite"] == suite], methods, lambda x: x["review"])
                   for suite in ["pilot", "heldout", "underspecified"]}
        summary["all"] = _summarize(flat, methods, lambda x: x["review"])
        reviewed = [c for c in cases if c.get("suggestion_correct") is not None]
        save_json(path, {"status": "scaled live evaluation; pilot families on the dev split, held-out and under-specified on the test split",
                         "evaluation_identity": identity,
                         "variants": variants, "max_usd": max_usd, "spent_usd": spent, "stopped": stopped, "retries": retries,
                         "expected_cases": len(expected_ids),
                         "completed_cases": sum(c["case"] in expected_ids and "runs" in c for c in cases),
                         "failed_cases": sum(c["case"] in expected_ids and "error" in c for c in cases),
                         "summary_denominator": "completed cases only; failed and pending cases are counted separately",
                         "data_splits": {s: _split_info(b, s) for s, b in bases.items()},
                         "summary": summary,
                         "attempt_history": history, "budget_ledger": "requests_budget.json",
                         "reserved_or_reported_spend_usd": float(budget.accounted),
                         "failed_calls": sum(c["status"] == "failed" for c in budget.calls),
                         "suggestions": {"escalated_with_plan": len(reviewed), "plan_would_have_been_correct": sum(c["suggestion_correct"] for c in reviewed)},
                         "cases": cases})

    for case_id, suite, kind, split, review, make in live_scenarios(variants):
        if case_id in done or (only and suite not in only):
            continue
        if budget.accounted + budget.per_call > budget.maximum:
            stopped = f"budget cannot reserve ${call_budget_usd:.2f} before {case_id}"
            break
        print(f"Live: {case_id}", flush=True)
        bundle, gold = make(bases[split]), golds[split]
        trace = output / "live_traces" / f"{case_id.replace('/', '_')}.json"
        t0 = perf_counter()
        try:
            first = budget.call(proposer, bundle, case=case_id, audit_path=trace)
        except BudgetExceeded as e:
            stopped = str(e)
            break
        except Exception as e:  # a failed call is a recorded failure, not a fabricated plan
            cases[:] = [c for c in cases if c["case"] != case_id]
            cases.append({"case": case_id, "suite": suite, "family": kind, "split": split, "expected_review": review,
                          "error": str(e)[:300], "seconds": perf_counter() - t0})
            history.append({"case":case_id, "status":"failed", "error":str(e)[:300]})
            spent = float(budget.accounted)
            log.emit(case=case_id, stage="agent", attempt=1, decision="error", detail=str(e)[:200], seconds=perf_counter() - t0, cost_usd=None)
            write()
            if getattr(e,"permanent",False):
                stopped=f"Authentication or configuration blocked: {e}"
                break
            continue
        plan, audit = first
        runs = {}
        for label, checked in [("agent_alone", False), ("agent_with_verifier", True)]:
            run = attempt(bundle, plan, checker=checked)
            runs[label] = {"decision": run["verdict"]["decision"], "failures": run["verdict"]["failures"][:3], "seconds": run["seconds"], **score(run, gold, review)}
        suggestion_correct = None
        if review and not plan["human_review"]:
            suggestion_correct = score(attempt(bundle, plan, checker=False), gold)["correct_recovery"]

        def retry_proposer(b, feedback=None):
            return budget.call(proposer, b, case=case_id, audit_path=trace.with_name(trace.stem + "_retry.json"), feedback=feedback)

        final = repair(bundle, case_id, retry_proposer, retries=retries, first=first, log=log, backoff=0)
        final_run = final["run"] or {"verdict": {"decision": "human_review", "failures": final["reasons"]}, "outcome": {}}
        runs["controller"] = {"decision": final["decision"], "source": final["source"], "attempts": len(final["trail"]),
                              "failures": final_run["verdict"]["failures"][:3], "seconds": final["seconds"], **score(final_run, gold, review)}
        for name, fn in [("inferring_rules_with_verifier", infer_plan), ("fixed_rules_with_verifier", fixed_plan)]:
            run = attempt(bundle, fn(bundle))
            runs[name] = {"decision": run["verdict"]["decision"], "failures": run["verdict"]["failures"][:3], "seconds": run["seconds"], **score(run, gold, review)}
        cost = final["cost_usd"]
        spent = float(budget.accounted)
        cases[:] = [c for c in cases if c["case"] != case_id]
        history.append({"case":case_id, "status":"complete", "error":None})
        cases.append({"case": case_id, "suite": suite, "family": kind, "split": split, "expected_review": review,
                      "plan": plan, "claude_seconds": audit.get("seconds"), "cost_usd": cost,
                      "suggestion_correct": suggestion_correct, "controller_trail": [{k: v for k, v in s.items() if k != "plan"} for s in final["trail"]],
                      "runs": runs})
        write()
    write()
    return json.loads(path.read_text())
