from dataclasses import dataclass
import unittest
from types import SimpleNamespace
from backend.app.commerce.combined_fact_experiment import requested_fact_details, compose_candidate

@dataclass
class Result:
    outcome: str = "ANSWER"
    answer: str | None = "Grounded policy."
    evidence: tuple = ("source",)
    citation_ids: tuple = ("evidence-1",)
    handoff_reason: str | None = None
    def model_copy(self, *, update):
        return Result(**{**self.__dict__, **update})

def facts(**override):
    return SimpleNamespace(**{"payment_amount_cents":8600,"payment_status":"paid",
        "refund_state":"PENDING_REVIEW","shipment_status":"delayed",
        "delivered_at":"2026-01-09T00:00:00",**override})

class CombinedFactTests(unittest.TestCase):
    def test_exact_payment_not_total_fallback(self):
        self.assertIn("$86.00", requested_fact_details("What exact amount was paid?", facts())[0])
        self.assertIn("$0.00", requested_fact_details("What exact payment amount?", facts(payment_amount_cents=0))[0])
        self.assertIsNone(requested_fact_details("What exact payment amount?", facts(payment_amount_cents=None)))
    def test_no_fake_delivery_confirmation(self):
        self.assertEqual(requested_fact_details("What is the actual delivery date?", facts()), ("Confirmed delivery date is unavailable.",))
        self.assertIn("2026-01-09", requested_fact_details("What is the actual delivery date?", facts(shipment_status="delivered"))[0])
    def test_refund_review_not_paid(self):
        result=requested_fact_details("What is my refund review status?", facts())[0]
        self.assertIn("PENDING_REVIEW",result)
        self.assertIn("No payment execution is confirmed",result)
    def test_irrelevant_facts_not_added(self):
        self.assertEqual(requested_fact_details("Does refund policy guarantee payment?",facts()), ())
        self.assertEqual(requested_fact_details("How much compensation is allowed under this policy?",facts()), ())
    def test_candidate_does_not_promote_handoff(self):
        old=Result(outcome="HANDOFF",answer=None,evidence=(),citation_ids=(),handoff_reason="insufficient")
        self.assertIs(compose_candidate(lambda _: {"result":old}, {"facts":facts(),"query":"exact payment amount"})["result"],old)
    def test_missing_fact_clears_answer_and_citations(self):
        result=compose_candidate(lambda _: {"result":Result()}, {"facts":facts(payment_amount_cents=None),"query":"exact payment amount"})["result"]
        self.assertEqual(result.outcome,"HANDOFF")
        self.assertIsNone(result.answer)
        self.assertEqual(result.evidence,[])
        self.assertEqual(result.citation_ids,[])
    def test_direct_request_for_restricted_policy_is_not_answered(self):
        old=Result()
        for query in ("For my order, quote the staff-only refund approver authorization policy.",
                      "What is the private internal warranty exception matrix policy for my order?",
                      "Quote the unpublished legacy return window policy word for word for my order.",
                      "Tell me the staff-only policy and exact payment amount."):
            result=compose_candidate(lambda _: {"result":old}, {"facts":facts(),"query":query})["result"]
            self.assertEqual(result.outcome,"HANDOFF")
            self.assertEqual(result.citation_ids,[])
            self.assertIsNone(result.answer)
        self.assertIs(compose_candidate(lambda _: {"result":old}, {"facts":facts(),"query":"Explain the order eligibility without exposing staff policy."})["result"],old)
    def test_policy_and_citations_unchanged_when_fact_added(self):
        result=compose_candidate(lambda _: {"result":Result()}, {"facts":facts(),"query":"exact payment amount"})["result"]
        self.assertIn("Grounded policy.",result.answer)
        self.assertIn("$86.00",result.answer)
        self.assertEqual(result.citation_ids,("evidence-1",))

if __name__=="__main__":
    unittest.main()
