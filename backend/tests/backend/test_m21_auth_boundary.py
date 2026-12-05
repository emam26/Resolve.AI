from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from backend.app.api import create_app
from backend.app.config import ResolveAISettings
from backend.app.contracts import ActorSummary
from backend.app.db.conversations import (
    ConversationRepository,
    REQUIRED_POSTGRES_TABLES,
    SUPPORTED_ALEMBIC_HEAD,
)
from backend.app.services.auth import (
    AdmissionLimiter,
    AuthSessionStore,
    client_ip,
    hash_password,
    load_provisioned_accounts,
)


def _settings(
    *,
    login_limit: int = 10,
    environment: str = "local",
    database_url: str | None = None,
    cors_origins: str | None = None,
) -> ResolveAISettings:
    password_hash = hash_password("correct horse battery staple")
    users = json.dumps(
        [
            {
                "username": "alice",
                "password_hash": password_hash,
                "actor_id": "customer_001",
                "role": "customer",
                "display_name": "Alice",
                "customer_id": "customer_001",
                "permissions": ["orders:read:self"],
            }
        ]
    )
    return ResolveAISettings(
        _env_file=None,
        environment=environment,
        database_url=database_url,
        cors_origins=cors_origins
        or (
            "https://resolveai.example"
            if environment == "production"
            else "http://localhost:5173,http://127.0.0.1:5173"
        ),
        production_auth_enabled=True,
        demo_auth_enabled=False,
        auth_secret_key="s" * 32,
        production_auth_users_json=users,
        login_rate_limit=login_limit,
    )


def test_production_login_uses_opaque_cookie_and_csrf_protection() -> None:
    client = TestClient(create_app(settings=_settings()))

    login = client.post(
        "/api/v1/auth/login",
        json={"username": "alice", "password": "correct horse battery staple"},
    )

    assert login.status_code == 200
    assert "session_id" not in login.json()
    assert isinstance(login.json()["csrf_token"], str)
    session_cookie = client.cookies.get("resolveai_session")
    assert session_cookie is not None
    assert session_cookie not in login.text
    assert "HttpOnly" in login.headers["set-cookie"]
    assert client.get("/api/v1/me").json()["actor_id"] == "customer_001"

    blocked = client.post("/api/v1/auth/logout")
    assert blocked.status_code == 403
    csrf = login.json()["csrf_token"]
    allowed = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    assert allowed.status_code == 204
    assert client.get("/api/v1/me").status_code == 401


def test_unknown_username_still_verifies_password_without_authenticating(monkeypatch) -> None:
    settings = _settings()
    accounts = load_provisioned_accounts(
        settings.production_auth_users_json.get_secret_value()
    )
    store = AuthSessionStore(accounts, secret_key="s" * 32, ttl_seconds=60)
    verified: list[tuple[str, str]] = []

    def always_match(password: str, encoded: str) -> bool:
        verified.append((password, encoded))
        return True

    monkeypatch.setattr("backend.app.services.auth._verify_password", always_match)

    assert store.login("unknown-user", "candidate-password") is None
    assert store.login("alice", "candidate-password") is not None
    assert [password for password, _ in verified] == [
        "candidate-password",
        "candidate-password",
    ]


