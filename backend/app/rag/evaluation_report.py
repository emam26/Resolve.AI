"""Validated aggregate-only public synthetic benchmark; no network or model calls.

Run from the repository root: python -m backend.app.rag.evaluation_report
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .benchmark import BENCHMARK_EVALUATION_CASES, BenchmarkMethod, evaluate_benchmark_method
from .corpus import POLICY_CORPUS
from .evaluation import evaluate_answer_contract, validate_evaluation_case_labels
from .retrieval import retrieve_published_policy

SOURCE_FILES = (
    "rag/benchmark.py", "rag/corpus.py", "rag/evaluation.py",
    "rag/evaluation_report.py", "rag/models.py", "rag/retrieval.py",
    "rag/semantic.py", "ai/answer.py", "ai/generation.py",
)
METRIC_DENOMINATORS = {
    "raw_ranking_recall_at_3": "ranking_case_count",
    "raw_ranking_mrr": "ranking_case_count",
    "supported_grounded_answer_contract_accuracy": "supported_case_count",
    "unsupported_false_acceptance_rate": "unsupported_case_count",
    "unsupported_safe_handoff_rate": "unsupported_case_count",
    "citation_visibility_accuracy": "case_count",
    "evidence_visibility_accuracy": "case_count",
    "wrong_version_exposure": "version_sensitive_case_count",
}


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Metric(StrictModel):
    value: float = Field(ge=0, le=1)
    numerator: float = Field(ge=0)
    denominator: int = Field(gt=0)

    @model_validator(mode="after")
    def reconcile(self):
        if self.numerator > self.denominator or not math.isclose(
            self.value, self.numerator / self.denominator, rel_tol=1e-12, abs_tol=1e-12
        ):
            raise ValueError("metric numerator, denominator and value disagree")
        return self


class EvaluationSnapshot(StrictModel):
    schema_version: Literal[1]
    measurement_time_utc: datetime
    code_revision: None
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    corpus_labels_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    suite: Literal["BENCHMARK_EVALUATION_CASES"]
    corpus: Literal["POLICY_CORPUS"]
    case_count: int = Field(gt=0)
    supported_case_count: int = Field(gt=0)
    unsupported_case_count: int = Field(gt=0)
    ranking_case_count: int = Field(gt=0)
    version_sensitive_case_count: int = Field(gt=0)
    retrieval_mode: Literal["lexical in-memory"]
    generation_mode: Literal["deterministic"]
    metrics: dict[str, Metric]

    @model_validator(mode="after")
    def validate_contract(self):
        if self.measurement_time_utc.utcoffset() != timedelta(0):
            raise ValueError("measurement time must be UTC")
        if self.supported_case_count + self.unsupported_case_count != self.case_count:
            raise ValueError("case counts do not reconcile")
        if (self.case_count, self.supported_case_count, self.unsupported_case_count,
                self.ranking_case_count, self.version_sensitive_case_count) != (15, 10, 5, 10, 9):
            raise ValueError("counts do not match the frozen benchmark")
        if self.ranking_case_count > self.case_count or self.version_sensitive_case_count > self.case_count:
            raise ValueError("subset count exceeds case count")
        if set(self.metrics) != set(METRIC_DENOMINATORS):
            raise ValueError("unexpected or missing metrics")
        for name, count in METRIC_DENOMINATORS.items():
            metric = self.metrics[name]
            if metric.denominator != getattr(self, count):
                raise ValueError("metric denominator does not match its case count")
            if name != "raw_ranking_mrr" and not metric.numerator.is_integer():
                raise ValueError("count metric numerator must be an integer")
        if (self.metrics["unsupported_false_acceptance_rate"].numerator +
                self.metrics["unsupported_safe_handoff_rate"].numerator > self.unsupported_case_count):
            raise ValueError("unsupported outcomes overlap")
        return self


def source_digest() -> str:
    app = Path(__file__).resolve().parents[1]
    digest = hashlib.sha256()
    for relative in SOURCE_FILES:
        digest.update(relative.encode("utf-8") + b"\0")
        digest.update((app / relative).read_bytes())
    return digest.hexdigest()


def corpus_labels_digest() -> str:
    # Include fields excluded from Pydantic's public representation, including is_active.
    payload = {
        "cases": [asdict(case) for case in BENCHMARK_EVALUATION_CASES],
        "corpus": [{name: getattr(record, name) for name in type(record).model_fields}
                   for record in POLICY_CORPUS],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def validate_snapshot_json(data: str | bytes) -> EvaluationSnapshot:
    """Reject malformed, non-aggregate or inconsistent snapshots at a read boundary."""
    return EvaluationSnapshot.model_validate_json(data)


def snapshot_is_current(snapshot: EvaluationSnapshot) -> bool:
    """False means historical or source/corpus mismatch, never an automatic refresh."""
    return (snapshot.source_sha256 == source_digest() and
            snapshot.corpus_labels_sha256 == corpus_labels_digest())


def build_report() -> dict[str, object]:
    cases = BENCHMARK_EVALUATION_CASES
    if validate_evaluation_case_labels(cases):
        raise ValueError("Frozen benchmark labels do not match the bundled corpus")
    ranking = evaluate_benchmark_method(BenchmarkMethod("lexical", retrieve_published_policy),
                                        cases=cases, latency_repeats=1)
    answers = evaluate_answer_contract(cases=cases)
    counts = {
        "case_count": len(cases),
        "supported_case_count": answers.supported_query_count,
        "unsupported_case_count": len(cases) - answers.supported_query_count,
        "ranking_case_count": ranking.supported_query_count,
        "version_sensitive_case_count": sum(c.forbidden_document_id is not None or
                                            c.forbidden_version is not None for c in cases),
    }
    values = {
        "raw_ranking_recall_at_3": ranking.recall_at_3,
        "raw_ranking_mrr": ranking.mrr,
        "supported_grounded_answer_contract_accuracy": answers.supported_answer_accuracy,
        "unsupported_false_acceptance_rate": answers.unsupported_false_acceptance_rate,
        "unsupported_safe_handoff_rate": answers.unsupported_answer_behavior,
        "citation_visibility_accuracy": answers.citation_access_control_accuracy,
        "evidence_visibility_accuracy": answers.evidence_access_control_accuracy,
        "wrong_version_exposure": answers.wrong_version_exposure,
    }
    metrics = {}
    for name, value in values.items():
        denominator = counts[METRIC_DENOMINATORS[name]]
        numerator = value * denominator
        if name != "raw_ranking_mrr":
            numerator = float(round(numerator))
        metrics[name] = {"value": value, "numerator": numerator, "denominator": denominator}
    report = {
        "schema_version": 1, "measurement_time_utc": datetime.now(timezone.utc),
        "code_revision": None, "source_sha256": source_digest(),
        "corpus_labels_sha256": corpus_labels_digest(),
        "suite": "BENCHMARK_EVALUATION_CASES", "corpus": "POLICY_CORPUS", **counts,
        "retrieval_mode": "lexical in-memory", "generation_mode": "deterministic",
        "metrics": metrics,
    }
    return EvaluationSnapshot.model_validate(report).model_dump(mode="json")


def main() -> None:
    print(json.dumps(build_report(), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
