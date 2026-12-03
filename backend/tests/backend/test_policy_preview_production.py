"""Production preview provenance boundary, with no PostgreSQL or model calls."""

import json
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import StaticPool

from backend.app.api import create_app
from backend.app.config import ResolveAISettings
from backend.app.contracts import ActorSummary
from backend.app.db.policies import PolicySection
from backend.app.rag.models import PolicyEvidence
from backend.app.rag.pgvector_store import PgVectorPolicyRetriever
from backend.app.services.auth import RateLimitResult, hash_password


PATH = "/api/v1/knowledge/playground"
QUERY = "What is the synthetic shipping policy?"
TEXT = "Synthetic shipments are dispatched within two business days."


class InjectedManagedRetriever(PgVectorPolicyRetriever):
    """Satisfy the production type boundary without creating a network engine."""

    def __init__(self):
        self._managed_only = True
        self.retrieve_published_policy = Mock(return_value=[])
        self.retrieve_published_policy_candidates = Mock(return_value=[])


@pytest.fixture
def preview(monkeypatch):
    engine = create_engine("sqlite+pysqlite:///:memory:",
                           connect_args={"check_same_thread": False}, poolclass=StaticPool)
    monkeypatch.setattr("backend.app.services.in_memory.create_database_engine", lambda _url: engine)

    class AdminAuth:
        def __init__(self, *args, **kwargs):
            pass

        def actor_for_session(self, token):
            if token != "synthetic-admin-session":
                return None
            return ActorSummary(actor_id="merchant_admin_001", display_name="Admin",
                                role="merchant_admin", customer_id=None,
                                permissions=["workspace:admin"])

    monkeypatch.setattr("backend.app.api.app.AuthSessionStore", AdminAuth)
    limiter = Mock()
    limiter.check.return_value = RateLimitResult(True, 0)
    monkeypatch.setattr("backend.app.api.app.AdmissionLimiter", Mock(return_value=limiter))
    settings = ResolveAISettings(
        _env_file=None, environment="production",
        database_url="postgresql+psycopg://synthetic:synthetic@localhost/synthetic",
        cors_origins="https://resolveai.example", production_auth_enabled=True,
        demo_auth_enabled=False, auth_secret_key="s" * 32,
        production_auth_users_json=json.dumps([{
            "username": "synthetic", "password_hash": hash_password("synthetic-password"),
            "actor_id": "merchant_admin_001", "role": "merchant_admin",
            "display_name": "Admin", "customer_id": None, "permissions": ["workspace:admin"],
        }]),
        policy_retrieval="semantic", external_inference_enabled=False, zero_cost_mode=True,
    )
    retriever = InjectedManagedRetriever()
    provider = Mock()
    commerce = Mock()
    commerce.database_ready.return_value = True
    app = create_app(settings=settings, policy_retriever=retriever,
                     policy_index_updater=lambda _policy: "READY",
                     commerce_repository=commerce, response_provider=provider)
    client = TestClient(app)
    repository = app.state.service.policy_repository
    headers = {"Authorization": "Bearer synthetic-admin-session"}

    def publish(document_id="managed-shipping", version="v1", visibility="public"):
        repository.create(actor_id="merchant_admin_001", document_id=document_id,
                          document_version=version, release_id=f"release-{document_id}-{version}",
                          visibility=visibility, sections=[PolicySection("Shipping", TEXT)])
        return repository.publish(document_id, version, actor_id="merchant_admin_001")

    def evidence(version, **changes):
        fields = dict(document_id=version.document_id, document_version=version.document_version,
                      section="Shipping", release_id=version.release_id, visibility="public",
                      status="published", is_active=True, score=0.99, text=TEXT)
        fields.update(changes)
        return PolicyEvidence(**fields)

    yield client, repository, retriever, provider, headers, publish, evidence
    client.close()
    engine.dispose()


def assert_handoff(response):
    assert response.status_code == 200
    body = response.json()
    assert body["answer"] is None
    assert body["evidence"] == []
    assert body["citation_ids"] == []
    assert body["grounded"] is False
    assert body["needs_handoff"] is True


def test_active_managed_public_evidence_is_returned_exactly(preview):
    client, repository, retriever, provider, headers, publish, evidence = preview
    version = publish()
    retriever.retrieve_published_policy.return_value = [evidence(version)]
    response = client.post(PATH, headers=headers, json={"query": QUERY})
    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == TEXT
    assert body["grounded"] is True and body["needs_handoff"] is False
    assert body["generation_mode"] == "deterministic"
    assert body["retrieval_mode"] == "semantic"
    assert body["citation_ids"] == ["evidence-1"]
    assert len(body["evidence"]) == 1
    assert body["evidence"][0]["text"] == TEXT
    assert body["evidence"][0]["release_id"] == version.release_id
    retriever.retrieve_published_policy.assert_called_once_with(QUERY, audience="customer", top_k=3)
    provider.generate.assert_not_called()


def test_superseded_managed_version_is_rejected(preview):
    client, repository, retriever, provider, headers, publish, evidence = preview
    old = publish()
    publish(version="v2")
    assert not repository.get(old.document_id, old.document_version).is_active
    retriever.retrieve_published_policy.return_value = [evidence(old)]
    assert_handoff(client.post(PATH, headers=headers, json={"query": QUERY}))
    provider.generate.assert_not_called()


@pytest.mark.parametrize("record_visibility,evidence_visibility", [("internal", "public"), ("internal", "internal")])
def test_internal_policy_cannot_be_exposed(preview, record_visibility, evidence_visibility):
    client, repository, retriever, provider, headers, publish, evidence = preview
    version = publish(visibility=record_visibility)
    retriever.retrieve_published_policy.return_value = [evidence(version, visibility=evidence_visibility)]
    assert_handoff(client.post(PATH, headers=headers, json={"query": QUERY}))
    provider.generate.assert_not_called()


@pytest.mark.parametrize("changes", [
    {"text": "Different stale synthetic text."},
    {"section": "Missing section"},
    {"release_id": "wrong-release"},
    {"document_version": "v99"},
    {"is_active": False},
])
def test_mismatched_or_inactive_evidence_is_rejected(preview, changes):
    client, repository, retriever, provider, headers, publish, evidence = preview
    version = publish()
    retriever.retrieve_published_policy.return_value = [evidence(version, **changes)]
    assert_handoff(client.post(PATH, headers=headers, json={"query": QUERY}))
    provider.generate.assert_not_called()


def test_repository_outage_fails_closed(preview, monkeypatch):
    client, repository, retriever, provider, headers, publish, evidence = preview
    version = publish()
    retriever.retrieve_published_policy.return_value = [evidence(version)]
    get = Mock(side_effect=OperationalError("select", {}, Exception("synthetic outage")))
    monkeypatch.setattr(repository, "get", get)
    assert_handoff(client.post(PATH, headers=headers, json={"query": QUERY}))
    get.assert_called_once_with(version.document_id, version.document_version)
    provider.generate.assert_not_called()
