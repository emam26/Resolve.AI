from fastapi.testclient import TestClient
import pytest

from backend.tests.browser_app import BrowserTestSettings, build_browser_settings, create_browser_app


def test_browser_factory_ignores_owner_environment_and_dotenv(monkeypatch, tmp_path):
    fake_dotenv = tmp_path / ".env"
    fake_dotenv.write_text(
        "RESOLVEAI_COMMERCE_DATABASE_URL=postgresql://dummy@never-connect.invalid/owner\n"
        "RESOLVEAI_LOCAL_POLICY_MODEL=never-download-model\n"
        "RESOLVEAI_LOGIN_RATE_LIMIT=1\n"
        "GROQ_API_KEY=synthetic-dotenv-sentinel\n",
        encoding="utf-8",
    )
    monkeypatch.setitem(BrowserTestSettings.model_config, "env_file", str(fake_dotenv))
    for name, value in {
        "RESOLVEAI_DATABASE_URL": "postgresql://dummy@never-connect.invalid/owner",
        "database_url": "postgresql://dummy@never-connect.invalid/other",
        "RESOLVEAI_ENVIRONMENT": "production",
        "RESOLVEAI_EXTERNAL_INFERENCE_ENABLED": "true",
        "RESOLVEAI_ZERO_COST_MODE": "false",
        "RESOLVEAI_GROQ_ENABLED": "true",
        "groq_api_key": "synthetic-inherited-sentinel",
        "RESOLVEAI_REQUEST_RATE_LIMIT": "1",
        "RESOLVEAI_PLAYWRIGHT_FRONTEND_PORT": "18672",
    }.items():
        monkeypatch.setenv(name, value)
    settings = build_browser_settings("18672")
    assert settings.environment == "local"
    assert settings.database_url == "sqlite+pysqlite:///:memory:"
    assert settings.commerce_database_url is None
    assert settings.groq_api_key is None
    assert settings.external_inference_enabled is False
    assert settings.zero_cost_mode is True
    assert not settings.groq_enabled
    assert settings.local_policy_model == ""
    assert settings.login_rate_limit == 10
    assert settings.request_rate_limit == 120

    def reject_global_settings():
        raise AssertionError("browser factory must not reload global settings")

    monkeypatch.setattr("backend.app.api.app.get_settings", reject_global_settings)
    with TestClient(create_browser_app()) as client:
        assert client.get("/healthz").status_code == 200
        response = client.post(
            "/api/v1/auth/demo-login",
            json={"demo_actor_id": "merchant_admin_001"},
        )
        assert response.status_code == 200
        monitor = client.get(
            "/api/v1/workspace/ai-gateway",
            headers={"Authorization": "Bearer " + response.json()["session_id"]},
        )
        assert monitor.status_code == 200
        assert monitor.json()["status"] == "disabled"
        assert all(not item["credential_present"] for item in monitor.json()["providers"])


@pytest.mark.parametrize("port", ["0", "65536", "https://not-local.invalid", "123;echo", ""])
def test_browser_settings_reject_invalid_port(port):
    with pytest.raises(ValueError, match="valid TCP port"):
        build_browser_settings(port)
