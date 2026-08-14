from app.services import output_verifier


def test_verify_empty_output_is_invalid():
    result = output_verifier.verify("")
    assert result.is_valid is False
    assert result.score == 0.0


def test_verify_normal_output_is_valid():
    result = output_verifier.verify("This is a perfectly reasonable, complete agent output with real content.")
    assert result.is_valid is True
    assert result.score == 1.0


def test_verify_too_short_output_is_flagged():
    # Length alone is a soft signal (-0.3), not a hard gate -- score drops
    # but a short-and-otherwise-clean output can still clear the 0.6 bar.
    result = output_verifier.verify("ok")
    assert result.score < 1.0
    assert any("unusually short" in i for i in result.issues)


def test_verify_short_output_combined_with_placeholder_is_invalid():
    # Two soft penalties together (short + placeholder) push it below the bar.
    result = output_verifier.verify("[TODO]")
    assert result.is_valid is False


def test_verify_flags_unresolved_placeholder():
    result = output_verifier.verify("Here is your report: [INSERT SUMMARY HERE] and the rest of the details follow.")
    assert any("placeholder" in i.lower() for i in result.issues)


def test_verify_flags_todo_marker():
    result = output_verifier.verify("Draft complete but TODO: verify the numbers before sending this out.")
    assert any("placeholder" in i.lower() for i in result.issues)


def test_verify_flags_broken_python_code_block():
    output = "Here is the fix:\n```python\ndef broken(:\n    pass\n```\n"
    result = output_verifier.verify(output)
    assert result.is_valid is False
    assert any("syntax error" in i for i in result.issues)


def test_verify_accepts_valid_python_code_block():
    output = "Here is the fix:\n```python\ndef works():\n    return 42\n```\nThis resolves the issue."
    result = output_verifier.verify(output)
    assert result.is_valid is True


def test_verify_flags_invalid_json_block():
    output = "Config:\n```json\n{invalid json here}\n```\nApply this configuration change."
    result = output_verifier.verify(output)
    assert result.is_valid is False
    assert any("invalid" in i.lower() for i in result.issues)


def test_verify_accepts_valid_json_block():
    output = 'Config:\n```json\n{"key": "value"}\n```\nApply this configuration change please.'
    result = output_verifier.verify(output)
    assert result.is_valid is True


def test_verify_quality_archetype_requires_assessment_language():
    result = output_verifier.verify("Everything looks generally fine and complete to me overall.", archetype="quality")
    assert any("pass/fail" in i for i in result.issues)


def test_verify_quality_archetype_passes_with_assessment_language():
    result = output_verifier.verify(
        "Validation complete: all business rules pass, no errors found in the output.", archetype="quality"
    )
    assert result.is_valid is True


def test_stats_track_pass_and_fail_counts():
    stats_before = output_verifier.get_stats()
    output_verifier.record(output_verifier.verify("A perfectly good, complete piece of agent output right here."))
    output_verifier.record(output_verifier.verify(""))
    stats_after = output_verifier.get_stats()
    assert stats_after["total_checks"] == stats_before["total_checks"] + 2
    assert stats_after["passed"] == stats_before["passed"] + 1


def test_pass_rate_is_one_when_nothing_recorded():
    from app.services.output_verifier import VerifierStats

    fresh = VerifierStats()
    assert fresh.pass_rate() == 1.0
