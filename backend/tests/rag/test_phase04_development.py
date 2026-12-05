from backend.app.rag.benchmark import BENCHMARK_EVALUATION_CASES
from backend.app.rag.phase04_development import (
    CASES,
    CONDITION_CASES,
    FROZEN_LABELS_SHA256,
    FROZEN_POLICY_CORPUS_SHA256,
    labels_digest,
    policy_corpus_digest,
    validate_labels,
)


def test_frozen_public_development_labels():
    assert len(CASES) == len(CONDITION_CASES) == 38
    assert sum(case.expect_supported_answer for case in CASES) == 28
    assert labels_digest() == FROZEN_LABELS_SHA256
    assert policy_corpus_digest() == FROZEN_POLICY_CORPUS_SHA256
    assert validate_labels() == ()
    assert len({case.query.casefold() for case in CASES}) == len(CASES)
    assert not ({case.query.casefold() for case in CASES} &
                {case.query.casefold() for case in BENCHMARK_EVALUATION_CASES})


def test_policy_conditions_and_case_alignment():
    for ranking, condition in zip(CASES, CONDITION_CASES, strict=True):
        assert ranking.label == condition.label
        assert ranking.query == condition.query
        assert ranking.expect_supported_answer == condition.expect_supported_answer
        if ranking.expect_supported_answer:
            assert condition.required_conditions
            assert all(item.evidence_phrases for item in condition.required_conditions)
            assert condition.expected_policy.document_id == ranking.expected_document_id
