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

    def test_bad_scores_rejected(self):
        self.scorer.score=lambda q,p: [0.]
        with self.assertRaises(ValueError):
            self.candidates.score("test","customer")
        self.scorer.score=lambda q,p: [float("nan")] * len(p)
        with self.assertRaises(ValueError):
            self.candidates.score("test","customer")
        self.assertEqual(_sigmoid(1000), 1.)
        self.assertEqual(_sigmoid(-1000), 0.)
