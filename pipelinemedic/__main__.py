"""Run with python -m pipelinemedic from this project directory."""
import argparse
import json
from pathlib import Path
from .data import prepare, load_sample, split_bundle
from .core import attempt, fixed_plan
from .evaluate import (NOOP, run_pilot, checker_challenges, run_live_pilot, run_heldout,
                       run_candidate_experiment, run_underspecified, run_live_eval, save_json)
from .heldout import inject_heldout
from .scenarios import inject
from .underspecified import FAMILIES, inject_underspecified

PILOT_FAULTS = ["rename", "date", "replay", "combined", "ambiguous"]
HELDOUT_FAULTS = ["rename_items", "date_items", "replay_orders", "rename_payments_alt", "triple_items", "ambiguous_estimated"]
SPLITS = ["dev", "test", "all"]


def main():
    p = argparse.ArgumentParser(description="PipelineMedic local prototype")
    sub = p.add_subparsers(dest="cmd", required=True)
    prep = sub.add_parser("prepare"); prep.add_argument("--source", required=True); prep.add_argument("--size", type=int, default=5000)

    def with_split(name, default, **kw):
        sp = sub.add_parser(name, **kw)
        sp.add_argument("--split", choices=SPLITS, default=default, help=f"data split to run on (default {default})")
        return sp

    with_split("baseline", "all")
    with_split("evaluate", "dev")
    with_split("heldout", "test")
    with_split("underspecified", "test", help="faults the contract does not document")
    with_split("checker-tests", "all")
    sub.add_parser("dashboard")
    mon = sub.add_parser("monitor", help="serve a live dashboard that refreshes from artifacts/")
    mon.add_argument("--port", type=int, default=8765); mon.add_argument("--refresh", type=int, default=5)
    live = with_split("live-pilot", "dev"); live.add_argument("--max-cases", type=int, default=4)
    lev = sub.add_parser("live-eval", help="agent on every fault family; budget-capped and resumable")
    lev.add_argument("--variants", type=int, default=1); lev.add_argument("--max-usd", type=float, default=2.0)
    lev.add_argument("--retries", type=int, default=1)
    lev.add_argument("--call-budget-usd", type=float, default=0.10)
    lev.add_argument("--suites", nargs="+", choices=["pilot", "heldout", "underspecified"])
    cand = with_split("candidate-experiment", "dev")
    cand.add_argument("--families", nargs="+", default=["date", "rename"], choices=PILOT_FAULTS)
    cand.add_argument("--n", type=int, default=3)
    quality=with_split("verifier-study", "test", help="shared candidate pools under full and weakened verification")
    quality.add_argument("--variants",type=int,default=2)
    quality.add_argument("--n",type=int,default=3)
    quality.add_argument("--max-usd",type=float,default=3.0)
    quality.add_argument("--call-budget-usd",type=float,default=.10)
    quality.add_argument("--cached-only",action="store_true")
    quality.add_argument("--output-dir",default="artifacts")
    rep = with_split("repair", "test", help="one incident through retry + fallback, logged to artifacts/events.jsonl")
    rep.add_argument("--fault", required=True, choices=PILOT_FAULTS + HELDOUT_FAULTS + list(FAMILIES))
    rep.add_argument("--variant", type=int, default=0); rep.add_argument("--retries", type=int, default=2)
    rep.add_argument("--offline", action="store_true", help="skip the agent; deterministic fallbacks only")
    demo = sub.add_parser("demo"); demo.add_argument("--fault", choices=PILOT_FAULTS, default="replay"); demo.add_argument("--agent", action="store_true")
    args = p.parse_args()
    data, out = Path("data/olist_5000"), Path("artifacts")
    if args.cmd == "prepare":
        print(json.dumps(prepare(args.source, data, args.size), indent=2)); return
    if args.cmd == "dashboard":
        from .dashboard import build
        print(f"Wrote {build(out)}"); return
    if args.cmd == "monitor":
        from .dashboard import serve
        serve(out, args.port, args.refresh); return
    full = load_sample(data)
    base = split_bundle(full, getattr(args, "split", "all"))
    if args.cmd == "baseline":
        run = attempt(base, NOOP, db_path=out / "baseline.duckdb")
        save_json(out / "baseline.json", {"verdict": run["verdict"], "metrics": run["outcome"].get("metrics"), "seconds": run["seconds"], "split": args.split})
        print(json.dumps(json.loads((out / "baseline.json").read_text()), indent=2))
    elif args.cmd == "evaluate":
        result = run_pilot(base, out, args.split); print(json.dumps(result["summary"], indent=2))
    elif args.cmd == "heldout":
        result = run_heldout(base, out, args.split); print(json.dumps(result["summary"], indent=2))
    elif args.cmd == "underspecified":
        result = run_underspecified(base, out, args.split); print(json.dumps(result["summary"], indent=2))
    elif args.cmd == "checker-tests":
        print(json.dumps(checker_challenges(base, out), indent=2))
    elif args.cmd == "live-pilot":
        print(json.dumps(run_live_pilot(base, out, args.max_cases), indent=2))
    elif args.cmd == "live-eval":
        bases = {"dev": split_bundle(full, "dev"), "test": split_bundle(full, "test")}
        result = run_live_eval(bases, out, args.variants, args.max_usd, args.retries, only=args.suites, call_budget_usd=args.call_budget_usd)
        print(json.dumps({"spent_usd": result["spent_usd"], "stopped": result["stopped"], "summary": result["summary"]["all"],
                          "suggestions": result["suggestions"]}, indent=2))
    elif args.cmd == "candidate-experiment":
        print(json.dumps(run_candidate_experiment(base, out, tuple(args.families), args.n), indent=2))
    elif args.cmd == "verifier-study":
        from .experiments import run_quality
        result=run_quality(base,args.output_dir,args.variants,args.n,args.max_usd,args.call_budget_usd,split=args.split,cached_only=args.cached_only)
        print(json.dumps({"summary":result["summary"],"stopped":result["stopped"]},indent=2))
    elif args.cmd == "repair":
        from .controller import EventLog, repair
        maker = inject if args.fault in PILOT_FAULTS else inject_heldout if args.fault in HELDOUT_FAULTS else inject_underspecified
        bundle = maker(base, args.fault, args.variant)
        proposer = None
        if not args.offline:
            from .agent import propose
            proposer = lambda b, feedback=None: propose(b, out / "repair_trace.json", feedback=feedback)
        case = f"{args.fault}-{args.variant + 1:02d}"
        result = repair(bundle, case, proposer, retries=args.retries, log=EventLog(out / "events.jsonl"), db_path=out / "accepted.duckdb")
        summary = {"case": case, "split": args.split, "decision": result["decision"], "source": result["source"], "plan": result["plan"],
                   "suggested_plan": result["suggested_plan"], "reasons": result["reasons"], "cost_usd": result["cost_usd"],
                   "trail": [{k: v for k, v in s.items() if k != "plan"} for s in result["trail"]],
                   "metrics": (result["run"] or {}).get("outcome", {}).get("metrics")}
        save_json(out / "repair.json", summary)
        print(json.dumps(summary, indent=2))
    else:
        b = inject(base, args.fault)
        before = attempt(b, NOOP, checker=False)
        if args.agent:
            from .agent import propose
            plan, _ = propose(b, out / "demo_claude.json")
        else:
            plan = fixed_plan(b)
        run = attempt(b, plan, db_path=out / "accepted.duckdb")
        save_json(out / "demo.json", {"fault": args.fault, "method": "Claude CLI" if args.agent else "fixed rules", "unchecked_before_metrics":before["outcome"].get("metrics"), "plan": plan, "decision": run["verdict"], "metrics": run["outcome"].get("metrics"), "ledger": run["outcome"].get("ledger")})
        print((out / "demo.json").read_text())

if __name__ == "__main__":
    main()
