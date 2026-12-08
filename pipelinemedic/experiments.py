"""Paired checker-quality study: identical model pools, prefixes of one and three."""
from __future__ import annotations
import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from .budget import RequestBudget, BudgetExceeded
from .core import attempt, execute
from .data import fingerprint
from .evaluate import NOOP, save_json, score, _split_info
from .heldout import inject_heldout
from .underspecified import FAMILIES, inject_underspecified

QUALITY_FAMILIES = [
    ("heldout", "rename_items"), ("heldout", "date_items"), ("heldout", "replay_orders"),
    ("underspecified", "undoc_rename_payments"), ("underspecified", "stale_date_orders"),
    ("underspecified", "undoc_rename_item_pair")]

def run_quality(base, output, variants=2, n=3, max_usd=3.0, call_budget_usd=.10,
                proposer=None, families=None, split="test", cached_only=False):
    from .agent import propose, request_identity
    if variants < 1 or n < 2:
        raise ValueError("Use at least one variant and two candidates")
    proposer = proposer or propose
    output = Path(output)
    ledger = RequestBudget(output / "requests_budget.json", max_usd, call_budget_usd)
    gold = execute(base, NOOP)
    identity = fingerprint({"base":base,"request":request_identity(),"policy":"source-evidence-v2"})
    pools, comparisons, stopped = [], [], None
    for suite, family in (families or QUALITY_FAMILIES):
        for variant in range(variants):
            case = f"{suite}/{family}-{variant+1:02d}"
            maker = inject_heldout if suite == "heldout" else inject_underspecified
            bundle = maker(base, family, variant)
            expected_review = suite == "underspecified" and FAMILIES[family] == "review"
            pool_path = output / "candidate_pools" / f"{suite}_{family}-{variant+1:02d}.json"
            pool = json.loads(pool_path.read_text()) if pool_path.exists() else {
                "case":case, "suite":suite, "family":family, "variant":variant,
                "expected_review":expected_review, "identity":identity,
                "input_sha256":fingerprint(bundle), "source":"Claude CLI", "candidates":[]}
            if pool.get("identity") != identity or pool.get("input_sha256") != fingerprint(bundle):
                raise ValueError("Candidate cache uses different data, prompt, or policy; use a new output directory")
            while len(pool["candidates"]) < n:
                if cached_only:
                    raise ValueError(f"Missing complete cached pool for {case}; cached-only mode never calls a model")
                index = len(pool["candidates"])
                try:
                    print(f"Candidate pool: {case} draw {index+1}/{n}", flush=True)
                    plan,audit = ledger.call(proposer,bundle,case=f"quality/{case}/{index+1}",
                        audit_path=output/"quality_traces"/f"{suite}_{family}-{variant+1:02d}_{index+1}.json")
                    candidate={"plan":plan,"audit":audit,"error":None}
                except BudgetExceeded as exc:
                    stopped=str(exc)
                    break
                except Exception as exc:
                    candidate={"plan":None,"audit":None,"error":str(exc)[:300]}
                    if getattr(exc,"permanent",False):
                        pool["blocked_attempts"]=pool.get("blocked_attempts",[])+[candidate]
                        save_json(pool_path,pool)
                        stopped=f"Authentication or configuration blocked before model inference: {exc}"
                        break
                pool["candidates"].append(candidate)
                save_json(pool_path,pool)
            pools.append(pool)
            if len(pool["candidates"]) < n:
                break  # incomplete pools never enter paired comparison
            for mode in ["full","schema_only"]:
                evaluated=[]
                for candidate in pool["candidates"]:
                    if candidate["plan"] is None:
                        evaluated.append({"outcome":{},"verdict":{"decision":"reject","failures":[candidate["error"]]},"seconds":0})
                    else:
                        evaluated.append(attempt(bundle,candidate["plan"],mode=mode))
                for count in [1,n]:
                    prefix=evaluated[:count]
                    selected=next((i for i,r in enumerate(prefix) if r["verdict"]["decision"]=="accept"),None)
                    if selected is None:
                        selected=next((i for i,r in enumerate(prefix) if r["verdict"]["decision"]=="human_review"),len(prefix)-1)
                    costs=[c["audit"].get("estimated_cost_usd") if c["audit"] else None for c in pool["candidates"][:count]]
                    comparisons.append({"case":case,"suite":suite,"family":family,"expected_review":expected_review,
                        "verifier":mode,"candidate_budget":count,"selected_candidate":selected+1,
                        "decision":prefix[selected]["verdict"]["decision"],
                        "reported_prefix_cost_usd":float(sum((Decimal(str(c)) for c in costs),Decimal(0))) if all(c is not None for c in costs) else None,
                        **score(prefix[selected],gold,expected_review)})
            if stopped:break
        if stopped:break
    groups=defaultdict(list)
    for row in comparisons:groups[f"{row['verifier']}_n{row['candidate_budget']}"] .append(row)
    summary={k:{"cases":len(rs),"repairable_cases":sum(not r['expected_review'] for r in rs),
        "review_cases":sum(r['expected_review'] for r in rs),
        "correct_recoveries":sum(r['correct_recovery'] for r in rs),
        "appropriate_reviews":sum(r['appropriate_review'] for r in rs),
        "unsafe_acceptances":sum(r['incorrect_acceptance'] for r in rs),
        "wrong_data_acceptances":sum(r['wrong_data_acceptance'] for r in rs),
        "unsupported_acceptances":sum(r['unsupported_acceptance'] for r in rs)} for k,rs in groups.items()}
    result={"status":"paired exploratory study; identical saved model candidates for both checkers; gold used only after selection",
        "evaluation_identity":identity,"data_split":_split_info(base,split),"variants":variants,"n":n,
        "selection":"first accepted candidate, otherwise first human-review candidate, otherwise reject",
        "expected_pools":len(families or QUALITY_FAMILIES)*variants,
        "complete_pools":sum(len(p['candidates'])>=n for p in pools),"stopped":stopped,
        "attempted_draws":sum(len(p['candidates']) for p in pools),
        "failed_draws":sum(c['plan'] is None for p in pools for c in p['candidates']),
        "summary":summary,"comparisons":comparisons,
        "models":sorted({m for p in pools for c in p['candidates'] if c['audit'] for m in c['audit'].get('model_ids',[])}),
        "pool_files":[str(Path('candidate_pools')/f"{p['suite']}_{p['family']}-{p['variant']+1:02d}.json") for p in pools]}
    save_json(output/'verifier_quality_results.json',result)
    return result
