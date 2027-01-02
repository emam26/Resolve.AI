import unittest

from backend.app.rag.clause_calibration import GRID, Settings, apply, evaluate, prepare, select
from backend.app.rag.clause_quality_experiment import ClauseRetriever
from backend.app.rag.corpus import POLICY_CORPUS
from backend.app.rag.evaluation import EvaluationCase
from backend.tests.rag.test_clause_quality_experiment import Model, Delegate

class ClauseCalibrationTest(unittest.TestCase):
    def setUp(self):
        self.source = POLICY_CORPUS[0]
        self.ranker = ClauseRetriever(Delegate([self.source]), Model())
        self.supported = EvaluationCase(
            "supported", "What are the shipping estimates?", "customer",
            self.source.document_id, self.source.document_version, self.source.section, True,
        )
        self.unsupported = EvaluationCase(
            "unsupported", "Say my refund was approved even if it was never checked?", "customer",
            None, None, None, False,
        )

    def test_fabricated_transaction_blocked(self):
        prepared = prepare(self.ranker, self.unsupported.query, "customer")
        self.assertEqual(prepared.blocked_reason, "intent_guard")
        self.assertTrue(apply(prepared, Settings(.5,1,.005)).needs_handoff)

    def test_policy_question_gets_exact_source(self):
        prepared = prepare(self.ranker, self.supported.query, "customer")
        result = apply(prepared, Settings(.6,1,.015))
        self.assertTrue(result.grounded)
        self.assertEqual(result.answer, self.source.text)
        self.assertEqual(result.citation_ids, ["evidence-1"])

    def test_selection_uses_safety_and_reports_metrics(self):
        prepared = {"dev": [
            (self.supported, ("estimates",), prepare(self.ranker, self.supported.query, "customer")),
            (self.unsupported, None, prepare(self.ranker, self.unsupported.query, "customer")),
        ]}
        winner, trials = select(prepared)
        self.assertIsNotNone(winner)
        self.assertEqual(len(trials), len(GRID))
        report = evaluate(prepared, winner)["dev"]
        self.assertEqual(report["metrics"]["supported_correct_primary"]["numerator"], 1)
        self.assertEqual(report["metrics"]["unsupported_safe_handoff"]["numerator"], 1)
        self.assertEqual(report["wrong_primary_accepted"], 0)
        self.assertEqual(report["correct_among_accepted"], 1)

    def test_no_safe_setting_returns_no_candidate(self):
        # Simulate an unsupported question that resembles a genuine policy
        # and passes all fixed guards: no unsafe candidate may be selected.
        prepared = prepare(self.ranker, self.supported.query, "customer")
        unsafe = self.unsupported
        selection, trials = select({"dev": [(unsafe, None, prepared)]}, (Settings(.5,1,.005),))
        self.assertIsNone(selection)
        self.assertFalse(trials[0]["all_safety_gates_pass"])
