from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
import os
from uuid import uuid4

import pytest

from backend.app.ai.evaluation import build_trusted_evaluation_provider
from backend.app.ai.model_control import (
    ModelDescriptor,
    ModelRegistry,
    QualificationEvidence,
    QuotaExceeded,
    QuotaLedger,
    QuotaUnavailable,
)
from backend.app.ai.provider_adapters import ProviderConfigurationError
from backend.app.config import ResolveAISettings


@pytest.fixture
def postgres_url() -> str:
    value = os.getenv("RESOLVEAI_TEST_POSTGRES_URL")
    if not value or not value.startswith(("postgresql", "postgres")):
        pytest.skip("set RESOLVEAI_TEST_POSTGRES_URL for PostgreSQL M18-FIX checks")
    return value


def test_postgres_shared_experiment_budget_persists_across_restart(postgres_url: str) -> None:
    experiment = f"pg-{uuid4().hex}"
    reset_at = datetime.now(timezone.utc) + timedelta(hours=1)
    ledger = QuotaLedger(postgres_url)
    scope = ledger.configure_experiment(
        experiment,
        request_limit=2,
        token_limit=30,
        concurrency_limit=1,
        reset_at=reset_at,
    )
    reservation = ledger.reserve(scope, 20)
    ledger.complete(reservation, 20)

    restarted = QuotaLedger(postgres_url)
    assert restarted.snapshot(scope).requests_used == 1
    assert restarted.snapshot(scope).tokens_used == 20
    with pytest.raises(QuotaExceeded, match="token"):
        restarted.reserve(scope, 11)


def test_postgres_evaluation_authorization_is_one_time_across_workers(postgres_url: str) -> None:
    suffix = uuid4().hex
    now = datetime.now(timezone.utc)
    owner = QuotaLedger(postgres_url, reconcile_on_startup=False)
    authorization_id = owner.issue_evaluation_authorization(
        f"phase04-{suffix}",
        candidate_model_keys=("groq:test-model", "gemini:test-model"),
        request_limit=48,
        token_limit=50_000,
        max_output_tokens=256,
        expires_at=now + timedelta(hours=1),
        now=now,
    )
    barrier = Barrier(8, timeout=10)

    def consume_once(_) -> bool:
        worker = QuotaLedger(postgres_url, reconcile_on_startup=False)
        barrier.wait()
        try:
            worker.consume_evaluation_authorization(
                authorization_id,
                f"phase04-{suffix}",
                candidate_model_keys=("groq:test-model", "gemini:test-model"),
                request_limit=48,
                token_limit=50_000,
                max_output_tokens=256,
                now=now,
            )
            return True
        except QuotaUnavailable:
            return False
        finally:
            worker._engine.dispose()

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(consume_once, range(8)))
    assert results.count(True) == 1
    assert results.count(False) == 7
    with pytest.raises(QuotaUnavailable, match="already used"):
        owner.consume_evaluation_authorization(
            authorization_id,
            f"phase04-{suffix}",
            candidate_model_keys=("groq:test-model", "gemini:test-model"),
            request_limit=48,
            token_limit=50_000,
            max_output_tokens=256,
            now=now,
        )


def test_postgres_trusted_evaluation_factory_consumes_the_exact_grant(postgres_url: str) -> None:
    suffix = uuid4().hex
    experiment_id = f"factory-{suffix}"
    model_id = f"synthetic-model-{suffix}"
    model = ModelDescriptor(
        provider="groq",
        model_id=model_id,
        capabilities=frozenset({"text", "structured_outputs"}),
        input_token_limit=8192,
        output_token_limit=256,
        structured_output_supported=True,
        free_eligible=True,
        privacy_eligible=True,
        quota_scope=f"phase04:{suffix}:model",
        catalog_version="phase04-offline-factory-test",
    )
    registry = ModelRegistry(postgres_url, initialize_schema=False)
    registry.upsert_discovered((model,))
    registry.admit(
        model.model_key,
        model,
        QualificationEvidence(1.0, 0.95, 1.0, 1.0, 0, 0, 50, f"test-{suffix}"),
    )
    registry.activate(model.model_key)

    requests, tokens, output = 5, 10_000, 128
    now = datetime.now(timezone.utc)
    ledger = QuotaLedger(postgres_url, reconcile_on_startup=False)
    grant_id = ledger.issue_evaluation_authorization(
        experiment_id,
        candidate_model_keys=(model.model_key,),
        request_limit=requests,
        token_limit=tokens,
        max_output_tokens=output,
        expires_at=now + timedelta(hours=1),
        now=now,
    )
    settings = ResolveAISettings(
        _env_file=None,
        environment="local",
        database_url=postgres_url,
        external_inference_enabled=True,
        zero_cost_mode=False,
        evaluation_enabled=True,
        evaluation_experiment_id=experiment_id,
        evaluation_allowed_providers="groq",
        evaluation_allowed_model_ids=model.model_key,
        evaluation_request_quota=requests,
        evaluation_token_quota=tokens,
        evaluation_max_concurrency=1,
        provider_request_quota=48,
        provider_token_quota=50_000,
        provider_max_output_tokens=output,
        groq_enabled=True,
        groq_api_key="synthetic-no-network-test-key",
    )

    provider = build_trusted_evaluation_provider(
        settings,
        database_url=postgres_url,
        synthetic_only=True,
        historical_usage_reconciled=True,
        authorization_id=grant_id,
    )
    assert provider._execution_mode == "evaluation"
    assert provider._experiment_scope_key == f"experiment:{experiment_id}"
    with pytest.raises(ProviderConfigurationError, match="one-time evaluation authorization"):
        build_trusted_evaluation_provider(
            settings,
            database_url=postgres_url,
            synthetic_only=True,
            historical_usage_reconciled=True,
            authorization_id=grant_id,
        )
    for adapter in provider._adapters.values():
        adapter.close()


