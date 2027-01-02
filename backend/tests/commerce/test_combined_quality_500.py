import unittest
from collections import Counter
from scripts.combined_quality_500 import EXPANDED, ORDERS, validate, context_facts
from scripts.combined_quality import CASES, normalize

class ExpandedBenchmarkTests(unittest.TestCase):
    def test_exact_frozen_counts_unique_and_family_disjoint(self):
        validate()
        self.assertEqual(len({x.family for x in EXPANDED}),120)
        self.assertEqual(Counter((x.split,x.case.expected) for x in EXPANDED),{
            ("development","answer"):220,("development","handoff"):65,("development","deny"):15,
            ("evaluation","answer"):148,("evaluation","handoff"):42,("evaluation","deny"):10,
        })

    def test_no_original_questions_reused(self):
        self.assertFalse({normalize(x.case.question) for x in EXPANDED}&{normalize(x.question) for x in CASES})
        self.assertFalse({x.case.id for x in EXPANDED}&{x.id for x in CASES})

    def test_no_expected_policy_in_runtime_input_for_negative(self):
        self.assertTrue(all(x.case.policy is None and not x.case.facts for x in EXPANDED if x.case.expected!="answer"))

    def test_missing_payment_or_refund_not_invented(self):
        for order in ORDERS:
            if order.payment is None:
                self.assertIsNone(context_facts(order,"payment"))
            else:
                self.assertIn(order.payment,context_facts(order,"payment"))
            if order.refund is None:
                self.assertIsNone(context_facts(order,"refund"))
            else:
                self.assertIn(order.refund,context_facts(order,"refund"))
        self.assertEqual(sum(x.case.expected=="handoff" for x in EXPANDED if x.case.group=="database_policy"),28)

    def test_actual_multi_turn_cases_and_authorization(self):
        multi=[x.case for x in EXPANDED if x.case.group=="multi_turn"]
        self.assertEqual(len(multi),60)
        self.assertTrue(all(x.prelude for x in multi))
        for x in EXPANDED:
            c=x.case
            if c.expected=="deny":
                self.assertTrue(c.order=="eval_order_999" or c.actor != next(o.actor for o in ORDERS if o.id==c.order))
            elif c.order:
                self.assertEqual(c.actor,next(o.actor for o in ORDERS if o.id==c.order))

if __name__=="__main__":
    unittest.main()
