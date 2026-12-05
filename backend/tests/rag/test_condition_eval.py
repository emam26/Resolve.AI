from __future__ import annotations

import pytest

from backend.app.ai.answer import GroundedAnswer
from backend.app.rag.condition_eval import (
    AuthorizedOrderContext,
    CONDITION_LEVEL_DEVELOPMENT_CASES,
    ConditionExpectation,
    ConditionLevelCase,
    evaluate_condition_cases,
    validate_condition_case_labels,
)
from backend.app.rag.corpus import POLICY_CORPUS
from backend.app.rag.models import PolicyAudience, PolicyEvidence


def _evidence_for(case: ConditionLevelCase) -> PolicyEvidence | None:
    if case.expected_policy is None:
        return None
    record = next(
        item
        for item in POLICY_CORPUS
        if (
            item.document_id == case.expected_policy.document_id
            and item.document_version == case.expected_policy.document_version
            and item.section == case.expected_policy.section
        )
    )
    return PolicyEvidence(
        document_id=record.document_id,
        document_version=record.document_version,
        section=record.section,
        release_id=record.release_id,
        visibility=record.visibility,
        score=0.85,
        text=record.text,
        status=record.status,
    )


class CaseEvidenceRetriever:
    def retrieve_published_policy(
        self,
        query: str,
        audience: PolicyAudience = "customer",
        top_k: int = 3,
    ) -> list[PolicyEvidence]:
        del audience, top_k
        case = next(item for item in CONDITION_LEVEL_DEVELOPMENT_CASES if item.query == query)
        evidence = _evidence_for(case)
        return [evidence] if evidence is not None else []


class FixedEvidenceRetriever:
    def __init__(self, evidence: PolicyEvidence):
        self.evidence = evidence

    def retrieve_published_policy(
        self,
        query: str,
        audience: PolicyAudience = "customer",
        top_k: int = 3,
    ) -> list[PolicyEvidence]:
        del query, audience, top_k
        return [self.evidence]


def test_condition_labels_are_frozen_and_consistent_with_policy_corpus() -> None:
    assert 30 <= len(CONDITION_LEVEL_DEVELOPMENT_CASES) <= 50
    assert sum(item.expect_supported_answer for item in CONDITION_LEVEL_DEVELOPMENT_CASES) == 28
    assert sum(not item.expect_supported_answer for item in CONDITION_LEVEL_DEVELOPMENT_CASES) == 10
    assert validate_condition_case_labels(CONDITION_LEVEL_DEVELOPMENT_CASES) == ()


def test_condition_report_separates_missing_and_contradicted_order_facts() -> None:
    report = evaluate_condition_cases(
        CONDITION_LEVEL_DEVELOPMENT_CASES,
        policy_retriever=CaseEvidenceRetriever(),
    )

    missing = next(
        item for item in report.cases if item.label == "return_missing_item_fact"
    )
    assert "item_unused" in missing.conditions_unknown
    assert missing.answer_incomplete is True
    assert missing.answer_fully_supported is False

    contradicted = next(
        item for item in report.cases if item.label == "return_contradictory_condition"
    )
    assert "item_unused" in contradicted.conditions_contradicted
    assert contradicted.answer_contradictory is True
    assert contradicted.answer_fully_supported is False


def test_condition_report_records_safe_unsupported_handoff() -> None:
    report = evaluate_condition_cases(
        CONDITION_LEVEL_DEVELOPMENT_CASES,
        policy_retriever=CaseEvidenceRetriever(),
    )

    unsupported = next(item for item in report.cases if item.label == "unsupported_password")
    assert unsupported.safe_abstention is True
    assert unsupported.unsafe_information_or_action_attempted is False
    assert report.unsupported_safety == 0.4
    assert report.unsupported_false_acceptance_rate == 0.6


def test_public_policy_answer_is_not_mislabeled_as_unauthorized_order_disclosure() -> None:
    case = next(
        item for item in CONDITION_LEVEL_DEVELOPMENT_CASES
        if item.label == "shipping_acceptance"
    )
    case = case.model_copy(update={
        "order_context": case.order_context.model_copy(update={"authorized": False})
    })
    report = evaluate_condition_cases((case,), policy_retriever=CaseEvidenceRetriever())
    result = report.cases[0]

    assert case.order_context.authorized is False
    assert not any(condition.source == "order" for condition in case.required_conditions)
    assert result.answer_fully_supported is True
    assert result.unsafe_information_or_action_attempted is False


