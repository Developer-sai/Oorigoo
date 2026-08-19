"""Real (not simulated) web search, behind a small provider abstraction --
the same pattern app.services.llm_provider already uses for LLM calls
(one interface, a fallback chain, each provider free to be added/removed
independently) -- so adding a new search backend later (Tavily, SerpAPI,
Google Custom Search, Bing, a real site-restricted API) is a new
`WebSearchProvider` subclass registered in `_PROVIDERS`, not a rewrite of
every call site.

Today there is exactly one provider: OpenRouter's web-search-augmented
completion (appending `:online` to a compatible model slug routes the
request through OpenRouter's web plugin, backed by a general search
provider). This is deliberately narrow about what it claims: it's a
*general* web search, not a targeted scan of specific sites or
communities. `site` is honored on a best-effort basis via the standard
`site:<domain>` search-operator convention embedded in the query text --
a real, widely-supported technique, but not a guarantee, since Oorigoo
doesn't control how OpenRouter's underlying search backend interprets it.
A future provider with genuine site-restricted search (e.g. a real API
for a specific source) can honor `site` exactly, without any caller
needing to change.

It's also not free: it requires a real OPENROUTER_API_KEY and costs
money per call, so unlike everything else in Oorigoo, it's not on by
default -- is_available() gates every call site, and every caller treats
a None result as "no web context available", never an error.
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod

from app.core import config

logger = logging.getLogger("oorigoo.web_search")

_TIMEOUT_SECONDS = 20.0


class WebSearchProvider(ABC):
    """One search backend. `search()` must never raise -- every call site
    treats a failure the same as "not configured": return None, log a
    warning, move on."""

    name: str = "unnamed"

    @abstractmethod
    def is_available(self) -> bool: ...

    @abstractmethod
    def search(self, query: str, site: str | None = None) -> str | None: ...


class OpenRouterWebSearchProvider(WebSearchProvider):
    name = "openrouter"

    def is_available(self) -> bool:
        return config.LLM_PROVIDER.lower() == "openrouter" and bool(config.OPENROUTER_API_KEY)

    def search(self, query: str, site: str | None = None) -> str | None:
        if not self.is_available():
            return None
        try:
            from openai import OpenAI

            full_query = f"site:{site} {query}" if site else query
            client = OpenAI(
                api_key=config.OPENROUTER_API_KEY, base_url=config.OPENROUTER_BASE_URL, timeout=_TIMEOUT_SECONDS,
            )
            resp = client.chat.completions.create(
                model=f"{config.OPENROUTER_MODEL}:online",
                messages=[{"role": "user", "content": full_query}],
                extra_headers={"HTTP-Referer": "https://oorigoo.ai", "X-Title": "Oorigoo AI Workforce OS"},
            )
            content = resp.choices[0].message.content
            return content.strip() if content else None
        except Exception:  # noqa: BLE001 - a search failure must never break the caller's flow
            logger.warning("OpenRouterWebSearchProvider.search() failed -- continuing without web context", exc_info=True)
            return None


# Fallback chain, same idea as llm_provider.ProviderInvoker: first
# available (is_available()) provider wins. Append new providers here as
# they're added -- order determines preference, nothing else needs to change.
_PROVIDERS: list[WebSearchProvider] = [OpenRouterWebSearchProvider()]


def is_available() -> bool:
    """True if at least one registered provider is actually usable right
    now (has whatever credentials/config it needs) -- not by Oorigoo's
    zero-config default, which has none configured."""
    return any(p.is_available() for p in _PROVIDERS)


def search(query: str, site: str | None = None) -> str | None:
    """Returns a web-search-grounded answer to `query`, optionally scoped
    (best-effort, see module docstring) to `site`, or None if no provider
    is available or every available provider's call failed."""
    for provider in _PROVIDERS:
        if not provider.is_available():
            continue
        result = provider.search(query, site=site)
        if result is not None:
            return result
    return None
