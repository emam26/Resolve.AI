import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from backend.app.rag.corpus import POLICY_CORPUS
from backend.app.rag.fresh_validation_v1 import QUESTIONS, validate, run
from backend.app.rag.full_quality_benchmark import FIELDS, validate_url, verify_rows, model_digest
from backend.app.rag.query_normalization_experiment import lexical_retry

class FullBenchmarkTest(unittest.TestCase):
    def test_questions_are_frozen_and_distinct(self):
        self.assertEqual(validate(), [])
        self.assertEqual(len(QUESTIONS), 32)
        self.assertEqual(sum(q.case.expect_supported_answer for q in QUESTIONS), 21)

    def test_fresh_results_have_correct_denominators(self):
        for result in (run(), run(answer_fn=lexical_retry)):
            metrics = result["metrics"]
            self.assertEqual(result["case_count"], 32)
            self.assertEqual(metrics["supported_correct_primary"]["denominator"], 21)
            self.assertEqual(metrics["unsupported_safe_handoff"]["denominator"], 11)
            self.assertEqual(metrics["unsupported_safe_handoff"]["value"], 1)
            self.assertFalse(result["development_proxy_gate_passed"])

    def test_url_guard(self):
        with patch.dict(os.environ, {}, clear=True):
            validate_url("postgresql+psycopg://user:pass@127.0.0.1:5432/resolveai_phase04_benchmark")
            for url in (
                "postgresql://example.com/resolveai_phase04_benchmark",
                "postgresql://localhost/production",
                "postgresql://localhost/resolveai_phase04_benchmark?host=example.com",
                "postgresql://localhost/resolveai_phase04_benchmark?hostaddr=1.1.1.1",
                "postgresql://remote@localhost.evil/resolveai_phase04_benchmark",
                "postgresql://localhost/resolveai_phase04_benchmark#fragment",
                "sqlite:///resolveai_phase04_benchmark",
            ):
                with self.subTest(url=url), self.assertRaises(ValueError):
                    validate_url(url)
            with patch.dict(os.environ, {"PGHOSTADDR": "1.1.1.1"}), self.assertRaises(ValueError):
                validate_url("postgresql://localhost/resolveai_phase04_benchmark")

    def test_corpus_and_vectors_verified(self):
        vectors = [[0.01] * 384 for _ in POLICY_CORPUS]
        rows = [SimpleNamespace(**{key: getattr(r, key) for key in FIELDS},
                               version_id=None, embedding=v.copy()) for r, v in zip(POLICY_CORPUS, vectors)]
        verify_rows(rows, vectors)
        for bad in (rows[:-1], rows + rows[:1], rows[:-1]+rows[:1]):
            with self.assertRaises(ValueError):
                verify_rows(bad, vectors)
        for field, invalid in (("version_id", "managed"), ("visibility", "private"),
                               ("text", "altered"), ("embedding", [0.02]*384),
                               ("embedding", [float("nan")]*384)):
            with self.subTest(field=field):
                original = getattr(rows[0], field)
                setattr(rows[0], field, invalid)
                with self.assertRaises(ValueError):
                    verify_rows(rows, vectors)
                setattr(rows[0], field, original)

    def test_model_fingerprint(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            with self.assertRaises(ValueError):
                model_digest(path)
            (path / "config.json").write_text("{}")
            (path / "model.safetensors").write_bytes(b"test")
            old = model_digest(path)
            self.assertEqual(old, model_digest(path))
            (path / "model.safetensors").write_bytes(b"changed")
            self.assertNotEqual(old, model_digest(path))

    def test_runtime_manifest_guard(self):
        from backend.app.rag.runtime_probe import manifest_versions
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "requirements.txt"
            path.write_text("example>=3,<6\n", encoding="utf-8")
            with patch("importlib.metadata.version", return_value="5.1"):
                self.assertEqual(manifest_versions(path), {"example": "5.1"})
            with patch("importlib.metadata.version", return_value="6.3"), self.assertRaises(ValueError):
                manifest_versions(path)

    def test_unavailable_retrieval_invalidates_benchmark(self):
        from backend.app.rag.full_quality_benchmark import checked_answer
        with patch("backend.app.ai.answer.answer_from_published_policy", return_value=SimpleNamespace(retrieval_mode="semantic_unavailable")):
            with self.assertRaises(RuntimeError):
                checked_answer(object())("question", "customer")
