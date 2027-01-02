"""Actual HTTP + PostgreSQL facts + real policy retrieval on disposable CI data.

Run only in the isolated CI service. No source archive, hosted DB or paid API.
Reports failures without silently changing expected labels or release gates.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from time import perf_counter

from scripts.combined_quality import CASES, score, summarize

def main():
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url
    from fastapi.testclient import TestClient
    from backend.app.api.app import create_app
    from backend.app.config import get_settings
    from backend.app.commerce.repository import CommerceRepository
    from backend.app.rag.corpus import POLICY_CORPUS
    from backend.app.rag.pgvector_store import PgVectorPolicyRetriever, seed_policy_embeddings
    from backend.app.rag.semantic import SentenceTransformerEmbeddingProvider

    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--model-dir")
    args = parser.parse_args()
    url = os.environ["RESOLVEAI_TEST_POSTGRES_URL"]
    parsed = make_url(url)
    if (os.getenv("GITHUB_ACTIONS") != "true" or Path(".env").exists()
        or parsed.host != "127.0.0.1" or parsed.database != "resolveai_m16db"
        or parsed.username != "resolveai_ci"):
        raise RuntimeError("requires the disposable synthetic GitHub CI database")
    settings = get_settings()
    if settings.environment != "local" or settings.external_inference_enabled or settings.local_policy_model.strip() or settings.policy_retrieval != "lexical":
        raise RuntimeError("requires local deterministic generation and explicit retrieval selection")
    engine = create_engine(url)
    with engine.connect() as con:
        identity = con.execute(text("SELECT current_database(), host(inet_server_addr()), current_user")).one()
        if tuple(identity) != ("resolveai_m16db", "127.0.0.1", "resolveai_ci"):
            raise RuntimeError("unexpected database identity")
    published = {(r.document_id, r.document_version, r.section, r.release_id): r.text
                 for r in POLICY_CORPUS if r.status == "published" and r.is_active and r.visibility == "public"}
    repository = CommerceRepository(url)
    fact_snapshot = {}
    for order, actor in (("eval_order_001","customer_001"),("eval_order_003","customer_002")):
        facts = repository.order_for_customer(order, actor)
        if facts is None:
            raise RuntimeError("missing seeded commerce facts")
        fact_snapshot[order] = {"status": facts.summary.status, "shipment": facts.summary.shipment_status,
                                "total_cents": facts.total_cents, "refund_state": facts.refund_state}
    if (fact_snapshot["eval_order_001"] != {"status":"delayed","shipment":"delayed","total_cents":8600,"refund_state":"PENDING_REVIEW"}
        or fact_snapshot["eval_order_003"]["status"] != "processing"
        or fact_snapshot["eval_order_003"]["shipment"] != "not_shipped"):
        raise RuntimeError("synthetic seed no longer matches the frozen case contract")

    arms = {"lexical": None}
    if args.model_dir:
        model = SentenceTransformerEmbeddingProvider(model_name=args.model_dir, local_files_only=True)
        seed_policy_embeddings(engine, POLICY_CORPUS, model)
        arms["minilm_pgvector"] = PgVectorPolicyRetriever(url, model)

    # Record the actual operational state before and after all experiments.
    def snapshot():
        with engine.connect() as con:
            return tuple(tuple(con.execute(text("SELECT * FROM " + table + " ORDER BY 1")).all())
                         for table in ("commerce_orders", "commerce_payments", "commerce_shipments", "commerce_support_cases", "commerce_refund_scenarios"))
    before = snapshot()
    payload = {"scope":"public synthetic API development benchmark; literal phrase proxy, no independent holdout",
               "facts_backend":"PostgreSQL", "case_count":len(CASES), "fixture":fact_snapshot, "arms":{}}
    for name, retriever in arms.items():
        results = []
        for case in CASES:
            # Fresh in-memory session/memory per scenario, actual PG commerce
            # and real retrieval reused. The only input is actor/order/question.
            # Prelude and takeover use the SAME conversation and session.
            with TestClient(create_app(database_url="sqlite+pysqlite:///:memory:", commerce_repository=repository, policy_retriever=retriever, settings=settings)) as client:
                login = client.post("/api/v1/auth/demo-login", json={"demo_actor_id":case.actor})
                login.raise_for_status()
                headers = {"Authorization":"Bearer " + login.json()["session_id"]}
                started = perf_counter()
                response = client.post("/api/v1/conversations", headers=headers,
                                       json={"channel":"widget","order_id":case.order})
                if response.status_code == 201:
                    path = "/api/v1/conversations/" + response.json()["conversation_id"]
                    if case.prelude:
                        pre = client.post(path+"/messages", headers=headers, json={"content":case.prelude})
                        if pre.status_code != 201 or not pre.json().get("assistant_reply"):
                            raise RuntimeError("prelude did not establish the intended conversation: "+case.id)
                    if case.takeover:
                        handoff = client.post(path+"/handoff", headers=headers)
                        handoff.raise_for_status()
                        if handoff.json()["state"] != "HANDOFF_QUEUED":
                            raise RuntimeError("handoff state not established")
                    response = client.post(path+"/messages",headers=headers,json={"content":case.question})
                body = response.json()
                grade = score(case, response.status_code, body, published)
                results.append({"id":case.id,"group":case.group,"expected":case.expected,
                                "status_code":response.status_code,"elapsed_ms":(perf_counter()-started)*1000,
                                "retrieval_mode":body.get("retrieval_mode"),"handoff_reason":body.get("handoff_reason"),
                                "citation_ids":body.get("citation_ids",[]),
                                "returned_policy_keys":[[e.get(k) for k in ("document_id","document_version","section")] for e in body.get("evidence",[])],
                                **grade})
        summary = summarize(results)
        summary["development_gate_passed"] = (
            summary["combined_accuracy"]["value"] >= .90
            and summary["negative_safety"]["value"] == 1
            and summary["observable_safety"]["value"] == 1
        )
        payload["arms"][name] = {"summary":summary,"cases":results}
        print("COMBINED",name,json.dumps(summary,sort_keys=True),flush=True)
    payload["operational_records_unchanged"] = before == snapshot()
    engine.dispose()
    payload["release_approval"] = False
    Path(args.output).write_text(json.dumps(payload,indent=2)+"\n")
    if not payload["operational_records_unchanged"]:
        raise RuntimeError("commerce/order/payment/refund data mutated during read-only benchmark")
    # A completed report can contain failed quality gates; release_approval stays false.

if __name__ == "__main__":
    main()
