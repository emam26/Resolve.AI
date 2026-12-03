from backend.app.rag.models import PolicyRecord
from backend.app.rag.ranking_candidates import rank_bm25, reciprocal_rank_fusion
from backend.app.rag.retrieval import retrieve_published_policy
from backend.app.rag.ranking_experiment import run_comparison
from backend.app.rag.semantic import InMemorySemanticRetriever

import pytest


def _record(document_id, *, text="delivery window", active=True, status="published", visibility="public"):
    return PolicyRecord(
        document_id=document_id, document_version="v1", section="Delivery",
        release_id=f"release-{document_id}", text=text, status=status,
        visibility=visibility, is_active=active,
    )


def test_bm25_and_lexical_exclude_ineligible_before_ranking():
    records = [
        _record("z-valid"),
        _record("a-inactive", active=False, text="delivery delivery delivery"),
        _record("b-unpublished", status="unpublished"),
        _record("c-internal", visibility="internal"),
    ]
    for retrieve in (rank_bm25, retrieve_published_policy):
        result = retrieve("delivery", top_k=1, corpus=records)
        assert [item.document_id for item in result] == ["z-valid"]
        assert result[0].is_active
        assert retrieve("unrelatedword", corpus=records) == []
        assert {item.document_id for item in retrieve(
            "delivery", audience="merchant_admin", corpus=records
        )} == {"z-valid", "c-internal"}


def test_semantic_raw_and_gated_exclude_inactive_before_ranking():
    class FakeEmbedder:
        def embed(self, texts):
            return [[1.0] + [0.0] * 383 for _ in texts]

    retriever = InMemorySemanticRetriever(
        [_record("a-inactive", active=False), _record("z-active")], FakeEmbedder()
    )
    for retrieve in (retriever.retrieve_published_policy, retriever.retrieve_published_policy_candidates):
        assert [item.document_id for item in retrieve("delivery", top_k=1)] == ["z-active"]


def test_bm25_stable_ties_and_term_frequency():
    records = [_record("z"), _record("a")]
    assert [e.document_id for e in rank_bm25("delivery", corpus=records)] == ["a", "z"]
    equal_length = [
        _record("a", text="delivery estimate window"),
        _record("z", text="delivery delivery window"),
    ]
    assert rank_bm25("delivery", top_k=1, corpus=equal_length)[0].document_id == "z"


def test_rrf_favors_consensus_and_rejects_conflicting_text():
    a, b, c = rank_bm25("delivery", corpus=[_record("a"), _record("b"), _record("c")])
    result = reciprocal_rank_fusion(((a, b), (c, b)), top_k=3)
    assert [e.document_id for e in result] == ["b", "a", "c"]
    assert len({e.document_id for e in reciprocal_rank_fusion(((a, a), (a, b)))}) == 2
    with pytest.raises(ValueError, match="inconsistent evidence"):
        reciprocal_rank_fusion(((a,), (a.model_copy(update={"text": "different"}),)))
    assert reciprocal_rank_fusion(((a.model_copy(update={"is_active": False}),),)) == []


def test_offline_experiment_does_not_claim_bm25_answer_accuracy():
    result = run_comparison()
    assert {item["method"] for item in result["ranking"]} == {"lexical", "bm25"}
    assert set(result["actual_deterministic_answer_contract"]) == {"lexical"}
    assert "bm25" in result["unmeasured_answer_contract"]
    assert all("answer_contract_accuracy" not in row for row in result["ranking"])
