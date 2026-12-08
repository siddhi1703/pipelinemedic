"""Persist request reservations before spending; retain unknown-cost failures."""
from __future__ import annotations
import inspect
import json
from decimal import Decimal
from pathlib import Path
from .core import PipelineError

class BudgetExceeded(PipelineError):
    pass

def _money(value):
    d = Decimal(str(value))
    if not d.is_finite() or d < 0:
        raise ValueError("Budget and costs must be finite and nonnegative")
    return d

def _overrun(record):
    if record.get("overrun"):
        return True
    # Older failed-call records may have costs but no explicit overrun flag.
    cost, reserved = record.get("reported_cost_usd"), record.get("reserved_usd")
    return cost is not None and reserved is not None and _money(cost) > _money(reserved)

class RequestBudget:
    """A conservative estimated-usage ledger, not a provider billing guarantee.

    A request is reserved before invocation. Unknown costs retain the full
    reservation across restarts. Reported overruns stop further requests.
    """
    def __init__(self, path, maximum=2.0, per_call=0.10):
        self.path = Path(path)
        self.maximum, self.per_call = _money(maximum), _money(per_call)
        if self.per_call <= 0:
            raise ValueError("Per-call reservation must be positive")
        self.calls = json.loads(self.path.read_text()).get("calls", []) if self.path.exists() else []

    @property
    def accounted(self):
        return sum((_money(c["accounted_usd"]) for c in self.calls), Decimal(0))

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        state = {"maximum_usd": float(self.maximum), "per_call_usd": float(self.per_call),
                 "accounted_usd": float(self.accounted), "calls": self.calls}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=2))
        tmp.replace(self.path)

    def call(self, proposer, bundle, *, case, audit_path=None, feedback=None):
        if any(_overrun(c) for c in self.calls):
            raise BudgetExceeded("A reported request cost exceeded its reservation; review the ledger before continuing")
        if self.accounted + self.per_call > self.maximum:
            raise BudgetExceeded(f"Insufficient remaining budget to reserve ${self.per_call} for {case}")
        record = {"id": len(self.calls)+1, "case": case, "status": "pending", "reserved_usd": float(self.per_call),
                  "accounted_usd": float(self.per_call), "reported_cost_usd": None}
        self.calls.append(record)
        self.save()  # a crash from this point retains the request's reservation
        kwargs = {"audit_path": audit_path, "feedback": feedback, "budget_usd": float(self.per_call)}
        params = inspect.signature(proposer).parameters
        if not any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
            kwargs = {k:v for k,v in kwargs.items() if k in params}
        try:
            plan, audit = proposer(bundle, **kwargs)
        except Exception as exc:
            record.update(status="failed", error=str(exc)[:300])
            reported=getattr(exc,"reported_cost_usd",None)
            if reported is not None:
                cost=_money(reported)
                record.update(reported_cost_usd=float(cost),accounted_usd=float(cost),overrun=cost > self.per_call,
                    cost_basis="preflight" if getattr(exc,"permanent",False) else "reported_error")
            record["permanent"]=getattr(exc,"permanent",False)
            self.save()
            raise
        reported = audit.get("estimated_cost_usd")
        if reported is not None:
            cost = _money(reported)
            record.update(reported_cost_usd=float(cost), accounted_usd=float(cost), overrun=cost > self.per_call)
        record["status"] = "complete"
        self.save()
        return plan, {**audit, "budget_request_id": record["id"]}
