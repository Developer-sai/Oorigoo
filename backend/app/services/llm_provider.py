"""Pluggable LLM provider layer.

Default provider is "heuristic": a deterministic, offline, zero-dependency
text engine, so Oorigoo runs fully free with no API keys and no third-party
licensing exposure out of the box. "ollama" (local, open-source models) and
"openai" / "anthropic" (bring-your-own-key) are optional drop-in upgrades
for higher-quality reasoning -- nothing in the app requires them.

── CS techniques applied (ProviderInvoker, below) ──────────────────────────
Every real (non-heuristic) provider call previously was a single, bare
attempt: any timeout/5xx/network blip failed the whole workflow step, with
no token/cost accounting at all. ProviderInvoker wraps the configured
provider with:
- Circuit breaker (Closed/Open/Half-Open) so a struggling provider stops
  being hammered with requests overwhelmingly likely to also fail.
- Exponential backoff with full jitter for transient failures.
- Bulkhead: caps concurrent in-flight calls per provider so one hung
  provider can't exhaust the whole shared worker pool.
- Provider fallback chain: if the configured provider's circuit is open
  (or it's out of retries), falls through to the next provider -- always
  ending in HeuristicProvider, which cannot fail (no network call).
- Dynamic model routing (app.services.model_router): classifies each
  prompt's complexity and picks a cheap or premium model accordingly,
  instead of always paying frontier-model rates for routine formatting/
  extraction work.
- Cost/token metering (app.services.cost_ledger) on every successful call,
  plus a hard per-team spend cap (app.services.team_budget) when a
  team_id is supplied.
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import re

from app.core import config
from app.services import cost_ledger, model_router, team_budget
from app.services.resilience import Bulkhead, CircuitBreaker, CircuitOpenError, retry_with_backoff


class LLMProvider:
    def complete(self, prompt: str, context: str = "", model: str | None = None) -> str:
        raise NotImplementedError


class HeuristicProvider(LLMProvider):
    """Rule-based summarizer/reasoner. No network calls, no model weights."""

    def complete(self, prompt: str, context: str = "", model: str | None = None) -> str:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", context) if s.strip()]
        top = sentences[:5] if sentences else ["No supporting context was available."]
        bullet_points = "\n".join(f"- {s}" for s in top)
        return f"{prompt.strip()}\n{bullet_points}"


class OllamaProvider(LLMProvider):
    """Local, free, open-source models served by Ollama (https://ollama.com)."""

    def complete(self, prompt: str, context: str = "", model: str | None = None) -> str:
        import requests

        full_prompt = f"{prompt}\n\nContext:\n{context}" if context else prompt
        resp = requests.post(
            f"{config.OLLAMA_BASE_URL}/api/generate",
            json={"model": model or config.OLLAMA_MODEL, "prompt": full_prompt, "stream": False},
            timeout=120,
        )
        resp.raise_for_status()
        return resp.json().get("response", "").strip()


class OpenAIProvider(LLMProvider):
    def complete(self, prompt: str, context: str = "", model: str | None = None) -> str:
        from openai import OpenAI

        client = OpenAI(api_key=config.OPENAI_API_KEY)
        full_prompt = f"{prompt}\n\nContext:\n{context}" if context else prompt
        resp = client.chat.completions.create(
            model=model or config.OPENAI_MODEL,
            messages=[{"role": "user", "content": full_prompt}],
        )
        return resp.choices[0].message.content.strip()


class AnthropicProvider(LLMProvider):
    def complete(self, prompt: str, context: str = "", model: str | None = None) -> str:
        import anthropic

        client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
        full_prompt = f"{prompt}\n\nContext:\n{context}" if context else prompt
        resp = client.messages.create(
            model=model or "claude-sonnet-5",
            max_tokens=1024,
            messages=[{"role": "user", "content": full_prompt}],
        )
        return resp.content[0].text.strip()


class OpenRouterProvider(LLMProvider):
    """Routes requests through openrouter.ai using the OpenAI-compatible API.

    Drop-in access to 200+ models (GPT-4.5, Claude, Gemini, Llama, Mistral…)
    with a single API key. Activate by setting:
        OORIGOO_LLM_PROVIDER=openrouter
        OPENROUTER_API_KEY=sk-or-v1-...
        OPENROUTER_MODEL=google/gemini-3.7-flash   # or any model slug from openrouter.ai/models
    """

    def complete(self, prompt: str, context: str = "", model: str | None = None) -> str:
        from openai import OpenAI

        client = OpenAI(
            api_key=config.OPENROUTER_API_KEY,
            base_url=config.OPENROUTER_BASE_URL,
        )
        full_prompt = f"{prompt}\n\nContext:\n{context}" if context else prompt
        resp = client.chat.completions.create(
            model=model or config.OPENROUTER_MODEL,
            messages=[{"role": "user", "content": full_prompt}],
            extra_headers={
                # OpenRouter recommends these headers for routing & analytics
                "HTTP-Referer": "https://oorigoo.ai",
                "X-Title": "Oorigoo AI Workforce OS",
            },
        )
        return resp.choices[0].message.content.strip()


def get_provider() -> LLMProvider:
    provider = config.LLM_PROVIDER.lower()
    if provider == "ollama":
        return OllamaProvider()
    if provider == "openai":
        return OpenAIProvider()
    if provider == "anthropic":
        return AnthropicProvider()
    if provider == "openrouter":
        return OpenRouterProvider()
    return HeuristicProvider()


def _model_name_for(provider_key: str) -> str:
    return {
        "ollama": config.OLLAMA_MODEL,
        "openai": config.OPENAI_MODEL,
        "anthropic": "claude-sonnet-5",
        "openrouter": config.OPENROUTER_MODEL,
        "heuristic": "default",
    }.get(provider_key, "default")


class ProviderInvoker:
    """Wraps an ordered chain of (name, default_model, provider) with a
    circuit breaker + backoff + bulkhead per provider, falling through to
    the next provider in the chain when one is unavailable. Every call is
    first routed to a cheap-or-premium model by app.services.model_router,
    then metered by app.services.cost_ledger, and -- when a team_id is
    supplied -- checked and recorded against that team's hard spend cap
    (app.services.team_budget) before/after the call. See module docstring
    for the full rationale.
    """

    def __init__(self, providers: list[tuple[str, str, LLMProvider]]) -> None:
        self._providers = providers
        self._breakers = {name: CircuitBreaker() for name, _, _ in providers}
        self._bulkheads = {name: Bulkhead(max_concurrent=4) for name, _, _ in providers}

    def complete(
        self, prompt: str, context: str = "", run_id: str | None = None, agent_id: str | None = None,
        team_id: str | None = None,
    ) -> str:
        if team_id is not None and team_budget.is_exceeded(team_id):
            raise team_budget.BudgetExceededError(
                team_id, team_budget.get_budget(team_id).current_spend_usd,
                team_budget.get_budget(team_id).monthly_budget_usd,
            )

        last_exc: Exception | None = None
        for name, default_model, provider in self._providers:
            breaker = self._breakers[name]
            bulkhead = self._bulkheads[name]
            try:
                breaker.before_call()
            except CircuitOpenError:
                continue  # this provider's circuit is open -- try the next one in the chain

            if not bulkhead.try_acquire():
                continue  # this provider is already at its concurrency cap -- try the next one

            decision = model_router.route(name, default_model, prompt, context)
            try:
                # Bind provider/decision as default args, not free variables:
                # this lambda is consumed synchronously by retry_with_backoff
                # within this same loop iteration, so the closure is safe
                # either way -- but binding makes that safety explicit rather
                # than relying on "nothing defers it," which a future
                # refactor could silently break.
                output = retry_with_backoff(
                    lambda p=provider, d=decision: p.complete(prompt, context, model=d.model), max_attempts=3
                )
                breaker.record_success()
                entry = cost_ledger.record_call(
                    name, decision.model, prompt + context, output, run_id=run_id, agent_id=agent_id
                )
                if team_id is not None:
                    team_budget.record(team_id, entry["cost_usd"])
                return output
            except Exception as exc:
                breaker.record_failure()
                last_exc = exc
            finally:
                bulkhead.release()

        if last_exc is not None:
            raise last_exc
        raise CircuitOpenError("no provider in the chain is currently available")


def get_provider_chain() -> ProviderInvoker:
    """The configured provider, falling back to HeuristicProvider (which
    makes no network call and therefore cannot fail) if it's unavailable."""
    primary_key = config.LLM_PROVIDER.lower()
    providers: list[tuple[str, str, LLMProvider]] = []
    if primary_key != "heuristic":
        providers.append((primary_key, _model_name_for(primary_key), get_provider()))
    providers.append(("heuristic", "default", HeuristicProvider()))
    return ProviderInvoker(providers)
