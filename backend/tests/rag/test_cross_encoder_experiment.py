import unittest
from backend.app.rag.cross_encoder_experiment import CrossEncoderCandidates, CrossEncoderRanker, _sigmoid
from backend.app.rag.clause_quality_experiment import ClauseRetriever
from backend.app.rag.corpus import POLICY_CORPUS
from backend.tests.rag.test_clause_quality_experiment import Model, Delegate

class Scorer:
    def __init__(self):
        self.calls = []
    def score(self, query, passages):
        self.calls.append((query, passages))
        return [float(i) for i in range(len(passages))]

class CrossEncoderTest(unittest.TestCase):
    def setUp(self):
        self.public = [r for r in POLICY_CORPUS if r.is_active and r.status=="published" and r.visibility=="public"][:2]
        self.private = next(r for r in POLICY_CORPUS if r.is_active and r.status=="published" and r.visibility=="internal")
        self.scorer = Scorer()
        self.clause = ClauseRetriever(Delegate(self.public+[self.private]), Model())
        self.candidates = CrossEncoderCandidates(self.clause, self.scorer)

    def test_rank_changes_without_changing_evidence(self):
        ranked = self.clause.rank("shipping policy", "customer")
        reranked = CrossEncoderRanker(self.candidates, 1.0).rank("shipping policy", "customer")
        self.assertEqual(reranked[0].evidence, ranked[-1].evidence)
        self.assertEqual(reranked[0].clause_score, ranked[-1].clause_score)
        self.assertEqual(reranked[0].anchors, ranked[-1].anchors)
        self.assertEqual(len(reranked),2)
        self.assertNotIn(self.private.text, " ".join(self.scorer.calls[0][1]))

    def test_cache_separates_audiences_and_reuses_for_two_arms(self):
        for weight in (.7,1.0):
            CrossEncoderRanker(self.candidates, weight).rank("test", "customer")
        self.assertEqual(len(self.scorer.calls),1)
        CrossEncoderRanker(self.candidates, 1.0).rank("test", "support_agent")
        self.assertEqual(len(self.scorer.calls),2)
        self.assertIn(self.private.text, " ".join(self.scorer.calls[-1][1]))

    def test_relevance_cannot_bypass_guard_or_minimum_anchors(self):
        from dataclasses import replace
        from backend.app.rag.clause_calibration import prepare, apply, Settings
        ranker = CrossEncoderRanker(self.candidates, 1.0)
        good = prepare(ranker, "What are the shipping estimates?", "customer")
        if good.response is None:
            # Use the single correct source for the controlled rule test.
            ranker = CrossEncoderRanker(CrossEncoderCandidates(
                ClauseRetriever(Delegate([self.public[0]]), Model()), self.scorer), 1.0)
            good = prepare(ranker, "What are the shipping estimates?", "customer")
        self.assertIsNotNone(good.response)
        candidate = replace(good, similarity=.3, reranker_relevance=.99, anchors=2, margin=.1)
        threshold = Settings(.55,2,.015,.97)
        self.assertTrue(apply(candidate, threshold).grounded)
        self.assertTrue(apply(replace(candidate, anchors=1), threshold).needs_handoff)
        self.assertTrue(apply(replace(candidate, response=None), threshold).needs_handoff)
        self.assertTrue(apply(replace(candidate, reranker_relevance=.5), threshold).needs_handoff)

    def test_followup_grid_preserves_guarded_relevance(self):
        from backend.app.rag.cross_encoder_experiment import CROSS_GRID
        from backend.app.rag.clause_calibration import Settings
        self.assertIn(Settings(.50,1,.015,.95), CROSS_GRID)
        self.assertIn(Settings(.50,2,.005,.95), CROSS_GRID)
        self.assertEqual(len(CROSS_GRID), len(set(CROSS_GRID)))

    def test_explicit_old_policy_correction_only(self):
        from backend.app.rag.clause_calibration import explicit_policy_correction
        self.assertTrue(explicit_policy_correction(
            "Is the old 14-day return rule still current?", "Return within 30 calendar days."))
        self.assertFalse(explicit_policy_correction(
            "Can I return within 14 days?", "Return within 30 calendar days."))
        self.assertFalse(explicit_policy_correction(
            "Is the old 14-business-day rule still current?", "Return within 30 calendar days."))
        self.assertFalse(explicit_policy_correction(
            "Is the old 14-day window still current and is a $20 fee charged?",
            "Return within 30 calendar days."))
        self.assertFalse(explicit_policy_correction(
            "Is the old 14-day rule still current?", "Return within 30 days or 60 days."))
        for query in ("Is the old 14-day return rule still current and is a $14 fee charged?",
                      "Is the old return policy still current for a $14 fee and 14 days?",
                      "Is the old 14-day return rule still current for 14 days?",
                      "Is the old 14-day return rule still current with a $14 fee?"):
            self.assertFalse(explicit_policy_correction(query, "Return within 30 calendar days."))
        self.assertFalse(explicit_policy_correction(
            "Is the old 14-day rule still current?", "Return within 30 days; fee $30."))

    def test_correction_is_experimental_and_exact_source(self):
        from backend.app.rag.clause_calibration import prepare, apply, Settings
        source = next(r for r in POLICY_CORPUS if r.document_id=="returns-policy"
                      and r.is_active and r.status=="published")
        clause = ClauseRetriever(Delegate([source]), Model())
        cross = CrossEncoderRanker(CrossEncoderCandidates(clause, self.scorer), .7)
        query = "Is the previous 14-day return deadline still applicable?"
        self.assertEqual(prepare(clause, query, "customer").blocked_reason, "numeric_constraint")
        response = apply(prepare(cross, query, "customer"), Settings(.50,1,.015,.95))
        self.assertEqual(response.answer, source.text)
        self.assertEqual(prepare(cross, "Is the previous 14-day return deadline still applicable with a $14 fee?", "customer").blocked_reason, "numeric_constraint")

    def test_bad_scores_rejected(self):
        self.scorer.score=lambda q,p: [0.]
        with self.assertRaises(ValueError):
            self.candidates.score("test","customer")
        self.scorer.score=lambda q,p: [float("nan")] * len(p)
        with self.assertRaises(ValueError):
            self.candidates.score("test","customer")
        self.assertEqual(_sigmoid(1000), 1.)
        self.assertEqual(_sigmoid(-1000), 0.)
