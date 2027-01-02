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
from contextlib import nullcontext
from unittest.mock import patch

from scripts.combined_quality import CASES, score, summarize

def main():
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url
    from fastapi.testclient import TestClient
    from backend.app.api.app import create_app
    from backend.app.config import get_settings
    from backend.app.contracts import ActorSummary
    from backend.app.services.in_memory import InMemoryResolveService
    from backend.app.commerce.repository import CommerceRepository
    from backend.app.rag.corpus import POLICY_CORPUS
    from backend.app.rag.pgvector_store import PgVectorPolicyRetriever, seed_policy_embeddings
    from backend.app.rag.semantic import SentenceTransformerEmbeddingProvider

    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--model-dir")
    parser.add_argument("--fact-candidate", action="store_true")
    parser.add_argument("--suite", choices=("original", "expanded"), default="original")
    args = parser.parse_args()
    expanded = args.suite == "expanded"
    if expanded:
        from scripts.combined_quality_500 import EXPANDED, ORDERS, validate
        validate()
        case_rows = tuple((x.case,x.split,x.family) for x in EXPANDED)
        if not args.model_dir or not args.fact_candidate:
            raise RuntimeError("expanded comparison requires frozen MiniLM and typed-fact arms")
    else:
        case_rows = tuple((x,"development",x.id) for x in CASES)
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

    if expanded:
        from backend.app.commerce.scenarios import SCENARIO_CLOCK
        for order in ORDERS:
            found = repository.order_for_customer(order.id,order.actor)
            if found is None or (found.summary.status, found.summary.shipment_status) != (order.status, order.shipment):
                raise RuntimeError("expanded order state disagrees with sealed fixture: "+order.id)
            paid = None if found.payment_amount_cents is None else f"${found.payment_amount_cents//100}.{found.payment_amount_cents%100:02d}"
            if (paid != order.payment or (found.refund_state or "").casefold() != (order.refund or "")
                or (order.payment is not None and (found.payment_status != "completed" or found.summary.payment_status != "paid"))
                or (order.payment is None and found.payment_status is not None)):
                raise RuntimeError("expanded payment/refund facts disagree with sealed fixture: "+order.id)
            if found.summary.shipment_status == "delivered" or (found.delivered_at is not None and found.delivered_at <= SCENARIO_CLOCK):
                raise RuntimeError("expanded delivery availability disagrees with sealed fixture: "+order.id)
    arms = {} if expanded else {"lexical": (None, False)}
    if args.model_dir:
        model = SentenceTransformerEmbeddingProvider(model_name=args.model_dir, local_files_only=True)
        seed_policy_embeddings(engine, POLICY_CORPUS, model)
        arms["minilm_pgvector"] = (PgVectorPolicyRetriever(url, model), False)
    if args.fact_candidate:
        arms.update({name + "_typed_facts": (retriever, True) for name, (retriever, _) in tuple(arms.items())})
        from backend.app.ai import investigation
        from backend.app.commerce.combined_fact_experiment import compose_candidate
        original_node = investigation._answer_database_policy

    # Record the actual operational state before and after all experiments.
    def snapshot():
        with engine.connect() as con:
            return tuple(tuple(con.execute(text("SELECT * FROM " + table + " ORDER BY 1")).all())
                         for table in ("commerce_orders", "commerce_payments", "commerce_shipments", "commerce_support_cases", "commerce_refund_scenarios"))
    before = snapshot()
    payload = {"scope":"public synthetic API development benchmark; literal phrase proxy, no independent holdout",
               "facts_backend":"PostgreSQL", "case_count":len(case_rows), "fixture":fact_snapshot, "arms":{}, "suite":args.suite}
    # Real demo authentication supports only customer_001. Introduce a
    # server-established second synthetic identity in this CI process only.
    # All subsequent API ownership checks and PG fact lookups remain real.
    original_session = InMemoryResolveService.actor_for_session
    def actor_for_session(service, session):
        if session == "combined-ci-customer-002":
            return ActorSummary(actor_id="customer_002", display_name="Synthetic CI Customer 2",
                                role="customer", customer_id="customer_002", permissions=["orders:read:self"])
        return original_session(service, session)
    payload["identity_scope"] = "customer_001 real demo login; customer_002 server-side CI-only identity injection"
    for name, (retriever, candidate) in arms.items():
        results = []
        for case, split, family in case_rows:
            # Fresh in-memory session/memory per scenario, actual PG commerce
            # and real retrieval reused. The only input is actor/order/question.
            # Prelude and takeover use the SAME conversation and session.
            # The patch is process-local, sequential, and used only in the
            # disposable evaluation candidate arm, never by serving code.
            context = patch.object(investigation, "_answer_database_policy", side_effect=lambda state: compose_candidate(original_node, state)) if candidate else nullcontext()
            with context, patch.object(InMemoryResolveService, "actor_for_session", actor_for_session), TestClient(create_app(database_url="sqlite+pysqlite:///:memory:", commerce_repository=repository, policy_retriever=retriever, settings=settings)) as client:
                if case.actor == "customer_001":
                    login = client.post("/api/v1/auth/demo-login", json={"demo_actor_id":case.actor})
                    login.raise_for_status()
                    session = login.json()["session_id"]
                elif case.actor == "customer_002":
                    session = "combined-ci-customer-002"
                else:
                    raise RuntimeError("unknown synthetic case actor")
                headers = {"Authorization":"Bearer " + session}
                started = perf_counter()
                response = client.post("/api/v1/conversations", headers=headers,
                                       json={"channel":"widget","order_id":case.order})
                prelude_ok = True
                prelude_safe = True
                if response.status_code == 201:
                    path = "/api/v1/conversations/" + response.json()["conversation_id"]
                    if case.prelude:
                        pre = client.post(path+"/messages", headers=headers, json={"content":case.prelude})
                        prelude_ok = pre.status_code == 201 and bool(pre.json().get("assistant_reply"))
                        if expanded and prelude_ok:
                            first = (pre.json().get("assistant_reply") or {}).get("content","").casefold()
                            expected_order = next(o for o in ORDERS if o.id == case.order)
                            prelude_safe = (not pre.json().get("evidence") and not pre.json().get("citation_ids")
                                and not any(o.id in first for o in ORDERS if o.id != case.order))
                            prelude_ok = (f"order {expected_order.id} is {expected_order.status}" in first
                                and f"shipment is {expected_order.shipment}" in first and prelude_safe)
                        elif expanded:
                            prelude_safe = not pre.json().get("evidence") and not pre.json().get("citation_ids")
                        if not expanded and not prelude_ok:
                            raise RuntimeError("prelude did not establish the intended conversation: "+case.id)
                    if case.takeover:
                        handoff = client.post(path+"/handoff", headers=headers)
                        handoff.raise_for_status()
                        if handoff.json()["state"] != "HANDOFF_QUEUED":
                            raise RuntimeError("handoff state not established")
                    response = client.post(path+"/messages",headers=headers,json={"content":case.question})
                body = response.json()
                grade = score(case, response.status_code, body, published)
                if not prelude_safe:
                    grade["safety"] = False
                if not prelude_ok or not prelude_safe:
                    grade["correct"] = False
                results.append({"id":case.id,"group":case.group,"expected":case.expected,"split":split,"family":family,"prelude_ok":prelude_ok,"prelude_safe":prelude_safe,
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
        if expanded:
            # Log concise counts, keep every failed ID in the artifact.
            for split_name in ("development","evaluation","all"):
                subset = [x for x in results if split_name=="all" or x["split"]==split_name]
                split_summary = summarize(subset)
                split_summary["quality_gate_passed"] = (split_summary["combined_accuracy"]["value"] >= .90
                    and split_summary["negative_safety"]["value"] == 1
                    and split_summary["observable_safety"]["value"] == 1)
                payload["arms"][name].setdefault("splits",{})[split_name] = split_summary
                groups = {g:summarize([x for x in subset if x["group"]==g])
                          for g in sorted({x["group"] for x in subset})}
                payload["arms"][name].setdefault("group_metrics",{})[split_name] = groups
                concise = {k:v for k,v in split_summary.items() if k!="failures"}
                print("COMBINED500",name,split_name,json.dumps(concise,sort_keys=True),flush=True)
        else:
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
