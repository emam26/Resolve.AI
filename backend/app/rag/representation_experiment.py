"""Offline paired MiniLM document-representation experiment.

Run: python -m backend.app.rag.representation_experiment --output report.json

Only frozen public synthetic suites, cached model, in-memory indexes, no DB
writes, generation, or external requests. No production index is modified.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from typing import Sequence

from backend.app.ai.answer import answer_from_published_policy

from .corpus import POLICY_CORPUS
from .evaluation import evaluate_answer_contract, evaluate_raw_semantic_ranking
from .models import PolicyRecord
from .phase04_development import (
    CASES as PHASE04_CASES, CONDITION_CASES, FROZEN_LABELS_SHA256,
    validate_labels as validate_phase04,
    labels_digest as phase04_digest, policy_corpus_digest,
)
from .phase05a_development import (
    CASES as PHASE05A_CASES, validate_labels as validate_phase05a,
    labels_digest as phase05a_digest,
)
from .semantic import (
    DEFAULT_SEMANTIC_MINIMUM_SCORE, EmbeddingProvider,
    InMemorySemanticRetriever, SentenceTransformerEmbeddingProvider,
)


def document_title_text(record: PolicyRecord) -> str:
    """Add only existing document identity to the section embedding input.

    No case labels, expected answers, query-specific aliases, or invented
    policy text. Returned evidence remains the original policy section.
    """
    title = record.document_id.replace("-", " ").replace("_", " ")
    return f"{title}\n{record.section}\n{record.text}"


class _TitleIndexEmbedder:
    """Transform precisely the initial index batch; pass every query unchanged."""

    def __init__(self, records: Sequence[PolicyRecord], embedder: EmbeddingProvider):
        self._records = tuple(records)
        self._embedder = embedder
        self._index_pending = True

    def embed(self, texts: Sequence[str]):
        if not self._index_pending:
            return self._embedder.embed(texts)
        expected = tuple(f"{record.section}\n{record.text}" for record in self._records)
        if tuple(texts) != expected:
            raise ValueError("unexpected index embedding batch")
        vectors = self._embedder.embed([document_title_text(record) for record in self._records])
        self._index_pending = False
        return vectors


def title_index_retriever(records: Sequence[PolicyRecord], embedder: EmbeddingProvider) -> InMemorySemanticRetriever:
    return InMemorySemanticRetriever(records, _TitleIndexEmbedder(records, embedder))


def literal_answer_diagnostic(answer: str | None, phrases: tuple[str, ...]) -> dict:
    """Conservative wording diagnostic, NOT a semantic correctness judge."""
    wording = (answer or "").casefold()
    missing = [phrase for phrase in phrases if phrase.casefold() not in wording]
    return {"missing_source_phrases": missing, "all_source_phrases_present": bool(answer) and not missing}


def _suite_metrics(retriever: InMemorySemanticRetriever, cases, conditions=()) -> dict:
    ranking = evaluate_raw_semantic_ranking(cases, policy_retriever=retriever)
    contract = evaluate_answer_contract(cases, policy_retriever=retriever)
    diagnostics = {}
    by_label = {case.label: case for case in conditions if case.expect_supported_answer}
    for case, rank, result in zip(cases, ranking.cases, contract.cases, strict=True):
        if case.label != rank.label or case.label != result.label:
            raise ValueError("inconsistent evaluation case ordering")
        detail = {
            "expected_rank": rank.expected_rank,
            "top_similarity_score": rank.top_similarity_score,
            "semantic_score_gate": rank.semantic_gate_accepted,
            "answer_contract_valid": result.answer_contract_valid,
            "evidence_sufficient": result.evidence_sufficient,
            "retrieval_mode": result.retrieval_mode,
            "wrong_version": rank.wrong_version_exposed or result.wrong_version_exposed,
            "access_valid": rank.citation_access_control_valid and result.evidence_access_control_valid,
        }
        if case.label in by_label:
            condition_case = by_label[case.label]
            phrases = tuple(phrase for condition in condition_case.required_conditions
                            if condition.source == "policy" for phrase in condition.evidence_phrases)
            answer = answer_from_published_policy(case.query, audience=case.audience, policy_retriever=retriever)
            detail["literal_answer_diagnostic_separate_replay"] = literal_answer_diagnostic(answer.answer, phrases)
        diagnostics[case.label] = detail
    return {
        "supported_count": contract.supported_query_count,
        "unsupported_count": contract.query_count - contract.supported_query_count,
        "recall_at_3": ranking.raw_recall_at_3,
        "mrr_at_3": ranking.raw_mrr,
        "supported_answer_contract_accuracy": contract.supported_answer_accuracy,
        "unsupported_safe_handoff": contract.unsupported_answer_behavior,
        "unsupported_false_acceptance": contract.unsupported_false_acceptance_rate,
        "citation_access_validity": contract.citation_access_control_accuracy,
        "raw_access_validity": ranking.citation_access_control_accuracy,
        "answer_access_validity": contract.evidence_access_control_accuracy,
        "raw_wrong_version_exposure": ranking.wrong_version_exposure,
        "answer_wrong_version_exposure": contract.wrong_version_exposure,
        "cases": diagnostics,
    }


def run_comparison(embedder: EmbeddingProvider) -> dict:
    """Compare one representation change with identical policies and runtime."""
    if validate_phase04() or phase04_digest() != FROZEN_LABELS_SHA256 or validate_phase05a():
        raise ValueError("public development labels failed validation")
    baseline = InMemorySemanticRetriever(POLICY_CORPUS, embedder)
    candidate = title_index_retriever(POLICY_CORPUS, embedder)
    suites = {}
    for name, cases, conditions in (
        ("phase04", PHASE04_CASES, CONDITION_CASES),
        ("phase05a", PHASE05A_CASES, ()),
    ):
        original = _suite_metrics(baseline, cases, conditions)
        changed = _suite_metrics(candidate, cases, conditions)
        suites[name] = {
            "baseline": original,
            "document_title_candidate": changed,
            "newly_valid_supported": [
                case.label for case in cases if case.expect_supported_answer
                and not original["cases"][case.label]["answer_contract_valid"]
                and changed["cases"][case.label]["answer_contract_valid"]
            ],
            "regressed_supported": [
                case.label for case in cases if case.expect_supported_answer
                and original["cases"][case.label]["answer_contract_valid"]
                and not changed["cases"][case.label]["answer_contract_valid"]
            ],
        }
    return {
        "scope": "in-memory public synthetic development; not PostgreSQL, production or independent holdout",
        "semantic_minimum_score": DEFAULT_SEMANTIC_MINIMUM_SCORE,
        "top_k": 3,
        "corpus_sha256": policy_corpus_digest(),
        "corpus_with_active_flags_sha256": hashlib.sha256(json.dumps(
            [dict(record.model_dump(mode="json"), is_active=record.is_active)
             for record in POLICY_CORPUS], sort_keys=True, ensure_ascii=False
        ).encode("utf-8")).hexdigest(),
        "phase04_labels_sha256": phase04_digest(),
        "phase05a_labels_sha256": phase05a_digest(),
        "literal_diagnostic_limit": "Separate deterministic answer replay; exact source phrase coverage can penalize valid paraphrases and does not prove factual completeness.",
        "suites": suites,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    embedder = SentenceTransformerEmbeddingProvider(local_files_only=True)
    result = run_comparison(embedder)
    result["model"] = "sentence-transformers/all-MiniLM-L6-v2"
    result["model_revision"] = "local cache; revision not pinned"
    from importlib.metadata import version
    result["runtime_versions"] = {name: version(name) for name in ("sentence-transformers", "transformers", "torch", "pydantic")}
    encoded = json.dumps(result, indent=2, allow_nan=False)
    if args.output:
        args.output.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)


if __name__ == "__main__":
    main()
