"""Synthetic, opt-in PostgreSQL checks; never invokes an external provider."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
from threading import Barrier
import time
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from sqlalchemy import text

from backend.app.ai.model_control import (
    QuotaExceeded,
    QuotaLedger,
    QuotaScopeConfig,
    QuotaUnavailable,
)


@pytest.fixture
def ledger():
    url = os.getenv("RESOLVEAI_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("set RESOLVEAI_TEST_POSTGRES_URL to the dedicated local test database")
    parsed = urlsplit(url)
    if (parsed.scheme not in {"postgresql", "postgresql+psycopg"}
            or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
            or parsed.path != "/resolveai_test"):
        pytest.fail("PostgreSQL tests require the local dedicated resolveai_test database")
    instance = QuotaLedger(url, reconcile_on_startup=False)
    yield instance
    instance._engine.dispose()


def _grant(ledger, experiment, *, seconds=60):
    now = datetime.now(timezone.utc)
    grant = ledger.issue_evaluation_authorization(
        experiment, candidate_model_keys=("groq:synthetic",), request_limit=2,
        token_limit=20, max_output_tokens=10, expires_at=now + timedelta(seconds=seconds),
    )
    return grant, now + timedelta(seconds=seconds)


def _config(scope, now, *, requests=2):
    return QuotaScopeConfig(
        scope_key=scope, provider="shared-experiment", request_limit=requests,
        token_limit=20, concurrency_limit=2, window_seconds=1,
        reset_at=now + timedelta(seconds=1),
    )


def _consume(ledger, grant, experiment, configs=()):
    return ledger.consume_evaluation_authorization(
        grant, experiment, candidate_model_keys=("groq:synthetic",), request_limit=2,
        token_limit=20, max_output_tokens=10, scope_configs=configs,
    )


def test_same_grant_concurrent_consumers_create_one_scope(ledger):
    experiment = f"phase04-race-{uuid4().hex}"
    grant, _ = _grant(ledger, experiment)
    config = _config(f"experiment:{experiment}", datetime.now(timezone.utc))
    barrier = Barrier(8, timeout=15)

    def attempt(_):
        worker = QuotaLedger(engine=ledger._engine, reconcile_on_startup=False)
        barrier.wait()
        try:
            return _consume(worker, grant, experiment, (config,))
        except QuotaUnavailable:
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(attempt, range(8)))
    assert outcomes.count(config.scope_key) == 1
    assert outcomes.count(None) == 7
    assert ledger.snapshot(config.scope_key).requests_used == 0
    with pytest.raises(QuotaUnavailable):
        _consume(ledger, grant, experiment, (config,))


def test_lifetime_cap_across_window_and_concurrent_workers(ledger):
    experiment = f"phase04-cap-{uuid4().hex}"
    grant, _ = _grant(ledger, experiment)
    now = datetime.now(timezone.utc)
    config = _config(f"experiment:{experiment}", now)
    _consume(ledger, grant, experiment, (config,))
    reservation = ledger.reserve(config.scope_key, 10, now)
    ledger.complete(reservation, 10, now)
    later = now + timedelta(seconds=2)
    barrier = Barrier(4, timeout=15)

    def attempt(_):
        worker = QuotaLedger(engine=ledger._engine, reconcile_on_startup=False)
        barrier.wait()
        try:
            reservation = worker.reserve(config.scope_key, 10, later)
            worker.complete(reservation, 10, later)
            return True
        except QuotaExceeded:
            return False

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(attempt, range(4))) == 1
    snapshot = ledger.snapshot(config.scope_key, later)
    assert (snapshot.requests_used, snapshot.tokens_used, snapshot.in_flight) == (2, 20, 0)
    with pytest.raises(QuotaExceeded):
        ledger.reserve(config.scope_key, 1, later + timedelta(days=1))


def test_scope_conflict_rolls_back_insert_and_preserves_grant_for_replay(ledger):
    experiment = f"phase04-rollback-{uuid4().hex}"
    grant, _ = _grant(ledger, experiment)
    now = datetime.now(timezone.utc)
    fresh = _config(f"experiment:{experiment}", now)
    existing = _config(f"phase04-existing:{uuid4().hex}", now)
    ledger.ensure_scopes(existing)
    conflicting = _config(existing.scope_key, now, requests=1)
    with pytest.raises(QuotaUnavailable, match="differs"):
        _consume(ledger, grant, experiment, (fresh, conflicting))
    with pytest.raises(QuotaUnavailable):
        ledger.snapshot(fresh.scope_key)
    assert _consume(ledger, grant, experiment, (fresh, existing)) == fresh.scope_key
    with pytest.raises(QuotaUnavailable):
        _consume(ledger, grant, experiment, (fresh, existing))


@pytest.mark.parametrize("locked_row", ["grant", "scope"])
def test_expiry_during_actual_postgres_lock_wait_rolls_back(ledger, locked_row):
    experiment = f"phase04-expiry-{uuid4().hex}"
    grant, expires_at = _grant(ledger, experiment, seconds=4)
    now = datetime.now(timezone.utc)
    fresh = _config(f"experiment:{experiment}", now)
    existing = _config(f"phase04-locked:{uuid4().hex}", now)
    ledger.ensure_scopes(existing)
    grant_hash = ledger._evaluation_authorization_hash(grant)

    with ledger._engine.connect() as blocker, ledger._engine.connect() as observer:
        transaction = blocker.begin()
        blocker_pid = blocker.execute(text("SELECT pg_backend_pid()" )).scalar_one()
        if locked_row == "grant":
            blocker.execute(text("SELECT 1 FROM ai_evaluation_authorizations WHERE authorization_hash = :key FOR UPDATE"), {"key": grant_hash})
        else:
            blocker.execute(text("SELECT 1 FROM ai_quota_windows WHERE scope_key = :key FOR UPDATE"), {"key": existing.scope_key})

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(_consume, QuotaLedger(engine=ledger._engine, reconcile_on_startup=False), grant, experiment, (fresh, existing))
            try:
                deadline = time.monotonic() + 3
                waiting = False
                while time.monotonic() < deadline:
                    observer.execute(text("SELECT pg_stat_clear_snapshot()"))
                    waiting = observer.execute(text(
                        "SELECT EXISTS (SELECT 1 FROM pg_stat_activity WHERE :pid = ANY(pg_blocking_pids(pid)))"
                    ), {"pid": blocker_pid}).scalar_one()
                    if waiting:
                        break
                    if future.done():
                        break
                    time.sleep(0.02)
                assert waiting, "consumer never blocked on the held PostgreSQL row lock"
                while datetime.now(timezone.utc) <= expires_at:
                    time.sleep(0.02)
            finally:
                transaction.rollback()
            with pytest.raises(QuotaUnavailable, match="expired"):
                future.result(timeout=10)

    with pytest.raises(QuotaUnavailable):
        ledger.snapshot(fresh.scope_key)
    with ledger._engine.connect() as conn:
        state = conn.execute(text("SELECT state FROM ai_evaluation_authorizations WHERE authorization_hash = :key"), {"key": grant_hash}).scalar_one()
    assert state in {"ISSUED", "EXPIRED"}
    with pytest.raises(QuotaUnavailable):
        _consume(ledger, grant, experiment, (fresh, existing))
