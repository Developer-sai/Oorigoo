"""Deep research brief for workflow planning: gathers real-world context
(common tools, typical failure modes, community-reported edge cases) about
a role or process via app.services.web_search, before
app.services.workflow_planner turns a prompt into a WorkflowGraphDSL.

── Honest about what this actually is ──────────────────────────────────
Matching app.services.web_search's own disclosure: OpenRouter's web-search
plugin is a *general* search backend, not an authenticated scraper of
Reddit, G2, or Glassdoor specifically. Queries here are worded to bias
toward that kind of community/review content, and best-effort site-scoped
via web_search.search()'s `site=` parameter (the standard `site:<domain>`
search-operator convention) -- but there is no guarantee the underlying
search index actually surfaces those sources. Never claim a literal
Reddit/G2/Glassdoor integration; `sources_note` on every response says
exactly this, so it's visible in the UI too, not just in a docstring.

Gracefully degrades to `available=False` with no summary if no web-search
provider is configured -- never fabricates research content out of thin air.
"""
from __future__ import annotations

from app.core.schemas import DeepResearchResponse
from app.services import llm_provider, web_search

_SITE_HINTS = ("reddit.com", "g2.com")


def _build_query(role_title: str, industry: str, focus: str) -> str:
    focus_clause = f", specifically around {focus}" if focus else ""
    return (
        f"Common tools, standard SaaS stack, typical failure modes, and community-reported pain points "
        f"for a {role_title} role in the {industry} industry{focus_clause}. Include what people discuss "
        "on forums like Reddit and in software review sites like G2."
    )


def research_role(role_title: str, industry: str = "General", focus: str = "") -> DeepResearchResponse:
    """Real (not simulated) web search when a provider is configured,
    synthesized into a short brief via the LLM provider chain; otherwise
    an honest `available=False` response with no fabricated content."""
    if not web_search.is_available():
        return DeepResearchResponse(
            available=False,
            sources_note=(
                "No web-search provider is configured (set OORIGOO_LLM_PROVIDER=openrouter and "
                "OPENROUTER_API_KEY) -- planning proceeds without live web context."
            ),
        )

    query = _build_query(role_title, industry, focus)

    snippets: list[str] = []
    for site in _SITE_HINTS:
        result = web_search.search(query, site=site)
        if result:
            snippets.append(f"[best-effort site:{site}]\n{result}")
    if not snippets:
        general = web_search.search(query)
        if general:
            snippets.append(general)

    sources_note = (
        "General web search via OpenRouter's web plugin, best-effort site-scoped to reddit.com/g2.com via "
        "the site: search operator -- not a guaranteed, authenticated scrape of those specific sites."
    )

    if not snippets:
        return DeepResearchResponse(
            query=query, available=True,
            sources_note=f"A web-search provider is configured but returned no results for this query. {sources_note}",
        )

    raw_context = "\n\n".join(snippets)
    synthesis_prompt = (
        f"Synthesize the following raw web search context into a short (4-6 bullet point) research brief "
        f"for someone designing an AI agent workflow to automate parts of a {role_title} role in "
        f"{industry}. Focus on concrete tools, edge cases, and failure modes an agent workflow should "
        "account for."
    )
    summary = llm_provider.get_provider_chain().complete(synthesis_prompt, raw_context)

    return DeepResearchResponse(query=query, summary=summary, available=True, sources_note=sources_note)
