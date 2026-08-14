from app.services import team_budget


def test_get_budget_returns_default_for_new_team():
    budget = team_budget.get_budget("budget-team-new")
    assert budget.monthly_budget_usd == 100.0
    assert budget.current_spend_usd == 0.0
    assert budget.is_paused is False


def test_record_accumulates_spend():
    team_budget.record("budget-team-accum", 1.5)
    team_budget.record("budget-team-accum", 2.5)
    budget = team_budget.get_budget("budget-team-accum")
    assert budget.current_spend_usd == 4.0


def test_record_pauses_team_once_cap_reached():
    team_budget.set_monthly_budget("budget-team-cap", 5.0)
    team_budget.record("budget-team-cap", 5.0)
    assert team_budget.is_exceeded("budget-team-cap") is True


def test_is_exceeded_false_below_cap():
    team_budget.set_monthly_budget("budget-team-ok", 100.0)
    team_budget.record("budget-team-ok", 1.0)
    assert team_budget.is_exceeded("budget-team-ok") is False


def test_is_exceeded_false_for_unknown_team():
    assert team_budget.is_exceeded("never-recorded-team") is False


def test_set_monthly_budget_above_spend_unpauses():
    team_budget.set_monthly_budget("budget-team-raise", 5.0)
    team_budget.record("budget-team-raise", 5.0)
    assert team_budget.is_exceeded("budget-team-raise") is True

    team_budget.set_monthly_budget("budget-team-raise", 50.0)
    assert team_budget.is_exceeded("budget-team-raise") is False


def test_budget_exceeded_error_carries_context():
    error = team_budget.BudgetExceededError("team-x", 12.5, 10.0)
    assert error.team_id == "team-x"
    assert error.current_spend_usd == 12.5
    assert error.monthly_budget_usd == 10.0
    assert "team-x" in str(error)
