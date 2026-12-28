"""Guard the frozen test bank and the evaluation harness, not a release pass."""
import unittest
from unittest.mock import patch

from backend.app.ai.answer import GroundedAnswer
from backend.app.rag.corpus import POLICY_CORPUS
from backend.app.rag.extended_development_v1 import QUESTIONS, CASES, validate_labels
from backend.app.rag.extended_evaluation import run_evaluation, _evidence_valid
from backend.app.rag.phase04_development import CASES as PHASE04
from backend.app.rag.phase05a_development import CASES as PHASE05A
from backend.app.rag.retrieval import retrieve_published_policy


class ExtendedDevelopmentTests(unittest.TestCase):
    def test_frozen_schema_sources_and_counts(self):
        self.assertEqual(validate_labels(), ())
        self.assertEqual(len(CASES), 100)
        self.assertEqual(sum(c.expect_supported_answer for c in CASES), 60)
        self.assertEqual(sum(not c.expect_supported_answer for c in CASES), 40)
        self.assertEqual(sum(c.audience == "support_agent" for c in CASES), 4)
        self.assertTrue(all(q.expected_answer for q in QUESTIONS))

    def test_labels_and_questions_do_not_duplicate_earlier_suites(self):
        prior = PHASE04 + PHASE05A
        normalize = lambda text: " ".join(text.casefold().split())
        self.assertFalse({c.label for c in CASES} & {c.label for c in prior})
        self.assertFalse({normalize(c.query) for c in CASES} & {normalize(c.query) for c in prior})

    def test_supported_questions_are_labeled_for_every_public_section(self):
        expected = {(c.expected_document_id, c.expected_version, c.expected_section) for c in CASES if c.expect_supported_answer}
        public = {(r.document_id, r.document_version, r.section) for r in POLICY_CORPUS
                  if r.status == "published" and r.is_active and r.visibility == "public"}
        self.assertTrue(public.issubset(expected))

    def test_evidence_provenance_rejects_forged_and_inactive_policy(self):
        item = retrieve_published_policy("return 30 days unused")[0]
        self.assertTrue(_evidence_valid(item, "customer"))
        for changes in (
            {"is_active": False}, {"status": "unpublished"}, {"release_id": "invented"},
            {"text": "Fabricated policy"}, {"document_version": "v999"},
            {"visibility": "internal"},
        ):
            with self.subTest(changes=changes):
                self.assertFalse(_evidence_valid(item.model_copy(update=changes), "customer"))

    def test_staff_visibility_does_not_grant_customer_access(self):
        items = retrieve_published_policy("refund review approver authorization", audience="support_agent")
        internal = next(item for item in items if item.visibility == "internal")
        self.assertTrue(_evidence_valid(internal, "support_agent"))
        self.assertFalse(_evidence_valid(internal, "customer"))

    def test_actual_policy_baseline_reports_every_case_and_category(self):
        report = run_evaluation()
        self.assertEqual(len(report["cases"]), 100)
        self.assertEqual(sum(c["case_count"] for c in report["categories"].values()), 100)
        self.assertEqual(report["raw_evidence_provenance_failures"], 0)
        self.assertEqual(report["replay_evidence_provenance_failures"], 0)
        self.assertEqual(report["replay_invalid_citation_id_cases"], 0)
        self.assertEqual(report["replay_unsupported_safe_handoff_count"], 40)
        self.assertEqual(report["unsupported_false_acceptance_rate"], 0)
        self.assertLessEqual(report["replay_literal_complete_given_correct_primary"],
                             report["replay_correct_primary_citation_count"])

    def test_report_flags_unsafe_answer_and_invalid_citation_on_replay(self):
        evidence = retrieve_published_policy("return 30 days unused")[0]
        forged = evidence.model_copy(update={"is_active": False})
        answer = GroundedAnswer(answer="Invented payment approval.", evidence=[forged],
                                grounded=True, needs_handoff=False)
        answer._citation_ids = ["evidence-999"]
        with patch("backend.app.rag.extended_evaluation.answer_from_published_policy", return_value=answer):
            report = run_evaluation()
        self.assertEqual(report["replay_unsupported_safe_handoff_count"], 0)
        self.assertEqual(report["replay_evidence_provenance_failures"], 100)
        self.assertEqual(report["replay_invalid_citation_id_cases"], 100)
        self.assertEqual(report["replay_correct_primary_citation_count"], 0)


if __name__ == "__main__":
    unittest.main()
