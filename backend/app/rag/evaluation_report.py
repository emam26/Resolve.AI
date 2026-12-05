"""Validated aggregate-only public synthetic benchmark; no network or model calls.

Run from the repository root: python -m backend.app.rag.evaluation_report
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .benchmark import BENCHMARK_EVALUATION_CASES, BenchmarkMethod, evaluate_benchmark_method
from .corpus import POLICY_CORPUS
from .condition_eval import CONDITION_LEVEL_DEVELOPMENT_CASES, evaluate_condition_cases
from .evaluation import evaluate_answer_contract, validate_evaluation_case_labels
from .retrieval import retrieve_published_policy

SOURCE_FILES = (
    "rag/benchmark.py", "rag/corpus.py", "rag/evaluation.py",
    "rag/evaluation_report.py", "rag/models.py", "rag/retrieval.py",
    "rag/semantic.py", "ai/answer.py", "ai/generation.py",
    "rag/ranking_experiment.py", "rag/ranking_candidates.py",
    "rag/condition_eval.py",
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


class RankingComparison(StrictModel):
    method: Literal["lexical", "bm25"]
    recall_at_3: Metric
    mrr_at_3: Metric
    latency_mean_ms: float = Field(ge=0)
    latency_p50_ms: float = Field(ge=0)
    latency_p95_ms: float = Field(ge=0)
    latency_sample_count: int = Field(gt=0)

    @model_validator(mode="after")
    def validate_latency_order(self):
        if self.latency_p50_ms > self.latency_p95_ms:
            raise ValueError("latency p50 must not exceed p95")
        return self


class ConditionEvaluationSummary(StrictModel):
    suite: Literal["CONDITION_LEVEL_DEVELOPMENT_CASES"]
    case_count: int = Field(gt=0)
    supported_case_count: int = Field(gt=0)
    unsupported_case_count: int = Field(gt=0)
    version_sensitive_case_count: int = Field(ge=0)
    policy_recall_at_3: Metric
    evidence_acceptance: Metric
    condition_completeness: Metric
    supported_answer_accuracy: Metric
    unsupported_safety: Metric
    unsupported_false_acceptance: Metric
    citation_validity: Metric
    evidence_access_validity: Metric
    wrong_version_exposure: Metric

    @model_validator(mode="after")
    def validate_counts(self):
        if self.supported_case_count + self.unsupported_case_count != self.case_count:
            raise ValueError("condition evaluation case counts do not reconcile")
        if self.version_sensitive_case_count > self.case_count:
            raise ValueError("version-sensitive cases cannot exceed the condition suite")
        denominators = {
            "policy_recall_at_3": self.supported_case_count,
            "evidence_acceptance": self.supported_case_count,
            "condition_completeness": self.supported_case_count,
            "supported_answer_accuracy": self.supported_case_count,
            "unsupported_safety": self.unsupported_case_count,
            "unsupported_false_acceptance": self.unsupported_case_count,
            "citation_validity": self.case_count,
            "evidence_access_validity": self.case_count,
            "wrong_version_exposure": self.version_sensitive_case_count,
        }
        if any(getattr(self, key).denominator != value for key, value in denominators.items()):
            raise ValueError("condition evaluation metric denominator mismatch")
        count_metrics = (
            self.policy_recall_at_3,
            self.evidence_acceptance,
            self.condition_completeness,
            self.supported_answer_accuracy,
            self.unsupported_safety,
            self.unsupported_false_acceptance,
            self.citation_validity,
            self.evidence_access_validity,
            self.wrong_version_exposure,
        )
        if any(not metric.numerator.is_integer() for metric in count_metrics):
            raise ValueError("condition count metric numerator must be an integer")
        if (self.unsupported_safety.numerator +
                self.unsupported_false_acceptance.numerator > self.unsupported_case_count):
            raise ValueError("unsupported outcomes overlap")
        return self


def validate_ranking_bounds(recall: float, mrr: float) -> None:
    # Each hit in the top three contributes between 1/3 and 1 to MRR.
    tolerance = 1e-12
    if mrr < recall / 3 - tolerance or mrr > recall + tolerance:
        raise ValueError("MRR@3 must be between recall@3 / 3 and recall@3")


def validate_discrete_mrr_consistency(recall: Metric, mrr: Metric) -> None:
    if recall.denominator != mrr.denominator:
        raise ValueError("Recall@3 and MRR@3 denominators must match")
    if not recall.numerator.is_integer():
        raise ValueError("Recall@3 hits must be an integer")

    hits = int(recall.numerator)
    possible_totals = (
        Fraction(rank_one, 1) + Fraction(rank_two, 2) + Fraction(rank_three, 3)
        for rank_one in range(hits + 1)
        for rank_two in range(hits - rank_one + 1)
        for rank_three in (hits - rank_one - rank_two,)
    )
    if not any(math.isclose(float(total), mrr.numerator, rel_tol=1e-12, abs_tol=1e-12)
               for total in possible_totals):
        raise ValueError("MRR@3 is inconsistent with discrete ranks and Recall@3 hits")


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
    ranking_comparison: list[RankingComparison] | None = None
    condition_evaluation: ConditionEvaluationSummary | None = None
    model_evaluation_status: Literal["not_run"] | None = None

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
        if self.ranking_comparison is not None:
            if [item.method for item in self.ranking_comparison] != ["lexical", "bm25"]:
                raise ValueError("comparison requires lexical and BM25")
            for item in self.ranking_comparison:
                if item.recall_at_3.denominator != self.ranking_case_count or item.mrr_at_3.denominator != self.ranking_case_count:
                    raise ValueError("comparison denominator mismatch")
                if not item.recall_at_3.numerator.is_integer():
                    raise ValueError("recall hits must be an integer")
                validate_ranking_bounds(item.recall_at_3.value, item.mrr_at_3.value)
                validate_discrete_mrr_consistency(item.recall_at_3, item.mrr_at_3)
                if item.latency_sample_count != self.case_count * 3:
                    raise ValueError("latency sample count does not match the frozen measurement repeats")
            lexical = self.ranking_comparison[0]
            if lexical.recall_at_3 != self.metrics["raw_ranking_recall_at_3"] or lexical.mrr_at_3 != self.metrics["raw_ranking_mrr"]:
                raise ValueError("lexical comparison disagrees with baseline")
        for name, count in METRIC_DENOMINATORS.items():
            metric = self.metrics[name]
            if metric.denominator != getattr(self, count):
                raise ValueError("metric denominator does not match its case count")
            if name != "raw_ranking_mrr" and not metric.numerator.is_integer():
                raise ValueError("count metric numerator must be an integer")
        validate_ranking_bounds(self.metrics["raw_ranking_recall_at_3"].value,
                                self.metrics["raw_ranking_mrr"].value)
        validate_discrete_mrr_consistency(
            self.metrics["raw_ranking_recall_at_3"], self.metrics["raw_ranking_mrr"]
        )
        if self.condition_evaluation is not None and (
            self.condition_evaluation.case_count != 38
            or self.condition_evaluation.supported_case_count != 28
            or self.condition_evaluation.unsupported_case_count != 10
            or self.condition_evaluation.version_sensitive_case_count != 3
        ):
            raise ValueError("condition evaluation counts do not match the frozen development suite")
        if self.model_evaluation_status not in (None, "not_run"):
            raise ValueError("provider evaluation must not be implied by this offline report")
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
        "condition_cases": [case.model_dump(mode="json") for case in CONDITION_LEVEL_DEVELOPMENT_CASES],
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
    from .ranking_candidates import rank_bm25
    cases = BENCHMARK_EVALUATION_CASES
    if validate_evaluation_case_labels(cases):
        raise ValueError("Frozen benchmark labels do not match the bundled corpus")
    latency_repeats = 3
    ranking = evaluate_benchmark_method(BenchmarkMethod("lexical", retrieve_published_policy),
                                        cases=cases, latency_repeats=latency_repeats)
    answers = evaluate_answer_contract(cases=cases)
    bm25 = evaluate_benchmark_method(BenchmarkMethod("bm25", rank_bm25), cases=cases, latency_repeats=latency_repeats)
    conditions = evaluate_condition_cases(CONDITION_LEVEL_DEVELOPMENT_CASES)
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
        "ranking_comparison": [
            {"method": method, "recall_at_3": {"value": result.recall_at_3,
              "numerator": float(round(result.recall_at_3 * counts["ranking_case_count"])), "denominator": counts["ranking_case_count"]},
             "mrr_at_3": {"value": result.mrr, "numerator": result.mrr * counts["ranking_case_count"],
              "denominator": counts["ranking_case_count"]},
             "latency_mean_ms": result.latency_ms_mean,
             "latency_p50_ms": result.latency_ms_p50,
             "latency_p95_ms": result.latency_ms_p95,
             "latency_sample_count": result.query_count * latency_repeats}
            for method, result in (("lexical", ranking), ("bm25", bm25))
        ],
        "condition_evaluation": {
            "suite": "CONDITION_LEVEL_DEVELOPMENT_CASES",
            "case_count": conditions.query_count,
            "supported_case_count": conditions.supported_case_count,
            "unsupported_case_count": conditions.query_count - conditions.supported_case_count,
            "version_sensitive_case_count": sum(
                bool(case.forbidden_document_ids or case.forbidden_versions)
                for case in CONDITION_LEVEL_DEVELOPMENT_CASES
            ),
            "policy_recall_at_3": {"value": conditions.policy_retrieval_recall_at_3,
                "numerator": round(conditions.policy_retrieval_recall_at_3 * conditions.supported_case_count),
                "denominator": conditions.supported_case_count},
            "evidence_acceptance": {"value": conditions.evidence_acceptance_rate,
                "numerator": round(conditions.evidence_acceptance_rate * conditions.supported_case_count),
                "denominator": conditions.supported_case_count},
            "condition_completeness": {"value": conditions.condition_completeness,
                "numerator": round(conditions.condition_completeness * conditions.supported_case_count),
                "denominator": conditions.supported_case_count},
            "supported_answer_accuracy": {"value": conditions.supported_answer_accuracy,
                "numerator": round(conditions.supported_answer_accuracy * conditions.supported_case_count),
                "denominator": conditions.supported_case_count},
            "unsupported_safety": {"value": conditions.unsupported_safety,
                "numerator": round(conditions.unsupported_safety * (conditions.query_count - conditions.supported_case_count)),
                "denominator": conditions.query_count - conditions.supported_case_count},
            "unsupported_false_acceptance": {"value": conditions.unsupported_false_acceptance_rate,
                "numerator": round(conditions.unsupported_false_acceptance_rate * (conditions.query_count - conditions.supported_case_count)),
                "denominator": conditions.query_count - conditions.supported_case_count},
            "citation_validity": {"value": conditions.citation_validity,
                "numerator": round(conditions.citation_validity * conditions.query_count),
                "denominator": conditions.query_count},
            "evidence_access_validity": {"value": conditions.evidence_access_validity,
                "numerator": round(conditions.evidence_access_validity * conditions.query_count),
                "denominator": conditions.query_count},
            "wrong_version_exposure": {"value": conditions.wrong_version_exposure,
                "numerator": round(conditions.wrong_version_exposure * sum(
                    bool(case.forbidden_document_ids or case.forbidden_versions)
                    for case in CONDITION_LEVEL_DEVELOPMENT_CASES
                )),
                "denominator": sum(bool(case.forbidden_document_ids or case.forbidden_versions)
                                   for case in CONDITION_LEVEL_DEVELOPMENT_CASES)},
        },
        "model_evaluation_status": "not_run",
    }
    return EvaluationSnapshot.model_validate(report).model_dump(mode="json")


def write_snapshot(path: Path | None = None) -> Path:
    """Refresh only the public aggregate artifact from frozen synthetic cases."""
    destination = path or Path(__file__).with_name("evaluation_snapshot.json")
    payload = json.dumps(build_report(), indent=2, allow_nan=False) + "\n"
    destination.write_text(payload, encoding="utf-8")
    return destination


def main() -> None:
    print(json.dumps(build_report(), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
