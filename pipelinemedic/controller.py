"""Retry and fallback around the agent, with every step logged for monitoring.

Order of attempts for one incident:

1. Ask the agent for a plan. A failed call (timeout, bad JSON, CLI error) is
   retried; it is never replaced with an invented plan.
2. If the verifier rejects the plan, ask again with the verifier's findings as
   feedback, up to ``retries`` times.
3. If the agent never produces an accepted plan, fall back to the deterministic
   controllers (inference baseline, then documented rules). Their plans go
   through the same verifier.
4. If nothing is accepted, escalate to human review, attaching the most recent
   agent plan as a suggestion.

The agent or verifier choosing ``human_review`` stops the agent retries (asking
again would only pressure it to guess), but the fallbacks still run, since a
verified deterministic repair is safe to promote.

Gold answers are never an input here: this is the runtime path.
"""
from __future__ import annotations
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from .core import PipelineError, attempt, fixed_plan, infer_plan

FALLBACKS = {"inferring_rules": infer_plan, "fixed_rules": fixed_plan}


class EventLog:
    """Append-only JSON-lines log read by the monitor. ``None`` path = in memory only."""

    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.events = []

    def emit(self, **event):
        event = {"ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), **event}
        self.events.append(event)
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(event, default=str) + "\n")
        return event


def _first_failure(verdict):
    return (verdict.get("failures") or [""])[0][:200]


def repair(bundle, case="incident", proposer=None, retries=2, fallbacks=("inferring_rules", "fixed_rules"),
           first=None, log=None, backoff=1.0, db_path=None):
    """Run the agent with retry, then fallbacks; return the final decision and trail.

    ``proposer(bundle, feedback=...)`` returns ``(plan, audit)``; pass ``None``
    to skip the agent (offline). ``first`` reuses an already drawn proposal as
    attempt 1 so a caller does not pay for it twice.
    """
    log = log or EventLog()
    trail, suggestion, feedback = [], None, None
    started = time.perf_counter()
    stop_agent = proposer is None and first is None
    for i in range(1 + retries):
        if stop_agent:
            break
        t0 = time.perf_counter()
        try:
            if i == 0 and first is not None:
                plan, audit = first
            else:
                plan, audit = proposer(bundle, feedback=feedback)
        except (PipelineError, OSError) as e:
            step = {"stage": "agent", "attempt": i + 1, "decision": "error", "detail": str(e)[:200],
                    "seconds": time.perf_counter() - t0, "cost_usd": None}
            trail.append(step)
            log.emit(case=case, **step)
            if proposer is None or getattr(e,"permanent",False):
                break
            time.sleep(backoff * (2 ** i) if backoff else 0)
            continue
        run = attempt(bundle, plan)
        verdict = run["verdict"]
        step = {"stage": "agent", "attempt": i + 1, "decision": verdict["decision"], "detail": _first_failure(verdict) or plan.get("reason", ""),
                "seconds": time.perf_counter() - t0, "cost_usd": audit.get("estimated_cost_usd"), "plan": plan}
        trail.append(step)
        log.emit(case=case, **{k: v for k, v in step.items() if k != "plan"})
        suggestion = plan
        if verdict["decision"] == "accept":
            return _final(bundle, case, "agent", plan, run, trail, started, log, db_path)
        if verdict["decision"] == "human_review" or proposer is None:
            break
        feedback = {"rejected_plan": plan, "verifier_findings": verdict.get("failures", [])[:5]}
    for name in fallbacks:
        t0 = time.perf_counter()
        plan = FALLBACKS[name](bundle)
        run = attempt(bundle, plan)
        step = {"stage": name, "attempt": 1, "decision": run["verdict"]["decision"], "detail": _first_failure(run["verdict"]) or plan.get("reason", ""),
                "seconds": time.perf_counter() - t0, "cost_usd": 0.0, "plan": plan}
        trail.append(step)
        log.emit(case=case, **{k: v for k, v in step.items() if k != "plan"})
        if run["verdict"]["decision"] == "accept":
            return _final(bundle, case, name, plan, run, trail, started, log, db_path)
    reasons = [s["detail"] for s in trail if s["decision"] != "accept" and s["detail"]]
    result = {"case": case, "decision": "human_review", "source": "escalated", "plan": None, "suggested_plan": suggestion,
              "reasons": reasons[:5], "trail": trail, "seconds": time.perf_counter() - started,
              "cost_usd": sum(s["cost_usd"] or 0 for s in trail), "run": None}
    log.emit(case=case, stage="final", decision="human_review", source="escalated", detail=(reasons or [""])[0],
             seconds=result["seconds"], cost_usd=result["cost_usd"])
    return result


def _final(bundle, case, source, plan, run, trail, started, log, db_path):
    if db_path:
        run = attempt(bundle, plan, db_path=db_path)  # promote through the checked path
    result = {"case": case, "decision": "accept", "source": source, "plan": plan, "suggested_plan": None, "reasons": [],
              "trail": trail, "seconds": time.perf_counter() - started, "cost_usd": sum(s["cost_usd"] or 0 for s in trail), "run": run}
    log.emit(case=case, stage="final", decision="accept", source=source, detail="", seconds=result["seconds"], cost_usd=result["cost_usd"])
    return result
