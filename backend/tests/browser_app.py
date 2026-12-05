"""Synthetic Playwright-only app factory. Never load the owner's .env.

The ordinary production entry point is unchanged. This factory has no
configurable database, credentials, external provider or local model source.
"""
from __future__ import annotations

import os

from backend.app.config import ResolveAISettings


class BrowserTestSettings(ResolveAISettings):
    @classmethod
    def settings_customise_sources(
        cls, settings_cls, init_settings, env_settings, dotenv_settings, file_secret_settings
    ):
        return (init_settings,)


def build_browser_settings(frontend_port: str, *, login_rate_limit: int = 10) -> ResolveAISettings:
    if not frontend_port.isascii() or not frontend_port.isdecimal() or not 1 <= int(frontend_port) <= 65535:
        raise ValueError("browser test frontend port must be a valid TCP port")
    if isinstance(login_rate_limit, bool) or not isinstance(login_rate_limit, int) or not 1 <= login_rate_limit <= 10_000:
        raise ValueError("browser test login limit must be between 1 and 10000")
    port = int(frontend_port)
    return BrowserTestSettings(
        _env_file=None,
        environment="local",
        database_url="sqlite+pysqlite:///:memory:",
        commerce_database_url=None,
        demo_auth_enabled=True,
        production_auth_enabled=False,
        external_inference_enabled=False,
        model_discovery_enabled=False,
        evaluation_enabled=False,
        zero_cost_mode=True,
        provider_request_quota=0,
        provider_token_quota=0,
        policy_retrieval="lexical",
        local_policy_model="",
        login_rate_limit=login_rate_limit,
        cors_origins=f"http://127.0.0.1:{port},http://localhost:{port}",
    )


def create_browser_app():
    from backend.app.api import create_app

    # The shared E2E server handles many synthetic sign-ins in one process;
    # keep the default factory limit at 10, but allow the explicit local test
    # runner to raise it without reading owner or production settings.
    raw_login_limit = os.environ.get("RESOLVEAI_PLAYWRIGHT_LOGIN_RATE_LIMIT", "10")
    if not raw_login_limit.isascii() or not raw_login_limit.isdecimal():
        raise ValueError("browser test login limit must be an integer")
    return create_app(settings=build_browser_settings(
        os.environ.get("RESOLVEAI_PLAYWRIGHT_FRONTEND_PORT", "18672"),
        login_rate_limit=int(raw_login_limit),
    ))
