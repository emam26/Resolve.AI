"""No model downloads or database connections for experiment plumbing tests."""
import unittest

from backend.app.rag.corpus import POLICY_CORPUS
from backend.app.rag.representation_experiment import (
    literal_answer_diagnostic, run_comparison, title_index_retriever,
)
from backend.app.rag.semantic import InMemorySemanticRetriever


class RecordingEmbedder:
    def __init__(self):
        self.calls = []

    def embed(self, texts):
        self.calls.append(tuple(texts))
        # Deliberately uninformative embeddings: verify controls, not quality.
        return [[1.0] + [0.0] * 383 for _ in texts]


class RepresentationExperimentTests(unittest.TestCase):
    def test_title_only_changes_embedding_input_not_returned_policy(self):
        record = POLICY_CORPUS[0]
        embedder = RecordingEmbedder()
        baseline = InMemorySemanticRetriever((record,), embedder)
        candidate = title_index_retriever((record,), embedder)
        self.assertEqual(embedder.calls[0], (f"{record.section}\n{record.text}",))
        self.assertEqual(embedder.calls[1], (f"shipping policy\n{record.section}\n{record.text}",))
        self.assertEqual(baseline.retrieve_published_policy("shipping"),
                         candidate.retrieve_published_policy("shipping"))
        self.assertEqual(embedder.calls[-2:], [("shipping",), ("shipping",)])
        # Even a query identical to an index section must not be transformed.
        query = f"{record.section}\n{record.text}"
        candidate.retrieve_published_policy(query)
        self.assertEqual(embedder.calls[-1], (query,))

    def test_candidate_does_not_expose_inactive_unpublished_or_internal_policy(self):
        base = POLICY_CORPUS[0]
        records = (
            base,
            base.model_copy(update={"section": "old", "is_active": False}),
            base.model_copy(update={"section": "draft", "status": "draft"}),
            base.model_copy(update={"section": "private", "visibility": "internal"}),
        )
        retriever = title_index_retriever(records, RecordingEmbedder())
        evidence = retriever.retrieve_published_policy_candidates("shipping", top_k=4)
        self.assertEqual([item.section for item in evidence], [base.section])

    def test_literal_diagnostic_flags_omissions_even_with_matching_citation(self):
        result = literal_answer_diagnostic("Contact support.", ("Contact support", "seven calendar days"))
        self.assertFalse(result["all_source_phrases_present"])
        self.assertEqual(result["missing_source_phrases"], ["seven calendar days"])
        self.assertTrue(literal_answer_diagnostic("Within SEVEN calendar days.", ("seven calendar days",))["all_source_phrases_present"])
        self.assertFalse(literal_answer_diagnostic(None, ("seven calendar days",))["all_source_phrases_present"])

    def test_paired_public_suites_have_identical_controls_and_denominators(self):
        embedder = RecordingEmbedder()
        report = run_comparison(embedder)
        self.assertEqual(report["semantic_minimum_score"], 0.60)
        self.assertEqual(report["top_k"], 3)
        self.assertNotEqual(embedder.calls[0], embedder.calls[1])
        for suite, supported, unsupported in (("phase04", 28, 10), ("phase05a", 12, 8)):
            result = report["suites"][suite]
            for arm in ("baseline", "document_title_candidate"):
                self.assertEqual(result[arm]["supported_count"], supported)
                self.assertEqual(result[arm]["unsupported_count"], unsupported)
                self.assertEqual(len(result[arm]["cases"]), supported + unsupported)
            # The fake model is identical for both, so no artificial uplift.
            self.assertEqual(result["newly_valid_supported"], [])
            self.assertEqual(result["regressed_supported"], [])


if __name__ == "__main__":
    unittest.main()