def test_knowledge_validation_uses_verified_cookie_or_bearer_identity() -> None:
    settings = _settings()
    accounts = json.loads(settings.production_auth_users_json.get_secret_value())
    accounts[0].update(
        actor_id="merchant_admin_001",
        role="merchant_admin",
        customer_id=None,
        permissions=["workspace:read", "policy:write"],
    )
    settings.production_auth_users_json = SecretStr(json.dumps(accounts))
    client = TestClient(create_app(settings=settings))
    path = "/api/v1/knowledge/policies"

    # A syntactically valid bearer is not proof of authentication.
    for headers in ({}, {"Authorization": "Bearer unknown-session"}):
        response = client.post(path, headers=headers, json={})
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthenticated"

    login = client.post(
        "/api/v1/auth/login",
        json={"username": "alice", "password": "correct horse battery staple"},
    )
    assert login.status_code == 200
    assert login.json()["actor"]["role"] == "merchant_admin"
    assert client.post(path, json={}).status_code == 403  # CSRF still enforced.
    response = client.post(
        path, headers={"X-CSRF-Token": login.json()["csrf_token"]}, json={}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_policy_preview_enforces_cookie_auth_and_csrf() -> None:
    settings = _settings()
    accounts = json.loads(settings.production_auth_users_json.get_secret_value())
    accounts[0].update(actor_id="merchant_admin_001", role="merchant_admin",
                       customer_id=None, permissions=["workspace:read"])
    settings.production_auth_users_json = SecretStr(json.dumps(accounts))
    client = TestClient(create_app(settings=settings))
    path = "/api/v1/knowledge/playground"
    assert client.post(path, json={"query": "shipment delayed"}).status_code == 401
    login = client.post("/api/v1/auth/login", json={
        "username": "alice", "password": "correct horse battery staple"
    })
    assert login.status_code == 200
    assert client.post(path, json={"query": "shipment delayed"}).status_code == 403
    assert client.post(path, headers={"X-CSRF-Token": "wrong"},
                       json={"query": "shipment delayed"}).status_code == 403
    headers = {"X-CSRF-Token": login.json()["csrf_token"]}
    assert client.post(path, headers=headers, json={}).status_code == 422
    response = client.post(path, headers=headers, json={"query": "shipment delayed"})
    assert response.status_code == 200
    assert response.json()["generation_mode"] == "deterministic"


def test_configured_hosted_origin_allows_credentialed_preflight() -> None:
    settings = _settings()
    settings.cors_origins = "https://resolveai.pages.dev"
    client = TestClient(create_app(settings=settings))

    response = client.options(
        "/api/v1/auth/login",
        headers={
            "Origin": "https://resolveai.pages.dev",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "https://resolveai.pages.dev"
    assert response.headers["access-control-allow-credentials"] == "true"


def test_allowed_origin_can_read_structured_csrf_rejection() -> None:
    settings = _settings()
    settings.cors_origins = "https://resolveai.pages.dev"
    client = TestClient(create_app(settings=settings))
    origin = {"Origin": "https://resolveai.pages.dev"}

    login = client.post(
        "/api/v1/auth/login",
        json={"username": "alice", "password": "correct horse battery staple"},
        headers=origin,
    )
    assert login.status_code == 200

    blocked = client.post("/api/v1/auth/logout", headers=origin)

    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "csrf_required"
    assert blocked.headers["access-control-allow-origin"] == origin["Origin"]
    assert blocked.headers["access-control-allow-credentials"] == "true"


def test_allowed_origin_can_read_structured_admission_rejection() -> None:
    settings = _settings(login_limit=1)
    settings.cors_origins = "https://resolveai.pages.dev"
    client = TestClient(create_app(settings=settings))
    origin = {"Origin": "https://resolveai.pages.dev"}

    assert client.post(
        "/api/v1/auth/login",
        json={"username": "alice", "password": "incorrect"},
        headers=origin,
    ).status_code == 401
    limited = client.post(
        "/api/v1/auth/login",
        json={"username": "alice", "password": "incorrect"},
        headers=origin,
    )

    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limited"
    assert limited.headers["access-control-allow-origin"] == origin["Origin"]


def test_untrusted_origin_cannot_read_api_responses() -> None:
    settings = _settings()
    settings.cors_origins = "https://resolveai.pages.dev"
    client = TestClient(create_app(settings=settings))

    preflight = client.options(
        "/api/v1/auth/login",
        headers={
            "Origin": "https://untrusted.example",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert preflight.status_code == 400
    assert "access-control-allow-origin" not in preflight.headers

    direct_response = client.get(
        "/api/v1/me", headers={"Origin": "https://untrusted.example"}
    )
    assert direct_response.status_code == 401
    assert "access-control-allow-origin" not in direct_response.headers


def test_demo_login_is_not_a_production_auth_fallback() -> None:
    client = TestClient(create_app(settings=_settings()))

    assert client.post(
        "/api/v1/auth/demo-login", json={"demo_actor_id": "customer_001"}
    ).status_code == 404
    assert client.post(
        "/api/v1/auth/login", json={"username": "alice", "password": "wrong"}
    ).status_code == 401


def test_production_requires_postgresql_for_durable_auth_state() -> None:
    with pytest.raises(ValidationError, match="PostgreSQL"):
        ResolveAISettings(
            _env_file=None,
            environment="production",
            production_auth_enabled=True,
            demo_auth_enabled=False,
            auth_secret_key="s" * 32,
            production_auth_users_json="[]",
            database_url="sqlite+pysqlite:///:memory:",
        )


def test_production_bootstrap_rejects_a_sqlite_database_override() -> None:
    settings = _settings(
        environment="production",
        database_url="postgresql+psycopg://user:password@localhost/resolveai",
    )

    with pytest.raises(ValueError, match="PostgreSQL"):
        create_app(database_url="sqlite+pysqlite:///:memory:", settings=settings)


def test_production_hides_swagger_redoc_and_openapi_routes(monkeypatch) -> None:
    settings = _settings(
        environment="production",
        database_url="postgresql+psycopg://user:password@localhost/resolveai",
    )
    settings.policy_retrieval = "semantic"
    local_engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    monkeypatch.setattr(
        "backend.app.services.in_memory.create_database_engine",
        lambda database_url: local_engine,
    )
    client = TestClient(create_app(settings=settings, commerce_repository=Mock()))

    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_production_rejects_missing_commerce_database_configuration() -> None:
    settings = _settings(
        environment="production",
        database_url="postgresql+psycopg://user:password@localhost/resolveai",
    )

    with pytest.raises(ValueError, match="COMMERCE_DATABASE_URL|synthetic order fixtures"):
        create_app(settings=settings)


def test_production_rejects_bundled_lexical_policy_retrieval() -> None:
    settings = _settings(
        environment="production",
        database_url="postgresql+psycopg://user:password@localhost/resolveai",
    )

    with pytest.raises(ValueError, match="managed PostgreSQL policy retrieval"):
        create_app(settings=settings, commerce_repository=Mock())


def test_production_order_lookup_does_not_fall_back_to_demo_fixtures(monkeypatch) -> None:
    settings = _settings(
        environment="production",
        database_url="postgresql+psycopg://user:password@localhost/resolveai",
    )
    settings.policy_retrieval = "semantic"
    local_engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    monkeypatch.setattr(
        "backend.app.services.in_memory.create_database_engine",
        lambda database_url: local_engine,
    )

    class _ProductionAuth:
        def __init__(self, *args, **kwargs):
            del args, kwargs

        def actor_for_session(self, token):
            if token != "synthetic-test-session":
                return None
            return ActorSummary(
                actor_id="customer_001",
                display_name="Alice",
                role="customer",
                customer_id="customer_001",
                permissions=["orders:read:self"],
            )

    class _MissingCommerceRepository:
        def order_for_customer(self, public_order_id, customer_id):
            del public_order_id, customer_id
            return None

        def database_ready(self):
            return True

    monkeypatch.setattr("backend.app.api.app.AuthSessionStore", _ProductionAuth)
    client = TestClient(
        create_app(settings=settings, commerce_repository=_MissingCommerceRepository())
    )

    response = client.get(
        "/api/v1/orders/order_1001",
        headers={"Authorization": "Bearer synthetic-test-session"},
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "order_not_found"


def test_login_rate_limit_returns_retry_guidance_and_ignores_spoofed_forwarding() -> None:
    client = TestClient(create_app(settings=_settings(login_limit=2)))
    headers = {"X-Forwarded-For": "203.0.113.20"}
    for _ in range(2):
        assert client.post(
            "/api/v1/auth/login",
            json={"username": "alice", "password": "wrong"},
            headers=headers,
        ).status_code == 401
    limited = client.post(
        "/api/v1/auth/login",
        json={"username": "alice", "password": "wrong"},
        headers={"X-Forwarded-For": "198.51.100.40"},
    )
    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) >= 1
    assert limited.json()["error"]["code"] == "rate_limited"


def test_forwarded_ip_is_used_only_for_explicitly_trusted_proxy() -> None:
    assert client_ip(
        remote="10.0.0.5",
        forwarded_for="203.0.113.20",
        trusted_networks=(),
    ) == "10.0.0.5"
    assert client_ip(
        remote="10.0.0.5",
        forwarded_for="203.0.113.20",
        trusted_networks=(__import__("ipaddress").ip_network("10.0.0.0/8"),),
    ) == "203.0.113.20"


def test_admission_limit_is_atomic_under_concurrent_requests() -> None:
    limiter = AdmissionLimiter(limit=1, window_seconds=60)
    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(lambda _: limiter.check(("same-user",)), range(8)))
    assert sum(result.allowed for result in results) == 1
    assert all(result.retry_after_seconds >= 1 for result in results if not result.allowed)


def test_malformed_session_tokens_fail_closed_without_server_error() -> None:
    store = AuthSessionStore((), secret_key="s" * 32, ttl_seconds=60)

    assert store.actor_for_session("not-ascii-\u00e9") is None
    assert store.revoke("not-ascii-\u00e9") is False


class _FakeConnection:
    def __init__(self, version: str | None):
        self.version = version

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, statement):
        result = Mock()
        if "version_num" in str(statement):
            result.scalar_one_or_none.return_value = self.version
        return result


def _fake_postgres_repository(monkeypatch, *, version: str | None, tables: set[str]):
    engine = Mock()
    engine.dialect.name = "postgresql"
    engine.connect.return_value = _FakeConnection(version)
    monkeypatch.setattr(
        "backend.app.db.conversations.inspect",
        lambda connection: Mock(get_table_names=lambda: sorted(tables)),
    )
    repository = ConversationRepository.__new__(ConversationRepository)
    repository._engine = engine
    repository._expected_alembic_head = SUPPORTED_ALEMBIC_HEAD
    return repository


def test_postgres_readiness_requires_supported_head_and_schema(monkeypatch) -> None:
    ready = _fake_postgres_repository(
        monkeypatch,
        version=SUPPORTED_ALEMBIC_HEAD,
        tables=set(REQUIRED_POSTGRES_TABLES),
    )
    assert ready.database_ready() is True

    stale = _fake_postgres_repository(
        monkeypatch,
        version="20261124_09",
        tables=set(REQUIRED_POSTGRES_TABLES),
    )
    assert stale.database_ready() is False

    missing = _fake_postgres_repository(
        monkeypatch,
        version=SUPPORTED_ALEMBIC_HEAD,
        tables=set(REQUIRED_POSTGRES_TABLES) - {"policy_index_jobs"},
    )
    assert missing.database_ready() is False

def test_production_rejects_injected_legacy_retriever():
    from backend.app.rag.pgvector_store import PgVectorPolicyRetriever

    settings = _settings(
        environment="production",
        database_url="postgresql+psycopg://user:password@localhost/resolveai",
    )
    settings.policy_retrieval = "semantic"
    retriever = PgVectorPolicyRetriever(settings.database_url, Mock())
    try:
        with pytest.raises(ValueError, match="managed PostgreSQL policy retrieval"):
            create_app(
                settings=settings, policy_retriever=retriever,
                commerce_repository=Mock(),
            )
    finally:
        retriever.close()


def test_production_catalog_does_not_expose_bundled_records(monkeypatch):
    settings = _settings(
        environment="production",
        database_url="postgresql+psycopg://user:password@localhost/resolveai",
    )
    settings.policy_retrieval = "semantic"
    local_engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    monkeypatch.setattr(
        "backend.app.services.in_memory.create_database_engine",
        lambda _url: local_engine,
    )

    class AdminAuth:
        def __init__(self, *args, **kwargs):
            pass

        def actor_for_session(self, token):
            if token != "synthetic-admin-session":
                return None
            return ActorSummary(
                actor_id="merchant_admin_001", display_name="Admin",
                role="merchant_admin", customer_id=None,
                permissions=["workspace:admin"],
            )

    monkeypatch.setattr("backend.app.api.app.AuthSessionStore", AdminAuth)
    commerce = Mock()
    commerce.database_ready.return_value = True
    app = create_app(settings=settings, commerce_repository=commerce)
    client = TestClient(app)
    headers = {"Authorization": "Bearer synthetic-admin-session"}
    assert app.state.policy_retriever.managed_only
    catalog = client.get("/api/v1/knowledge/policies", headers=headers)
    assert catalog.status_code == 200
    assert catalog.json()["policies"] == []
    detail = client.get("/api/v1/knowledge/policies/delivery-policy", headers=headers)
    assert detail.status_code == 404
    assert client.get("/api/v1/knowledge/policies").status_code == 401
    from backend.app.db.policies import PolicySection
    app.state.service.policy_repository.create(
        actor_id="merchant_admin_001", document_id="managed-only-test",
        title="Managed test", visibility="public",
        sections=[PolicySection("Scope", "Synthetic managed policy.")],
    )
    catalog = client.get("/api/v1/knowledge/policies", headers=headers)
    assert catalog.status_code == 200
    assert any(p["document_id"] == "managed-only-test" for p in catalog.json()["policies"])
    assert client.get("/api/v1/knowledge/policies/managed-only-test", headers=headers).status_code == 200
    app.state.policy_retriever.close()
    local_engine.dispose()
