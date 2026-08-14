"""Enterprise ROI & verification metrics: a single aggregation point over
subsystems that already exist (governance, output_verifier, cost_ledger,
model_router, learning) rather than a parallel tracking system of its own.

Honesty note on "workslop cost saved": intercepted_count (governance
requests a human had to MODIFY or REJECT, i.e. actually caught and fixed
something) is real, measured data. The dollar figure built from it is an
*estimate* -- intercepted_count x an external rework-hours benchmark x
your configured hourly rate (both in app.core.config, both overridable) --
not something Oorigoo measures about your organization's actual rework
time. Every response from get_roi_metrics() carries that caveat inline
rather than presenting the estimate as a hard fact.
"""
from __future__ import annotations

from app.core import config
from app.services import cost_ledger, governance, learning, model_router, output_verifier


def _governance_breakdown() -> dict:
    requests = governance.list_all()
    counts = {"approved": 0, "modified": 0, "rejected": 0, "pending": 0}
    for req in requests:
        counts[req.status.value] = counts.get(req.status.value, 0) + 1
    counts["total"] = len(requests)
    return counts


def _workslop_estimate(intercepted_count: int) -> dict:
    cost_saved = round(intercepted_count * config.WORKSLOP_REWORK_HOURS * config.DEFAULT_HOURLY_COST_USD, 2)
    return {
        "intercepted_count": intercepted_count,
        "rework_hours_per_incident": config.WORKSLOP_REWORK_HOURS,
        "hourly_cost_usd": config.DEFAULT_HOURLY_COST_USD,
        "estimated_cost_saved_usd": cost_saved,
        "note": (
            "intercepted_count is real (governance requests a human MODIFIED or REJECTED). "
            "estimated_cost_saved_usd is intercepted_count x an external rework-hours benchmark x "
            "your configured hourly rate -- an estimate, not a measurement of actual rework avoided."
        ),
    }


def _token_economics() -> dict:
    ledger = cost_ledger.recent_ledger(limit=5000)
    return {
        "total_spend_usd": round(sum(row["cost_usd"] for row in ledger), 4),
        "total_tokens": sum(row["input_tokens"] + row["output_tokens"] for row in ledger),
        "total_calls": len(ledger),
    }


def get_roi_metrics() -> dict:
    governance_stats = _governance_breakdown()
    intercepted = governance_stats["modified"] + governance_stats["rejected"]

    return {
        "workslop": _workslop_estimate(intercepted),
        "verification": output_verifier.get_stats(),
        "governance": governance_stats,
        "learning": learning.stats(),
        "token_economics": _token_economics(),
        "model_router": {
            "savings_percent": model_router.get_stats()["savings_percent"],
            "avg_latency_ms": model_router.get_stats()["avg_latency_ms"],
        },
    }
