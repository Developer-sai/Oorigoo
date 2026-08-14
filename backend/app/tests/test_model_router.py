from app.services import model_router


def test_classify_complexity_simple_prompt():
    assert model_router.classify_complexity("Please summarize and format this into a bullet list") == "simple"


def test_classify_complexity_complex_prompt():
    assert model_router.classify_complexity("Design the security architecture and assess compliance risk") == "complex"


def test_classify_complexity_ambiguous_defaults_to_complex():
    assert model_router.classify_complexity("Do the thing with the data") == "complex"


def test_classify_complexity_mixed_signals_favor_complex():
    # Contains both a simple keyword ("summarize") and a complex one ("risk") -- complex wins.
    assert model_router.classify_complexity("Summarize the risk assessment") == "complex"


def test_route_heuristic_provider_has_no_tier_split():
    decision = model_router.route("heuristic", "default", "design a complex architecture")
    assert decision.model == "default"
    assert decision.cost_tier == "cheap"
    assert decision.complexity == "n/a"


def test_route_openai_simple_prompt_uses_cheap_model():
    decision = model_router.route("openai", "gpt-4o", "please format and list these items")
    assert decision.cost_tier == "cheap"
    assert decision.complexity == "simple"


def test_route_openai_complex_prompt_uses_premium_model():
    decision = model_router.route("openai", "gpt-4o-mini", "design the strategy and evaluate compliance risk")
    assert decision.cost_tier == "premium"
    assert decision.model == "gpt-4o"


def test_route_records_stats():
    before = model_router.get_stats()["total_calls"]
    model_router.route("openai", "gpt-4o-mini", "summarize this")
    after = model_router.get_stats()["total_calls"]
    assert after == before + 1


def test_route_records_latency():
    decision = model_router.route("openai", "gpt-4o-mini", "summarize this briefly")
    assert decision.latency_ms >= 0.0
    stats = model_router.get_stats()
    assert stats["avg_latency_ms"] >= 0.0
    assert "latency_ms" in stats["recent_decisions"][0]


def test_savings_percent_matches_cheap_ratio_as_percentage():
    stats = model_router.get_stats()
    assert stats["savings_percent"] == round(stats["cheap_ratio"] * 100, 1)