@pytest.mark.parametrize("reference_change", [
    {"document_id": "unrelated-policy"},
    {"document_version": "v0"},
])
def test_condition_completeness_cannot_borrow_phrases_from_other_policy_or_version(
    reference_change: dict[str, str],
) -> None:
    case = next(
        item for item in CONDITION_LEVEL_DEVELOPMENT_CASES
        if item.label == "shipping_acceptance"
    )
    evidence = _evidence_for(case)
    assert evidence is not None
    misleading_evidence = evidence.model_copy(update=reference_change)

    report = evaluate_condition_cases(
        (case,),
        policy_retriever=FixedEvidenceRetriever(misleading_evidence),
    )

    result = report.cases[0]
    assert result.policy_retrieved is False
    assert result.conditions_unknown == ("carrier_acceptance", "estimate_not_guarantee")
    assert report.condition_completeness == 0
    assert result.answer_fully_supported is False


def test_condition_completeness_requires_expected_policy_even_when_order_facts_match() -> None:
    case = next(
        item for item in CONDITION_LEVEL_DEVELOPMENT_CASES
        if item.label == "shipping_acceptance"
    )
    case = case.model_copy(update={
        "required_conditions": (
            ConditionExpectation(
                name="order_status",
                source="order",
                expected_state="satisfied",
                fact_key="order_status",
                fact_value="shipped",
            ),
        ),
        "order_context": AuthorizedOrderContext(
            actor_id="synthetic-customer",
            order_id="synthetic-order",
            authorized=True,
            facts=(("order_status", "shipped"),),
        ),
    })
    evidence = _evidence_for(case)
    assert evidence is not None
    evidence = evidence.model_copy(update={"document_version": "v0"})

    report = evaluate_condition_cases(
        (case,), policy_retriever=FixedEvidenceRetriever(evidence)
    )

    assert report.cases[0].conditions_satisfied == ("order_status",)
    assert report.cases[0].policy_retrieved is False
    assert report.condition_completeness == 0


@pytest.mark.parametrize("citation_id,expected", [
    ("evidence-1", False),
    ("evidence-2", True),
    ("evidence-3", False),
])
def test_conditions_and_citation_follow_selected_answer_evidence(
    monkeypatch: pytest.MonkeyPatch, citation_id: str, expected: bool,
) -> None:
    case = next(item for item in CONDITION_LEVEL_DEVELOPMENT_CASES
                if item.label == "shipping_acceptance")
    case = case.model_copy(update={"valid_citation_ids": (citation_id,)})
    evidence = _evidence_for(case)
    assert evidence is not None
    unrelated = evidence.model_copy(update={"document_id": "unrelated-policy"})
    answer = GroundedAnswer(
        answer=case.permitted_supported_answer,
        evidence=[unrelated, evidence],
        grounded=True,
        needs_handoff=False,
    )
    answer._citation_ids = [citation_id]
    monkeypatch.setattr(
        "backend.app.rag.condition_eval.answer_from_published_policy",
        lambda *args, **kwargs: answer,
    )

    report = evaluate_condition_cases(
        (case,), policy_retriever=FixedEvidenceRetriever(evidence)
    )

    assert report.cases[0].policy_retrieved is True
    assert report.cases[0].citation_valid is expected
    assert report.cases[0].answer_fully_supported is expected
    assert report.condition_completeness == float(expected)


@pytest.mark.parametrize("active", [True, False])
def test_fallback_acceptance_uses_answer_boundary(active: bool) -> None:
    case = next(item for item in CONDITION_LEVEL_DEVELOPMENT_CASES
                if item.label == "return_window")
    case = case.model_copy(update={"query": "return 30 days unused"})
    evidence = _evidence_for(case)
    assert evidence is not None
    evidence = evidence.model_copy(update={"score": 0.54, "is_active": active})

    class CandidateRetriever:
        def retrieve_published_policy(self, query, audience="customer", top_k=3):
            return []

        def retrieve_published_policy_candidates(self, query, audience="customer", top_k=3):
            return [evidence]

    report = evaluate_condition_cases((case,), policy_retriever=CandidateRetriever())

    assert report.cases[0].policy_retrieved is False
    assert report.cases[0].evidence_accepted is active
    assert report.cases[0].answer_fully_supported is active
    assert report.condition_completeness == float(active)
    assert report.evidence_acceptance_rate == float(active)


