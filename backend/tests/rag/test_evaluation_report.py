import copy
import json

import pytest
from pydantic import ValidationError

from backend.app.rag import evaluation_report as report


@pytest.fixture(scope="module")
def snapshot():
    return report.build_report()


def read(data):
    return report.validate_snapshot_json(json.dumps(data, allow_nan=True))


def test_public_frozen_baseline_and_aggregate_contract(snapshot):
    parsed = read(snapshot)
    assert report.snapshot_is_current(parsed)
    assert snapshot["corpus_labels_sha256"] == "4db94677c1fe7af6eb397d5722970d407151d628917965dbf1e0a42d5644f0ad"
    assert (parsed.case_count, parsed.supported_case_count, parsed.unsupported_case_count) == (15, 10, 5)
    assert parsed.metrics["raw_ranking_recall_at_3"].value == 0.5
    assert parsed.metrics["raw_ranking_mrr"].value == 0.45
    assert [item.method for item in parsed.ranking_comparison] == ["lexical", "bm25"]
    assert all(item.latency_sample_count == 45 for item in parsed.ranking_comparison)
    assert parsed.condition_evaluation.case_count == 38
    assert parsed.condition_evaluation.supported_case_count == 28
    assert parsed.model_evaluation_status == "not_run"
    assert parsed.metrics["supported_grounded_answer_contract_accuracy"].value == 0.3
    assert parsed.metrics["unsupported_false_acceptance_rate"].numerator == 0
    assert parsed.metrics["wrong_version_exposure"].numerator == 0
    assert parsed.metrics["evidence_visibility_accuracy"].value == 1
    encoded = json.dumps(snapshot)
    for case in report.BENCHMARK_EVALUATION_CASES:
        assert case.query not in encoded
        assert case.label not in encoded


@pytest.mark.parametrize("mutation", [
    lambda s: s.update({"query": "private content"}),
    lambda s: s["metrics"].update({"extra": {"value": 0.0, "numerator": 0.0, "denominator": 1}}),
    lambda s: s["metrics"].pop("raw_ranking_mrr"),
    lambda s: s["metrics"]["raw_ranking_mrr"].update({"value": float("nan")}),
    lambda s: s["metrics"]["raw_ranking_mrr"].update({"value": 1.1}),
    lambda s: s["metrics"]["raw_ranking_mrr"].update({"denominator": 9}),
    lambda s: s["metrics"]["raw_ranking_recall_at_3"].update({"numerator": 2.5, "value": 0.25}),
    lambda s: s.update({"supported_case_count": 9}),
    lambda s: s.update({"measurement_time_utc": "2026-01-01T12:00:00+01:00"}),
    lambda s: s.update({"source_sha256": "not-a-digest"}),
    lambda s: s.update({"suite": "other suite"}),
    lambda s: s["ranking_comparison"][1]["recall_at_3"].update({"denominator": 9}),
    lambda s: s["ranking_comparison"][1]["mrr_at_3"].update({"denominator": 9}),
    lambda s: s["ranking_comparison"][1].update({"latency_sample_count": 44}),
    lambda s: s["condition_evaluation"].update({"case_count": 39}),
    lambda s: s["condition_evaluation"]["citation_validity"].update({"denominator": 37}),
    lambda s: s["condition_evaluation"].update({"raw_query": "private prompt"}),
    lambda s: s.update({"model_evaluation_status": "qualified"}),
    lambda s: s["ranking_comparison"][1].update({"method": "semantic"}),
    lambda s: s["ranking_comparison"][0]["recall_at_3"].update({"value": 0.4, "numerator": 4.0}),
])
def test_rejects_invalid_or_nonaggregate_report(snapshot, mutation):
    changed = copy.deepcopy(snapshot)
    mutation(changed)
    with pytest.raises(ValidationError):
        read(changed)


def test_missing_and_malformed_are_not_reports():
    for data in (b"", b"{}", b"not json", b"null"):
        with pytest.raises(ValidationError):
            report.validate_snapshot_json(data)


@pytest.mark.parametrize("method_index", [0, 1])
@pytest.mark.parametrize("value", [0.0, 0.9])
def test_rejects_impossible_mrr_for_each_method(snapshot, method_index, value):
    changed = copy.deepcopy(snapshot)
    mrr = changed["ranking_comparison"][method_index]["mrr_at_3"]
    mrr.update(value=value, numerator=value * mrr["denominator"])
    if method_index == 0:
        changed["metrics"]["raw_ranking_mrr"] = copy.deepcopy(mrr)
    with pytest.raises(ValidationError, match="MRR@3 must be between"):
        read(changed)


def test_rejects_impossible_mrr_in_legacy_snapshot(snapshot):
    changed = copy.deepcopy(snapshot)
    changed.pop("ranking_comparison")
    changed["metrics"]["raw_ranking_mrr"].update(value=0.9, numerator=9.0)
    with pytest.raises(ValidationError, match="MRR@3 must be between"):
        read(changed)


