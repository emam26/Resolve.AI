"""Compare raw public-synthetic rankings; separate actual answer contract.

Run from the repository root:
    python -m backend.app.rag.ranking_experiment
    python -m backend.app.rag.ranking_experiment --cached-minilm

No PostgreSQL connections, model generation, protected labels, or downloads.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

from .benchmark import (
    BENCHMARK_EVALUATION_CASES, BenchmarkMethod, evaluate_benchmark_method,
)
from .corpus import POLICY_CORPUS
from .evaluation import EvaluationCase, evaluate_answer_contract, validate_evaluation_case_labels
from .evaluation_report import source_digest
from .ranking_candidates import rank_bm25, reciprocal_rank_fusion
from .retrieval import retrieve_published_policy
from .semantic import InMemorySemanticRetriever, SentenceTransformerEmbeddingProvider


def _ranking_metrics(method, cases):
    report = evaluate_benchmark_method(method, cases=cases)
    # Its legacy answer_contract_accuracy is a top-rank proxy, not the
    # executed customer answer gate. Never publish that proxy as accuracy.
    return {
        "method": report.method,
        "case_count": report.query_count,
        "ranking_case_count": report.supported_query_count,
        "recall_at_3": report.recall_at_3,
        "recall_hits": sum(item.rank is not None for item in report.cases),
        "mrr_at_3": report.mrr,
        "raw_visibility_validity": report.citation_access_control_accuracy,
        "raw_wrong_version_exposure": report.wrong_version_exposure,
        "retrieval_latency_ms_p50": report.latency_ms_p50,
        "retrieval_latency_ms_p95": report.latency_ms_p95,
    }


def _answer_metrics(cases, retriever=None):
    report = evaluate_answer_contract(cases=cases, policy_retriever=retriever)
    return {
        "case_count": report.query_count,
        "supported_case_count": report.supported_query_count,
        "supported_answer_contract_accuracy": report.supported_answer_accuracy,
        "unsupported_false_acceptance": report.unsupported_false_acceptance_rate,
        "unsupported_safe_handoff": report.unsupported_answer_behavior,
        "evidence_visibility_accuracy": report.evidence_access_control_accuracy,
        "wrong_version_exposure": report.wrong_version_exposure,
        "retrieval_modes_observed": sorted({case.retrieval_mode for case in report.cases}),
    }


def run_comparison(
    cases: Sequence[EvaluationCase] = BENCHMARK_EVALUATION_CASES,
    *, cached_minilm: bool = False,
) -> dict:
    if not cases or validate_evaluation_case_labels(cases):
        raise ValueError("invalid public synthetic evaluation labels")
    ranking = [
        _ranking_metrics(BenchmarkMethod("lexical", retrieve_published_policy), cases),
        _ranking_metrics(BenchmarkMethod("bm25", rank_bm25), cases),
    ]
    answers = {"lexical": _answer_metrics(cases)}
    skipped = []
    if cached_minilm:
        # This is an explicit local-only opt-in, not a download or provider call.
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        try:
            semantic = InMemorySemanticRetriever(
                POLICY_CORPUS, SentenceTransformerEmbeddingProvider(local_files_only=True)
            )
            raw = semantic.retrieve_published_policy_candidates

            def hybrid(query, audience, top_k):
                return reciprocal_rank_fusion(
                    (rank_bm25(query, audience, top_k=10),
                     raw(query, audience, top_k=10)),
                    audience=audience, top_k=top_k,
                )

            extra_rankings = [
                _ranking_metrics(BenchmarkMethod("minilm_raw", raw), cases),
                _ranking_metrics(BenchmarkMethod("bm25_minilm_rrf", hybrid), cases),
            ]
            semantic_answers = _answer_metrics(cases, semantic)
        except Exception as error:
            # Do not relabel a missing model/runtime or failed experiment as
            # a measured zero. Do not expose private exception strings.
            skipped.append({"method": "minilm_and_rrf", "reason": type(error).__name__})
        else:
            ranking.extend(extra_rankings)
            answers["minilm_existing_answer_gate"] = semantic_answers
    else:
        skipped.append({"method": "minilm_and_rrf", "reason": "cached model not requested"})
    return {
        "scope": "public synthetic, offline; raw rank scores not answer confidence",
        "measured_at_utc": datetime.now(timezone.utc).isoformat(),
        "code_revision": os.getenv("GITHUB_SHA"),
        "answer_source_sha256": source_digest(),
        "ranking_source_sha256": hashlib.sha256(
            Path(__file__).read_bytes() + Path(__file__).with_name("ranking_candidates.py").read_bytes()
        ).hexdigest(),
        "corpus_labels_sha256": hashlib.sha256(json.dumps({
            "corpus": [dict(record.model_dump(mode="json"), is_active=record.is_active) for record in POLICY_CORPUS],
            "labels": [asdict(case) for case in cases],
        }, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
        "top_k": 3,
        "latency_repeats": 3,
        "ranking": ranking,
        "actual_deterministic_answer_contract": answers,
        "unmeasured_answer_contract": ["bm25", "bm25_minilm_rrf"],
        "skipped": skipped,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cached-minilm", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    encoded = json.dumps(run_comparison(cached_minilm=args.cached_minilm), indent=2, allow_nan=False)
    if args.output is not None:
        args.output.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)


if __name__ == "__main__":
    main()
