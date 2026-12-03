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
    assert snapshot["corpus_labels_sha256"] == "f49dc80d11b266863f81bfc30b65033f0c897a0f4c97c10a47ba582e6bdbe848"
    assert (parsed.case_count, parsed.supported_case_count, parsed.unsupported_case_count) == (15, 10, 5)
    assert parsed.metrics["raw_ranking_recall_at_3"].value == 0.5
    assert parsed.metrics["raw_ranking_mrr"].value == 0.45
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


def test_source_or_suite_mismatch_marks_historical(snapshot):
    changed = copy.deepcopy(snapshot)
    changed["source_sha256"] = "0" * 64
    assert not report.snapshot_is_current(read(changed))
    changed = copy.deepcopy(snapshot)
    changed["corpus_labels_sha256"] = "0" * 64
    assert not report.snapshot_is_current(read(changed))
