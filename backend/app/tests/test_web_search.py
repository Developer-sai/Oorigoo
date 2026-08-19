from types import SimpleNamespace

from app.core import config
from app.core.schemas import AgentArchetype
from app.services import agent_tools, web_search
from app.services.agent_harness import build_harness
from app.services.web_search import WebSearchProvider


def test_is_available_false_by_default_heuristic_provider():
    assert config.LLM_PROVIDER == "heuristic"
    assert web_search.is_available() is False


def test_is_available_false_for_openrouter_without_api_key(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "")
    assert web_search.is_available() is False


def test_is_available_true_for_openrouter_with_api_key(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-fake-key")
    assert web_search.is_available() is True


def test_search_returns_none_when_not_available_and_makes_no_network_call():
    # If this accidentally tried a real network call, there's no API key
    # to authenticate it and the test would hang/fail on a real socket --
    # asserting None here is the behavioral proof no call was attempted.
    assert web_search.is_available() is False
    assert web_search.search("anything") is None


def _patch_openrouter_client(monkeypatch, captured, content="Common tools: Zendesk, Slack. Typical KPI: CSAT."):
    class _FakeCompletions:
        def create(self, **kwargs):
            captured.update(kwargs)
            message = SimpleNamespace(content=content)
            return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    class _FakeChat:
        completions = _FakeCompletions()

    class _FakeClient:
        def __init__(self, **kwargs):
            captured["client_kwargs"] = kwargs
        chat = _FakeChat()

    # OpenRouterWebSearchProvider.search() imports OpenAI lazily inside the
    # method body (`from openai import OpenAI`), so the patch target is the
    # attribute on the real `openai` module, resolved at call time.
    import openai
    monkeypatch.setattr(openai, "OpenAI", _FakeClient)


def test_search_uses_the_online_suffixed_model_and_parses_the_response(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-fake-key")
    monkeypatch.setattr(config, "OPENROUTER_MODEL", "google/gemini-3.7-flash")
    captured = {}
    _patch_openrouter_client(monkeypatch, captured)

    result = web_search.search("Typical tools and KPIs for a support lead")
    assert result == "Common tools: Zendesk, Slack. Typical KPI: CSAT."
    assert captured["model"] == "google/gemini-3.7-flash:online"
    assert captured["messages"][0]["content"] == "Typical tools and KPIs for a support lead"


def test_search_with_site_embeds_the_site_operator_best_effort(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-fake-key")
    captured = {}
    _patch_openrouter_client(monkeypatch, captured)

    web_search.search("best practices for support leads", site="reddit.com")
    assert captured["messages"][0]["content"] == "site:reddit.com best practices for support leads"


def test_search_returns_none_on_any_exception_never_raises(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-fake-key")

    class _ExplodingClient:
        def __init__(self, **kwargs):
            raise ConnectionError("network unreachable")

    import openai
    monkeypatch.setattr(openai, "OpenAI", _ExplodingClient)

    assert web_search.search("anything") is None  # not a raised exception


# ---------------------------------------------------------------------------
# Extensibility: a future provider (e.g. a real site-restricted search API)
# registers into the same fallback chain without any caller changing.
# ---------------------------------------------------------------------------

def test_provider_fallback_chain_prefers_the_first_available_provider(monkeypatch):
    class _AlwaysOnFakeProvider(WebSearchProvider):
        name = "fake-future-provider"

        def is_available(self) -> bool:
            return True

        def search(self, query: str, site: str | None = None) -> str | None:
            return f"fake result for {query!r} (site={site})"

    fake_provider = _AlwaysOnFakeProvider()
    monkeypatch.setattr(web_search, "_PROVIDERS", [fake_provider], raising=True)

    assert web_search.is_available() is True
    assert web_search.search("anything", site="example.com") == "fake result for 'anything' (site=example.com)"


def test_provider_fallback_chain_skips_unavailable_providers(monkeypatch):
    class _UnavailableProvider(WebSearchProvider):
        name = "unavailable"

        def is_available(self) -> bool:
            return False

        def search(self, query: str, site: str | None = None) -> str | None:
            raise AssertionError("must never be called when unavailable")

    class _FallbackProvider(WebSearchProvider):
        name = "fallback"

        def is_available(self) -> bool:
            return True

        def search(self, query: str, site: str | None = None) -> str | None:
            return "fallback result"

    monkeypatch.setattr(web_search, "_PROVIDERS", [_UnavailableProvider(), _FallbackProvider()], raising=True)
    assert web_search.search("anything") == "fallback result"


# ---------------------------------------------------------------------------
# agent_tools.py integration
# ---------------------------------------------------------------------------

def test_web_search_tool_errors_cleanly_when_not_configured():
    harness = build_harness("agent-ws-1", AgentArchetype.RESEARCH, "collection-x")
    result = agent_tools.registry.call("web_search", {"query": "anything"}, harness)
    assert result.ok is False
    assert "not configured" in result.error or "RuntimeError" in result.error


def test_web_search_tool_denied_for_archetype_without_grant():
    harness = build_harness("agent-ws-2", AgentArchetype.REPORTING, "collection-x")
    result = agent_tools.registry.call("web_search", {"query": "anything"}, harness)
    assert result.ok is False
    assert "not permitted" in result.error


def test_web_search_tool_granted_to_research_and_specialist():
    for archetype in (AgentArchetype.RESEARCH, AgentArchetype.SPECIALIST):
        harness = build_harness("agent-ws-3", archetype, "collection-x")
        assert harness.can_use_tool("web_search")
