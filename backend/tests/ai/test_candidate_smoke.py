import pytest

from backend.app.ai.candidate_smoke import CASES, MODELS, run_mock_candidate_smoke


@pytest.mark.parametrize("provider", tuple(MODELS))
def test_mock_candidate_success_uses_real_answer_boundary_and_accounting(provider):
    result = run_mock_candidate_smoke(provider)
    assert result["scope"] == "MOCK_ONLY"
    assert result["eligible_for_model_qualification"] is False
    assert result["external_requests"] == 0
    assert result["stop_reason"] is None
    assert result["completed_cases"] == len(CASES)
    assert 0 < result["mock_http_attempts"] <= result["request_cap"]
    assert result["ledger_requests"] == result["mock_http_attempts"]
    assert result["accepted_mock_answers"] == result["schema_valid_attempts"] == result["known_usage_attempts"]
    assert result["accounted_mock_tokens"] == 100 * result["mock_http_attempts"]
    assert result["unsupported_safe_handoffs"] == result["planned_unsupported_cases"]
    assert result["unsupported_false_accepts"] == 0
    assert result["in_flight"] == 0


@pytest.mark.parametrize("provider", tuple(MODELS))
@pytest.mark.parametrize("scenario,expected", [
    ("rate_limit", "rate_limited"),
    ("timeout", "timeout"),
    ("unknown_usage", "unknown_usage"),
    ("forged_citation", "invalid_response"),
])
def test_mock_candidate_stops_without_retry_and_settles_reservation(provider, scenario, expected):
    result = run_mock_candidate_smoke(provider, scenario)
    assert result["stop_reason"] == expected
    assert result["mock_http_attempts"] == result["ledger_requests"] == 1
    assert result["accepted_mock_answers"] == 0
    assert result["in_flight"] == 0
    assert 0 < result["accounted_mock_tokens"] <= result["token_cap"]
    if scenario == "forged_citation":
        assert result["accounted_mock_tokens"] == 100
    else:
        assert result["accounted_mock_tokens"] > 100
    assert result["eligible_for_model_qualification"] is False


def test_no_arbitrary_provider_or_scenario():
    with pytest.raises(ValueError, match="unsupported mock fixture"):
        run_mock_candidate_smoke("arbitrary-provider")
    with pytest.raises(ValueError, match="unsupported mock fixture"):
        run_mock_candidate_smoke("groq", "live")
