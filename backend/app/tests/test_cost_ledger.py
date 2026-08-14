from app.services import cost_ledger


def test_count_tokens_nonempty_text_positive():
    assert cost_ledger.count_tokens("hello world, this is a test") > 0


def test_count_tokens_scales_with_length():
    short = cost_ledger.count_tokens("hi")
    long = cost_ledger.count_tokens("hi " * 200)
    assert long > short


def test_price_for_heuristic_is_free():
    assert cost_ledger.price_for("heuristic", "default", 1000, 1000) == 0.0


def test_price_for_known_model_uses_specific_rate():
    generic = cost_ledger.price_for("openai", "unknown-model", 1000, 1000)
    specific = cost_ledger.price_for("openai", "gpt-4o-mini", 1000, 1000)
    assert specific != generic
    assert specific > 0


def test_record_call_persists_and_totals_by_run():
    entry = cost_ledger.record_call("heuristic", "default", "prompt text", "completion text", run_id="run-cost-1")
    assert entry["cost_usd"] == 0.0
    assert entry["input_tokens"] > 0
    total = cost_ledger.total_cost_for_run("run-cost-1")
    assert total == 0.0  # heuristic provider is free, but the call is still recorded

    entry2 = cost_ledger.record_call("openai", "gpt-4o-mini", "a longer prompt here", "a completion", run_id="run-cost-2")
    assert entry2["cost_usd"] > 0
    assert cost_ledger.total_cost_for_run("run-cost-2") == entry2["cost_usd"]


def test_knapsack_select_respects_budget():
    items = [("a", 5, 10.0), ("b", 5, 8.0), ("c", 5, 6.0)]
    selected = cost_ledger.knapsack_select(items, budget=10)
    assert set(selected) == {"a", "b"}  # highest combined value that fits in budget=10


def test_knapsack_select_zero_budget_selects_nothing():
    items = [("a", 5, 10.0)]
    assert cost_ledger.knapsack_select(items, budget=0) == []


def test_knapsack_select_empty_items():
    assert cost_ledger.knapsack_select([], budget=100) == []


def test_cost_trend_monitor_flags_statistical_outlier():
    monitor = cost_ledger.CostTrendMonitor(alpha=0.3, z_threshold=3.0)
    for _ in range(10):
        monitor.record(0.01)
    is_anomaly = monitor.record(5.0)  # wildly larger than the established trend
    assert is_anomaly is True


def test_cost_trend_monitor_does_not_flag_consistent_costs():
    monitor = cost_ledger.CostTrendMonitor(alpha=0.3, z_threshold=3.0)
    flagged = False
    for _ in range(10):
        flagged = monitor.record(0.01) or flagged
    assert flagged is False


def test_budget_limiter_isolates_keys():
    limiter = cost_ledger.BudgetLimiter(capacity=1, rate_per_second=0.0001)
    assert limiter.try_consume("org-a") is True
    assert limiter.try_consume("org-a") is False  # org-a exhausted its own bucket
    assert limiter.try_consume("org-b") is True  # org-b has its own independent bucket
