from app.core import config
from app.services import deep_researcher, web_search


def test_unavailable_by_default_heuristic_provider():
    assert config.LLM_PROVIDER == "heuristic"
    result = deep_researcher.research_role("Support Lead", "Technology")
    assert result.available is False
    assert result.summary == ""
    assert "No web-search provider is configured" in result.sources_note


def test_available_but_no_results(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-fake-key")
    monkeypatch.setattr(web_search, "search", lambda query, site=None: None)

    result = deep_researcher.research_role("Support Lead", "Technology")
    assert result.available is True
    assert result.summary == ""
    assert "returned no results" in result.sources_note


def test_synthesizes_a_summary_from_site_scoped_snippets(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-fake-key")

    calls = []

    def fake_search(query, site=None):
        calls.append((query, site))
        if site == "reddit.com":
            return "Reddit thread: agents mishandle escalations."
        if site == "g2.com":
            return "G2 review: users want Zendesk integration."
        return None

    monkeypatch.setattr(web_search, "search", fake_search)

    result = deep_researcher.research_role("Support Lead", "Technology", focus="escalation handling")
    assert result.available is True
    assert result.query  # a real query string was built
    assert "escalation handling" in result.query
    assert result.summary  # heuristic provider echoes the prompt + bullets, never empty
    assert "reddit.com/g2.com" in result.sources_note
    assert ("reddit.com" in [c[1] for c in calls]) and ("g2.com" in [c[1] for c in calls])


def test_falls_back_to_general_search_when_no_site_scoped_result(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-fake-key")

    def fake_search(query, site=None):
        return None if site else "General web result about support leads."

    monkeypatch.setattr(web_search, "search", fake_search)

    result = deep_researcher.research_role("Support Lead", "Technology")
    assert result.available is True
    assert result.summary
