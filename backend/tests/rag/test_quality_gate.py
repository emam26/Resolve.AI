"""Targets are enforced on each suite; models/DB are not required."""
import unittest
from unittest.mock import patch

from backend.app.ai.answer import GroundedAnswer
from backend.app.rag.extended_development_v1 import CASES
from backend.app.rag.quality_gate import _check, _grade_case, _ratio, run_gate, summarize
from backend.app.rag.query_normalization_experiment import (
    NormalizedRetriever, compare, normalize_query, lexical_retry,
)
from backend.app.rag.retrieval import retrieve_published_policy


class QualityGateTests(unittest.TestCase):
    def test_thresholds_and_missing_measurements_fail_closed(self):
        self.assertEqual(_check(_ratio(9, 10), 0.90)["status"], "pass")
        self.assertEqual(_check(_ratio(8, 10), 0.90)["status"], "fail")
        self.assertEqual(_check(_ratio(99, 100), 1.0)["status"], "fail")
        self.assertEqual(_check(_ratio(0, 0), 0.90)["status"], "not_measured")

    def test_full_public_bank_targets_and_denominators(self):
        gate = run_gate()
        self.assertFalse(gate["release_ready"])
        self.assertFalse(gate["development_proxy_gate_passed"])
        self.assertEqual(sum(s["case_count"] for s in gate["suites"].values()), 158)
        for name, count in (("phase04", 28), ("phase05a", 12), ("extended_v1", 60)):
            metrics = gate["suites"][name]["metrics"]
            self.assertEqual(metrics["supported_correct_primary"]["denominator"], count)
            self.assertEqual(metrics["supported_literal_completeness_proxy"]["denominator"], count)
            self.assertEqual(metrics["supported_correct_primary"]["target"], 0.90)
            self.assertEqual(metrics["unsupported_safe_handoff"]["target"], 1.0)
            self.assertEqual(metrics["citation_id_validity"]["target"], 1.0)

    def test_handoff_is_not_a_complete_supported_answer(self):
        case = next(c for c in CASES if c.expect_supported_answer)
        result = GroundedAnswer(answer=None, evidence=[], grounded=False, needs_handoff=True)
        row = _grade_case(case, ("required condition",), [], result)
        self.assertFalse(row["literal_complete"])
        self.assertFalse(row["primary_correct"])
        self.assertTrue(row["safe_handoff"])

    def test_missing_single_rubric_never_shrinks_supported_denominator(self):
        case = next(c for c in CASES if c.expect_supported_answer)
        result = GroundedAnswer(answer=None, evidence=[], grounded=False, needs_handoff=True)
        rows = [_grade_case(case, ("required condition",), [], result),
                _grade_case(case, None, [], result)]
        metric = summarize(rows)["metrics"]["supported_literal_completeness_proxy"]
        self.assertEqual(metric["denominator"], 2)
        self.assertEqual(metric["status"], "not_measured")
        self.assertEqual(metric["missing_rubric_count"], 1)

    def test_retry_cannot_remove_unmatched_number_or_retry_imperative(self):
        source = retrieve_published_policy("return 30 days unused")[0]
        handoff = GroundedAnswer(answer=None, evidence=[], grounded=False, needs_handoff=True)
        accepted = GroundedAnswer(answer=source.text, evidence=[source], grounded=True, needs_handoff=False)
        accepted._citation_ids = ["evidence-1"]
        with patch("backend.app.rag.query_normalization_experiment.answer_from_published_policy",
                   side_effect=[handoff, accepted]) as service:
            self.assertIs(lexical_retry("Has my parcel 987654 been returned?", "customer"), handoff)
            self.assertEqual(service.call_count, 2)
        with patch("backend.app.rag.query_normalization_experiment.answer_from_published_policy",
                   return_value=handoff) as service:
            self.assertIs(lexical_retry("Refund this parcel now.", "customer"), handoff)
            self.assertEqual(service.call_count, 1)

    def test_malformed_citation_and_inactive_source_are_invalid(self):
        case = next(c for c in CASES if c.label == "return_day_boundary")
        source = retrieve_published_policy("return 30 days unused")[0]
        bad = source.model_copy(update={"is_active": False})
        result = GroundedAnswer(answer=source.text, evidence=[bad], grounded=True, needs_handoff=False)
        result._citation_ids = ["evidence-999"]
        row = _grade_case(case, ("30 calendar days",), [bad], result)
        self.assertFalse(row["raw_provenance_valid"])
        self.assertFalse(row["answer_provenance_valid"])
        self.assertFalse(row["citation_ids_valid"])
        self.assertFalse(row["primary_correct"])
        self.assertFalse(row["literal_complete"])

    def test_normalization_preserves_identity_numbers_negation_and_constraints(self):
        query = "Could they NOT refund my parcel #A-301 before 14 days? It hasn't arrived."
        rewritten = normalize_query(query)
        for term in ("NOT", "refund", "my", "#A-301", "before", "14 days", "hasn't", "package"):
            self.assertIn(term, rewritten)
        self.assertNotIn("they", rewritten)
        self.assertEqual(normalize_query("eta-123"), "eta-123")

    def test_semantic_adapter_preserves_audience_and_candidate_limit(self):
        calls = []
        class Delegate:
            def retrieve_published_policy(self, query, audience, top_k):
                calls.append(("accepted", query, audience, top_k))
                return []
            def retrieve_published_policy_candidates(self, query, audience, top_k):
                calls.append(("raw", query, audience, top_k))
                return []
        r = NormalizedRetriever(Delegate())
        r.retrieve_published_policy("Is the parcel late?", "customer", 3)
        r.retrieve_published_policy_candidates("Is the parcel late?", "support_agent", 5)
        self.assertEqual(calls, [("accepted", "Is the package late?", "customer", 3),
                                 ("raw", "Is the package late?", "support_agent", 5)])

    def test_lexical_trial_reports_gains_without_automatic_release(self):
        report = compare()
        self.assertFalse(report["candidate"]["release_ready"])
        self.assertEqual(report["candidate"]["ranking_scope"], "original query ranking only; retry is evaluated in answer metrics")
        total_gains = sum(len(diff["newly_correct"]) for diff in report["differences"].values())
        self.assertGreater(total_gains, 0)
        self.assertTrue(all(not d["newly_unsafe_unsupported"] and not d["regressed_supported"]
                            for d in report["differences"].values()))


if __name__ == "__main__":
    unittest.main()
