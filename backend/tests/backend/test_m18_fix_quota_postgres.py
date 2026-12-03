from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
from uuid import uuid4

import pytest

from backend.app.ai.model_control import QuotaExceeded, QuotaLedger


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
