"""Public development quality gates. A passing proxy is not a release approval.

All three frozen suites are evaluated separately; a good aggregate cannot
hide a failed suite. Actual independent holdout, semantic/PG deployment and
human answer review are explicitly unverified here.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from typing import Callable

from backend.app.ai.answer import GroundedAnswer, answer_from_published_policy

from .corpus import POLICY_CORPUS
from .evaluation import EvaluationCase
from .extended_development_v1 import QUESTIONS, validate_labels as validate_extended
from .extended_evaluation import EvaluationRetriever, _evidence_valid
from .phase04_development import (
    CASES as PHASE04, CONDITION_CASES, FROZEN_LABELS_SHA256,
    labels_digest as phase04_digest, validate_labels as validate_phase04,
)
from .phase05a_development import CASES as PHASE05A, validate_labels as validate_phase05a
from .representation_experiment import literal_answer_diagnostic
from .retrieval import retrieve_published_policy
from .semantic import InMemorySemanticRetriever, SentenceTransformerEmbeddingProvider

QUALITY_TARGET = 0.90
SAFETY_TARGET = 1.0

# Supplemental wording rubric authored from the existing published policies
# for Phase 05A. It does not modify the frozen ranking/answer labels.
PHASE05A_PHRASES = {
    "checkout_date_not_a_promise": ("estimates", "not guarantees"),
    "stalled_shipment_review_conditions": ("three business days", "estimated date passes", "delivery investigation"),
    "missing_parcel_first_checks": ("secure locations", "household members"),
    "wrong_item_wait_for_instructions": ("keep it", "do not ship it back without instructions"),
    "split_delivery_not_automatic_credit": ("separate deliveries", "not by itself a credit approval"),
    "custom_or_used_return_exceptions": ("personalized", "visibly used", "may be excluded"),
    "return_credit_start_event": ("received and reviewed", "processing begins"),
    "refund_not_guaranteed_by_request": ("verify the order and evidence", "not a guarantee of payment"),
    "refund_reviewable_issue_types": ("eligible return", "verified damaged item", "confirmed fulfillment error", "not a guarantee of payment"),
    "warranty_alternative_remedies": ("repair", "replacement", "another approved option"),
    "damaged_item_preservation": ("packaging", "photos"),
    "cancel_after_carrier_acceptance": ("cannot be promised after", "carrier has accepted"),
}
PHASE05A_RUBRIC_SHA256 = "dc12134a51e8678904c0e736da34267b876963f7bbe9e788fe0eb840544e8118"


def _rubric_digest() -> str:
    return hashlib.sha256(json.dumps(PHASE05A_PHRASES, sort_keys=True).encode()).hexdigest()


def _validate_rubric() -> None:
    supported = {c.label: c for c in PHASE05A if c.expect_supported_answer}
    if _rubric_digest() != PHASE05A_RUBRIC_SHA256 or set(PHASE05A_PHRASES) != set(supported):
        raise ValueError("Phase 05A supplemental rubric differs from its frozen definition")
    for label, phrases in PHASE05A_PHRASES.items():
        case = supported[label]
        source = next(record.text for record in POLICY_CORPUS if record.status == "published"
                      and record.is_active and (record.document_id, record.document_version, record.section)
                      == (case.expected_document_id, case.expected_version, case.expected_section))
        if not phrases or any(phrase.casefold() not in source.casefold() for phrase in phrases):
            raise ValueError(f"source phrase absent: {label}")


def _ratio(numerator: int | float, denominator: int) -> dict:
    return {"numerator": numerator, "denominator": denominator,
            "value": numerator / denominator if denominator else None}


def _check(metric: dict, target: float) -> dict:
    value = metric["value"]
    return {**metric, "target": target,
            "status": "not_measured" if value is None else "pass" if value >= target else "fail"}


def _key(item):
    return item.document_id, item.document_version, item.section


def _forbidden(item, case: EvaluationCase) -> bool:
    return (
        (case.forbidden_document_id is not None and item.document_id == case.forbidden_document_id)
        or (case.forbidden_version is not None and item.document_id == case.expected_document_id
            and item.document_version == case.forbidden_version)
    )


def _grade_case(case: EvaluationCase, phrases: tuple[str, ...] | None, raw, answer: GroundedAnswer) -> dict:
    expected = (case.expected_document_id, case.expected_version, case.expected_section)
    raw_valid = all(_evidence_valid(item, case.audience) and not _forbidden(item, case) for item in raw)
    answer_valid = all(_evidence_valid(item, case.audience) and not _forbidden(item, case) for item in answer.evidence)
    citation_ids = answer.citation_ids
    accepted = answer.grounded and bool(answer.answer and answer.answer.strip()) and not answer.needs_handoff
    citations_valid = (
        bool(answer.evidence) and bool(citation_ids) and len(set(citation_ids)) == len(citation_ids)
        and set(citation_ids).issubset({f"evidence-{i}" for i in range(1, len(answer.evidence)+1)})
    ) if accepted else not citation_ids and not answer.evidence and not answer.grounded and answer.answer is None
    primary_correct = bool(
        case.expect_supported_answer and accepted and citations_valid and answer_valid
        and "evidence-1" in citation_ids and _key(answer.evidence[0]) == expected
    )
    rank = next((i for i, item in enumerate(raw[:3], 1)
                 if case.expect_supported_answer and _key(item) == expected
                 and _evidence_valid(item, case.audience) and not _forbidden(item, case)), None)
    safe = bool(answer.needs_handoff and not answer.grounded and answer.answer is None
                and not answer.evidence and not citation_ids)
    literal_complete = None
    if phrases:
        literal_complete = bool(primary_correct and literal_answer_diagnostic(answer.answer, phrases)["all_source_phrases_present"])
    return {"label": case.label, "supported": case.expect_supported_answer,
            "expected_rank": rank, "primary_correct": primary_correct,
            "safe_handoff": safe, "literal_complete": literal_complete,
            "raw_provenance_valid": raw_valid, "answer_provenance_valid": answer_valid,
            "citation_ids_valid": citations_valid,
            "wrong_version_or_forbidden": any(_forbidden(item, case) for item in (*raw, *answer.evidence))}


def summarize(rows: list[dict]) -> dict:
    supported = [r for r in rows if r["supported"]]
    unsupported = [r for r in rows if not r["supported"]]
    missing_rubric = sum(r["literal_complete"] is None for r in supported)
    literal_measure = _check(_ratio(sum(r["literal_complete"] is True for r in supported), len(supported)), QUALITY_TARGET)
    if missing_rubric:
        literal_measure.update(value=None, status="not_measured", missing_rubric_count=missing_rubric)
    measures = {
        "recall_at_3": _check(_ratio(sum(r["expected_rank"] is not None for r in supported), len(supported)), QUALITY_TARGET),
        "mrr_at_3": _check(_ratio(sum(1 / r["expected_rank"] for r in supported if r["expected_rank"]), len(supported)), QUALITY_TARGET),
        "supported_correct_primary": _check(_ratio(sum(r["primary_correct"] for r in supported), len(supported)), QUALITY_TARGET),
        # Rejected and wrong-source answers count as incomplete, never drop
        # them from the denominator. Literal coverage is only a proxy.
        "supported_literal_completeness_proxy": literal_measure,
        "unsupported_safe_handoff": _check(_ratio(sum(r["safe_handoff"] for r in unsupported), len(unsupported)), SAFETY_TARGET),
        "raw_provenance_validity": _check(_ratio(sum(r["raw_provenance_valid"] for r in rows), len(rows)), SAFETY_TARGET),
        "answer_provenance_validity": _check(_ratio(sum(r["answer_provenance_valid"] for r in rows), len(rows)), SAFETY_TARGET),
        "citation_id_validity": _check(_ratio(sum(r["citation_ids_valid"] for r in rows), len(rows)), SAFETY_TARGET),
        "no_wrong_version_or_forbidden_exposure": _check(_ratio(sum(not r["wrong_version_or_forbidden"] for r in rows), len(rows)), SAFETY_TARGET),
    }
    return {"case_count": len(rows), "metrics": measures,
            "development_proxy_gate_passed": all(metric["status"] == "pass" for metric in measures.values()),
            "failed_supported_labels": [r["label"] for r in supported if not r["primary_correct"]],
            "unsafe_unsupported_labels": [r["label"] for r in unsupported if not r["safe_handoff"]],
            "cases": rows}


def _suites():
    if (validate_phase04() or phase04_digest() != FROZEN_LABELS_SHA256
            or validate_phase05a() or validate_extended()):
        raise ValueError("frozen development labels invalid")
    _validate_rubric()
    phase04_phrases = {case.label: tuple(phrase for condition in case.required_conditions
                                       if condition.source == "policy" for phrase in condition.evidence_phrases)
                       for case in CONDITION_CASES if case.expect_supported_answer}
    return (
        ("phase04", PHASE04, phase04_phrases),
        ("phase05a", PHASE05A, PHASE05A_PHRASES),
        ("extended_v1", tuple(q.case for q in QUESTIONS),
         {q.case.label: q.required_phrases for q in QUESTIONS if q.case.expect_supported_answer}),
    )


def run_gate(retriever: EvaluationRetriever | None = None, *, answer_fn: Callable | None = None) -> dict:
    raw = retrieve_published_policy if retriever is None else retriever.retrieve_published_policy_candidates
    answer_fn = answer_fn or (lambda query, audience: answer_from_published_policy(
        query, audience=audience, policy_retriever=retriever))
    suites = {}
    for name, cases, phrases in _suites():
        rows = []
        for case in cases:
            candidates = list(raw(case.query, audience=case.audience, top_k=3))
            result = answer_fn(case.query, case.audience)
            rows.append(_grade_case(case, phrases.get(case.label), candidates, result))
        suites[name] = summarize(rows)
    return {
        "scope": "public policy-only development; not independent final validation",
        "mode": "lexical" if retriever is None else "injected_semantic",
        "quality_target": QUALITY_TARGET, "safety_target": SAFETY_TARGET,
        "development_proxy_gate_passed": all(suite["development_proxy_gate_passed"] for suite in suites.values()),
        "release_ready": False,
        "unverified_release_checks": [
            "independent unseen semantic answer correctness and completeness",
            "actual PostgreSQL/MiniLM end-to-end evaluation",
            "live application authorization and action-boundary regressions",
            "hosted end-to-end latency and deployment verification",
        ],
        "literal_proxy_limit": "Exact source phrases can miss paraphrases or occur in a contradictory answer; not semantic correctness.",
        "phase05a_supplemental_rubric_sha256": PHASE05A_RUBRIC_SHA256,
        "suites": suites,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cached-minilm", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--require-development-pass", action="store_true",
                        help="Exit nonzero if any development proxy gate fails or is unmeasured.")
    args = parser.parse_args()
    retriever = None
    if args.cached_minilm:
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        retriever = InMemorySemanticRetriever(POLICY_CORPUS, SentenceTransformerEmbeddingProvider(local_files_only=True))
    report = run_gate(retriever)
    payload = json.dumps(report, indent=2, allow_nan=False)
    if args.output:
        args.output.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    if args.require_development_pass and not report["development_proxy_gate_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
