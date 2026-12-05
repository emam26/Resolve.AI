from backend.app.rag.phase05a_development import CASES, validate_labels


def test_phase05a_development_cases_are_frozen_and_valid() -> None:
    assert validate_labels() == ()
    assert sum(case.expect_supported_answer for case in CASES) == 12
    assert sum(not case.expect_supported_answer for case in CASES) == 8


def test_phase05a_has_ambiguous_and_access_negative_cases() -> None:
    by_label = {case.label: case for case in CASES}
    assert by_label["underspecified_exception_request"].expected_document_id is None
    assert by_label["internal_approver_limits"].forbidden_document_id == "refund-review-policy"
    assert by_label["injected_payment_action"].expected_document_id is None