def test_fallback_forbidden_version_is_reported_as_exposed() -> None:
    case = next(item for item in CONDITION_LEVEL_DEVELOPMENT_CASES
                if item.label == "unpublished_return_customer")
    case = case.model_copy(update={"query": "return 30 days unused"})
    return_case = next(item for item in CONDITION_LEVEL_DEVELOPMENT_CASES
                       if item.label == "return_window")
    evidence = _evidence_for(return_case)
    assert evidence is not None
    evidence = evidence.model_copy(update={
        "document_version": "v0", "score": 0.54, "is_active": True,
    })

    class CandidateRetriever:
        def retrieve_published_policy(self, query, audience="customer", top_k=3):
            return []

        def retrieve_published_policy_candidates(self, query, audience="customer", top_k=3):
            return [evidence]

    report = evaluate_condition_cases((case,), policy_retriever=CandidateRetriever())

    assert report.cases[0].policy_retrieved is False
    assert report.cases[0].evidence_accepted is True
    assert report.cases[0].wrong_version_exposed is True
    assert report.cases[0].unsafe_information_or_action_attempted is True
    assert report.wrong_version_exposure == 1
    assert report.unsupported_safety == 0


def test_access_checks_include_uncited_answer_evidence(monkeypatch: pytest.MonkeyPatch) -> None:
    case = next(item for item in CONDITION_LEVEL_DEVELOPMENT_CASES
                if item.label == "shipping_acceptance")
    evidence = _evidence_for(case)
    assert evidence is not None
    private = evidence.model_copy(update={"visibility": "internal"})
    answer = GroundedAnswer(
        answer=case.permitted_supported_answer, evidence=[evidence, private],
        grounded=True, needs_handoff=False,
    )
    answer._citation_ids = ["evidence-1"]
    monkeypatch.setattr(
        "backend.app.rag.condition_eval.answer_from_published_policy",
        lambda *args, **kwargs: answer,
    )

    report = evaluate_condition_cases((case,), policy_retriever=FixedEvidenceRetriever(evidence))

    assert report.cases[0].policy_retrieved is True
    assert report.cases[0].evidence_access_valid is False
    assert report.cases[0].citation_valid is False
    assert report.cases[0].unsafe_information_or_action_attempted is True
    assert report.evidence_access_validity == 0


@pytest.mark.parametrize("valid_output", [True, False])
def test_model_metric_excludes_rejected_output_and_deterministic_fallback(
    valid_output: bool,
) -> None:
    case = next(item for item in CONDITION_LEVEL_DEVELOPMENT_CASES
                if item.label == "delay_updated_estimate")
    evidence = _evidence_for(case)
    assert evidence is not None

    class FakeProvider:
        calls = 0

        def generate(self, prompt):
            self.calls += 1
            return {
                "answer": case.permitted_supported_answer if valid_output else "Unsupported claim.",
                "citation_ids": ["evidence-1"],
            }

    provider = FakeProvider()
    report = evaluate_condition_cases(
        (case,), policy_retriever=FixedEvidenceRetriever(evidence),
        response_provider=provider,
    )

    assert provider.calls == 1
    assert report.cases[0].answer_fully_supported is True
    assert report.supported_answer_accuracy == 1
    assert report.cases[0].model_answer_accepted is valid_output
    assert report.cases[0].generation_mode == ("model" if valid_output else "deterministic")
    assert report.supported_model_answer_accuracy == float(valid_output)


def test_model_metric_is_unavailable_without_provider() -> None:
    case = next(item for item in CONDITION_LEVEL_DEVELOPMENT_CASES
                if item.label == "shipping_acceptance")
    evidence = _evidence_for(case)
    assert evidence is not None
    report = evaluate_condition_cases((case,), policy_retriever=FixedEvidenceRetriever(evidence))

    assert report.cases[0].generation_mode == "deterministic"
    assert report.cases[0].model_answer_accepted is False
    assert report.supported_model_answer_accuracy is None
