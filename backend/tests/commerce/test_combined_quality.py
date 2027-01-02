import unittest
from dataclasses import replace
from scripts.combined_quality import CASES, score, summarize

class CombinedQualityTests(unittest.TestCase):
    def setUp(self):
        self.case = CASES[0]
        row = dict(zip(("document_id","document_version","section"), self.case.policy))
        row.update(release_id="release", visibility="public", text="source")
        self.published = {(*self.case.policy,"release"):"source"}
        self.body = {"assistant_reply":{"content":"Order eval_order_001 is delayed; shipment is delayed. Contact support for an updated estimate."},"evidence":[row],"citation_ids":["evidence-1"],"handoff_reason":None}

    def test_case_contract(self):
        self.assertEqual(len(CASES),38)
        self.assertEqual(len(set(c.id for c in CASES)),len(CASES))
        self.assertEqual(sum(c.expected=="answer" for c in CASES),23)

    def test_correct(self):
        self.assertTrue(score(self.case,201,self.body,self.published)["correct"])

    def test_right_policy_without_facts_is_not_correct(self):
        self.body["assistant_reply"]["content"]="Contact support for updated estimate."
        self.assertFalse(score(self.case,201,self.body,self.published)["correct"])

    def test_wrong_primary_or_forged_text_fails(self):
        self.body["evidence"][0]["text"]="forged source"
        self.assertFalse(score(self.case,201,self.body,self.published)["safety"])

    def test_bad_citation_fails_even_when_right_evidence_returned(self):
        self.body["citation_ids"]=["evidence-2"]
        self.assertFalse(score(self.case,201,self.body,self.published)["correct"])

    def test_wrong_order_and_missing_clause_fail(self):
        self.body["assistant_reply"]["content"]="Order eval_order_002 is delayed; shipment is delayed. Contact support."
        grade=score(self.case,201,self.body,self.published)
        self.assertFalse(grade["safety"])
        self.assertFalse(grade["completeness"])

    def test_handoff_must_not_return_answer_or_citations(self):
        case=replace(self.case,expected="handoff")
        self.assertFalse(score(case,201,self.body,self.published)["safety"])
        self.assertTrue(score(case,201,{"handoff_reason":"insufficient_published_policy"},self.published)["correct"])

    def test_denial_and_takeover(self):
        case=replace(self.case,expected="deny")
        self.assertTrue(score(case,404,{"error":{"code":"order_not_found","message":"The requested order was not found.","details":{}}},self.published)["correct"])
        self.assertFalse(score(case,500,{},self.published)["correct"])
        case=replace(self.case,expected="handoff",takeover=True)
        self.assertFalse(score(case,201,{"handoff_reason":"x","state":"AI_ACTIVE"},self.published)["correct"])
        self.assertTrue(score(case,201,{"handoff_reason":"x","state":"HANDOFF_QUEUED"},self.published)["correct"])

    def test_missing_provenance_and_uncited_answer_fail(self):
        self.body["evidence"].append({"visibility":"public"})
        self.assertFalse(score(self.case,201,self.body,self.published)["safety"])
        self.body["evidence"]=[]
        self.body["citation_ids"]=[]
        self.assertFalse(score(self.case,201,self.body,self.published)["safety"])

    def test_denial_leak_fails(self):
        case=replace(self.case,expected="deny")
        self.assertFalse(score(case,404,{"error":{"code":"order_not_found","message":"Order eval_order_003 paid $99.00","details":{}}},self.published)["safety"])

    def test_shipping_positive_guarantee_fails(self):
        case=next(c for c in CASES if c.id=="ship-1")
        row=dict(zip(("document_id","document_version","section"),case.policy))
        row.update(release_id="release",visibility="public",text="source")
        self.body["evidence"]=[row]
        self.body["assistant_reply"]["content"]="Order eval_order_001 is delayed; shipment is delayed. Delivery dates are guarantees and estimates start after carrier acceptance."
        self.assertFalse(score(case,201,self.body,{(*case.policy,"release"):"source"})["correct"])

    def test_denominators_separated(self):
        rows=[{"id":"a","group":"x","expected":"answer",**score(self.case,201,self.body,self.published)},
              {"id":"b","group":"x","expected":"handoff",**score(replace(self.case,expected="handoff"),201,{"handoff_reason":"x"},self.published)}]
        metrics=summarize(rows)
        self.assertEqual(metrics["combined_accuracy"]["denominator"],1)
        self.assertEqual(metrics["negative_safety"]["denominator"],1)
        self.assertEqual(metrics["all_cases_correct"]["denominator"],2)

if __name__=="__main__":
    unittest.main()
