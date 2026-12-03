"""Local deterministic admin preview: real authorization and retrieval, no model."""

from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from backend.app.api import create_app
from backend.app.config import ResolveAISettings


PATH = "/api/v1/knowledge/playground"


def _client(**kwargs):
    provider = Mock()
    settings = ResolveAISettings(
        _env_file=None, environment="local",
        database_url="sqlite+pysqlite:///:memory:",
        demo_auth_enabled=True, production_auth_enabled=False,
        external_inference_enabled=False, zero_cost_mode=True,
        provider_request_quota=0, provider_token_quota=0,
    )
    app = create_app(
        database_url="sqlite+pysqlite:///:memory:",
        settings=settings, response_provider=provider, **kwargs,
    )
    return TestClient(app), provider


def _login(client, actor="merchant_admin_001"):
    result = client.post("/api/v1/auth/demo-login", json={"demo_actor_id": actor})
    assert result.status_code == 200
    return {"Authorization": f"Bearer {result.json()['session_id']}"}


@pytest.mark.parametrize("actor", ["customer_001", "support_001", "refund_approver_001"])
def test_preview_requires_admin(actor):
    client, provider = _client()
    assert client.post(PATH, json={"query": "shipment delayed"}).status_code == 401
    headers = _login(client, actor)
    assert client.post(PATH, json={"query": "shipment delayed"}, headers=headers).status_code == 403
    assert client.post(PATH, json={}, headers=headers).status_code == 403
    provider.generate.assert_not_called()


def test_preview_returns_grounded_public_policy_and_handoff():
    client, provider = _client()
    headers = _login(client)
    before = client.get("/api/v1/ops/summary", headers=headers).json()
    response = client.post(PATH, json={"query": "  shipment delayed  "}, headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["grounded"] is True
    assert body["needs_handoff"] is False
    assert body["generation_mode"] == "deterministic"
    assert body["retrieval_mode"] == "lexical"
    assert body["citation_ids"] == ["evidence-1"]
    assert body["evidence"][0]["document_version"] == "v2"
    assert all(e["visibility"] == "public" for e in body["evidence"])
    unknown = client.post(PATH, json={"query": "explain moon cheese logistics"}, headers=headers)
    assert unknown.status_code == 200
    assert unknown.json()["needs_handoff"] is True
    assert unknown.json()["answer"] is None
    assert unknown.json()["evidence"] == []
    for query in ("   ", "x" * 501):
        assert client.post(PATH, json={"query": query}, headers=headers).status_code == 422
    after = client.get("/api/v1/ops/summary", headers=headers).json()
    assert before == after
    provider.generate.assert_not_called()


def test_preview_configured_retriever_failure_does_not_fall_back():
    retriever = Mock(spec=["retrieve_published_policy"])
    retriever.retrieve_published_policy.side_effect = RuntimeError("unavailable")
    client, provider = _client(policy_retriever=retriever)
    response = client.post(PATH, json={"query": "shipment delayed"}, headers=_login(client))
    assert response.status_code == 200
    assert response.json()["retrieval_mode"] == "semantic_unavailable"
    assert response.json()["needs_handoff"] is True
    assert response.json()["evidence"] == []
    provider.generate.assert_not_called()


def test_evaluation_report_admin_only_and_invalid_snapshot_fails_closed(monkeypatch):
    from pathlib import Path
    client, _ = _client()
    path = "/api/v1/knowledge/evaluation-report"
    assert client.get(path).status_code == 401
    assert client.get(path, headers=_login(client, "support_001")).status_code == 403
    headers = _login(client)
    result = client.get(path, headers=headers)
    assert result.status_code == 200
    assert result.json()["status"] in {"current", "historical"}
    assert result.json()["report"]["case_count"] == 15
    original = Path.read_bytes
    def broken_snapshot(self):
        if self.name == "evaluation_snapshot.json":
            return b'{"metrics": "not valid"}'
        return original(self)
    monkeypatch.setattr(Path, "read_bytes", broken_snapshot)
    assert client.get(path, headers=headers).json() == {"status": "unavailable", "report": None}
