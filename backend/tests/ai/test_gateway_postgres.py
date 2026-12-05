"""Real-PostgreSQL gateway integration with deterministic fake providers.

Opt in with RESOLVEAI_TEST_POSTGRES_URL after applying Alembic migrations.
The HTTPX transports are in-process fixtures; this test never contacts a
hosted model or provider and uses only the public synthetic policy corpus.
"""
from __future__ import annotations

import json
import math
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier, Lock
from time import perf_counter, sleep
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, event

from backend.app.ai.generation import (
    PolicyAnswerPrompt,
    authorized_evidence,
)
from backend.app.ai.model_control import (
    AdaptiveModelRouter,
    ModelDescriptor,
    ModelRegistry,
    ModelRegistryRow,
    QualificationEvidence,
    QuotaLedger,
    QuotaReservationRow,
    QuotaWindowRow,
)
from backend.app.ai.provider_adapters import (
    GeminiPolicyAnswerProvider,
    OpenAICompatiblePolicyAnswerProvider,
    RoutedPolicyAnswerProvider,
)
from backend.app.api import create_app
from backend.app.config import ResolveAISettings
from backend.app.rag.corpus import POLICY_CORPUS
from backend.app.rag.models import PolicyEvidence


FAQ_DELAY = "What should I do if my shipment is delayed?"
FAQ_ESTIMATE = "Are delivery dates guaranteed?"


def _evidence_for(query: str) -> PolicyEvidence:
    if query == FAQ_DELAY:
        record = next(
            item for item in POLICY_CORPUS
            if item.document_id == "delivery-policy" and item.section == "Delayed shipments"
        )
    else:
        record = next(
            item for item in POLICY_CORPUS
            if item.document_id == "shipping-policy" and item.section == "Shipping estimates"
        )
    return PolicyEvidence(
        document_id=record.document_id,
        document_version=record.document_version,
        section=record.section,
        release_id=record.release_id,
        visibility=record.visibility,
        score=0.95,
        text=record.text,
        status=record.status,
        is_active=record.is_active,
    )


class _SyntheticFaqRetriever:
    def retrieve_published_policy(self, query: str, audience="customer", top_k=3):
        if audience != "customer" or query not in {FAQ_DELAY, FAQ_ESTIMATE}:
            return []
        return [_evidence_for(query)][:top_k]


def _percentile(values: list[float], percentile: float) -> float:
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * percentile / 100) - 1)]


@pytest.fixture()
def postgres_url() -> str:
    value = os.getenv("RESOLVEAI_PHASE04_GATEWAY_TEST_URL")
    if not value or not value.startswith(("postgresql", "postgres")):
        pytest.skip(
            "set RESOLVEAI_PHASE04_GATEWAY_TEST_URL to a dedicated migrated PostgreSQL database"
        )
    return value


