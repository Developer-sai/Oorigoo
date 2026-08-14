"""Dynamic model routing: classifies a prompt's complexity and routes it to
the cheapest model actually capable of handling it, reserving frontier/
premium models for genuinely complex reasoning (architecture, strategy,
compliance, root-cause analysis). Routine formatting/extraction/summarizing
work -- typically the bulk of agent-step volume -- goes to a cheap/fast
model instead of a frontier one by default.

This is a pure classification + pricing-tier decision; app.services.
llm_provider.ProviderInvoker is what actually acts on it, passing
decision.model down to the concrete provider for the call. For the
"heuristic"/"ollama" providers there's only one model available, so
routing is a no-op there (the decision always resolves to that one model).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from app.core import config

_SIMPLE_KEYWORDS = {
    "summarise", "summarize", "format", "list", "bullet", "reformat",
    "translate", "spell", "grammar", "short", "brief", "one sentence",
    "extract", "parse", "classify", "label",
}

_COMPLEX_KEYWORDS = {
    "architect", "design", "strategy", "plan", "analyse", "analyze",
    "evaluate", "recommend", "reason", "critique", "investigate",
    "diagnose", "synthesise", "synthesize", "propose", "assess", "review",
    "security", "compliance", "risk", "root cause",
}

_CHEAP_MODEL_OVERRIDE = {
    "openai": lambda: config.OPENAI_MODEL,  # already defaults to gpt-4o-mini
    "anthropic": lambda: "claude-haiku-4-5",
    "openrouter": lambda: config.OPENROUTER_CHEAP_MODEL,
}
_PREMIUM_MODEL_OVERRIDE = {
    "openai": lambda: getattr(config, "OPENAI_PREMIUM_MODEL", "") or "gpt-4o",
    "anthropic": lambda: "claude-sonnet-5",
    "openrouter": lambda: config.OPENROUTER_MODEL,
}


def classify_complexity(prompt: str, context: str = "") -> str:
    """Returns 'simple' or 'complex' from prompt/context vocabulary. Ties
    or ambiguous cases default to 'complex' -- prefer quality over savings
    when the classifier isn't confident."""
    lowered = (prompt + " " + context[:300]).lower()
    complex_hits = sum(1 for k in _COMPLEX_KEYWORDS if k in lowered)
    simple_hits = sum(1 for k in _SIMPLE_KEYWORDS if k in lowered)
    return "simple" if simple_hits > complex_hits and complex_hits == 0 else "complex"


@dataclass
class RoutingDecision:
    provider: str
    model: str
    complexity: str
    cost_tier: str  # "cheap" | "premium"
    latency_ms: float = 0.0  # time spent making *this routing decision* (classification), not the LLM call itself


@dataclass
class RouterStats:
    total_calls: int = 0
    cheap_calls: int = 0
    premium_calls: int = 0
    total_latency_ms: float = 0.0
    recent: list[RoutingDecision] = field(default_factory=list)

    def record(self, decision: RoutingDecision) -> None:
        self.total_calls += 1
        if decision.cost_tier == "cheap":
            self.cheap_calls += 1
        else:
            self.premium_calls += 1
        self.total_latency_ms += decision.latency_ms
        self.recent.append(decision)
        if len(self.recent) > 200:
            self.recent = self.recent[-200:]

    def cheap_ratio(self) -> float:
        return round(self.cheap_calls / self.total_calls, 3) if self.total_calls else 0.0

    def savings_percent(self) -> float:
        """% of calls that were routed to a cheap model instead of premium
        -- the fraction of volume that avoided frontier-model pricing.
        Same figure as cheap_ratio(), expressed as a 0-100 percentage
        rather than a 0-1 ratio, for direct display on the ROI dashboard."""
        return round(self.cheap_ratio() * 100, 1)

    def avg_latency_ms(self) -> float:
        return round(self.total_latency_ms / self.total_calls, 3) if self.total_calls else 0.0

    def to_dict(self) -> dict:
        return {
            "total_calls": self.total_calls,
            "cheap_calls": self.cheap_calls,
            "premium_calls": self.premium_calls,
            "cheap_ratio": self.cheap_ratio(),
            "savings_percent": self.savings_percent(),
            "avg_latency_ms": self.avg_latency_ms(),
            "recent_decisions": [
                {
                    "provider": d.provider, "model": d.model, "complexity": d.complexity,
                    "cost_tier": d.cost_tier, "latency_ms": d.latency_ms,
                }
                for d in reversed(self.recent[-20:])
            ],
        }


_stats = RouterStats()


def get_stats() -> dict:
    return _stats.to_dict()


def route(provider_key: str, default_model: str, prompt: str, context: str = "") -> RoutingDecision:
    """Decide which model to use for this call against `provider_key`.
    `default_model` is what the caller would otherwise use -- returned
    as-is for providers with no cheap/premium split (heuristic, ollama,
    or any provider not in the override tables above)."""
    started = time.monotonic()

    if provider_key not in _CHEAP_MODEL_OVERRIDE:
        decision = RoutingDecision(
            provider=provider_key, model=default_model, complexity="n/a", cost_tier="cheap",
            latency_ms=round((time.monotonic() - started) * 1000, 4),
        )
        _stats.record(decision)
        return decision

    complexity = classify_complexity(prompt, context)
    if complexity == "simple":
        model = _CHEAP_MODEL_OVERRIDE[provider_key]()
        tier = "cheap"
    else:
        model = _PREMIUM_MODEL_OVERRIDE[provider_key]()
        tier = "premium"

    decision = RoutingDecision(
        provider=provider_key, model=model, complexity=complexity, cost_tier=tier,
        latency_ms=round((time.monotonic() - started) * 1000, 4),
    )
    _stats.record(decision)
    return decision
