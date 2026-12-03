from __future__ import annotations

from types import SimpleNamespace

import pytest

from backend.app.ai.local_transformers import LocalTransformersPolicyAnswerProvider
from backend.app.api.app import (
    _configured_external_policy_response_provider,
    _configured_policy_response_provider,
)
from backend.app.config import ResolveAISettings


def test_local_model_provider_is_disabled_without_explicit_configuration(monkeypatch) -> None:
    monkeypatch.delenv("RESOLVEAI_LOCAL_POLICY_MODEL", raising=False)

    assert _configured_policy_response_provider() is None


def test_external_provider_data_plane_is_disabled_by_default() -> None:
    assert _configured_external_policy_response_provider(ResolveAISettings(_env_file=None)) is None


def test_external_startup_initializes_customer_and_account_quota_scopes(monkeypatch) -> None:
    import backend.app.api.app as app_module

    model = SimpleNamespace(
        model_key="groq:qualified",
        provider="groq",
        model_id="qualified",
        quota_scope="groq:qualified",
    )
    captured: dict[str, object] = {}

    class FakeRegistry:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        def list(self):
            return (model,)

    class FakeLedger:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        def ensure_scopes(self, *configs) -> None:
            captured["configs"] = configs

    monkeypatch.setattr(app_module, "ModelRegistry", FakeRegistry)
    monkeypatch.setattr(app_module, "QuotaLedger", FakeLedger)
    monkeypatch.setattr(
        app_module, "build_provider_adapter",
        lambda *_args, **_kwargs: SimpleNamespace(provider="groq", model_id="qualified"),
    )
    settings = ResolveAISettings(
        _env_file=None,
        database_url="postgresql://synthetic.invalid/resolveai",
        external_inference_enabled=True,
        zero_cost_mode=False,
        provider_request_quota=48,
        provider_token_quota=50_000,
        provider_max_concurrency=2,
        customer_provider_limits_json='{"groq":{"rpm":5,"tpm":10000,"rpd":40,"tpd":40000,"concurrency":1}}',
        groq_enabled=True,
        groq_model="qualified",
        groq_api_key="synthetic-key",
    )

    provider = _configured_external_policy_response_provider(settings)

    assert provider is not None
    configs = captured["configs"]
    by_key = {config.scope_key: config for config in configs}
    assert set(by_key) == {
        "groq:qualified", "account:groq",
        "rolling:account:groq:minute", "rolling:account:groq:day",
    }
    assert by_key["account:groq"].request_limit == 48
    assert by_key["rolling:account:groq:minute"].request_limit == 5
    assert by_key["rolling:account:groq:minute"].token_limit == 10_000
    assert by_key["rolling:account:groq:minute"].window_seconds == 60
    assert by_key["rolling:account:groq:day"].token_limit == 40_000
    assert by_key["rolling:account:groq:day"].concurrency_limit == 1

    # Keys alone do not authorize a provider without explicit account caps.
    assert _configured_external_policy_response_provider(
        settings.model_copy(update={"customer_provider_limits_json": "{}"})
    ) is None


def test_evaluation_mode_keeps_external_customer_provider_disabled() -> None:
    settings = ResolveAISettings(
        _env_file=None,
        external_inference_enabled=True,
        zero_cost_mode=False,
        provider_request_quota=48,
        provider_token_quota=50_000,
        evaluation_enabled=True,
    )
    assert _configured_external_policy_response_provider(settings) is None


def test_local_model_provider_is_local_only_and_lazy(monkeypatch) -> None:
    monkeypatch.setenv("RESOLVEAI_LOCAL_POLICY_MODEL", "C:/models/example")
    monkeypatch.setenv("RESOLVEAI_LOCAL_POLICY_TIMEOUT_SECONDS", "3.5")

    provider = _configured_policy_response_provider()

    assert isinstance(provider, LocalTransformersPolicyAnswerProvider)
    assert provider.model_name == "C:/models/example"
    assert provider.timeout_seconds == 3.5


def test_local_model_provider_rejects_invalid_timeout_configuration(monkeypatch) -> None:
    monkeypatch.setenv("RESOLVEAI_LOCAL_POLICY_MODEL", "C:/models/example")
    monkeypatch.setenv("RESOLVEAI_LOCAL_POLICY_TIMEOUT_SECONDS", "not-a-number")

    with pytest.raises(ValueError, match="must be numeric"):
        _configured_policy_response_provider()


def test_explicit_provider_settings_do_not_reload_global_configuration(monkeypatch) -> None:
    import backend.app.api.app as app_module

    settings = ResolveAISettings(
        _env_file=None,
        local_policy_model="synthetic-local-model",
        local_policy_timeout_seconds=2.5,
        external_inference_enabled=False,
    )

    def unexpected_settings_read():
        pytest.fail("explicit provider settings must not reload global configuration")

    monkeypatch.setattr(app_module, "get_settings", unexpected_settings_read)
    provider = _configured_policy_response_provider(settings)
    assert isinstance(provider, LocalTransformersPolicyAnswerProvider)
    assert provider.model_name == "synthetic-local-model"
    assert provider.timeout_seconds == 2.5


def test_create_app_keeps_explicit_safe_provider_settings(monkeypatch) -> None:
    import backend.app.api.app as app_module

    settings = ResolveAISettings(
        _env_file=None,
        environment="local",
        database_url="sqlite+pysqlite:///:memory:",
        commerce_database_url=None,
        cors_origins="http://127.0.0.1:5173",
        demo_auth_enabled=True,
        production_auth_enabled=False,
        policy_retrieval="lexical",
        local_policy_model="",
        external_inference_enabled=False,
        zero_cost_mode=True,
        evaluation_enabled=False,
        model_discovery_enabled=False,
        provider_request_quota=0,
        provider_token_quota=0,
    )
    # Pollution after explicit configuration is resolved must not cause
    # application construction to load another settings object.
    monkeypatch.setenv("RESOLVEAI_LOCAL_POLICY_MODEL", "unexpected-inherited-model")
    monkeypatch.setenv("RESOLVEAI_DATABASE_URL", "postgresql://sentinel.invalid/never-connect")
    monkeypatch.setenv("RESOLVEAI_EXTERNAL_INFERENCE_ENABLED", "true")

    def unexpected_settings_read():
        pytest.fail("create_app must not reload global provider settings")

    monkeypatch.setattr(app_module, "get_settings", unexpected_settings_read)
    app = app_module.create_app(settings=settings)

    assert app.state.service._response_provider is None