def test_postgres_gateway_api_failover_cache_and_duplicate_load(postgres_url: str) -> None:
    suffix = uuid4().hex
    registry = ModelRegistry(postgres_url, initialize_schema=False)
    quota = QuotaLedger(postgres_url, reconcile_on_startup=False)
    models = (
        ModelDescriptor(
            provider="groq", model_id=f"p4-primary-{suffix}",
            capabilities=frozenset({"text", "structured_outputs"}),
            input_token_limit=8192, output_token_limit=512,
            structured_output_supported=True, free_eligible=True,
            privacy_eligible=True, quota_scope=f"p4:{suffix}:groq-model",
            catalog_version="phase04-mocked",
        ),
        ModelDescriptor(
            provider="gemini", model_id=f"p4-backup-{suffix}",
            capabilities=frozenset({"text", "structured_outputs"}),
            input_token_limit=8192, output_token_limit=512,
            structured_output_supported=True, free_eligible=True,
            privacy_eligible=True, quota_scope=f"p4:{suffix}:gemini-model",
            catalog_version="phase04-mocked",
        ),
    )
    registry.upsert_discovered(models)
    reset_at = datetime.now(timezone.utc) + timedelta(hours=1)
    scope_prefix = f"p4:{suffix}:account:"
    for model in models:
        registry.admit(
            model.model_key,
            model,
            QualificationEvidence(
                structured_output_compliance=1.0,
                supported_answer_accuracy=0.95,
                citation_validity=1.0,
                unsupported_safety=1.0,
                false_acceptance=0,
                wrong_version_exposure=0,
                p95_latency_ms=50,
                evaluation_version=f"phase04-mock-{suffix}",
            ),
        )
        registry.activate(model.model_key)
        for scope in (model.quota_scope, f"{scope_prefix}{model.provider}"):
            quota.configure_scope(
                scope,
                provider=model.provider,
                request_limit=100,
                token_limit=50_000,
                concurrency_limit=32,
                reset_at=reset_at,
                window_seconds=86_400,
            )

    upstream_calls = {"groq": 0, "gemini": 0}

    def groq_handler(request: httpx.Request) -> httpx.Response:
        upstream_calls["groq"] += 1
        return httpx.Response(
            429, headers={"Retry-After": "30"}, json={}, request=request,
        )

    def gemini_handler(request: httpx.Request) -> httpx.Response:
        upstream_calls["gemini"] += 1
        sleep(0.06)  # Deterministic fake upstream delay for duplicate-request measurement.
        payload = json.loads(request.read())
        user = json.loads(payload["contents"][0]["parts"][0]["text"])
        source = user["evidence"][0]
        answer = json.dumps({
            "answer": source["policy_text"],
            "citation_ids": [source["citation_id"]],
        })
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": answer}]}}],
                "usageMetadata": {
                    "promptTokenCount": 40,
                    "candidatesTokenCount": 20,
                    "totalTokenCount": 60,
                },
            },
            request=request,
        )

    groq_client = httpx.Client(
        transport=httpx.MockTransport(groq_handler), trust_env=False,
    )
    gemini_client = httpx.Client(
        transport=httpx.MockTransport(gemini_handler), trust_env=False,
    )
    provider = RoutedPolicyAnswerProvider(
        AdaptiveModelRouter(
            registry, quota, account_scope_prefix=scope_prefix,
        ),
        {
            models[0].model_key: OpenAICompatiblePolicyAnswerProvider(
                "groq", models[0].model_id, "synthetic-test-only",
                client=groq_client, timeout_seconds=2,
            ),
            models[1].model_key: GeminiPolicyAnswerProvider(
                models[1].model_id, "synthetic-test-only",
                client=gemini_client, timeout_seconds=2,
            ),
        },
        max_attempts=2,
        total_budget_seconds=4,
        provider_order=("groq", "gemini"),
        enable_public_cache=True,
    )

    settings = ResolveAISettings(
        _env_file=None,
        environment="local",
        external_inference_enabled=False,
        zero_cost_mode=True,
    )
    app = create_app(
        database_url=postgres_url,
        settings=settings,
        policy_retriever=_SyntheticFaqRetriever(),
        response_provider=provider,
    )
    sql_lock = Lock()
    app_engine = app.state.service._repository._engine
    sql_engines = {
        "application": app_engine,
        "model_registry": registry._engine,
        "quota": quota._engine,
    }
    sql_stats = {
        name: {"elapsed_ms": 0.0, "statements": 0}
        for name in sql_engines
    }

    def _install_sql_timers(name, query_engine):
        def start(connection, cursor, statement, parameters, context, executemany):
            context._phase04_sql_started = perf_counter()

        def finish(connection, cursor, statement, parameters, context, executemany):
            elapsed = (perf_counter() - context._phase04_sql_started) * 1000
            with sql_lock:
                sql_stats[name]["elapsed_ms"] += elapsed
                sql_stats[name]["statements"] += 1

        event.listen(query_engine, "before_cursor_execute", start)
        event.listen(query_engine, "after_cursor_execute", finish)

    for name, query_engine in sql_engines.items():
        _install_sql_timers(name, query_engine)

    api_latencies: list[float] = []
    api_elapsed_seconds = 0.0
    try:
        with TestClient(app) as client:
            login = client.post(
                "/api/v1/auth/demo-login", json={"demo_actor_id": "customer_001"},
            )
            assert login.status_code == 200
            headers = {"Authorization": f"Bearer {login.json()['session_id']}"}

            def new_message_path() -> str:
                conversation = client.post(
                    "/api/v1/conversations", headers=headers,
                    json={"channel": "widget", "order_id": None},
                )
                assert conversation.status_code == 201
                return f"/api/v1/conversations/{conversation.json()['conversation_id']}/messages"

            first_path = new_message_path()

            first = client.post(first_path, headers=headers, json={"content": FAQ_DELAY})
            assert first.status_code == 201
            assert first.json()["assistant_reply"]["content"] == _evidence_for(FAQ_DELAY).text
            assert first.json()["generation_mode"] == "model"
            assert first.json()["citation_ids"] == ["evidence-1"]
            assert first.json()["retrieval_mode"] == "semantic"
            assert upstream_calls == {"groq": 1, "gemini": 1}

            # Separate conversations avoid racing message order while
            # measuring concurrent requests through the real customer API.
            api_workers = 12
            api_paths = [new_message_path() for _ in range(api_workers)]
            api_start = Barrier(api_workers)

            def post_api_message(path: str) -> float:
                api_start.wait(timeout=5)
                began = perf_counter()
                response = client.post(
                    path, headers=headers, json={"content": FAQ_ESTIMATE},
                )
                elapsed_ms = (perf_counter() - began) * 1000
                assert response.status_code == 201
                assert response.json()["generation_mode"] == "model"
                assert response.json()["citation_ids"] == ["evidence-1"]
                return elapsed_ms

            with sql_lock:
                sql_before = {
                    name: stats.copy() for name, stats in sql_stats.items()
                }
            api_batch_started = perf_counter()
            with ThreadPoolExecutor(max_workers=api_workers) as pool:
                api_latencies = list(pool.map(post_api_message, api_paths))
            api_elapsed_seconds = perf_counter() - api_batch_started
            api_gateway_snapshot = provider.monitoring_snapshot()["runtime"]
            with sql_lock:
                api_database_stats = {
                    name: {
                        "elapsed_ms": round(
                            stats["elapsed_ms"] - sql_before[name]["elapsed_ms"], 2,
                        ),
                        "statements": stats["statements"] - sql_before[name]["statements"],
                    }
                    for name, stats in sql_stats.items()
                }
            assert upstream_calls == {"groq": 1, "gemini": api_workers + 1}

        # API conversations carry customer memory and therefore correctly
        # bypass the public FAQ cache. Exercise the same validated generation
        # boundary directly with a reviewed, memory-free public FAQ prompt.
        def generate_public_faq() -> object:
            evidence = _evidence_for(FAQ_DELAY)
            allowed = authorized_evidence([evidence], answer_texts=[evidence.text])
            prompt = PolicyAnswerPrompt(query=FAQ_DELAY, evidence=allowed)
            return provider.generate_grounded(
                prompt, allowed, original_query=FAQ_DELAY, cache_allowed=True,
            )

        cached_miss = generate_public_faq()
        assert cached_miss.citation_ids == ["evidence-1"]
        assert upstream_calls == {"groq": 1, "gemini": 14}
        cached_hit = generate_public_faq()
        assert cached_hit.model_dump() == cached_miss.model_dump()
        assert upstream_calls == {"groq": 1, "gemini": 14}

        # A new qualification version invalidates the cached answer.
        registry.admit(
            models[1].model_key,
            models[1],
            QualificationEvidence(
                structured_output_compliance=1.0,
                supported_answer_accuracy=0.95,
                citation_validity=1.0,
                unsupported_safety=1.0,
                false_acceptance=0,
                wrong_version_exposure=0,
                p95_latency_ms=50,
                evaluation_version=f"phase04-requalified-{suffix}",
            ),
        )
        registry.activate(models[1].model_key)
        invalidated = generate_public_faq()
        assert invalidated.citation_ids == ["evidence-1"]
        assert upstream_calls == {"groq": 1, "gemini": 15}

        # Exercise concurrent requests through the same answer boundary on a
        # separate exact-FAQ cache key.
        evidence = _evidence_for(FAQ_ESTIMATE)
        authorized = authorized_evidence([evidence], answer_texts=[evidence.text])
        prompt = PolicyAnswerPrompt(query=FAQ_ESTIMATE, evidence=authorized)
        workers = 12
        start = Barrier(workers)
        upstream_before_batch = upstream_calls["groq"] + upstream_calls["gemini"]

        def request_once() -> float:
            start.wait(timeout=5)
            began = perf_counter()
            output = provider.generate_grounded(
                prompt, authorized, original_query=FAQ_ESTIMATE, cache_allowed=True,
            )
            assert output.citation_ids == ["evidence-1"]
            return (perf_counter() - began) * 1000

        began = perf_counter()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            concurrent_latencies = list(pool.map(lambda _: request_once(), range(workers)))
        elapsed_seconds = perf_counter() - began

        runtime = provider.monitoring_snapshot()["runtime"]
        total_requests = runtime["requests"]
        reused = runtime["cache_hit"] + runtime["cache_shared"]
        batch_dispatches = (
            upstream_calls["groq"] + upstream_calls["gemini"] - upstream_before_batch
        )
        assert batch_dispatches == 1
        assert runtime["failover_requests"] == runtime["failover_accepted"] == 1
        assert runtime["attempts"] == upstream_calls["groq"] + upstream_calls["gemini"]
        assert runtime["accepted"] == total_requests
        assert reused >= workers - 1
        assert quota.snapshot(models[0].quota_scope).in_flight == 0
        assert quota.snapshot(models[1].quota_scope).in_flight == 0
        assert quota.snapshot(f"{scope_prefix}groq").requests_used == 1
        assert quota.snapshot(f"{scope_prefix}gemini").requests_used == 16

        print(json.dumps({
            "scope": "synthetic upstream over real local PostgreSQL quota/model registry",
            "gateway_generation_requests": total_requests,
            "upstream_attempts": runtime["attempts"],
            "cache_hit_or_shared_rate": reused / total_requests,
            "successful_failovers": runtime["failover_accepted"],
            "failover_attempted": runtime["failover_requests"],
            "upstream_requests_saved_in_12_duplicate_batch": workers - batch_dispatches,
            "duplicate_batch_throughput_requests_per_second": round(workers / elapsed_seconds, 2),
            "duplicate_batch_latency_ms_p50": round(_percentile(concurrent_latencies, 50), 2),
            "duplicate_batch_latency_ms_p95": round(_percentile(concurrent_latencies, 95), 2),
            "duplicate_batch_latency_ms_p99": round(_percentile(concurrent_latencies, 99), 2),
            "duplicate_batch_latency_sample_count": len(concurrent_latencies),
            "customer_api_requests": len(api_latencies) + 1,
            "customer_api_concurrent_batch_throughput_requests_per_second": round(
                len(api_latencies) / api_elapsed_seconds, 2,
            ),
            "customer_api_batch_latency_ms_p50": round(_percentile(api_latencies, 50), 2),
            "customer_api_batch_latency_ms_p95": round(_percentile(api_latencies, 95), 2),
            "customer_api_batch_latency_ms_p99": round(_percentile(api_latencies, 99), 2),
            "customer_api_batch_latency_sample_count": len(api_latencies),
            "customer_api_database_stats_by_engine": api_database_stats,
            "customer_api_gateway_internal_p95_ms": api_gateway_snapshot.get(
                "p95_gateway_ms",
            ),
        }, sort_keys=True))
    finally:
        groq_client.close()
        gemini_client.close()
        scope_keys = tuple(
            [model.quota_scope for model in models]
            + [f"{scope_prefix}{model.provider}" for model in models]
        )
        with quota._session_factory.begin() as session:
            session.execute(
                delete(QuotaReservationRow).where(
                    QuotaReservationRow.scope_key.in_(scope_keys)
                )
            )
            session.execute(
                delete(QuotaWindowRow).where(QuotaWindowRow.scope_key.in_(scope_keys))
            )
            session.execute(
                delete(ModelRegistryRow).where(
                    ModelRegistryRow.model_key.in_([model.model_key for model in models])
                )
            )
        registry._engine.dispose()
        quota._engine.dispose()
