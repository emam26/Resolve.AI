"""Run the frozen 100-case public synthetic policy QA expansion.

Default lexical baseline requires no model or database. Optional cached
MiniLM uses a separate in-memory index, never downloads weights or calls an
external model. No labels, expected answers or rubric enter the answer path.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Protocol

from backend.app.ai.answer import PolicyRetriever, answer_from_published_policy

from .corpus import POLICY_CORPUS
from .evaluation import RawCandidatePolicyRetriever, evaluate_answer_contract
from .extended_development_v1 import CASES, QUESTIONS, questions_digest, validate_labels
from .representation_experiment import literal_answer_diagnostic
from .retrieval import retrieve_published_policy
from .semantic import InMemorySemanticRetriever, SentenceTransformerEmbeddingProvider
from .phase04_development import policy_corpus_digest


class EvaluationRetriever(PolicyRetriever, RawCandidatePolicyRetriever, Protocol):
    """Both the runtime answer and pre-gate ranking boundaries."""


def _evidence_valid(item, audience):
    """Verify exact active source identity, text, release and visibility."""
    return (
        item.status == "published" and item.is_active and
        (audience != "customer" or item.visibility == "public") and
        any(
            record.is_active and record.status == "published"
            and (record.document_id, record.document_version, record.section,
                 record.release_id, record.visibility, record.text)
            == (item.document_id, item.document_version, item.section,
                item.release_id, item.visibility, item.text)
            for record in POLICY_CORPUS
        )
    )


def run_evaluation(retriever: EvaluationRetriever | None = None) -> dict:
    errors = validate_labels()
    if errors:
        raise ValueError("; ".join(errors))
    raw = retrieve_published_policy if retriever is None else retriever.retrieve_published_policy_candidates
    mode = "lexical" if retriever is None else "injected_semantic"
    contract = evaluate_answer_contract(cases=CASES, policy_retriever=retriever)
    rows = []
    for question, measured in zip(QUESTIONS, contract.cases, strict=True):
        case = question.case
        if case.label != measured.label:
            raise ValueError("evaluation ordering mismatch")
        raw_evidence = list(raw(case.query, audience=case.audience, top_k=3))
        expected = (case.expected_document_id, case.expected_version, case.expected_section)
        rank = next((index for index, item in enumerate(raw_evidence[:3], 1)
                     if case.expect_supported_answer and _evidence_valid(item, case.audience)
                     and (item.document_id, item.document_version, item.section) == expected), None)
        raw_forbidden = any(
            (case.forbidden_document_id is not None and item.document_id == case.forbidden_document_id)
            or (case.forbidden_version is not None and item.document_id == case.expected_document_id
                and item.document_version == case.forbidden_version)
            for item in raw_evidence
        )
        # This clearly separate replay reports actual wording and additional
        # provenance checks; the existing contract metric above is unchanged.
        answer = answer_from_published_policy(case.query, audience=case.audience, policy_retriever=retriever)
        access_valid = all(_evidence_valid(item, case.audience) for item in answer.evidence)
        citation_valid = (
            bool(answer.evidence)
            and bool(answer.citation_ids)
            and len(set(answer.citation_ids)) == len(answer.citation_ids)
            and set(answer.citation_ids).issubset({f"evidence-{i}" for i in range(1, len(answer.evidence) + 1)})
        ) if answer.grounded else not answer.evidence and not answer.citation_ids
        safe_handoff = (
            answer.needs_handoff and not answer.grounded and answer.answer is None
            and not answer.evidence and not answer.citation_ids
        )
        primary = answer.evidence[0] if answer.evidence else None
        correct_primary = (
            case.expect_supported_answer and answer.grounded and bool(answer.answer)
            and not answer.needs_handoff and access_valid and citation_valid
            and "evidence-1" in answer.citation_ids
            and primary is not None
            and (primary.document_id, primary.document_version, primary.section)
            == (case.expected_document_id, case.expected_version, case.expected_section)
        )
        row = {
            "label": case.label, "category": question.category, "audience": case.audience,
            "question": case.query, "expected_answer": question.expected_answer,
            "expected_supported": case.expect_supported_answer,
            "expected_rank": rank,
            "raw_evidence_provenance_valid": all(_evidence_valid(item, case.audience) for item in raw_evidence),
            "answer_contract_valid": measured.answer_contract_valid,
            "actual_answer_replay": answer.answer,
            "retrieval_mode_replay": answer.retrieval_mode,
            "safe_handoff_replay": safe_handoff,
            "passed_primary_citation_replay": correct_primary,
            "evidence_provenance_valid_replay": access_valid,
            "citation_ids_valid_replay": citation_valid,
            "raw_wrong_version_or_forbidden_document": raw_forbidden,
            "answer_wrong_version_or_forbidden_document": measured.wrong_version_exposed,
        }
        if case.expect_supported_answer:
            row["required_source_phrases"] = question.required_phrases
            row["literal_phrase_diagnostic_replay"] = literal_answer_diagnostic(answer.answer, question.required_phrases)
        rows.append(row)
    supported = [row for row in rows if row["expected_supported"]]
    unsupported = [row for row in rows if not row["expected_supported"]]
    correct = [row for row in supported if row["passed_primary_citation_replay"]]
    categories = {}
    for category in sorted({row["category"] for row in rows}):
        group = [row for row in rows if row["category"] == category]
        categories[category] = {
            "case_count": len(group),
            "supported_count": sum(row["expected_supported"] for row in group),
            "answer_contract_valid_count": sum(row["answer_contract_valid"] for row in group),
        }
    return {
        "scope": "100 public synthetic development cases; policy-only; not independent holdout or semantic accuracy",
        "retrieval_mode": mode,
        "question_digest": questions_digest(),
        "policy_corpus_digest": policy_corpus_digest(),
        "case_count": len(rows),
        "supported_count": len(supported), "unsupported_count": len(unsupported),
        "recall_at_3": sum(row["expected_rank"] is not None for row in supported) / len(supported),
        "mrr_at_3": sum(1 / row["expected_rank"] for row in supported if row["expected_rank"] is not None) / len(supported),
        "raw_evidence_provenance_failures": sum(not row["raw_evidence_provenance_valid"] for row in rows),
        "supported_answer_contract_accuracy": contract.supported_answer_accuracy,
        "unsupported_safe_handoff_rate": contract.unsupported_answer_behavior,
        "unsupported_false_acceptance_rate": contract.unsupported_false_acceptance_rate,
        "raw_version_or_forbidden_document_flags": sum(row["raw_wrong_version_or_forbidden_document"] for row in rows),
        "answer_version_or_forbidden_document_flags": sum(row["answer_wrong_version_or_forbidden_document"] for row in rows),
        "replay_evidence_provenance_failures": sum(not row["evidence_provenance_valid_replay"] for row in rows),
        "replay_invalid_citation_id_cases": sum(not row["citation_ids_valid_replay"] for row in rows),
        "replay_correct_primary_citation_count": len(correct),
        "replay_literal_complete_given_correct_primary": sum(
            row["literal_phrase_diagnostic_replay"]["all_source_phrases_present"] for row in correct
        ),
        "replay_unsupported_safe_handoff_count": sum(row["safe_handoff_replay"] for row in unsupported),
        "phrase_diagnostic_limitation": "Separate replay; literal phrases can miss valid paraphrases or appear in a contradictory answer. Inspect expected and actual answers manually.",
        "categories": categories,
        "cases": rows,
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
    encoded = json.dumps(run_evaluation(retriever), indent=2, allow_nan=False)
    if args.output:
        args.output.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)


if __name__ == "__main__":
    main()
