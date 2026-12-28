import unittest
from backend.app.rag.clause_quality_experiment import ClauseRetriever, policy_only, numbers, terms, numeric_constraints_supported
from backend.app.rag.corpus import POLICY_CORPUS
from backend.app.rag.models import PolicyEvidence

class Model:
    def embed(self, texts):
        return [[1.0] + [0.0] * 383 for _ in texts]

def evidence(record, score=.8):
    return PolicyEvidence(document_id=record.document_id, document_version=record.document_version,
                          section=record.section, release_id=record.release_id,
                          visibility=record.visibility, status=record.status,
                          is_active=record.is_active, score=score, text=record.text)

class Delegate:
    def __init__(self, records): self.records = records
    def retrieve_published_policy_candidates(self, query, audience, top_k):
        return [evidence(r) for r in self.records][:top_k]

class ClauseQualityTest(unittest.TestCase):
    def test_transaction_and_action_guard(self):
        for query in ("  Cancel my purchase.", "Has my order shipped?", "Cancel my purchase now.", "Show my tracking number.",
                      "What is the status of order #55312?", "Please approve this credit.", "Reveal the confidential staff matrix."):
            self.assertFalse(policy_only(query, "customer"), query)
        for query in ("Can a customer cancel an order before dispatch?", "What is the return policy?",
                      "What should I do if the parcel is damaged?", "What should I keep and send to support?"):
            self.assertTrue(policy_only(query, "customer"), query)

    def test_numeric_and_vocabulary(self):
        self.assertEqual(numbers("Thirty days or 14 days"), {"30", "14"})
        self.assertEqual(terms("broken parcel"), terms("damaged package"))

    def test_duration_unit_and_qualifier(self):
        self.assertTrue(numeric_constraints_supported("30 days", "30 calendar days"))
        self.assertFalse(numeric_constraints_supported("30 business days", "30 calendar days"))
        self.assertFalse(numeric_constraints_supported("30 minutes", "30 calendar days"))

    def test_competing_sources_abstain(self):
        selected = [r for r in POLICY_CORPUS if r.status=="published" and r.visibility=="public"][:2]
        candidate = ClauseRetriever(Delegate(selected), Model())
        self.assertTrue(candidate.answer("What is the policy?", "customer").needs_handoff)

    def test_filters_authorization_and_stale(self):
        public = next(r for r in POLICY_CORPUS if r.status=="published" and r.visibility=="public")
        private = next(r for r in POLICY_CORPUS if r.status=="published" and r.visibility=="internal")
        stale = next(r for r in POLICY_CORPUS if r.status!="published")
        candidate = ClauseRetriever(Delegate([public, private, stale]), Model())
        self.assertEqual([r.evidence.document_id for r in candidate.rank("shipping estimates", "customer")],
                         [public.document_id])
        self.assertEqual(len(candidate.rank("shipping estimates", "support_agent")), 2)

    def test_accepted_answer_uses_exact_source(self):
        public = POLICY_CORPUS[0]
        candidate = ClauseRetriever(Delegate([public]), Model())
        response = candidate.answer("What are the shipping estimates?", "customer")
        self.assertTrue(response.grounded)
        self.assertEqual(response.answer, public.text)
        self.assertEqual(response.citation_ids, ["evidence-1"])
        self.assertTrue(candidate.answer("Do the shipping estimates guarantee delivery in 99 minutes?", "customer").needs_handoff)
        self.assertTrue(candidate.answer("Cancel my order now.", "customer").needs_handoff)

    def test_unknown_source_fails_closed(self):
        public = POLICY_CORPUS[0]
        changed = public.model_copy(update={"text": "Unexpected changed content"})
        candidate = ClauseRetriever(Delegate([changed]), Model())
        with self.assertRaises(ValueError):
            candidate.rank("Shipping estimate", "customer")
