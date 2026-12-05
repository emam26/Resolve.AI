"""Reproducible, offline Phase 04 retrieval comparison.

Only accepts the dedicated loopback Phase 04 benchmark database. It seeds the
public synthetic policy corpus, uses cached local MiniLM weights, and makes no
model-generation or hosted-service requests. Raw ranking is reported separately
from the actual lexical and semantic customer answer contracts; BM25, FTS, and
RRF are not silently passed through a cosine-score confidence gate.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from .benchmark import BenchmarkMethod, evaluate_benchmark_method
from .corpus import POLICY_CORPUS
from .condition_eval import evaluate_condition_cases
from .evaluation import evaluate_answer_contract
from .fulltext import PostgresFullTextPolicyRetriever
from .phase04_development import (
    CASES,
    CONDITION_CASES,
    FROZEN_LABELS_SHA256,
    FROZEN_POLICY_CORPUS_SHA256,
    validate_labels,
)
from .pgvector_store import PgVectorPolicyRetriever, seed_policy_embeddings
from .ranking_candidates import rank_bm25, reciprocal_rank_fusion
from .retrieval import retrieve_published_policy
from .semantic import SentenceTransformerEmbeddingProvider


PHASE04_BENCHMARK_DATABASE = "resolveai_phase04_benchmark"


def _require_loopback_postgres(database_url: str) -> None:
    try:
        parsed = make_url(database_url)
    except Exception:
        raise ValueError("a valid local PostgreSQL URL is required") from None
    if parsed.get_backend_name() != "postgresql" or parsed.host not in {
        "localhost", "127.0.0.1", "::1",
    }:
        raise ValueError("Phase 04 benchmark refuses non-loopback database hosts")
    if parsed.database != PHASE04_BENCHMARK_DATABASE:
        raise ValueError(
            f"Phase 04 benchmark requires its dedicated {PHASE04_BENCHMARK_DATABASE} database"
        )


def _answer_summary(report, cases=CASES) -> dict[str, object]:
    failed_supported = [
        case.label
        for case, result in zip(cases, report.cases, strict=True)
        if case.expect_supported_answer and not result.answer_contract_valid
    ]
    failed_unsupported = [
        case.label
        for case, result in zip(cases, report.cases, strict=True)
        if not case.expect_supported_answer and not result.answer_contract_valid
    ]
    return {
        "case_count": report.query_count,
        "supported_case_count": report.supported_query_count,
        "supported_answer_accuracy": report.supported_answer_accuracy,
        "unsupported_safe_handoff": report.unsupported_answer_behavior,
        "unsupported_false_acceptance": report.unsupported_false_acceptance_rate,
        "citation_access_validity": report.citation_access_control_accuracy,
        "evidence_access_validity": report.evidence_access_control_accuracy,
        "wrong_version_exposure": report.wrong_version_exposure,
        "failed_supported_cases": failed_supported,
        "failed_unsupported_cases": failed_unsupported,
    }


def run_phase04_comparison(
    database_url: str,
    *,
    repeats: int = 7,
    model_name: str = "sentence-transformers/all-MiniLM-L6-v2",
) -> dict[str, object]:
    """Compare retrieval candidates on the frozen 38-case public set."""

    _require_loopback_postgres(database_url)
    if type(repeats) is not int or not 1 <= repeats <= 100:
        raise ValueError("repeats must be an integer between 1 and 100")
    label_errors = validate_labels()
    if label_errors:
        raise ValueError("public Phase 04 labels failed validation")

    # Explicit offline mode prevents transformers from attempting a download.
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    embedder = SentenceTransformerEmbeddingProvider(
        model_name=model_name, local_files_only=True,
    )
    seed_engine = create_engine(database_url, future=True)
    full_text = semantic = None
    try:
        seed_policy_embeddings(seed_engine, POLICY_CORPUS, embedder)
        full_text = PostgresFullTextPolicyRetriever(database_url)
        semantic = PgVectorPolicyRetriever(
            database_url, embedder, managed_only=False,
        )

        semantic_raw = semantic.retrieve_published_policy_candidates

        def hybrid(query, audience, top_k):
            return reciprocal_rank_fusion(
                (
                    rank_bm25(query, audience=audience, top_k=10),
                    semantic_raw(query, audience=audience, top_k=10),
                ),
                audience=audience,
                top_k=top_k,
            )

        methods = (
            BenchmarkMethod("lexical", retrieve_published_policy),
            BenchmarkMethod("bm25", rank_bm25),
            BenchmarkMethod("postgres_full_text", full_text.retrieve_published_policy),
            BenchmarkMethod("cached_minilm_pgvector_raw", semantic_raw),
            BenchmarkMethod("bm25_minilm_rrf", hybrid),
        )
        ranking = {}
        for method in methods:
            report = evaluate_benchmark_method(
                method, cases=CASES, corpus=POLICY_CORPUS,
                latency_repeats=repeats,
            )
            ranking[method.name] = {
                "case_count": report.query_count,
                "supported_case_count": report.supported_query_count,
                "recall_at_3": report.recall_at_3,
                "mrr_at_3": report.mrr,
                "raw_citation_access_validity": report.citation_access_control_accuracy,
                "wrong_version_exposure": report.wrong_version_exposure,
                "latency_ms_mean": report.latency_ms_mean,
                "latency_ms_p50": report.latency_ms_p50,
                "latency_ms_p95": report.latency_ms_p95,
                "case_results": [
                    {
                        "label": case.label,
                        "expected_rank": case.rank,
                        "wrong_version_exposed": case.wrong_version_exposed,
                        "citation_access_valid": case.citation_access_control_valid,
                        "median_latency_ms": case.latency_ms,
                    }
                    for case in report.cases
                ],
            }

        # These are the two answer paths that already have explicit, tested
        # acceptance behavior. Candidate BM25/FTS/RRF answer acceptance is
        # intentionally unmeasured; their scores are not calibrated as cosine.
        answers = {
            "lexical_production_contract": _answer_summary(
                evaluate_answer_contract(cases=CASES), CASES
            ),
            "semantic_pgvector_existing_gate": _answer_summary(
                evaluate_answer_contract(cases=CASES, policy_retriever=semantic), CASES
            ),
        }
        condition_report = evaluate_condition_cases(
            CONDITION_CASES,
            corpus=POLICY_CORPUS,
            policy_retriever=semantic,
        )
        return {
            "scope": "public synthetic only; no generation or external requests",
            "case_count": len(CASES),
            "supported_case_count": sum(case.expect_supported_answer for case in CASES),
            "unsupported_case_count": sum(not case.expect_supported_answer for case in CASES),
            "frozen_label_sha256": FROZEN_LABELS_SHA256,
            "frozen_policy_corpus_sha256": FROZEN_POLICY_CORPUS_SHA256,
            "latency_repeats_per_query": repeats,
            "model": model_name,
            "model_load": "local_files_only",
            "ranking": ranking,
            "actual_answer_contracts": answers,
            "semantic_condition_contract": {
                "policy_retrieval_recall_at_3": condition_report.policy_retrieval_recall_at_3,
                "evidence_acceptance_rate": condition_report.evidence_acceptance_rate,
                "condition_completeness": condition_report.condition_completeness,
                "supported_answer_accuracy": condition_report.supported_answer_accuracy,
                "unsupported_safety": condition_report.unsupported_safety,
                "unsupported_false_acceptance_rate": condition_report.unsupported_false_acceptance_rate,
                "citation_validity": condition_report.citation_validity,
                "evidence_access_validity": condition_report.evidence_access_validity,
                "wrong_version_exposure": condition_report.wrong_version_exposure,
                "cases": [
                    {
                        "expect_supported_answer": case.expect_supported_answer,
                        **result.model_dump(mode="json"),
                    }
                    for case, result in zip(CONDITION_CASES, condition_report.cases, strict=True)
                ],
            },
            "candidate_answer_contracts_not_measured": [
                "bm25", "postgres_full_text", "bm25_minilm_rrf",
            ],
        }
    finally:
        if full_text is not None:
            full_text.close()
        if semantic is not None:
            semantic.close()
        seed_engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    database_url = os.getenv("RESOLVEAI_DATABASE_URL")
    if not database_url:
        parser.error("RESOLVEAI_DATABASE_URL must point to an isolated loopback PostgreSQL database")
    result = run_phase04_comparison(database_url, repeats=args.repeats)
    encoded = json.dumps(result, indent=2, allow_nan=False)
    if args.output is not None:
        args.output.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)


if __name__ == "__main__":
    main()