def test_postgres_concurrent_reservations_do_not_oversubscribe_shared_budget(
    postgres_url: str,
) -> None:
    experiment = f"pg-concurrent-{uuid4().hex}"
    reset_at = datetime.now(timezone.utc) + timedelta(hours=1)
    setup = QuotaLedger(postgres_url)
    scope = setup.configure_experiment(
        experiment,
        request_limit=4,
        token_limit=40,
        concurrency_limit=4,
        reset_at=reset_at,
    )

    def reserve_one() -> bool:
        ledger = QuotaLedger(postgres_url, reconcile_on_startup=False)
        try:
            reservation = ledger.reserve(scope, 10)
            ledger.complete(reservation, 10)
            return True
        except QuotaExceeded:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(lambda _: reserve_one(), range(8)))

    snapshot = QuotaLedger(postgres_url).snapshot(scope)
    assert sum(outcomes) == 4
    assert snapshot.requests_used == 4
    assert snapshot.tokens_used == 40
    assert snapshot.in_flight == 0


def test_postgres_shared_rolling_scopes_do_not_clear_live_reservations(postgres_url: str) -> None:
    suffix = uuid4().hex
    minute = f"rolling:account:groq:minute:{suffix}"
    day = f"rolling:account:groq:day:{suffix}"
    ledger = QuotaLedger(postgres_url, reconcile_on_startup=False)
    now = datetime.now(timezone.utc)
    for scope, seconds in ((minute, 60), (day, 86400)):
        ledger.configure_scope(
            scope, provider="groq", request_limit=2, token_limit=20,
            concurrency_limit=1, window_seconds=seconds,
            reset_at=now + timedelta(seconds=seconds),
        )
    pending = ledger.reserve_scopes((minute, day), 10, now)
    second = QuotaLedger(postgres_url, reconcile_on_startup=False)
    assert second.snapshot(minute, now).in_flight == 1
    with pytest.raises(QuotaExceeded):
        second.reserve_scopes((minute, day), 10, now + timedelta(seconds=61))
    ledger.complete(pending, 10, now + timedelta(seconds=61))
    assert second.snapshot(day, now + timedelta(seconds=61)).tokens_used == 10


def test_postgres_rolling_minute_and_day_reservations_are_atomic(postgres_url: str) -> None:
    suffix = uuid4().hex
    minute = f"rolling:account:groq:minute:{suffix}"
    day = f"rolling:account:groq:day:{suffix}"
    ledger = QuotaLedger(postgres_url, reconcile_on_startup=False)
    now = datetime.now(timezone.utc)
    for scope, seconds in ((minute, 60), (day, 86400)):
        ledger.configure_scope(
            scope, provider="groq", request_limit=2, token_limit=20,
            concurrency_limit=2, reset_at=now + timedelta(seconds=seconds),
            window_seconds=seconds,
        )
    barrier = Barrier(8, timeout=10)

    def run(_):
        worker = QuotaLedger(postgres_url, reconcile_on_startup=False)
        barrier.wait()
        try:
            reservation = worker.reserve_scopes((minute, day), 10, now)
        except QuotaExceeded:
            return False
        worker.complete(reservation, 10, now + timedelta(seconds=1))
        return True

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(run, range(8))) == 2
    for scope in (minute, day):
        snapshot = ledger.snapshot(scope, now + timedelta(seconds=1))
        assert (snapshot.requests_used, snapshot.tokens_used, snapshot.in_flight) == (2, 20, 0)


def test_postgres_provider_recovery_probe_is_shared_between_workers(postgres_url: str) -> None:
    from backend.app.ai.model_control import ModelDescriptor, ModelRegistry, QualificationEvidence

    suffix = uuid4().hex
    models = [
        ModelDescriptor(
            provider="groq", model_id=f"probe-{suffix}-{i}",
            capabilities=frozenset({"text", "structured_outputs"}),
            structured_output_supported=True, free_eligible=True, privacy_eligible=True,
            quota_scope=f"probe-{suffix}-{i}",
        )
        for i in range(2)
    ]
    registry = ModelRegistry(postgres_url, initialize_schema=False)
    registry.upsert_discovered(models)
    for model in models:
        registry.admit(model.model_key, model, QualificationEvidence(1, .95, 1, 1, 0, 0, 50, "pg-probe"))
        registry.activate(model.model_key)
    registry.update_runtime(models[0].model_key, success=False, failure_kind="rate_limited", cooldown_seconds=1)
    now = datetime.now(timezone.utc) + timedelta(seconds=2)
    barrier = Barrier(2, timeout=10)

    def attempt(i):
        worker = ModelRegistry(postgres_url, initialize_schema=False)
        barrier.wait()
        return worker.claim_recovery_probe(models[i].model_key, f"probe-{suffix}-{i}", now)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, range(2)))
    assert results.count((True, True)) == 1
    assert results.count((False, False)) == 1
    winner = results.index((True, True))
    assert ModelRegistry(postgres_url, initialize_schema=False).get(models[winner].model_key).recovery_probe_in_progress
    registry.finish_recovery_probe(models[winner].model_key, f"probe-{suffix}-{winner}", success=None)
    assert not registry.get(models[winner].model_key).recovery_probe_in_progress
