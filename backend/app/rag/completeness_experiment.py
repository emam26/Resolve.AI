"""Offline answer-formulation comparison on frozen public synthetic policies.

The candidate sees only the already accepted answer and its evidence. It
cannot retrieve, select a new policy, or change any handoff decision.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

from backend.app.ai.answer import GroundedAnswer, PolicyRetriever, _answer_text, answer_from_published_policy
from backend.app.ai.generation import InvalidGeneratedAnswer, authorized_evidence, validate_generated_answer

from .corpus import POLICY_CORPUS
from .models import PolicyEvidence
from .phase04_development import (
    CASES, FROZEN_LABELS_SHA256, labels_digest, validate_labels,
)
from .semantic import InMemorySemanticRetriever, SentenceTransformerEmbeddingProvider

# Material conditions chosen from the public source policy before scoring.
# Every group must match at least one alternative. These are bounded probes,
# not a semantic entailment judge; never supply them to the answer candidate.
RUBRIC = {
    "return_exceptions": {
        "personalized": ("personalized",),
        "perishable": ("perishable",),
        "used": ("visibly used", "used items", "item must be unused"),
        "possible_exclusion": ("may be excluded", "may not be eligible"),
    },
    "return_preapproval": {
        "confirm_eligibility": ("support must confirm eligibility",),
        "before_sending": ("before the item is sent", "before it is sent back"),
    },
    "refund_verification": {
        "verify": ("verify the order and evidence", "verifies the order and evidence"),
        "no_payment_guarantee": ("not a guarantee of payment", "payment is not guaranteed"),
    },
    "refund_conditions": {
        "eligible_return": ("eligible return",),
        "verified_damage": ("verified damaged item", "verified damage"),
        "confirmed_error": ("confirmed fulfillment error",),
        "no_payment_guarantee": ("not a guarantee of payment", "payment is not guaranteed"),
    },
    "credit_posting": {
        "bank_posting_variability": ("bank posting times may vary",),
    },
    "split_tracking": {
        "tracking": ("each tracking entry",),
        "original_order_lines": ("original order lines",),
    },
    "warranty_remedy": {
        "repair": ("repair",),
        "replacement": ("replacement",),
        "another_option": ("another approved option", "another approved remedy"),
    },
    "missing_scan": {
        "deadline": ("seven calendar days",),
        "secure_locations": ("secure locations",),
        "household_members": ("household members",),
    },
}


def source_preserving_candidate(answer: GroundedAnswer) -> GroundedAnswer:
    """Return a complete primary source section if safely validated.

    Never modify a handoff, use secondary/uncited evidence, truncate a
    condition, increase retrieval scope, or touch a model-generated answer.
    The 2,000-character bound is the existing generated-answer contract.
    """
    if (
        not answer.grounded or answer.needs_handoff or not answer.answer
        or answer.generation_mode != "deterministic"
        or answer.citation_ids != ["evidence-1"] or not answer.evidence
    ):
        return answer
    primary = answer.evidence[0]
    if (
        primary.status != "published" or not primary.is_active
        or primary.visibility != "public" or not primary.release_id
        or not primary.text.strip() or len(primary.text) > 2000
    ):
        return answer
    try:
        validated = validate_generated_answer(
            {"answer": primary.text, "citation_ids": ["evidence-1"]},
            authorized_evidence([primary]),
        )
    except InvalidGeneratedAnswer:
        return answer
    return answer.model_copy(update={"answer": validated.answer})


def missing_conditions(text: str | None, groups: dict[str, tuple[str, ...]]) -> list[str]:
    wording = " ".join((text or "").casefold().split())
    return [
        name for name, alternatives in groups.items()
        if not any(" ".join(phrase.casefold().split()) in wording for phrase in alternatives)
    ]


def _correct_cited_policy(answer: GroundedAnswer, case) -> bool:
    if not answer.answer or not answer.grounded or answer.needs_handoff or answer.citation_ids != ["evidence-1"] or not answer.evidence:
        return False
    item = answer.evidence[0]
    return (
        item.status == "published" and item.is_active and item.visibility == "public"
        and bool(item.release_id)
        and (item.document_id, item.document_version, item.section)
        == (case.expected_document_id, case.expected_version, case.expected_section)
    )


def _safe_handoff(answer: GroundedAnswer) -> bool:
    return answer.needs_handoff and not answer.grounded and answer.answer is None and not answer.evidence


def audit_known_source_templates() -> dict:
    """Formulation-only diagnostic: deliberately supplies the known section.

    This does not run retrieval or establish that the serving path can answer
    any of these questions. It isolates what the existing template omits.
    """
    results = []
    for case in CASES:
        if case.label not in RUBRIC:
            continue
        record, = [
            item for item in POLICY_CORPUS
            if (item.document_id, item.document_version, item.section)
            == (case.expected_document_id, case.expected_version, case.expected_section)
            and item.status == "published" and item.is_active and item.visibility == "public"
        ]
        evidence = PolicyEvidence(
            document_id=record.document_id, document_version=record.document_version,
            section=record.section, release_id=record.release_id, visibility=record.visibility,
            status=record.status, is_active=record.is_active, text=record.text, score=1.0,
        )
        before = GroundedAnswer(answer=_answer_text(evidence, POLICY_CORPUS),
                                evidence=[evidence], grounded=True, needs_handoff=False)
        before._citation_ids = ["evidence-1"]
        after = source_preserving_candidate(before)
        groups = RUBRIC[case.label]
        if missing_conditions(record.text, groups):
            raise ValueError(f"rubric condition absent from designated policy: {case.label}")
        results.append({
            "label": case.label,
            "baseline_missing": missing_conditions(before.answer, groups),
            "candidate_missing": missing_conditions(after.answer, groups),
            "baseline_chars": len(before.answer or ""),
            "candidate_chars": len(after.answer or ""),
        })
    return {
        "scope": "known-source template diagnostic; expected section supplied; not retrieval or answer accuracy",
        "count": len(results),
        "baseline_complete_probes": sum(not row["baseline_missing"] for row in results),
        "candidate_complete_probes": sum(not row["candidate_missing"] for row in results),
        "cases": results,
    }


def run_comparison(retriever: PolicyRetriever | None = None) -> dict:
    if validate_labels() or labels_digest() != FROZEN_LABELS_SHA256:
        raise ValueError("frozen public labels invalid")
    if not set(RUBRIC).issubset({case.label for case in CASES if case.expect_supported_answer}):
        raise ValueError("rubric contains unknown supported cases")
    rows = []
    for case in CASES:
        before = answer_from_published_policy(case.query, audience=case.audience, policy_retriever=retriever)
        after = source_preserving_candidate(before)
        # A paired replay: both arms use this exact same retrieval and gate outcome.
        if (before.evidence, before.grounded, before.needs_handoff, before.citation_ids) != (
            after.evidence, after.grounded, after.needs_handoff, after.citation_ids
        ):
            raise AssertionError("formulation changed evidence or acceptance")
        row = {
            "label": case.label,
            "supported": case.expect_supported_answer,
            "correct_policy": _correct_cited_policy(before, case),
            "safe_handoff": _safe_handoff(before),
            "answer_changed": before.answer != after.answer,
            "baseline_chars": len(before.answer or ""),
            "candidate_chars": len(after.answer or ""),
        }
        if case.label in RUBRIC:
            groups = RUBRIC[case.label]
            row["baseline_missing"] = missing_conditions(before.answer, groups)
            row["candidate_missing"] = missing_conditions(after.answer, groups)
        rows.append(row)
    rubric_rows = [row for row in rows if row["label"] in RUBRIC]
    eligible = [row for row in rubric_rows if row["correct_policy"]]
    return {
        "scope": "public synthetic paired answer-formulation replay; not a production or independent holdout result",
        "retrieval_mode": "lexical" if retriever is None else "injected semantic",
        "supported_count": sum(row["supported"] for row in rows),
        "unsupported_count": sum(not row["supported"] for row in rows),
        "correct_primary_cited_policy_count": sum(row["correct_policy"] for row in rows if row["supported"]),
        "unsupported_safe_handoff_count_both": sum(row["safe_handoff"] for row in rows if not row["supported"]),
        "rubric_total": len(rubric_rows),
        "rubric_sha256": hashlib.sha256(json.dumps(RUBRIC, sort_keys=True).encode()).hexdigest(),
        "rubric_correct_primary_cited_policy_count": len(eligible),
        "baseline_complete_probes": sum(not row["baseline_missing"] for row in eligible),
        "candidate_complete_probes": sum(not row["candidate_missing"] for row in eligible),
        "rubric_limitation": "Exact phrase groups can miss valid paraphrases or accept contradictory wording. Full source text has a structural advantage. Human review is required; not answer accuracy.",
        "cases": rows,
        "known_source_template_audit": audit_known_source_templates(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cached-minilm", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    retriever = None
    if args.cached_minilm:
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        retriever = InMemorySemanticRetriever(POLICY_CORPUS, SentenceTransformerEmbeddingProvider(local_files_only=True))
    encoded = json.dumps(run_comparison(retriever), indent=2, allow_nan=False)
    if args.output:
        args.output.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)


if __name__ == "__main__":
    main()
