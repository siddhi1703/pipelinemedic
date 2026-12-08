"""Explicitly approved, metadata-only Claude requests for uploaded Olist data."""
from .agent import prepare_request, propose
from .budget import RequestBudget
from .controller import repair
from .core import PipelineError


def repair_uploaded(bundle, reviewed_request, ledger_path, *, consent=False,
                    usage_covered=False, proposer=None):
    if not consent or not usage_covered:
        raise PipelineError("Review the request and confirm data sharing and usage coverage first")
    if reviewed_request != prepare_request(bundle):
        raise PipelineError("Data or model configuration changed; review the new request first")
    budget = RequestBudget(ledger_path, maximum=3, per_call=.10)
    provider = proposer or propose

    def approved_call(data, feedback=None):
        def invoke(b, audit_path=None, feedback=None, budget_usd=.10):
            return provider(b, prepared_request=reviewed_request,
                            feedback=feedback, budget_usd=budget_usd)
        return budget.call(invoke, data, case="uploaded-olist", feedback=feedback)

    # One explicitly reviewed request; no automatic transmission of new feedback.
    result = repair(bundle, case="uploaded-olist", proposer=approved_call,
                    retries=0, backoff=0)
    result["accounted_session_usd"] = float(budget.accounted)
    return result
