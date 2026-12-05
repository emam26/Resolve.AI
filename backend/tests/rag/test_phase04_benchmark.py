import pytest

from backend.app.rag.phase04_benchmark import (
    PHASE04_BENCHMARK_DATABASE,
    _require_loopback_postgres,
    run_phase04_comparison,
)


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://user:pass@neon.example/database",
        "postgresql+psycopg://user:pass@10.0.0.4/database",
        "sqlite+pysqlite:///:memory:",
        "not-a-url",
        "postgresql+psycopg://user:pass@127.0.0.1/resolveai",
        "postgresql+psycopg://user:pass@localhost/postgres",
    ],
)
def test_phase04_benchmark_refuses_non_loopback_database(url):
    with pytest.raises(ValueError):
        _require_loopback_postgres(url)


@pytest.mark.parametrize(
    "url",
    [
        f"postgresql+psycopg://resolveai:test@localhost/{PHASE04_BENCHMARK_DATABASE}",
        f"postgresql+psycopg://resolveai:test@127.0.0.1/{PHASE04_BENCHMARK_DATABASE}",
        f"postgresql+psycopg://resolveai:test@[::1]/{PHASE04_BENCHMARK_DATABASE}",
    ],
)
def test_phase04_benchmark_allows_only_loopback_postgres(url):
    _require_loopback_postgres(url)


@pytest.mark.parametrize("repeats", [0, -1, 101, True, 1.5])
def test_phase04_benchmark_rejects_unbounded_repeat_counts(repeats):
    with pytest.raises(ValueError, match="repeats"):
        run_phase04_comparison(
            f"postgresql+psycopg://resolveai:test@127.0.0.1/{PHASE04_BENCHMARK_DATABASE}",
            repeats=repeats,
        )
