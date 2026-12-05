"""Offline and isolated checks for the reconciled migration chain."""

import importlib
from io import StringIO
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from backend.app.db.conversations import REQUIRED_POSTGRES_TABLES, SUPPORTED_ALEMBIC_HEAD


def test_revision_chain_and_readiness_contract():
    backend = Path(__file__).resolve().parents[2]
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "migrations"))
    script = ScriptDirectory.from_config(config)
    assert script.get_heads() == [SUPPORTED_ALEMBIC_HEAD] == ["20261204_13"]
    assert script.get_revision("20261204_13").down_revision == "20261202_12"
    assert script.get_revision("20261202_12").down_revision == "20261202_11"
    assert script.get_revision("20261202_11").down_revision == "20261124_10"
    assert {
        "internal_notes", "operational_activity_log", "knowledge_gaps",
        "ai_evaluation_authorizations",
    } <= REQUIRED_POSTGRES_TABLES


def test_deployment_template_uses_supported_schema_head():
    root = Path(__file__).resolve().parents[3]
    template = (root / "render.yaml").read_text(encoding="utf-8")
    assert f'key: RESOLVEAI_SUPPORTED_ALEMBIC_HEAD\n        value: "{SUPPORTED_ALEMBIC_HEAD}"' in template
    assert (
        "startCommand: uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT"
        in template
    )
    assert "healthCheckPath: /readyz" in template
    assert "autoDeployTrigger: off" in template


def test_deployment_preparation_distinguishes_code_head_and_database_revision():
    root = Path(__file__).resolve().parents[3]
    guide = (root / "docs" / "DEPLOYMENT_PREPARATION.md").read_text(
        encoding="utf-8"
    )
    assert f"RESOLVEAI_SUPPORTED_ALEMBIC_HEAD={SUPPORTED_ALEMBIC_HEAD}" in guide
    assert "`alembic heads`" in guide
    assert "`alembic current`" in guide
    assert "RESOLVEAI_DATABASE_URL" in guide
    assert "backend/migrations/env.py" in guide


def test_alembic_environment_uses_explicit_database_url_without_connecting(
    monkeypatch,
):
    backend = Path(__file__).resolve().parents[2]
    config = Config(str(backend / "alembic.ini"), output_buffer=StringIO())
    config.set_main_option("script_location", str(backend / "migrations"))
    # A deliberately unusable ini URL proves that env.py applies the explicit
    # variable. Offline upgrade through head renders every migration without
    # opening a DB connection or executing the generated SQL.
    config.set_main_option("sqlalchemy.url", "unusable://local-fallback")
    monkeypatch.setenv(
        "RESOLVEAI_DATABASE_URL",
        "postgresql+psycopg://offline:offline@127.0.0.1/offline",
    )

    command.upgrade(config, "head", sql=True)
    generated_sql = config.output_buffer.getvalue()
    assert "CREATE TABLE" in generated_sql
    assert SUPPORTED_ALEMBIC_HEAD in generated_sql


def test_alembic_offline_mode_uses_ini_url_when_database_variable_is_missing(
    monkeypatch,
):
    backend = Path(__file__).resolve().parents[2]
    config = Config(str(backend / "alembic.ini"), output_buffer=StringIO())
    config.set_main_option("script_location", str(backend / "migrations"))
    config.set_main_option(
        "sqlalchemy.url",
        "postgresql+psycopg://offline:offline@127.0.0.1/offline",
    )
    monkeypatch.delenv("RESOLVEAI_DATABASE_URL", raising=False)

    command.upgrade(config, "head", sql=True)
    generated_sql = config.output_buffer.getvalue()
    assert "CREATE TABLE" in generated_sql
    assert SUPPORTED_ALEMBIC_HEAD in generated_sql


def test_revisions_upgrade_downgrade_and_constraints_in_isolated_sqlite():
    note = importlib.import_module("backend.migrations.versions.20261202_11_internal_notes")
    operations = importlib.import_module("backend.migrations.versions.20261202_12_operational_activity_knowledge_gaps")
    authorization = importlib.import_module("backend.migrations.versions.20261204_13_evaluation_authorizations")
    engine = create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("PRAGMA foreign_keys=ON"))
        connection.execute(text("CREATE TABLE conversations (conversation_id VARCHAR(128) PRIMARY KEY)"))
        connection.execute(text("CREATE TABLE conversation_messages (message_id VARCHAR(128) PRIMARY KEY)"))
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            note.upgrade()
            operations.upgrade()
            authorization.upgrade()
            assert {
                "internal_notes", "operational_activity_log", "knowledge_gaps",
                "ai_evaluation_authorizations",
            } <= set(inspect(connection).get_table_names())
            connection.execute(text("INSERT INTO conversations VALUES ('c')"))
            with pytest.raises(IntegrityError):
                connection.execute(text("INSERT INTO internal_notes VALUES ('n', 'c', 's', ' ', '2026-01-01')"))
            with pytest.raises(IntegrityError):
                connection.execute(text(
                    "INSERT INTO ai_evaluation_authorizations VALUES "
                    "('grant', 'experiment:test', '[\"groq:model\"]', 1, 1, 257, "
                    "'ISSUED', '2026-12-04', '2026-12-05', NULL)"
                ))
            authorization.downgrade()
            operations.downgrade()
            note.downgrade()
            assert "internal_notes" not in inspect(connection).get_table_names()
            assert "ai_evaluation_authorizations" not in inspect(connection).get_table_names()
            note.upgrade()
            operations.upgrade()
            authorization.upgrade()
            assert "knowledge_gaps" in inspect(connection).get_table_names()
    engine.dispose()
