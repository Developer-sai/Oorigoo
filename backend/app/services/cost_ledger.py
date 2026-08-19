"""Accurate LLM cost/token metering -- previously nonexistent (the only
"cost" figure in the codebase was config.DEFAULT_HOURLY_COST_USD, a flat
knowledge-worker hourly rate used for marketing ROI estimates, unrelated to
actual LLM spend). This module gives every provider call a real token
count, a $ price from a per-model table, and an append-only ledger row.

── CS techniques applied ───────────────────────────────────────────────────
1. Real token counting via tiktoken's BPE encoder when available, with a
   heuristic (~4 chars/token) fallback so cost metering keeps working
   without tiktoken's encoding-file download -- consistent with the rest
   of Oorigoo's "runs fully offline, no hard third-party dependency"
   design (see app.services.llm_provider's HeuristicProvider).
2. 0/1 knapsack token budgeting: given candidate context chunks each with
   a token cost and a relevance score, select the subset maximizing total
   relevance under a hard token ceiling -- classic bounded-knapsack DP,
   O(n * budget), which is the actual "pack the best context that fits"
   problem a fixed n_results cutoff only approximates.
3. EMA (exponential moving average) + z-score anomaly detection: flags a
   call whose cost is a statistical outlier against the recent trend
   *as it happens*, instead of only being visible after the fact in a
   monthly bill.
4. Token-bucket rate limiting (reused from app.services.resilience) for
   weighted allocation of spend across concurrent workflow runs, so one
   expensive run can't starve every other org's budget.
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from app.core import db as _db
from app.core.utils import new_id as _id
from app.core.utils import now_iso as _now
from app.services.resilience import TokenBucket

try:
    import tiktoken

    _encoder = tiktoken.get_encoding("cl100k_base")
except Exception:
    _encoder = None


def count_tokens(text: str) -> int:
    if _encoder is not None:
        try:
            return len(_encoder.encode(text))
        except Exception:  # noqa: S110 - hot path (every LLM call): logging every
            pass            # failure here would spam, not help; the heuristic
                             # fallback below is itself the meaningful signal.
    # Heuristic fallback: ~4 characters per token is the standard rough
    # estimate for English text, used when a real BPE tokenizer isn't
    # available -- still far better than the previous "nothing counted".
    return max(1, len(text) // 4)


# ---------------------------------------------------------------------------
# Pricing table -- $ per 1,000 tokens. Approximate published rates; update
# as providers change pricing. HeuristicProvider (the zero-dependency
# default) is intentionally priced at $0 -- it makes no network call.
# ---------------------------------------------------------------------------

PRICING_PER_1K: dict[str, dict[str, tuple[float, float]]] = {
    "heuristic": {"default": (0.0, 0.0)},
    "ollama": {"default": (0.0, 0.0)},  # local inference -- no per-token API cost
    "openai": {
        "gpt-4o-mini": (0.00015, 0.0006),
        "default": (0.005, 0.015),
    },
    "anthropic": {
        "claude-sonnet-5": (0.003, 0.015),
        "default": (0.003, 0.015),
    },
    "openrouter": {"default": (0.002, 0.006)},
}


def price_for(provider: str, model: str, input_tokens: int, output_tokens: int) -> float:
    table = PRICING_PER_1K.get(provider, PRICING_PER_1K["openai"])
    input_rate, output_rate = table.get(model, table["default"])
    return round((input_tokens / 1000) * input_rate + (output_tokens / 1000) * output_rate, 6)


# ---------------------------------------------------------------------------
# Ledger
# ---------------------------------------------------------------------------

def record_call(
    provider: str, model: str, prompt: str, completion: str,
    run_id: str | None = None, agent_id: str | None = None,
) -> dict:
    input_tokens = count_tokens(prompt)
    output_tokens = count_tokens(completion)
    cost = price_for(provider, model, input_tokens, output_tokens)

    entry_id = _id()
    created_at = _now()
    _db.cost_ledger_insert(entry_id, run_id, agent_id, provider, model, input_tokens, output_tokens, cost, created_at)

    is_anomaly = _trend_monitor.record(cost)
    return {
        "id": entry_id, "run_id": run_id, "agent_id": agent_id, "provider": provider, "model": model,
        "input_tokens": input_tokens, "output_tokens": output_tokens, "cost_usd": cost,
        "created_at": created_at, "is_anomaly": is_anomaly,
    }


def total_cost_for_run(run_id: str) -> float:
    return round(sum(row["cost_usd"] for row in _db.cost_ledger_for_run(run_id)), 6)


def recent_ledger(limit: int = 200) -> list[dict]:
    return _db.cost_ledger_all(limit=limit)


# ---------------------------------------------------------------------------
# 0/1 knapsack token budgeter
# ---------------------------------------------------------------------------

def knapsack_select(items: list[tuple[str, int, float]], budget: int) -> list[str]:
    """items: [(id, token_cost, relevance_score), ...]. Selects the subset
    maximizing total relevance_score subject to sum(token_cost) <= budget
    -- the standard 0/1 knapsack DP, O(n * budget). Used to pack a prompt's
    system instructions + retrieved context + past corrections under a
    hard token ceiling by actual value, instead of a fixed "top N chunks"
    cutoff that ignores how expensive each chunk is.
    """
    budget = max(0, int(budget))
    n = len(items)
    if n == 0 or budget == 0:
        return []

    # dp[i][b] = best achievable score using the first i items within budget b
    dp = [[0.0] * (budget + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        _, cost, value = items[i - 1]
        cost = max(0, int(cost))
        for b in range(budget + 1):
            dp[i][b] = dp[i - 1][b]
            if cost <= b:
                dp[i][b] = max(dp[i][b], dp[i - 1][b - cost] + value)

    selected: list[str] = []
    b = budget
    for i in range(n, 0, -1):
        if dp[i][b] != dp[i - 1][b]:
            item_id, cost, _ = items[i - 1]
            selected.append(item_id)
            b -= max(0, int(cost))
    selected.reverse()
    return selected


# ---------------------------------------------------------------------------
# EMA cost-trend forecasting + z-score anomaly detection
# ---------------------------------------------------------------------------

@dataclass
class CostTrendMonitor:
    """Welford-style running mean/variance combined with an exponential
    moving average, so a cost spike is flagged the moment it happens
    (compared against the recent trend) rather than only being visible
    later in an aggregate report."""

    alpha: float = 0.2
    z_threshold: float = 3.0
    _ema: float = 0.0
    _ema_var: float = 0.0
    _count: int = 0

    def record(self, cost: float) -> bool:
        """Updates the trend with `cost` and returns True if this call was
        a statistical anomaly (z-score beyond z_threshold) against the
        trend *before* this call was folded in."""
        self._count += 1
        if self._count == 1:
            self._ema = cost
            self._ema_var = 0.0
            return False

        std = math.sqrt(self._ema_var) or 1e-9
        z_score = abs(cost - self._ema) / std
        is_anomaly = self._count > 5 and z_score > self.z_threshold

        delta = cost - self._ema
        self._ema += self.alpha * delta
        self._ema_var = (1 - self.alpha) * (self._ema_var + self.alpha * delta * delta)
        return is_anomaly

    @property
    def trend(self) -> float:
        return round(self._ema, 6)


_trend_monitor = CostTrendMonitor()


# ---------------------------------------------------------------------------
# Weighted fair queuing across concurrent runs (token-bucket per org/run)
# ---------------------------------------------------------------------------

@dataclass
class BudgetLimiter:
    """One TokenBucket per key (org_id or run_id), so one expensive run
    can't exhaust shared LLM spend/throughput -- each key gets its own
    replenishing allowance instead of a single global limit that a single
    run can monopolize."""

    capacity: float = 50.0
    rate_per_second: float = 0.5
    _buckets: dict[str, TokenBucket] = field(default_factory=dict)

    def try_consume(self, key: str, amount: float = 1.0) -> bool:
        bucket = self._buckets.setdefault(key, TokenBucket(self.capacity, self.rate_per_second))
        return bucket.try_consume(amount)