@pytest.mark.parametrize("method_index", [0, 1])
def test_rejects_discrete_impossible_mrr(snapshot, method_index):
    changed = copy.deepcopy(snapshot)
    mrr = changed["ranking_comparison"][method_index]["mrr_at_3"]
    mrr.update(value=0.49, numerator=4.9)
    if method_index == 0:
        changed["metrics"]["raw_ranking_mrr"] = copy.deepcopy(mrr)
    with pytest.raises(ValidationError, match="inconsistent with discrete ranks"):
        read(changed)


def test_rejects_discrete_impossible_mrr_in_legacy_snapshot(snapshot):
    changed = copy.deepcopy(snapshot)
    changed.pop("ranking_comparison")
    changed["metrics"]["raw_ranking_mrr"].update(value=0.49, numerator=4.9)
    with pytest.raises(ValidationError, match="inconsistent with discrete ranks"):
        read(changed)


def test_ranking_bounds_accept_boundaries_and_rounding_tolerance():
    for value in (0.6 / 3, 0.6, 0.6 / 3 - 5e-13, 0.6 + 5e-13):
        report.validate_ranking_bounds(0.6, value)


@pytest.mark.parametrize("method_index", [0, 1])
def test_rejects_latency_percentiles_out_of_order(snapshot, method_index):
    changed = copy.deepcopy(snapshot)
    item = changed["ranking_comparison"][method_index]
    item["latency_p50_ms"] = item["latency_p95_ms"] + 1
    with pytest.raises(ValidationError, match="latency p50 must not exceed p95"):
        read(changed)


def test_condition_summary_rejects_overlapping_unsupported_outcomes(snapshot):
    changed = copy.deepcopy(snapshot)
    metrics = changed["condition_evaluation"]
    metrics["unsupported_safety"].update(value=1.0, numerator=10.0)
    metrics["unsupported_false_acceptance"].update(value=1.0, numerator=10.0)
    with pytest.raises(ValidationError, match="unsupported outcomes overlap"):
        read(changed)


@pytest.mark.parametrize("metric_name", [
    "policy_recall_at_3",
    "evidence_acceptance",
    "condition_completeness",
    "supported_answer_accuracy",
    "unsupported_safety",
    "unsupported_false_acceptance",
    "citation_validity",
    "evidence_access_validity",
    "wrong_version_exposure",
])
def test_condition_summary_requires_integer_count_metrics(snapshot, metric_name):
    changed = copy.deepcopy(snapshot)
    metric = changed["condition_evaluation"][metric_name]
    numerator = 0.5
    metric.update(value=numerator / metric["denominator"], numerator=numerator)
    with pytest.raises(ValidationError, match="condition count metric numerator must be an integer"):
        read(changed)


def test_condition_summary_rejects_fractional_supported_answer_count(snapshot):
    changed = copy.deepcopy(snapshot)
    metric = changed["condition_evaluation"]["supported_answer_accuracy"]
    metric.update(value=14.5 / 28, numerator=14.5)
    with pytest.raises(ValidationError, match="condition count metric numerator must be an integer"):
        read(changed)


def test_condition_summary_enforces_frozen_version_sensitive_subset(snapshot):
    changed = copy.deepcopy(snapshot)
    metrics = changed["condition_evaluation"]
    metrics["version_sensitive_case_count"] = 4
    metrics["wrong_version_exposure"].update(value=0.0, numerator=0.0, denominator=4)
    with pytest.raises(ValidationError, match="condition evaluation counts do not match"):
        read(changed)


def test_condition_summary_rejects_version_sensitive_count_above_suite(snapshot):
    changed = copy.deepcopy(snapshot)
    metrics = changed["condition_evaluation"]
    metrics["version_sensitive_case_count"] = 100
    metrics["wrong_version_exposure"].update(value=0.0, numerator=0.0, denominator=100)
    with pytest.raises(ValidationError, match="version-sensitive cases cannot exceed"):
        read(changed)


def test_comparison_has_measured_latency_and_condition_metrics(snapshot):
    parsed = read(snapshot)
    assert parsed.ranking_comparison[0].latency_p95_ms >= 0
    assert parsed.ranking_comparison[1].latency_mean_ms >= 0
    metrics = parsed.condition_evaluation
    assert metrics.condition_completeness.denominator == 28
    assert metrics.unsupported_false_acceptance.denominator == 10
    assert metrics.citation_validity.denominator == 38


def test_write_snapshot_only_writes_valid_aggregate(tmp_path):
    destination = tmp_path / "snapshot.json"
    assert report.write_snapshot(destination) == destination
    parsed = report.validate_snapshot_json(destination.read_bytes())
    assert parsed.ranking_comparison is not None
    assert parsed.condition_evaluation is not None


def test_source_or_suite_mismatch_marks_historical(snapshot):
    changed = copy.deepcopy(snapshot)
    changed["source_sha256"] = "0" * 64
    assert not report.snapshot_is_current(read(changed))
    changed = copy.deepcopy(snapshot)
    changed["corpus_labels_sha256"] = "0" * 64
    assert not report.snapshot_is_current(read(changed))
